"""
Servicio de extracción de raw data.

Invoca science/raw_julia.py con lector VD/VE o el lector de compatibilidad. Responsabilidades de la capa API:
  - Resolver rutas de entrada dentro de /data (read-only)
  - Crear carpeta de salida con timestamp Chile (YYYY-MM-DD/HHMMSS_nombre) en /extracted
  - Capturar el stdout del científico (usa print()) por job
  - Generar metadata.json por extracción
  - Reportar progreso vía callback
"""

from __future__ import annotations

import contextlib
import glob
import io
import json
import os
import sys
from datetime import datetime
from typing import Callable, List, Optional

from app.core.config import DATA_DIR, EXTRACTED_DIR, TIMEZONE

# ── Configurar sys.path para importar el módulo científico ────────────────────
# __file__ = <root>/app/services/extraction.py → subir 2 niveles = <root>
# science/extraer_rawdata.py vive en <root>/science/
_SCIENCE_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "../../science")
)
if _SCIENCE_DIR not in sys.path:
    sys.path.insert(0, _SCIENCE_DIR)

# La importación de twixtools (vía el científico) se difiere al momento del job
# para no bloquear el arranque de la API.


# ── Tipos auxiliares ──────────────────────────────────────────────────────────

ProgressCallback = Callable[[int, str], None]  # (porcentaje, mensaje)


# ── Helpers de rutas ──────────────────────────────────────────────────────────

def resolve_input(input_path: str) -> str:
    """
    Devuelve ruta absoluta dentro del contenedor.
    - Absoluta → tal cual.
    - Relativa → se resuelve bajo DATA_DIR (/data).
    """
    if os.path.isabs(input_path):
        return input_path
    return os.path.join(DATA_DIR, input_path)


def build_output_path(job_name: str) -> str:
    """
    Construye la ruta de salida con timestamp de Chile:
      /extracted/YYYY-MM-DD/HHMMSS_job_name/

    Garantiza unicidad aunque se lancen varias extracciones el mismo segundo.
    """
    now = datetime.now(tz=TIMEZONE)
    date_str = now.strftime("%Y-%m-%d")       # ej: 2026-05-30
    time_str = now.strftime("%H%M%S")          # ej: 143025
    folder_name = f"{time_str}_{job_name}"     # ej: 143025_pac_11111111
    return os.path.join(EXTRACTED_DIR, date_str, folder_name)


# ── Metadata ──────────────────────────────────────────────────────────────────

