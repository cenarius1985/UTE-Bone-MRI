"""Adaptador Twix/NPY y exportación multi-eco para Julia."""
import os
import json
import shutil
from pathlib import Path
from datetime import datetime
import numpy as np
from .reconstruccion import reconstruct, reconstruct_joint, ENGINE
from .parametros import parametros_efectivos
from .utils import (calculate_metrics, calculate_score_with_profile, compute_echo_scale_factor,
                    compute_global_max, find_data_files, parse_te_ms, save_metrics_to_excel)
from .guardar import save_reconstruction_organized, save_reconstruction_metrics

METHODS = ("cs", "sense", "rss")


def adc_nodes(path, points, projections):
    """Los vectores Siemens ya tienen el readout como eje rápido."""
    def flatten(x):
        x = np.squeeze(x)
        if x.shape == (points, projections):
            x = x.T
        elif x.shape not in ((projections, points), (points * projections,)):
            raise ValueError(f"Trayectoria {x.shape} incompatible con {points} x {projections}")
        return x.ravel()

    with np.load(path) as data:
        nodes = np.column_stack([flatten(data[k]) for k in ("ktraj_adc_x", "ktraj_adc_y")])
    peak = np.max(np.abs(nodes))
    if not np.isfinite(peak) or peak <= 0:
        raise ValueError("Trayectoria nula o no finita")
    return nodes / (2 * peak)


def process_file(raw_data_path, ktraj_path, output_dir, save_immediately=False,
                 tv_scale=1e-4, parametros=None, methods=METHODS, defer_score=False):
    p = parametros_efectivos(parametros if parametros is not None else {"tv_scale": tv_scale})
    name = os.path.splitext(os.path.basename(raw_data_path))[0]
    if raw_data_path.endswith(".npy"):
        raw = np.load(raw_data_path, mmap_mode="r")
    else:
        # Binario complejo sin cabecera. La API extrae antes los Twix Siemens.
        with np.load(ktraj_path) as d:
            points, projections = d["ktraj_adc_x"].squeeze().shape
        raw = np.fromfile(raw_data_path, dtype=np.complex64).reshape(points, -1, projections)
    points, channels, projections = raw.shape
    k = raw.transpose(1, 2, 0).reshape(channels, -1)
    images, meta = reconstruct(k, adc_nodes(ktraj_path, points, projections), p, methods)
    row = dict(filename=name, date=datetime.now().isoformat())
    row["recons"] = {**images, "metadata": meta}
    if not defer_score and not save_immediately:
        _score(row, images, p)
    if save_immediately:
        _export([row], output_dir, p, methods)
    return row


def _score(row, images, p):
    scores = {}
    for method, image in images.items():
        metrics = calculate_metrics(np.abs(image), profile=p["score_profile"])
        scores[method] = calculate_score_with_profile(metrics, p["score_profile"])
        row.update({f"{key}_{method}": value for key, value in metrics.items()})
        row[f"method_{method}"] = method.upper()
        row[f"score_{method}"] = scores[method]
    best = max(scores, key=scores.get)
    row.update(best_method=best.upper(), best_score=scores[best])


def _publish_registered(output, method, echoes):
    """El registro por rampa ya se aplicó antes de CG. Evitar otra interpolación."""
    root = Path(output) / method
    png = root/"png/magnitude_alineadas"
    module = root/"numpy/complex_alineadas"
    phase = root/"numpy/complex_fase_alineadas"
    mag = root/"numpy/magnitude_alineadas"
    for folder in (png, module, phase, mag):
        folder.mkdir(exist_ok=True)
    for echo in echoes:
        stem = echo["filename"]+"_"+method
        for suffix in (".png","_metadata.json"):
            shutil.copyfile(root/"png/magnitude"/(stem+"_magnitude"+suffix),
                            png/(stem+"_magnitude"+suffix))
        raw = root/"numpy/complex"/(stem+"_complex.npy")
        np.save(module/raw.name, np.abs(np.load(raw)))
        shutil.copyfile(raw, phase/raw.name)
        counts = root/"numpy/magnitude"/(stem+"_magnitude.npy")
        shutil.copyfile(counts, mag/counts.name)
    shifts = np.linalg.norm([e["ecc_shift_px"] for e in echoes],axis=1)
    metrics = dict(desplazamiento_promedio=float(shifts.mean()), desplazamiento_max=float(shifts.max()),
                   n_imagenes=len(echoes), complejos_alineados=len(echoes), source="joint_ecc_kspace")
    (png/"metrics.json").write_text(json.dumps(metrics),encoding="utf8")


