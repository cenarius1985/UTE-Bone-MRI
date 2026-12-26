"""
Gestor de jobs de cálculo de mapas T2* en memoria (Etapas 5 y 7).

Comparte el patrón de `align_job_manager.py` (C-V de tricomponent). Soporta
prefijos `t2_` (sin separación, Etapa 5), `t2w_` (water, Etapa 7) y `t2f_` (fat,
Etapa 7) — todos enrutan al mismo job manager.
"""

from datetime import datetime
from typing import Dict, Optional

from app.core.config import API_PREFIX, TIMEZONE
from app.core.id_utils import gen_id


class _T2MapJob:
    """Estructura interna de un job de cálculo T2 pixel-wise."""

    def __init__(
        self,
        prefix: str,                       # "t2" | "t2w" | "t2f"
        date: str,
        folder: str,
        algorithm: str,
        image_type: str,
        segmentation_id: str,
        modelo: str,
        threshold_snr: float,
    ) -> None:
        self.job_id: str = gen_id(prefix)
        self.status: str = "PENDING"
        self.created_at: datetime = datetime.now(tz=TIMEZONE)
        self.completed_at: Optional[datetime] = None
        # Input echo
        self.date = date
        self.folder = folder
        self.algorithm = algorithm
        self.image_type = image_type
        self.segmentation_id = segmentation_id
        self.modelo = modelo
        self.threshold_snr = threshold_snr
        # Result echo (poblados al completar)
        self.fiable_url: Optional[str] = None
        self.fat_fraction_url: Optional[str] = None
        self.t2_map_url: Optional[str] = None
        self.t2_std_url: Optional[str] = None
        self.r2_url: Optional[str] = None
        self.mask_url: Optional[str] = None
        self.preview_url: Optional[str] = None
        self.overlay_url: Optional[str] = None
        self.n_pixels_fit: Optional[int] = None
        self.n_pixels_failed: Optional[int] = None
        self.elapsed_s: Optional[float] = None
        self.parse_object_id: Optional[str] = None
        self.error: Optional[str] = None

    @property
    def poll_url(self) -> str:
        # Mismo endpoint sirve para sin / con separación; se distingue por prefijo del id
        return f"{API_PREFIX}/t2-map/{self.job_id}"


class T2MapJobManager:
    """Almacén singleton de jobs T2 en memoria."""

    def __init__(self) -> None:
        self._store: Dict[str, _T2MapJob] = {}

    def create(self, prefix: str, **kwargs) -> _T2MapJob:
        job = _T2MapJob(prefix=prefix, **kwargs)
        self._store[job.job_id] = job
        return job

    def get(self, job_id: str) -> Optional[_T2MapJob]:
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
t2_job_manager = T2MapJobManager()
