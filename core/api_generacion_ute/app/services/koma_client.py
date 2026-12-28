"""
Cliente del motor Julia/KomaMRI (PRD 16).

Llama a `POST /seq/ute` de koma-api (mismo docker network), recoge los
archivos que éste dejó en el staging compartido y los publica en el layout
canónico de sequence-api:

    SEQUENCES_DIR/YYYY-MM-DD/HHMMSS_<id>/<nombre>.seq + <nombre>_ktraj.npz

El .seq lo escribe Julia con el ramp sampling REAL (ADC multi-evento); el
ktraj .h5 de Julia se convierte aquí a .npz con las MISMAS claves que produce
el motor pypulseq (ktraj_adc_x/y, ktraj_x/y, t_adc, t_ktraj, t_excitation,
t_refocusing) para no romper consumidores.

Staging por archivo (no por HTTP): el .seq fiel a Nx0=500 pesa decenas de MB —
mismo patrón que mrireco_staging entre koma-api y reconstruction-api.
"""

import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict
from urllib.request import Request, urlopen

import numpy as np

from app.core.config import TIMEZONE

# Nombre de servicio Docker (red interna mri-net) — ver docker-compose.yml.
KOMA_API_URL = os.environ.get("KOMA_API_URL", "http://koma-api-diia:8007")
KOMA_STAGING_DIR = os.environ.get("KOMA_SEQ_STAGING_DIR", "/seq_staging")
KOMA_TIMEOUT_S = float(os.environ.get("KOMA_TIMEOUT_S", "900"))


def run_sequence_julia(params, output_dir: str, extra_params: dict | None = None) -> Dict[str, Any]:
    """
    Genera la secuencia con el motor komamri.

    Mismo contrato de retorno que `generation.run_sequence`:
      seq_path, npz_path, metadata_path, metadata, validation (+console_log).
    """
    os.makedirs(output_dir, exist_ok=True)

    # ── 1. Payload plano para Julia (request + avanzados, claves de uteseq.jl) ─
    avanzados = extra_params or {}
    jparams = {
        "fov": params.fov,
        "Nx0": params.Nx0,
        "oversamplingRadial": params.oversamplingRadial,
        "cs_undersampling_factor": params.cs_undersampling_factor,
        "alpha": params.alpha,
        "sliceThickness": params.sliceThickness,
        "TR": params.TR,
        "minRF_to_ADC_time": params.minRF_to_ADC_time_us * 1e-6,  # µs → s
        **avanzados,
    }
    name = params.sequence_name or "ute_koma"
    body = json.dumps({"name": name, "params": jparams}).encode("utf-8")

    req = Request(
        f"{KOMA_API_URL}/seq/ute",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=KOMA_TIMEOUT_S) as resp:
        result = json.loads(resp.read().decode("utf-8"))

    if "error" in result:
        raise RuntimeError(f"koma-api (motor Julia): {result['error']}")

    # ── 2. Recoger archivos del staging compartido ─────────────────────────────
    staging_dir = Path(KOMA_STAGING_DIR) / result["staging_date"] / result["staging_subdir"]
    if not staging_dir.is_dir():
        raise RuntimeError(f"koma-api no dejó archivos en el staging: {staging_dir}")

    seq_files = sorted(staging_dir.glob("*.seq"))
    if not seq_files:
        raise RuntimeError(f"koma-api no generó ningún .seq en {staging_dir}")
    seq_path = os.path.join(output_dir, seq_files[0].name)
    shutil.move(str(seq_files[0]), seq_path)

    h5_path = staging_dir / "ktraj.h5"
    npz_path = os.path.join(output_dir, f"{seq_files[0].stem}_ktraj.npz")
    _h5_to_npz(h5_path, npz_path)

    meta_path = staging_dir / "generator_meta.json"
    gen_meta = {}
    if meta_path.is_file():
        gen_meta = json.loads(meta_path.read_text(encoding="utf-8"))

    # El staging queda limpio (patrón mrireco_staging)
    shutil.rmtree(staging_dir, ignore_errors=True)

    # ── 3. Metadata con el MISMO esquema que el motor pypulseq ─────────────────
    metadata = _build_metadata(params, gen_meta, avanzados, seq_path, npz_path)
    metadata_path = os.path.join(output_dir, "metadata.json")
    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, ensure_ascii=False)

    validation = {
        "timing_ok": bool(gen_meta.get("validation", {}).get("roundtrip_ok")),
        "errors": [],
        "warnings": _warnings(gen_meta),
        "hardware_limits": {
            "max_grad_mT_m": round(float(params_dict(gen_meta, "max_grad", 18.0)), 2),
            "max_slew_T_m_s": round(float(params_dict(gen_meta, "max_slew", 30.0)), 2),
        },
        "sequence_report": gen_meta.get("console_log", ""),
        "motor": "komamri",
    }
    return {
        "seq_path": seq_path,
        "npz_path": npz_path,
        "metadata_path": metadata_path,
        "metadata": metadata,
        "validation": validation,
        "console_log": gen_meta.get("console_log", ""),
    }