def _export(rows, output, p, methods):
    # Una escala de adquisición por método. El percentil únicamente afecta al PNG.
    maximum, window, first = {}, {}, {}
    for m in methods:
        images = [row["recons"][m] for row in rows]
        maximum[m] = max(float(np.max(np.abs(x))) for x in images)
        window[m] = compute_global_max(images, p["norm_percentile"]) or maximum[m]
        first[m] = compute_global_max(images[:1], p["norm_percentile"])
    echoes = []
    for row in rows:
        name = row["filename"]
        images = row.pop("recons")
        meta = images["metadata"]
        _score(row, {m: images[m] for m in methods}, p)
        meta.update(filename=name, te_ms=parse_te_ms(name), png_gain={})
        for m in methods:
            peak = compute_global_max([images[m]], p["norm_percentile"])
            gain = compute_echo_scale_factor(peak, first[m], p["echo_max_amp"])
            meta["png_gain"][m] = gain
            save_reconstruction_organized(
                images[m], m, name, output, global_max=maximum[m], png_max=window[m],
                echo_scale_factor=gain, fov_mm=p["fov_mm"], tr_ms=p["tr_ms"], field_t=p["field_t"])
        save_reconstruction_metrics(*(meta["info"].get(m) for m in METHODS), name, output,
                                    {m: meta["info"][m] for m in methods if m not in METHODS})
        echoes.append(meta)
    for method in methods:
        if all(e["info"][method].get("registered") for e in echoes):
            _publish_registered(output, method, echoes)
    save_metrics_to_excel(rows, os.path.join(output, "metrics_summary.xlsx"))
    return dict(engine="MRIReco.jl/CUDA.jl" if p["engine"]=="mrireco" else ENGINE, echoes=echoes, magnitude_max=maximum,
                magnitude_gain={m: 65535 / v if v else 0 for m, v in maximum.items()},
                png_max=window, echo_scale_factor=1.0)


def process_batch(data_dir="test", ktraj_path=None, output_dir=None, tv_scale=1e-4,
                  parametros=None, methods=METHODS, on_progress=None):
    p = parametros_efectivos(parametros if parametros is not None else {"tv_scale": tv_scale})
    ktraj_path = ktraj_path or os.path.join(data_dir, "ktraj_data.npz")
    output_dir = output_dir or os.path.join(data_dir, "resultados")
    files = find_data_files(data_dir)
    if not files:
        raise ValueError("No hay ecos para reconstruir")
    def order(path):
        te = parse_te_ms(os.path.basename(path))
        return (te is None, te, path)
    files.sort(key=order)
    joint = [m for m in methods if m not in METHODS]
    single = [m for m in methods if m in METHODS]
    if joint:
        tes = [order(f)[1] for f in files]
        validate_series(tes, joint, p)
        dimensions = {np.load(f, mmap_mode="r").shape for f in files}
        if len(dimensions) != 1:
            raise ValueError("Geometrías distintas en reconstrucción conjunta")
        points, channels, projections = dimensions.pop()
        nodes = adc_nodes(ktraj_path, points, projections)
        if p["joint_ecc"] and "cs" not in single:
            single.append("cs")
    rows = []
    for index, path in enumerate(files, start=1):
        if single:
            row = process_file(path, ktraj_path, output_dir, parametros=p, methods=single, defer_score=True)
        else:
            row = dict(filename=os.path.splitext(os.path.basename(path))[0],
                       date=datetime.now().isoformat(), recons={"metadata": {"info": {}}})
        rows.append(row)
        if on_progress:
            on_progress(30 + (35 if joint else 60) * index // len(files), f"Eco {index}/{len(files)}")
    if joint:
        if on_progress:
            on_progress(68, "Reconstrucción conjunta multi-eco")
        cs = [row["recons"]["cs"] for row in rows] if p["joint_ecc"] else []
        stacks, meta = reconstruct_joint(files, nodes, tes, channels, p, joint, cs)
        phases, shifts = meta.pop("phases"), meta.pop("shifts")
        info = meta.pop("info")
        for j, row in enumerate(rows):
            images = row["recons"]
            echo = images["metadata"]
            if "cs" not in methods:
                images.pop("cs", None)
                echo["info"].pop("cs", None)
            images.update({m: stack[j] for m, stack in stacks.items()})
            echo.update(meta, phase_rad=phases[j], ecc_shift_px=shifts[j])
            echo["info"].update(info)
    shapes = {(r["recons"]["metadata"]["channels"], r["recons"]["metadata"]["samples"]) for r in rows}
    if len(shapes) != 1:
        raise ValueError("Los ecos tienen geometrías incompatibles")
    return _export(rows, output_dir, p, methods)


def validate_series(tes, methods, params):
    if len(tes)<2 or None in tes or len(set(tes))!=len(tes) or min(tes)<=0:
        raise ValueError("Se necesitan al menos dos TE positivos distintos (TE...us)")
    if set(methods).intersection(("m3","m4","w4d")) and len(tes)<4:
        raise ValueError("M3, M4 y W4D requieren al menos 4 ecos")
    if set(methods).intersection(("uniform","weighted","fisher")) and params["subspace_rank"]>len(tes):
        raise ValueError("El rango supera la cantidad de ecos")
    if "fisher" in methods and tes != [0.03,0.06,0.1,0.2,0.5,1,2.5,4,8,12.2,20,25]:
        raise ValueError("Fisher requiere los 12 TE del protocolo RESULTADOS-RECO-UTE")
