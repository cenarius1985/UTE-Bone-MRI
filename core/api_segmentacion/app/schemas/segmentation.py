"""
Schemas de la segmentación metaheurística.

Etapa 4 — configuración: opciones disponibles + validación de la combinación.
Etapa 5 — ejecución: lanzamiento del job (SegRunRequest) y polling de estado +
resultados (SegJobResponse).
"""

from datetime import datetime
from typing import List, Optional, Dict
from pydantic import BaseModel, Field, model_validator

from app.schemas.source import SourceType


class SegmentationDefaults(BaseModel):
    """Combinación por defecto sugerida al frontend."""
    metaheuristic: str = "HBA"
    objective: str = "Kapur"
    dimension: int = 5
    pop_size: int = 30
    epochs: int = 50


class SegmentationOptions(BaseModel):
    """Opciones configurables de la segmentación metaheurística (Etapa 4)."""
    metaheuristics: List[str]   # Julia: TSO, HBA, BES, GWO, HHO, CSA, WOA, SCSO
    objectives: List[str]       # Kapur, Otsu, Tsallis
    dimensions: List[int]       # nº de umbrales (clases = dimension + 1)
    defaults: SegmentationDefaults


class ValidateRequest(BaseModel):
    """Combinación a validar antes de lanzar el job (Etapa 4)."""
    metaheuristic: str
    objective: str
    dimension: int = Field(..., ge=1, le=20)
    pop_size: int = Field(30, ge=1)
    epochs: int = Field(50, ge=1)


class ValidateResponse(BaseModel):
    valid: bool
    errores: List[str] = []
    advertencias: List[str] = []


# ── Etapa 5 — Ejecución del job metaheurístico ──────────────────────────────


class SegRunRequest(BaseModel):
    """Lanza un job de segmentación metaheurística sobre una imagen específica.

    Fuente de imagen (Etapa 1, 3ª actualización):
      - source_type="reconstruction" (default): requiere date/folder/algorithm/filename
        (reconstrucción radial UTE — comportamiento original, sin cambios).
      - source_type="dicom": requiere src_id (corte DICOM ya materializado, job src_).
        El input_resolver (Etapa 6) resuelve la imagen y el pixel_spacing del src_.
    """
    # ── Fuente de imagen ──
    source_type: SourceType = "reconstruction"
    src_id: Optional[str] = None        # job src_ (cuando source_type="dicom")

    # ── Direccionamiento de la reconstrucción UTE (cuando source_type="reconstruction") ──
    date: Optional[str] = None
    folder: Optional[str] = None
    algorithm: Optional[str] = None
    image_type: str = "magnitude"
    filename: Optional[str] = None      # imagen específica a segmentar

    metaheuristic: str = "HBA"
    objective: str = "Kapur"
    seed: int = Field(42, ge=0, le=2**32-1)
    dimension: int = Field(5, ge=2, le=9)
    pop_size: int = Field(30, ge=5)     # Config.N
    epochs: int = Field(50, ge=5)       # Config.T
    mode: str = "PROD"                  # "PROD" | "TEST" (TEST = parámetros rápidos)
    analysis_id: Optional[str] = None   # id del análisis (Etapa 12); se hila a mask_/thk_
    # Región de interés: polígono [[x,y],...] (coords píxel original). El algoritmo
    # segmenta SÓLO dentro del ROI — su histograma se calcula sobre esos píxeles.
    roi_polygon: Optional[List[List[int]]] = None
    # Percentil de recorte para los límites robustos del espacio de búsqueda:
    # se descarta el `robust_percentile` % inferior y superior de intensidades para
    # excluir píxeles aislados (spikes/artefactos radiales). 0 = min/max crudos.
    robust_percentile: float = Field(1.0, ge=0.0, le=20.0)

    @model_validator(mode="after")
    def _check_source(self) -> "SegRunRequest":
        if self.source_type == "dicom":
            if not self.src_id:
                raise ValueError("source_type='dicom' requiere 'src_id'.")
        else:  # reconstruction
            faltan = [
                c for c in ("date", "folder", "algorithm", "filename")
                if not getattr(self, c)
            ]
            if faltan:
                raise ValueError(
                    "source_type='reconstruction' requiere: " + ", ".join(faltan) + "."
                )
        return self


class SegLaunchResponse(BaseModel):
    seg_id: str
    poll_url: str
    message: str


class SegJobResponse(BaseModel):
    """Estado + resultados del job (polling)."""
    seg_id: str
    status: str                         # PENDING | RUNNING | COMPLETED | FAILED
    poll_url: str
    created_at: datetime
    completed_at: Optional[datetime] = None
    # Resultados (poblados al COMPLETED)
    thresholds: Optional[List[float]] = None
    thresholds_16bit: Optional[List[float]] = None   # umbrales en la escala original 16-bit
    bounds: Optional[Dict[str, float]] = None         # límites del espacio de búsqueda (robustos)
    roi_area_px: Optional[int] = None                 # nº de píxeles del ROI segmentado
    n_levels: Optional[int] = None
    levels_preview_url: Optional[str] = None
    level_urls: Optional[List[str]] = None
    level_preview_urls: Optional[List[str]] = None   # un PNG por nivel (clickeable)
    labels_url: Optional[str] = None
    convergence_url: Optional[str] = None
    metrics: Optional[Dict[str, float]] = None   # best_fitness, psnr, ssim
    elapsed_s: Optional[float] = None
    parse_id: Optional[str] = None
    error: Optional[str] = None
    message: str = ""
