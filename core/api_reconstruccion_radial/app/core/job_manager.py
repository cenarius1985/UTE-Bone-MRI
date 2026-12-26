"""
Gestor de Jobs de reconstrucción.

Arquitectura:
  - ThreadPoolExecutor: la espera del proceso Julia es bloqueante → corre en thread pool.
  - _jobs dict en memoria: caché rápido de JobDetail (se reconstruye desde metadata.json
    en caso de reinicio del contenedor).
  - metadata.json en /results/fecha/id/: fuente de verdad persistente.

Flujo:
  submit_job()
      → crea JobDetail en _jobs (status=queued)
      → encola tarea en _executor
      → el thread llama a run_reconstruction() y actualiza el job en tiempo real
"""

from __future__ import annotations

import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.core.config import TIMEZONE, TIPO_DEFECTO
from app.schemas.job import JobDetail, JobStatus
from app.services.reconstruction import run_reconstruction
from app.services.reconstruccion_cartesiana import run_reconstruccion_cartesiana
from app.services import reconstruccion_libre as libre_service


# ── Estado global (singleton por proceso) ────────────────────────────────────

# Un solo worker a la vez: serializa el uso de la GPU.
# Cambiar max_workers si el servidor tiene múltiples GPUs o RAM suficiente.
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="recon-worker")
_jobs: Dict[str, JobDetail] = {}
_futures: Dict[str, Future] = {}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _now_iso() -> str:
    return datetime.now(tz=TIMEZONE).isoformat()


def _make_job_id() -> str:
    return str(uuid.uuid4())


# ── API pública ───────────────────────────────────────────────────────────────

def submit_libre(
    job_name: str,
    upload_id: str,
    kspace_filename: str,
    config: Dict[str, Any],
    trayectoria_filename: Optional[str] = None,
    receta_id: Optional[str] = None,
    prompt: Optional[str] = None,
) -> JobDetail:
    """Encola un job LIBRE (k-space inyectado, PRD 09)."""
    job_id = _make_job_id()
    from app.services.reconstruction import build_output_path  # evitar circular
    job = JobDetail(
        job_id=job_id,
        job_name=job_name,
        status=JobStatus.QUEUED,
        input_path=f"{upload_id}/{kspace_filename}",
        output_path=build_output_path(job_name),
        created_at=_now_iso(),
        algorithms=[config.get("motor", {}).get("algoritmo", "fft")],
        algorithms_completed=[],
        progress=0,
        started_at=None,
        finished_at=None,
        error_msg=None,
    )
    _jobs[job_id] = job
    future = _executor.submit(
        _execute_libre, job_id, job_name, upload_id, kspace_filename,
        config, trayectoria_filename, receta_id, prompt)
    _futures[job_id] = future
    return job


def _execute_libre(
    job_id, job_name, upload_id, kspace_filename, config,
    trayectoria_filename=None, receta_id=None, prompt=None,
) -> None:
    update_job(job_id, status=JobStatus.RUNNING, started_at=_now_iso(),
               progress=0)

    def on_progress(pct: int, msg: str) -> None:
        update_job(job_id, progress=pct)

    try:
        result = libre_service.run_reconstruccion_libre(
            job_id=job_id, job_name=job_name, upload_id=upload_id,
            kspace_filename=kspace_filename, config=config,
            trayectoria_filename=trayectoria_filename,
            receta_id=receta_id, on_progress=on_progress, prompt=prompt)
        if result["success"]:
            completed = _read_completed_from_metadata(result["output_path"])
            update_job(job_id, status=JobStatus.DONE, progress=100,
                       output_path=result["output_path"],
                       algorithms_completed=completed,
                       finished_at=_now_iso())
        else:
            update_job(job_id, status=JobStatus.ERROR,
                       error_msg=result["error_msg"], finished_at=_now_iso())
    except Exception as exc:
        import traceback
        update_job(job_id, status=JobStatus.ERROR,
                   error_msg=f"Error no controlado: {exc}\n{traceback.format_exc()}",
                   finished_at=_now_iso())


def submit_job(
    job_name: str,
    input_path: str,
    algorithms: List[str],
    params: Optional[Dict[str, Any]] = None,
    reconstruction_type: str = TIPO_DEFECTO,
    dat_file: Optional[str] = None,
) -> JobDetail:
    """
    Crea un nuevo job y lo encola en el ThreadPoolExecutor.

    Args:
        params: parámetros YA VALIDADOS que decidirán el ajuste; el
                servicio los registra en metadata.json.
        reconstruction_type: "radial" (CUDA.jl) o "cartesiana" (Julia).
        dat_file: en cartesiana, el nombre del .dat dentro de input_path.
    """
    job_id = _make_job_id()

    # Calcular el output_path esperado antes de ejecutar
    # (se recalcula igual en el servicio; aquí solo es informativo)
    from app.services.reconstruction import build_output_path  # evitar import circular
    output_path = build_output_path(job_name)

    job = JobDetail(
        job_id=job_id,
        job_name=job_name,
        status=JobStatus.QUEUED,
        input_path=input_path,
        output_path=output_path,
        created_at=_now_iso(),
        algorithms=algorithms,
        algorithms_completed=[],
        progress=0,
        started_at=None,
        finished_at=None,
        error_msg=None,
    )
    _jobs[job_id] = job

    # Encolar en el pool
    future = _executor.submit(
        _execute_job, job_id, job_name, input_path, algorithms, params,
        reconstruction_type, dat_file,
    )
    _futures[job_id] = future

    return job


