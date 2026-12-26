"""
Schemas de la máscara consolidada (Etapas 6-10).

Etapa 6 — selección del nivel del hueso (mask_raw).
Etapas 8-10 (siguientes) añadirán los schemas de relleno, suavizado y
confirmación.
"""

from typing import List, Optional
from pydantic import BaseModel, Field


class MaskSelectRequest(BaseModel):
    """Selecciona el/los nivel(es) que corresponden al hueso (Etapa 6)."""
    seg_id: str                                   # job de segmentación (Etapa 5)
    level_index: int = Field(..., ge=0)           # nivel elegido como hueso
    combine_levels: Optional[List[int]] = None    # opcional: unir varios niveles (OR)


class MaskResponse(BaseModel):
    """Resultado de la selección de máscara (Etapa 6)."""
    mask_id: str
    seg_ref: str
    level_index: int
    combine_levels: Optional[List[int]] = None
    mask_raw_url: str
    overlay_url: str
    area_px: int
    parse_id: Optional[str] = None


class OverlayResponse(BaseModel):
    """Resultado de la superposición regenerable (Etapa 7)."""
    mask_id: str
    stage: str             # "raw" | "filled" | "final"
    overlay_url: str
    color: str
    alpha: float


class FillRequest(BaseModel):
    """Relleno de píxeles aislados dentro de la banda ósea (Etapa 8)."""
    close_kernel: int = Field(3, ge=1, le=15)   # cierre morfológico previo (impar)
    keep_marrow: bool = True                     # preservar la cavidad medular (agujero grande)


class FillResponse(BaseModel):
    mask_id: str
    mask_filled_url: str
    overlay_url: str
    holes_filled: int          # nº de píxeles rellenados (area_after - area_before)
    area_px_after: int
    kept_marrow: bool          # si se preservó la cavidad medular
    marrow_area_px: Optional[int] = None


class SmoothRequest(BaseModel):
    """Suavizado de bordes difusos → bordes lisos (Etapa 9)."""
    open_kernel: int = Field(3, ge=1, le=15)        # apertura morfológica (quita protuberancias)
    blur_ksize: int = Field(5, ge=1, le=15)         # suavizado de borde (mediana); se fuerza impar
    approx_epsilon: float = Field(0.0, ge=0.0, le=0.1)  # >0 → approxPolyDP (fracción del perímetro)


class SmoothResponse(BaseModel):
    mask_id: str
    mask_final_url: str
    overlay_url: str
    contour_external_url: str
    contour_internal_url: Optional[str] = None
    is_ring: bool              # true si se detectó borde externo + interno (anillo)
    area_px_final: int


class ConfirmResponse(BaseModel):
    """Máscara final consolidada / oficial del análisis (Etapa 10)."""
    mask_id: str
    estado: str = "confirmada"
    source_stage: str          # "final" | "filled" | "raw" (de cuál se consolidó)
    modo: str = "metaheuristic"   # "metaheuristic" | "manual"
    mask_final_url: str
    overlay_url: str
    contour_external_url: str
    contour_internal_url: Optional[str] = None
    # Área cortical (la máscara = el anillo). `area_px`/`area_mm2` se mantienen por
    # compatibilidad y equivalen a la cortical.
    area_px: int
    area_mm2: Optional[float] = None
    # Médula ósea (la cavidad interior del anillo).
    mask_marrow_url: Optional[str] = None
    area_marrow_px: Optional[int] = None
    area_marrow_mm2: Optional[float] = None
    pixel_spacing_mm: Optional[List[float]] = None
    is_ring: bool
    warning: Optional[str] = None


class AreaRequest(BaseModel):
    """Cálculo de área cortical + medular.

    FOV/Nx → pixel = FOV/Nx (isotrópico, fuente UTE). Si se OMITEN (DICOM), se usa el
    PixelSpacing del header guardado en el metadata de la máscara (puede ser anisótropo).
    """
    fov_mm: Optional[float] = Field(None, gt=0)   # FOV (mm); None → spacing del header
    nx: Optional[int] = Field(None, gt=0)          # puntos por rayo; None → spacing del header


class AreaResponse(BaseModel):
    mask_id: str
    area_cortical_px: int
    area_cortical_mm2: Optional[float] = None
    area_marrow_px: int
    area_marrow_mm2: Optional[float] = None
    pixel_spacing_mm: Optional[float] = None            # escalar (isotrópico); None si anisótropo
    pixel_spacing_mm_xy: Optional[List[float]] = None   # [row, col] mm/px (DICOM anisótropo)
    pixel_spacing_source: Optional[str] = None          # fov_nx_manual | dicom_header | none
    fov_mm: Optional[float] = None
    nx: Optional[int] = None


class DeleteResponse(BaseModel):
    mask_id: str
    disk_deleted: bool
    blockers: List[str] = []   # thk_ que referencian esta máscara (bloquean el borrado)