def _write_metadata(output_path: str, data: dict) -> None:
    """Persiste metadata.json en el directorio de salida."""
    os.makedirs(output_path, exist_ok=True)
    meta_file = os.path.join(output_path, "metadata.json")
    with open(meta_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _now_iso() -> str:
    return datetime.now(tz=TIMEZONE).isoformat()


def _count_dat_files(folder: str) -> List[str]:
    """Lista los nombres base de los .dat en una carpeta."""
    return sorted(os.path.basename(p) for p in glob.glob(os.path.join(folder, "*.dat")))


# ── Servicio principal ────────────────────────────────────────────────────────

def run_extraction(
    job_id: str,
    job_name: str,
    input_path: str,
    on_progress: Optional[ProgressCallback] = None,
) -> dict:
    """
    Ejecuta la extracción de raw data completa.

    Este método es BLOQUEANTE y debe llamarse siempre en un thread separado
    (ThreadPoolExecutor), nunca directamente desde un endpoint async.

    Args:
        job_id:      UUID del job (para metadata).
        job_name:    Nombre descriptivo (usado en la carpeta de salida).
        input_path:  Ruta de entrada (relativa a /data o absoluta).
        on_progress: Callback opcional (progress: int 0-100, message: str).

    Returns:
        dict con claves: success, output_path, error_msg, files, failed_files,
        n_extracted, n_failed.
    """

    def _progress(pct: int, msg: str) -> None:
        if on_progress:
            on_progress(pct, msg)

    # ── 1. Resolver rutas ─────────────────────────────────────────────────────
    abs_input = resolve_input(input_path)
    output_path = build_output_path(job_name)

    metadata: dict = {
        "job_id": job_id,
        "job_name": job_name,
        "input_path": abs_input,
        "output_path": output_path,
        "status": "running",
        "progress": 0,
        "created_at": _now_iso(),
        "started_at": _now_iso(),
        "finished_at": None,
        "error_msg": None,
        "files": [],
        "failed_files": [],
        "n_extracted": 0,
        "n_failed": 0,
    }
    _write_metadata(output_path, metadata)
    _progress(5, "Verificando carpeta de entrada...")

    def _fail(msg: str, progress: int) -> dict:
        metadata.update(
            status="error", error_msg=msg, finished_at=_now_iso(), progress=progress
        )
        _write_metadata(output_path, metadata)
        return {
            "success": False,
            "output_path": output_path,
            "error_msg": msg,
            "files": [],
            "failed_files": metadata["failed_files"],
            "n_extracted": 0,
            "n_failed": metadata["n_failed"],
        }

    # ── 2. Validar carpeta de entrada ─────────────────────────────────────────
    if not os.path.isdir(abs_input):
        return _fail(f"La carpeta de entrada no existe: {abs_input}", 5)

    dat_files = _count_dat_files(abs_input)
    if not dat_files:
        return _fail(f"No se encontraron archivos .dat en: {abs_input}", 10)

    _progress(10, f"{len(dat_files)} archivo(s) .dat encontrados.")
    metadata.update(progress=10)
    _write_metadata(output_path, metadata)

    # ── 3. Importar el adaptador del lector ───────────────
    _progress(15, "Inicializando lector de RawData...")
    try:
        from raw_julia import backend, extract_rawdata_batch  # noqa: PLC0415
    except ImportError as exc:
        return _fail(f"No se pudo importar el módulo de extracción: {exc}", 15)

    # ── 4. Ejecutar la extracción (captura del stdout del científico) ─────────
    _progress(20, "Extrayendo raw data de archivos .dat...")
    metadata.update(progress=20)
    _write_metadata(output_path, metadata)

    metadata["backend"] = backend()
    log_buffer = io.StringIO()
    try:
        if metadata["backend"] == "twixtools":
            with contextlib.redirect_stdout(log_buffer):
                processed = extract_rawdata_batch(abs_input, output_folder=output_path)
        else:
            processed = extract_rawdata_batch(abs_input, output_folder=output_path, log=log_buffer)
    except Exception as exc:
        import traceback
        metadata["science_log"] = log_buffer.getvalue()[-4000:]
        return _fail(f"Error durante la extracción: {exc}\n{traceback.format_exc()}", 20)

    # ── 5. Normalizar resultados → schema ─────────────────────────────────────
    files: List[dict] = []
    extracted_originals = set()
    for info in processed or []:
        original = info.get("original_file", "")
        extracted_originals.add(original)
        files.append({
            "original_file": original,
            "output_file": os.path.basename(info.get("output_file", "")),
            "channel_ids": info.get("channel_ids", []),
            "shape": list(info.get("shape", ())),
            "timestamp": info.get("timestamp", _now_iso()),
        })

    failed_files = [d for d in dat_files if d not in extracted_originals]

    if not files:
        metadata["science_log"] = log_buffer.getvalue()[-4000:]
        metadata["failed_files"] = failed_files
        metadata["n_failed"] = len(failed_files)
        return _fail("Ningún archivo se pudo extraer. Ver science_log.", 20)
    metadata.update(
        status="done",
        progress=100,
        finished_at=_now_iso(),
        files=files,
        failed_files=failed_files,
        n_extracted=len(files),
        n_failed=len(failed_files),
        science_log=log_buffer.getvalue()[-4000:],
    )
    _write_metadata(output_path, metadata)

    _progress(100, f"Extracción completada: {len(files)} .npy, {len(failed_files)} fallidos.")

    return {
        "success": True,
        "output_path": output_path,
        "error_msg": None,
        "files": files,
        "failed_files": failed_files,
        "n_extracted": len(files),
        "n_failed": len(failed_files),
    }