def get_job(job_id: str) -> Optional[JobDetail]:
    """
    Devuelve el JobDetail desde el caché en memoria.
    Si no está en memoria, intenta reconstruirlo desde metadata.json.
    """
    if job_id in _jobs:
        return _jobs[job_id]
    return _load_from_disk(job_id)


def list_jobs(date: Optional[str] = None) -> List[JobDetail]:
    """
    Lista todos los jobs conocidos en memoria.
    Si se pasa `date` (YYYY-MM-DD), filtra por fecha de creación.
    """
    jobs = list(_jobs.values())
    if date:
        jobs = [j for j in jobs if j.created_at.startswith(date)]
    return sorted(jobs, key=lambda j: j.created_at, reverse=True)


def update_job(job_id: str, **kwargs) -> None:
    """
    Actualiza campos de un job en el caché en memoria.
    Llamado por el worker thread para reportar progreso.
    """
    if job_id not in _jobs:
        return
    job = _jobs[job_id]
    for key, value in kwargs.items():
        if hasattr(job, key):
            setattr(job, key, value)


# ── Ejecución en background ───────────────────────────────────────────────────

def _execute_job(
    job_id: str,
    job_name: str,
    input_path: str,
    algorithms: List[str],
    params: Optional[Dict[str, Any]] = None,
    reconstruction_type: str = TIPO_DEFECTO,
    dat_file: Optional[str] = None,
) -> None:
    """
    Función que corre en el ThreadPoolExecutor.
    Despacha al servicio según el tipo (radial con CUDA.jl / cartesiana Julia)
    y mantiene el JobDetail actualizado.
    """
    update_job(
        job_id,
        status=JobStatus.RUNNING,
        started_at=_now_iso(),
        progress=0,
    )

    def on_progress(pct: int, msg: str) -> None:
        update_job(job_id, progress=pct)

    try:
        if reconstruction_type == "cartesiana":
            if not dat_file:
                raise ValueError(
                    "El tipo cartesiana requiere dat_file (nombre del .dat)"
                )
            result = run_reconstruccion_cartesiana(
                job_id=job_id,
                job_name=job_name,
                input_path=input_path,
                dat_file=dat_file,
                on_progress=on_progress,
                params=params,
                algorithms=algorithms,
            )
        else:
            result = run_reconstruction(
                job_id=job_id,
                job_name=job_name,
                input_path=input_path,
                algorithms=algorithms,
                on_progress=on_progress,
                params=params,
            )

        if result["success"]:
            # Leer algoritmos completados desde metadata.json (escrito por el servicio)
            completed = _read_completed_from_metadata(result["output_path"])
            update_job(
                job_id,
                status=JobStatus.DONE,
                progress=100,
                output_path=result["output_path"],
                algorithms_completed=completed,
                finished_at=_now_iso(),
            )
        else:
            update_job(
                job_id,
                status=JobStatus.ERROR,
                error_msg=result["error_msg"],
                finished_at=_now_iso(),
            )

    except Exception as exc:
        import traceback
        update_job(
            job_id,
            status=JobStatus.ERROR,
            error_msg=f"Error no controlado: {exc}\n{traceback.format_exc()}",
            finished_at=_now_iso(),
        )


# ── Persistencia desde disco ──────────────────────────────────────────────────

def _read_completed_from_metadata(output_path: str) -> List[str]:
    """Lee algorithms_completed del metadata.json generado por el servicio."""
    import json
    import os

    meta_file = os.path.join(output_path, "metadata.json")
    if not os.path.exists(meta_file):
        return []
    try:
        with open(meta_file, encoding="utf-8") as f:
            data = json.load(f)
        return data.get("algorithms_completed", [])
    except Exception:
        return []


def _load_from_disk(job_id: str) -> Optional[JobDetail]:
    """
    Intenta reconstruir un JobDetail escaneando /results buscando metadata.json
    con el job_id dado. Útil tras un reinicio del contenedor.
    """
    import json
    import os

    from app.core.config import RESULTS_DIR

    for root, _, files in os.walk(RESULTS_DIR):
        if "metadata.json" in files:
            meta_file = os.path.join(root, "metadata.json")
            try:
                with open(meta_file, encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("job_id") == job_id:
                    job = JobDetail(
                        job_id=data["job_id"],
                        job_name=data.get("job_name", ""),
                        status=JobStatus(data.get("status", "done")),
                        input_path=data.get("input_path", ""),
                        output_path=data.get("output_path", root),
                        created_at=data.get("created_at", ""),
                        algorithms=data.get("algorithms_requested", []),
                        algorithms_completed=data.get("algorithms_completed", []),
                        progress=data.get("progress", 100),
                        started_at=data.get("started_at"),
                        finished_at=data.get("finished_at"),
                        error_msg=data.get("error_msg"),
                    )
                    _jobs[job_id] = job   # poblar caché
                    return job
            except Exception:
                continue
    return None
