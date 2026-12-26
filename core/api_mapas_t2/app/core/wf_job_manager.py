"""
Gestor de jobs de separación agua/grasa hmrGC (Etapa 6).

Patrón idéntico a `align_job_manager.py` (C-V de tricomponent) y al t2_job_manager.
Prefijo: `wf_` (water-fat).
"""

from datetime import datetime
from typing import Dict, List, Optional

from app.core.config import API_PREFIX, TIMEZONE
from app.core.id_utils import gen_id


class _WFJob:
    """Job de separación agua/grasa con hmrGC."""

    def __init__(
        self,
        date: str,
        folder: str,
        algorithm: str,
        image_type: str,
        segmentation_id: str,
        field_strength_T: float,
        center_freq_Hz: Optional[float],
        r2s_correction: bool,
        include_marrow_in_mask: bool,
    ) -> None:
        self.job_id: str = gen_id("wf")
        self.status: str = "PENDING"
        self.created_at: datetime = datetime.now(tz=TIMEZONE)
        self.completed_at: Optional[datetime] = None
        # Input echo
        self.date = date
        self.folder = folder
        self.algorithm = algorithm
        self.image_type = image_type
        self.segmentation_id = segmentation_id
        self.field_strength_T = field_strength_T
        self.center_freq_Hz = center_freq_Hz
        self.r2s_correction = r2s_correction
        self.include_marrow_in_mask = include_marrow_in_mask
        # Result echo
        self.water_npy_url: Optional[str] = None
        self.fat_npy_url: Optional[str] = None
        self.df_hz_npy_url: Optional[str] = None
        self.r2s_npy_url: Optional[str] = None
        self.pdff_npy_url: Optional[str] = None
        self.pdff_png_url: Optional[str] = None
        self.water_series_urls: List[str] = []
        self.fat_series_urls: List[str] = []
        # La misma serie en flotante (`.npy` por eco): lo que consume el ajuste T2*.
        self.water_series_npy_urls: List[str] = []
        self.fat_series_npy_urls: List[str] = []
        # `series.json` de cada carpeta: TE, archivo de cada eco y procedencia.
        self.water_series_descriptor_url: Optional[str] = None
        self.fat_series_descriptor_url: Optional[str] = None
        self.collage_url: Optional[str] = None
        self.collage_resumen_url: Optional[str] = None
        self.n_echoes: Optional[int] = None
        self.elapsed_s: Optional[float] = None
        self.parse_object_id: Optional[str] = None
        self.error: Optional[str] = None

    @property
    def poll_url(self) -> str:
        return f"{API_PREFIX}/wf-separation/{self.job_id}"


class WFJobManager:
    def __init__(self) -> None:
        self._store: Dict[str, _WFJob] = {}

    def create(self, **kwargs) -> _WFJob:
        job = _WFJob(**kwargs)
        self._store[job.job_id] = job
        return job

    def get(self, job_id: str) -> Optional[_WFJob]:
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


wf_job_manager = WFJobManager()
