"""
Gestor de jobs de análisis T2* en memoria.
Thread-safe para uso con BackgroundTasks de FastAPI (single-process).
"""

import uuid
from datetime import datetime
from typing import Dict, Optional

import pytz

from app.core.config import API_PREFIX, TIMEZONE
from app.schemas.analysis import AnalysisStatus, T2StarPlotData, T2StarResults


class _AnalysisJob:
    """Estructura interna de un job de análisis."""

    def __init__(
        self,
        date: str,
        folder: str,
        algorithm: str,
        image_type: str,
        tipo_tejido: str,
    ) -> None:
        self.job_id: str = self._gen_id()
        self.status: AnalysisStatus = AnalysisStatus.PENDING
        self.created_at: datetime = datetime.now(tz=TIMEZONE)
        self.completed_at: Optional[datetime] = None
        self.date = date
        self.folder = folder
        self.algorithm = algorithm
        self.image_type = image_type
        self.tipo_tejido = tipo_tejido
        self.results: Optional[T2StarResults] = None
        self.plot_data: Optional[T2StarPlotData] = None
        self.preview_roi_url: Optional[str] = None
        self.parse_object_id: Optional[str] = None
        self.error: Optional[str] = None

    @staticmethod
    def _gen_id() -> str:
        ts = datetime.now(tz=pytz.utc).strftime("%Y%m%d_%H%M%S")
        return f"t2_{ts}_{uuid.uuid4().hex[:6]}"

    @property
    def poll_url(self) -> str:
        return f"{API_PREFIX}/analysis/{self.job_id}"


class AnalysisJobManager:
    """Almacén de jobs de análisis en memoria."""

    def __init__(self) -> None:
        self._store: Dict[str, _AnalysisJob] = {}

    def create(
        self,
        date: str,
        folder: str,
        algorithm: str,
        image_type: str,
        tipo_tejido: str,
    ) -> _AnalysisJob:
        job = _AnalysisJob(date, folder, algorithm, image_type, tipo_tejido)
        self._store[job.job_id] = job
        return job

    def get(self, job_id: str) -> Optional[_AnalysisJob]:
        return self._store.get(job_id)

    def mark_running(self, job_id: str) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = AnalysisStatus.RUNNING

    def mark_completed(
        self,
        job_id: str,
        results: T2StarResults,
        plot_data: Optional[T2StarPlotData] = None,
        parse_object_id: Optional[str] = None,
        preview_roi_url: Optional[str] = None,
    ) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = AnalysisStatus.COMPLETED
            job.completed_at = datetime.now(tz=TIMEZONE)
            job.results = results
            job.plot_data = plot_data
            job.preview_roi_url = preview_roi_url
            job.parse_object_id = parse_object_id

    def mark_failed(self, job_id: str, error: str) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = AnalysisStatus.FAILED
            job.completed_at = datetime.now(tz=TIMEZONE)
            job.error = error


# Singleton compartido
analysis_job_manager = AnalysisJobManager()
