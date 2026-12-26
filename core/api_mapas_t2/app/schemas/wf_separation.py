"""
Schemas para Etapa 6 — Separación agua/grasa con hmrGC.
"""

from datetime import datetime
from typing import List, Literal, Optional

from app.core.config import ReconstructionAlgorithm
from pydantic import BaseModel, Field

from app.schemas.visualization import Encuadre


class WFSeparationRequest(BaseModel):
    """Body de POST /api/v1/wf-separation."""

    date: str
    folder: str
    algorithm: ReconstructionAlgorithm
    image_type: str = "magnitude"

    segmentation_id: str = Field(
        ...,
        description=(
            "ID de segmentación cortical (Etapa 4) — OBLIGATORIO. "
            "Restringe el grafo de cuts de hmrGC a la región anatómica relevante."
        ),
    )

    graph_engine: Literal["hmrgc_python", "julia_cpu", "julia_cuda"] = "hmrgc_python"
    field_strength_T: float = Field(default=0.55, gt=0)
    center_freq_Hz: Optional[float] = Field(
        default=None,
        description="Si null, se calcula como 42.577e6 × field_strength_T.",
    )
    r2s_correction: bool = Field(
        default=False,
        description=(
            "Activar corrección R2* en hmrGC. Default False — en UTE-knee la "
            "corrección puede divergir en píxeles de hueso cortical (T2* muy corto)."
        ),
    )
    include_marrow_in_mask: bool = Field(
        default=True,
        description=(
            "Si True, la máscara entregada a hmrGC es (cortical ∪ marrow) — "
            "incluye la médula como referencia de grasa. Mejora la estimación "
            "del fieldmap."
        ),
    )


class WFLaunchResponse(BaseModel):
    job_id: str
    poll_url: str
    message: str = "Separación agua/grasa iniciada."


class WFJobResponse(BaseModel):
    job_id: str
    status: Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]
    poll_url: str
    created_at: datetime
    completed_at: Optional[datetime] = None

    # Mapas paramétricos
    water_npy_url: Optional[str] = None
    fat_npy_url: Optional[str] = None
    df_hz_npy_url: Optional[str] = None
    r2s_npy_url: Optional[str] = None
    pdff_npy_url: Optional[str] = None
    pdff_png_url: Optional[str] = None

    # Series por eco (Ne PNGs cada una) — para ver
    water_series_urls: List[str] = []
    fat_series_urls: List[str] = []

    # La misma serie en flotante, un .npy float32 por eco: lo que consume el
    # ajuste T2*. Vacío en separaciones anteriores al formato flotante.
    water_series_npy_urls: List[str] = []
    fat_series_npy_urls: List[str] = []

    # `series.json` de cada carpeta: TE, archivo de cada eco y procedencia
    # (R2* compartido del que nace la serie).
    water_series_descriptor_url: Optional[str] = None
    fat_series_descriptor_url: Optional[str] = None

    # Collage diagnóstico 2×3 (Etapa 6.b)
    collage_url: Optional[str] = None
    collage_resumen_url: Optional[str] = None

    n_echoes: Optional[int] = None
    elapsed_s: Optional[float] = None
    parse_object_id: Optional[str] = None
    error: Optional[str] = None
    message: str


class CollageRegenerateRequest(BaseModel):
    """Body (opcional) de POST /api/v1/wf-separation/{wf_id}/collage."""

    encuadre: Encuadre = Field(
        default="mascara",
        description=(
            "Encuadre de cada panel. `mascara` (por defecto): la caja cuadrada "
            "de la segmentación con 30 % de margen a cada lado, agrandada sin "
            "interpolar. `completa`: la imagen entera."
        ),
    )
