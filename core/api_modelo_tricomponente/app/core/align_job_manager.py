"""
Gestor de jobs de alineación en memoria.

Cada job representa una operación de alineación de una serie de imágenes.
Thread-safe para uso con BackgroundTasks de FastAPI (single-process).
"""

import uuid
from datetime import datetime
from typing import Dict, Optional

import pytz

from app.core.config import API_PREFIX, TIMEZONE
from app.schemas.alignment import AlignMetrics, AlignStatus


class _AlignJob:
    """Estructura interna de un job de alineación."""

    def __init__(self, date: str, folder: str, algorithm: str, image_type: str) -> None:
        self.job_id: str = self._gen_id()
        self.status: AlignStatus = AlignStatus.PENDING
        self.created_at: datetime = datetime.now(tz=TIMEZONE)
        self.completed_at: Optional[datetime] = None
        self.date = date
        self.folder = folder
        self.algorithm = algorithm
        self.image_type = image_type
        self.aligned_folder: Optional[str] = None
        self.metrics: Optional[AlignMetrics] = None
        self.error: Optional[str] = None

    @staticmethod
    def _gen_id() -> str:
        ts = datetime.now(tz=pytz.utc).strftime("%Y%m%d_%H%M%S")
        return f"align_{ts}_{uuid.uuid4().hex[:6]}"

    @property
    def poll_url(self) -> str:
        return f"{API_PREFIX}/align/{self.job_id}"


class AlignJobManager:
    """
    Almacén de jobs de alineación en memoria.
    Instancia singleton compartida por toda la aplicación.
    """

    def __init__(self) -> None:
        self._store: Dict[str, _AlignJob] = {}

    def create(
        self,
        date: str,
        folder: str,
        algorithm: str,
        image_type: str,
    ) -> _AlignJob:
        job = _AlignJob(date, folder, algorithm, image_type)
        self._store[job.job_id] = job
        return job

    def get(self, job_id: str) -> Optional[_AlignJob]:
        return self._store.get(job_id)

    def mark_running(self, job_id: str) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = AlignStatus.RUNNING

    def mark_completed(
        self,
        job_id: str,
        aligned_folder: str,
        metrics: AlignMetrics,
    ) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = AlignStatus.COMPLETED
            job.completed_at = datetime.now(tz=TIMEZONE)
            job.aligned_folder = aligned_folder
            job.metrics = metrics

    def mark_failed(self, job_id: str, error: str) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = AlignStatus.FAILED
            job.completed_at = datetime.now(tz=TIMEZONE)
            job.error = error


# Singleton compartido
align_job_manager = AlignJobManager()
