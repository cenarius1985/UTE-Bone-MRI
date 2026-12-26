"""
Gestor de jobs de segmentación metaheurística en memoria (Etapa 5).

Copiado/adaptado de `core/api_mapas_t2/app/core/t2_job_manager.py` — mismo patrón
PENDING → RUNNING → COMPLETED/FAILED con almacén singleton en memoria.
Prefijo `seg_`. El job pesado (Mealpy) corre en background; el frontend hace
polling a `GET /segmentation/{seg_id}`.
"""

from datetime import datetime
from typing import Dict, List, Optional

from app.core.config import API_PREFIX, TIMEZONE
from app.core.id_utils import gen_id


class _SegJob:
    """Estructura interna de un job de segmentación metaheurística."""

    def __init__(
        self,
        date: str,
        folder: str,
        algorithm: str,
        image_type: str,
        filename: str,
        metaheuristic: str,
        objective: str,
        dimension: int,
        pop_size: int,
        epochs: int,
        mode: str,
    ) -> None:
        self.job_id: str = gen_id("seg")
        self.status: str = "PENDING"
        self.created_at: datetime = datetime.now(tz=TIMEZONE)
        self.completed_at: Optional[datetime] = None
        # Input echo
        self.date = date
        self.folder = folder
        self.algorithm = algorithm
        self.image_type = image_type
        self.filename = filename
        self.metaheuristic = metaheuristic
        self.objective = objective
        self.dimension = dimension
        self.pop_size = pop_size
        self.epochs = epochs
        self.mode = mode
        # Result echo (poblados al completar)
        self.thresholds: Optional[List[float]] = None
        self.thresholds_16bit: Optional[List[float]] = None
        self.bounds: Optional[dict] = None
        self.roi_area_px: Optional[int] = None
        self.n_levels: Optional[int] = None
        self.levels_preview_url: Optional[str] = None
        self.level_urls: Optional[List[str]] = None
        self.level_preview_urls: Optional[List[str]] = None
        self.labels_url: Optional[str] = None
        self.convergence_url: Optional[str] = None
        self.metrics: Optional[dict] = None
        self.elapsed_s: Optional[float] = None
        self.parse_object_id: Optional[str] = None
        self.error: Optional[str] = None

    @property
    def poll_url(self) -> str:
        return f"{API_PREFIX}/segmentation/{self.job_id}"


class SegJobManager:
    """Almacén singleton de jobs de segmentación en memoria."""

    def __init__(self) -> None:
        self._store: Dict[str, _SegJob] = {}

    def create(self, **kwargs) -> _SegJob:
        job = _SegJob(**kwargs)
        self._store[job.job_id] = job
        return job

    def get(self, job_id: str) -> Optional[_SegJob]:
        return self._store.get(job_id)

    def mark_running(self, job_id: str) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = "RUNNING"

    def mark_completed(self, job_id: str, **fields) -> None:
        job = self._store.get(job_id)
        if not job:
            return
        job.status = "COMPLETED"
        job.completed_at = datetime.now(tz=TIMEZONE)
        for k, v in fields.items():
            if hasattr(job, k):
                setattr(job, k, v)

    def mark_failed(self, job_id: str, error: str) -> None:
        job = self._store.get(job_id)
        if not job:
            return
        job.status = "FAILED"
        job.completed_at = datetime.now(tz=TIMEZONE)
        job.error = error


# Singleton compartido
seg_job_manager = SegJobManager()
