"""
Servicio de reconstrucción cartesiana (puerto de SIEMENSFile).

Espejo de app/services/reconstruction.py (el radial): mismas reglas de
carpeta de salida (YYYY-MM-DD/HHMMSS_nombre, tz Chile), mismo
metadata.json como fuente de verdad del job — sólo cambia el núcleo
científico que se invoca (src/coordinador_cartesiano.py, Julia/CUDA.jl) y la entrada: UN archivo .dat dentro de la carpeta input.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Callable, Dict, List, Optional

from app.core.config import ALGORITMO_CARTESIANA, DATA_DIR, RESULTS_DIR, TIMEZONE

# Mismo sys.path que el servicio radial: radial-reconstruction/ al path.
_RECON_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "../../radial-reconstruction")
)
if _RECON_DIR not in sys.path:
    sys.path.insert(0, _RECON_DIR)

ProgressCallback = Callable[[int, str], None]


def resolver_archivo_dat(input_path: str, dat_file: str) -> str:
    """Ruta absoluta del .dat: carpeta (relativa a /data) + nombre de archivo.

    Raises:
        ValueError: si la carpeta no existe o el archivo no está.
    """
    carpeta = input_path if os.path.isabs(input_path) else os.path.join(DATA_DIR, input_path)
    ruta = os.path.join(carpeta, os.path.basename(dat_file))
    if not os.path.isfile(ruta):
        raise ValueError(
            f"No se encontró {os.path.basename(dat_file)} dentro de {carpeta}"
        )
    return ruta


def run_reconstruccion_cartesiana(
    job_id: str,
    job_name: str,
    input_path: str,
    dat_file: str,
    on_progress: Optional[Callable[[int, str], None]] = None,
    params: Optional[dict] = None,
    algorithms: Optional[List[str]] = None,
) -> dict:
    """Ejecuta la reconstrucción cartesiana de UN .dat. BLOQUEANTE.

    Debe llamarse en un thread separado (el job_manager lo hace), igual
    que run_reconstruction radial.

    Args:
        dat_file:  nombre del .dat dentro de input_path.
        params:    overrides YA VALIDADOS (parametros_efectivos_cartesiana);
                   se re-validan como defensa y quedan en metadata.json.
        algorithms: subconjunto de ("fft", "sense"); defecto: ambos.

    Returns:
        dict con claves: success, output_path, error_msg
    """
    from datetime import datetime

    from src.parametros_cartesiana import parametros_efectivos_cartesiana
    parametros_usados = parametros_efectivos_cartesiana(params)

    def _progress(pct: int, msg: str) -> None:
        if on_progress:
            on_progress(pct, msg)

    def _now_iso() -> str:
        return datetime.now(tz=TIMEZONE).isoformat()

    # ── 1. Resolver rutas y validar entrada ──────────────────────────────────
    try:
        abs_dat = resolver_archivo_dat(input_path, dat_file)
    except ValueError as exc:
        return {"success": False, "output_path": None, "error_msg": str(exc)}

    now = datetime.now(tz=TIMEZONE)
    output_path = os.path.join(
        RESULTS_DIR,
        now.strftime("%Y-%m-%d"),
        f"{now.strftime('%H%M%S')}_{job_name}",
    )

    metadata: Dict[str, object] = {
        "job_id": job_id,
        "job_name": job_name,
        "reconstruction_type": "cartesiana",
        "input_path": abs_dat,
        "dat_file": os.path.basename(abs_dat),
        "output_path": output_path,
        "algorithms_requested": algorithms or ["fft", "sense"],
        "algorithms_completed": [],
        "parametros_usados": parametros_usados,
        "status": "running",
        "progress": 0,
        "created_at": _now_iso(),
        "started_at": _now_iso(),
        "finished_at": None,
        "error_msg": None,
    }
    os.makedirs(output_path, exist_ok=True)
    with open(os.path.join(output_path, "metadata.json"), "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
    _progress(5, f"Archivo de entrada: {os.path.basename(abs_dat)}")

    # ── 2. Núcleo científico (Julia/CUDA.jl) ─────────
    from src.coordinador_cartesiano import procesar_dat_cartesiano

    def _on_progress_core(pct: int, msg: str) -> None:
        # El núcleo reporta 10-100; se mapea al tramo 10-97 del job para
        # que quede lugar para el cierre.
        _progress(10 + int(pct * 0.87), msg)

    try:
        resultado = procesar_dat_cartesiano(
            abs_dat, output_path,
            parametros=parametros_usados,
            on_progress=_on_progress_core,
            algoritmos=algorithms,
        )
    except Exception as exc:  # defensa: el núcleo ya captura, esto es cinturón
        import traceback
        resultado = {
            "success": False,
            "error_msg": f"{exc}\n{traceback.format_exc()}",
        }

    if not resultado.get("success"):
        metadata.update(
            status="error",
            error_msg=resultado.get("error_msg", "error desconocido"),
            finished_at=_now_iso(),
        )
        with open(os.path.join(output_path, "metadata.json"), "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
        return {
            "success": False,
            "output_path": output_path,
            "error_msg": metadata["error_msg"],
        }

    # ── 3. Cierre: detectar completados y registrar el resumen ────────────────
    from app.services.post_alignment import queue_alignment
    completados = []
    for algo in (algorithms or ["fft", "sense"]):
        png_dir = os.path.join(output_path, algo, "png", "magnitude")
        if os.path.isdir(png_dir) and any(
            f.endswith(".png") for f in os.listdir(png_dir)
        ):
            completados.append(algo)

    metadata.update(
        status="done" if completados else "error",
        progress=100 if completados else 97,
        algorithms_completed=completados,
        alignment=queue_alignment(output_path,completados),
        engine=resultado.get("engine"),
        n_slices=resultado.get("n_slices"),
        kspace_shape=resultado.get("kspace_shape"),
        imagen_shape=resultado.get("imagen_shape"),
        serie=resultado.get("meta_serie"),
        archivos_generados=resultado.get("archivos"),
        finished_at=_now_iso(),
        error_msg=None if completados else "No se generaron PNG de magnitud",
    )
    with open(os.path.join(output_path, "metadata.json"), "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2, default=str)

    _progress(100, f"Cartesiana completada: {completados} (motor "
                   f"{resultado.get('engine')})")
    return {"success": bool(completados), "output_path": output_path, "error_msg": metadata["error_msg"]}


def listar_dat_carpeta(input_path: str) -> List[dict]:
    """Lista los .dat de una carpeta de /data (nombre + tamaño en MB).

    Para el selector de archivo del frontend cuando el tipo es cartesiana.
    """
    carpeta = input_path if os.path.isabs(input_path) else os.path.join(DATA_DIR, input_path)
    if not os.path.isdir(carpeta):
        return []
    archivos = []
    for nombre in sorted(os.listdir(carpeta)):
        ruta = os.path.join(carpeta, nombre)
        if os.path.isfile(ruta) and nombre.lower().endswith(".dat"):
            archivos.append({
                "name": nombre,
                "size_mb": round(os.path.getsize(ruta) / (1024 * 1024), 1),
            })
    return archivos