def publish_epi(params: dict, output_dir: str):
    """Julia generates the protocol. Archive it using the sequence job layout."""
    req = Request(f"{KOMA_API_URL}/seq/epi-blipped",
                  data=json.dumps({"params": params, "stage": True}, allow_nan=False).encode(),
                  headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(req, timeout=KOMA_TIMEOUT_S) as resp:
        meta = json.load(resp)
    if "error" in meta:
        raise ValueError(meta.get("field", meta["error"]))
    root = Path(KOMA_STAGING_DIR).resolve()
    stage = (root / meta.pop("staging_subdir")).resolve()
    if stage.parent != root or not stage.name.startswith("epi_") or not stage.is_dir():
        raise RuntimeError("epi_staging")
    out = Path(output_dir)
    seq = out / "epi_blipped.seq"
    npz = out / "epi_blipped_ktraj.npz"
    try:
        out.mkdir(parents=True, exist_ok=False)
        _h5_to_npz(stage / "ktraj.h5", str(npz))
        shutil.move(str(stage / seq.name), str(seq))
        meta.update(generated_at=datetime.now(tz=TIMEZONE).isoformat(), motor="komamri",
                    files={"seq": seq.name, "npz": npz.name},
                    validation={"timing_ok": meta["timing_ok"], "hardware_limits": meta["diagnostics"]})
        (out / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return str(seq), str(npz), meta


def params_dict(gen_meta: dict, key: str, default: float) -> float:
    return (gen_meta.get("params") or {}).get(key, default)


def _warnings(gen_meta: dict) -> list:
    w = []
    adc = gen_meta.get("adc") or {}
    if adc.get("dwell_distintos", 0) and adc.get("dwell_distintos") > 1:
        w.append(
            f"ADC multi-evento: {adc.get('n_runs')} runs, "
            f"{adc.get('dwell_distintos')} dwells distintos "
            "(ramp sampling cuadrático real — PRD 16)."
        )
    rt = (gen_meta.get("validation") or {}).get("roundtrip_ok")
    if rt is False:
        w.append("Round-trip de tiempos FALLÓ: revisar generator_meta (no usar en escáner).")
    return w


def _h5_to_npz(h5_path: Path, npz_path: str) -> None:
    """Convierte el ktraj.h5 de Julia a .npz con las claves del motor pypulseq."""
    import h5py

    with h5py.File(str(h5_path), "r") as h:
        kx = np.asarray(h["ktraj_adc_x"])
        ky = np.asarray(h["ktraj_adc_y"])
        t_adc = np.asarray(h["t_adc"])
        t_exc = np.asarray(h["t_excitation"])
        # Denso (motor Julia): el propio muestreo ADC a 2 µs; para diagnósticos
        # es la misma información sin duplicar decenas de MB.
        t_k = t_adc
        np.savez(
            npz_path,
            ktraj_adc_x=kx,
            ktraj_adc_y=ky,
            ktraj_x=kx,
            ktraj_y=ky,
            t_adc=t_adc,
            t_ktraj=t_k,
            t_excitation=t_exc,
            t_refocusing=np.asarray([]),
            **({"t_inversion": np.asarray(h["t_inversion"])} if "t_inversion" in h else {}),
        )


def _build_metadata(params, gen_meta: dict, avanzados: dict, seq_path: str, npz_path: str):
    """Espejo de generation._build_metadata para el motor komamri."""
    now = datetime.now(tz=TIMEZONE).isoformat()
    gparams = gen_meta.get("params") or {}
    timing = gen_meta.get("timing") or {}
    adc = gen_meta.get("adc") or {}
    return {
        "generated_at": now,
        "motor": "komamri",
        "koma_version": gen_meta.get("koma_version", "0.15"),
        "sequence_type": gen_meta.get(
            "sequence_type", "UTE-2D rampSampled RadialOut (Julia/KomaMRI)"
        ),
        "params": {
            "fov_m": params.fov,
            "fov_mm": round(params.fov * 1e3, 1),
            "Nx0_user": params.Nx0,
            "Nx_final": adc.get("N_total", params.Nx0),
            "Nr_spokes": (gen_meta.get("spokes") or {}).get("Nr"),
            "oversamplingRadial": params.oversamplingRadial,
            "cs_undersampling_factor": params.cs_undersampling_factor,
            "cs_acceleration": round(1 / params.cs_undersampling_factor, 2),
            "alpha_deg": params.alpha,
            "sliceThickness_m": params.sliceThickness,
            "sliceThickness_mm": round(params.sliceThickness * 1e3, 1),
            "TR_s": params.TR,
            "TR_ms": round(params.TR * 1e3, 3),
            "minRF_to_ADC_time_us": params.minRF_to_ADC_time_us,
            "TE_us": timing.get("TE_efectivo_us"),
            "TE_efectivo_us": timing.get("TE_efectivo_us"),
            "delta_theta_rad": (gen_meta.get("spokes") or {}).get("delta_theta_rad"),
            **avanzados,
        },
        "adc": {
            "T_adc_ms": None,  # sin equivalente único: la lectura es multi-evento
            "dwell_us": None,
            "ramp_samples": adc.get("ramp_samples"),
            "flat_samples": adc.get("flat_samples"),
            "n_runs": adc.get("n_runs"),
            "dwell_min_us": (adc.get("dwell_min_ns") or 0) / 1000.0,
            "dwell_max_us": (adc.get("dwell_max_ns") or 0) / 1000.0,
            "dwell_distintos": adc.get("dwell_distintos"),
            "modo": "multi-evento (ramp sampling real)",
        },
        "files": {
            "seq": os.path.basename(seq_path),
            "npz": os.path.basename(npz_path),
        },
        "koma_generator": gen_meta,
    }
