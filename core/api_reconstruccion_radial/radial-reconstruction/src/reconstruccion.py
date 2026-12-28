"""Un proceso Julia por servicio. Sólo viajan rutas privadas y opciones por stdin."""
import atexit
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock, Timer

import numpy as np

PROJECT = Path(__file__).resolve().parents[2] / "julia"
ENGINE = "Julia/CUDA.jl"
_lock = Lock()
_worker = None


@atexit.register
def shutdown():
    if _worker is not None and _worker.poll() is None:
        _worker.stdin.close()
        try:
            _worker.wait(timeout=10)
        except subprocess.TimeoutExpired:
            _worker.kill()
            _worker.wait()


def _request(request):
    global _worker
    with _lock:
        if _worker is None or _worker.poll() is not None:
            _worker = subprocess.Popen(
                ["julia", "--startup-file=no", f"--project={PROJECT}", str(PROJECT / "worker.jl")],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf8")
        timer = Timer(float(os.getenv("RECO_TIMEOUT_SECONDS", "1800")), _worker.kill)
        timer.start()
        try:
            print(json.dumps(request, allow_nan=False), file=_worker.stdin, flush=True)
            for line in _worker.stdout:
                if line.startswith("RECO "):
                    result = json.loads(line[5:])
                    if "error" in result:
                        raise RuntimeError(result["error"])
                    return result
            raise RuntimeError("Julia terminó sin respuesta. Revise CUDA, memoria y tiempo límite.")
        finally:
            timer.cancel()


def operator(op, data, axes=(), steps=10, **options):
    with TemporaryDirectory() as folder:
        path = Path(folder)
        np.save(path / "data.npy", np.asarray(data, dtype=np.complex64))
        _request(dict(op=op, dir=folder, steps=steps, axes=[i % data.ndim for i in axes], **options))
        return np.load(path / "out.npy")


def reconstruct(kspace, nodes, params, methods=("cs", "sense", "rss"), density="pipe"):
    """Nodos en ciclos/píxel y k-space [bobina, muestra] en el mismo orden ADC."""
    with TemporaryDirectory() as folder:
        path = Path(folder)
        np.save(path / "data.npy", np.asarray(kspace, dtype=np.complex64))
        np.save(path / "traj.npy", np.asarray(nodes, dtype=np.float32))
        meta = _request(dict(op="radial", dir=folder, methods=methods,
                             params={"engine":"cuda", **params, "density": density}))
        # Campos que también consumen las métricas históricas y la relaxometría.
        for key, row in meta["info"].items():
            row.update(method=key.upper(), processing_time_s=row["seconds"])
            if key == "rss":
                nc = meta["channels"]
                row.update(n_coils=nc, noise_model="noncentral_chi",
                           noise_floor_factor=math.sqrt(2) * math.exp(math.lgamma(nc + 0.5) - math.lgamma(nc)))
            elif key == "cs":
                row.update(method="Compressed_Sensing", regularizer="Total_Variation",
                           optimizer="ADMM", tv_scale=params["tv_scale"], kspace_normalized=True)
            else:
                row.update(optimizer="Conjugate_Gradient", tikhonov_param=params["tikhonov_param"],
                           noise_model="rician", kspace_normalized=True)
        return {key: np.load(path / f"{key}.npy") for key in methods}, meta


def extract_twix(files, destination, on_progress=None, *, joint=False):
    """Extrae VD/VE en orden ADC y verifica la identidad de canales por eco."""
    ids = None
    layouts = {}
    with TemporaryDirectory(dir=destination) as folder:
        for index, source in enumerate(files, start=1):
            result = _request(dict(op="twix", dir=folder, source=str(source)))
            if not joint and ids is not None and ids != result["ids"]:
                raise ValueError("Cambió el orden de las bobinas entre ecos")
            ids = result["ids"]
            target = Path(destination) / (Path(source).stem + "_kspace_data_Python.npy")
            layouts[target] = ids
            os.replace(Path(folder) / "raw.npy", target)
            if on_progress:
                on_progress(22 + 6 * index // len(files), f"Lectura VD/VE {index}/{len(files)}")
        if joint:
            return align_channels(layouts)
    return ids


def align_channels(layouts):
    """Selecciona bobinas comunes por ID conservando el orden del primer archivo."""
    if not layouts:
        raise ValueError("Serie vacía")
    first = next(iter(layouts.values()))
    common = [i for i in first if all(i in ids for ids in layouts.values())]
    if not common:
        raise ValueError("Los ecos no tienen bobinas comunes")
    for path, ids in layouts.items():
        if ids != common:
            raw = np.load(path, mmap_mode="r")
            selected = np.ascontiguousarray(raw[:, [ids.index(i) for i in common], :])
            del raw
            np.save(path, selected)
    return common


def reconstruct_joint(files, nodes, tes, channels, params, methods, cs):
    with TemporaryDirectory() as folder:
        path = Path(folder)
        np.save(path / "traj.npy", np.asarray(nodes, dtype=np.float32))
        if cs:
            np.save(path / "cs.npy", np.abs(np.stack(cs)))
        meta = _request(dict(op="joint", dir=folder, methods=methods, tes=tes,
                             channels=channels, files=[str(Path(f).resolve()) for f in files],
                             params={**params, "density": "pipe"}))
        for key, row in meta["info"].items():
            row.update(method=key.upper(), processing_time_s=row["seconds"],
                       tikhonov_param=params["tikhonov_param"])
        return {key: np.load(path / f"{key}.npy") for key in methods}, meta
