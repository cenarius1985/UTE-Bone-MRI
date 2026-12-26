"""
Schemas para datos ROI por TE (Etapa 7).
Una fila por imagen/TE dentro de un análisis.
"""

from typing import List, Optional
from pydantic import BaseModel


class DatosROIItem(BaseModel):
    """Una fila del Excel DatosROI — un punto TE de un análisis."""
    object_id: Optional[str] = None

    # ── Identificadores ───────────────────────────────────────────────
    analysis_id: str
    paciente_id: str
    timestamp: str        # ISO, cuando se lanzó el análisis
    fecha: str            # "2026-03-24"
    hora: str             # "15:49:05"

    # ── Metadatos del análisis ────────────────────────────────────────
    carpeta_reconstruccion: str
    algoritmo: str
    tipo_tejido: str
    usar_alineadas: bool

    # ── Datos por imagen / TE ─────────────────────────────────────────
    archivo: str
    te_us: float
    promedio_tejido: float
    std_tejido: float
    mediana_tejido: float
    min_tejido: float
    max_tejido: float
    num_pixeles_tejido: int
    std_ruido: float
    promedio_ruido: float
    # Opcionales desde el 2026-07-22: con el prior de médula fijado no se dibuja
    # esa ROI, así que no hay nada que medir. `None` significa "no se midió", que
    # es distinto de un 0.0 —"se midió y salió cero"— y es la diferencia que hay
    # que poder leer después.
    promedio_medula: Optional[float] = None
    std_medula: Optional[float] = None
    snr_db: float
    snr_ratio: float

    # ── Configuración ROI (misma para todas las filas del análisis) ────
    roi_tejido_cx: int
    roi_tejido_cy: int
    radio_tejido: int
    roi_ruido_cx: int
    roi_ruido_cy: int
    radio_ruido: int
    roi_medula_cx: Optional[int] = None
    roi_medula_cy: Optional[int] = None
    radio_medula: Optional[int] = None


class ROIDataResponse(BaseModel):
    """Respuesta paginada de GET /roi-data."""
    total: int
    skip: int
    limit: int
    items: List[DatosROIItem]
