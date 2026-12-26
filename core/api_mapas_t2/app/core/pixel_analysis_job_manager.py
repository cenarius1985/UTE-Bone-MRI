"""
Gestor en memoria de jobs de análisis T2* pixel-wise sobre máscara arbitraria
(feature "selección por decaimiento rápido").

Mismo patrón que `t2_job_manager.py`, pero con los campos propios de este flujo
(tabla de píxeles + estadísticas T2 en lugar de mapas .npy). El prefijo de id es
`px_`.
"""

from datetime import datetime
from typing import Dict, Optional

from app.core.config import API_PREFIX, TIMEZONE
from app.core.id_utils import gen_id


class _PixelAnalysisJob:
    """Estructura interna de un job de análisis pixel-wise sobre máscara."""

    def __init__(
        self,
        date: str,
        folder: str,
        algorithm: str,
        image_type: str,
        modelo: str,
        threshold_snr: float,
        usar_alineadas: bool = True,
    ) -> None:
        self.job_id: str = gen_id("px")
        self.status: str = "PENDING"
        self.created_at: datetime = datetime.now(tz=TIMEZONE)
        self.completed_at: Optional[datetime] = None
        # Input echo
        self.date = date
        self.folder = folder
        self.algorithm = algorithm
        self.image_type = image_type
        self.modelo = modelo
        self.threshold_snr = threshold_snr
        self.usar_alineadas = usar_alineadas          # espacio SOLICITADO
        # Result echo (poblados al completar)
        self.n_pixels_mask: Optional[int] = None
        self.n_pixels_total: Optional[int] = None
        self.t2_min_us: Optional[float] = None
        self.t2_median_us: Optional[float] = None
        self.t2_max_us: Optional[float] = None
        self.pixel_table_url: Optional[str] = None
        self.elapsed_s: Optional[float] = None
        self.parse_object_id: Optional[str] = None
        self.error: Optional[str] = None
        # Espacio EFECTIVO usado por el ajuste + detalle técnico de la alineación
        self.usar_alineadas_efectivo: Optional[bool] = None
        self.align_info: Optional[dict] = None

    @property
    def poll_url(self) -> str:
        return f"{API_PREFIX}/pixel-analysis/{self.job_id}"


class PixelAnalysisJobManager:
    """Almacén singleton de jobs de análisis pixel-wise en memoria."""

    def __init__(self) -> None:
        self._store: Dict[str, _PixelAnalysisJob] = {}

    def create(self, **kwargs) -> _PixelAnalysisJob:
        job = _PixelAnalysisJob(**kwargs)
        self._store[job.job_id] = job
        return job

    def get(self, job_id: str) -> Optional[_PixelAnalysisJob]:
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
pixel_analysis_job_manager = PixelAnalysisJobManager()
