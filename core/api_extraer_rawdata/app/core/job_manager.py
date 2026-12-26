"""
Gestor de Jobs de extracción de raw data.

Arquitectura (espejo de reconstruction-api):
  - ThreadPoolExecutor: twixtools/read_twix es bloqueante → corre en thread pool.
    A diferencia de reconstrucción (TensorFlow, 1 worker), la extracción puede
    paralelizarse → MAX_WORKERS configurable (default 2).
  - _jobs dict en memoria: caché rápido de JobDetail.
  - metadata.json en /extracted/fecha/id/: fuente de verdad persistente
    (permite reconstruir un job tras reinicio del contenedor).
"""

from __future__ import annotations

import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from typing import Dict, List, Optional

from app.core.config import MAX_WORKERS, TIMEZONE
from app.schemas.job import JobDetail, JobStatus
from app.services.extraction import run_extraction


# ── Estado global (singleton por proceso) ────────────────────────────────────

_executor = ThreadPoolExecutor(
    max_workers=MAX_WORKERS, thread_name_prefix="extract-worker"
)
_jobs: Dict[str, JobDetail] = {}
_futures: Dict[str, Future] = {}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _now_iso() -> str:
    return datetime.now(tz=TIMEZONE).isoformat()


def _make_job_id() -> str:
    return str(uuid.uuid4())


# ── API pública ───────────────────────────────────────────────────────────────

def submit_job(job_name: str, input_path: str) -> JobDetail:
    """
    Crea un nuevo job y lo encola en el ThreadPoolExecutor.

    Returns:
        JobDetail con status=queued recién creado.
    """
    job_id = _make_job_id()

    from app.services.extraction import build_output_path  # evitar import circular
    output_path = build_output_path(job_name)

    job = JobDetail(
        job_id=job_id,
        job_name=job_name,
        status=JobStatus.QUEUED,
        input_path=input_path,
        output_path=output_path,
        created_at=_now_iso(),
        progress=0,
        started_at=None,
        finished_at=None,
        error_msg=None,
        n_extracted=0,
        n_failed=0,
    )
    _jobs[job_id] = job

    future = _executor.submit(_execute_job, job_id, job_name, input_path)
    _futures[job_id] = future

    return job


def get_job(job_id: str) -> Optional[JobDetail]:
    """Devuelve el JobDetail desde el caché; si no, intenta reconstruirlo del disco."""
    if job_id in _jobs:
        return _jobs[job_id]
    return _load_from_disk(job_id)


def list_jobs(date: Optional[str] = None) -> List[JobDetail]:
    """Lista los jobs conocidos en memoria, opcionalmente filtrados por fecha."""
    jobs = list(_jobs.values())
    if date:
        jobs = [j for j in jobs if j.created_at.startswith(date)]
    return sorted(jobs, key=lambda j: j.created_at, reverse=True)


def update_job(job_id: str, **kwargs) -> None:
    """Actualiza campos de un job en el caché en memoria."""
    if job_id not in _jobs:
        return
    job = _jobs[job_id]
    for key, value in kwargs.items():
        if hasattr(job, key):
            setattr(job, key, value)


# ── Ejecución en background ───────────────────────────────────────────────────

def _execute_job(job_id: str, job_name: str, input_path: str) -> None:
    """Corre en el ThreadPoolExecutor: llama a run_extraction y mantiene el job al día."""
    update_job(job_id, status=JobStatus.RUNNING, started_at=_now_iso(), progress=0)

    def on_progress(pct: int, msg: str) -> None:
        update_job(job_id, progress=pct)

    try:
        result = run_extraction(
            job_id=job_id,
            job_name=job_name,
            input_path=input_path,
            on_progress=on_progress,
        )

        if result["success"]:
            update_job(
                job_id,
                status=JobStatus.DONE,
                progress=100,
                output_path=result["output_path"],
                n_extracted=result["n_extracted"],
                n_failed=result["n_failed"],
                finished_at=_now_iso(),
            )
        else:
            update_job(
                job_id,
                status=JobStatus.ERROR,
                output_path=result["output_path"],
                error_msg=result["error_msg"],
                n_failed=result["n_failed"],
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

def _load_from_disk(job_id: str) -> Optional[JobDetail]:
    """
    Reconstruye un JobDetail escaneando /extracted en busca del metadata.json
    con el job_id dado. Útil tras un reinicio del contenedor.
    """
    import json
    import os

    from app.core.config import EXTRACTED_DIR

    for root, _, files in os.walk(EXTRACTED_DIR):
        if "metadata.json" not in files:
            continue
        meta_file = os.path.join(root, "metadata.json")
        try:
            with open(meta_file, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("job_id") != job_id:
                continue
            job = JobDetail(
                job_id=data["job_id"],
                job_name=data.get("job_name", ""),
                status=JobStatus(data.get("status", "done")),
                input_path=data.get("input_path", ""),
                output_path=data.get("output_path", root),
                created_at=data.get("created_at", ""),
                progress=data.get("progress", 100),
                started_at=data.get("started_at"),
                finished_at=data.get("finished_at"),
                error_msg=data.get("error_msg"),
                n_extracted=data.get("n_extracted", 0),
                n_failed=data.get("n_failed", 0),
            )
            _jobs[job_id] = job  # poblar caché
            return job
        except Exception:
            continue
    return None
