"""
Schemas para Etapa 4 — Segmentación cortical (polígono externo + interno).

El frontend envía dos listas de vértices (coords de píxel en imagen original).
El backend rasteriza con cv2.fillPoly y produce:
  - mask_cortical = (mask_externo - mask_interno)  → región anular cortical
  - mask_marrow   = mask_interno                    → médula ósea
"""

from datetime import datetime
from typing import List, Literal, Optional, Tuple

from app.core.config import ReconstructionAlgorithm
from pydantic import BaseModel, Field, field_validator

from app.schemas.visualization import Encuadre, RecorteMascara


# Restricciones documentadas (Etapa 4):
#   - cada polígono debe tener ≥ 3 vértices (mínimo geométrico)
#   - distancia mínima entre vértices > 1 px (rechazar duplicados consecutivos)
SEG_MIN_VERTICES: int = 3


# Tipo alias: vértice = (x, y) en píxeles enteros, espacio de imagen ORIGINAL.
# Pydantic acepta tanto list como tuple — se normaliza a tuple en validación.
Vertex = Tuple[int, int]


class CorticalSegmentationRequest(BaseModel):
    """Request POST /api/v1/segmentation/cortical."""

    date: str = Field(..., examples=["2026-05-18"])
    folder: str = Field(..., examples=["120000_Paciente-555"])
    algorithm: ReconstructionAlgorithm
    image_type: str = "magnitude"

    reference_te_us: int = Field(
        ...,
        description="TE (µs) de la imagen de referencia sobre la que se dibujaron los polígonos.",
    )

    polygon_external: List[Vertex] = Field(
        ...,
        min_length=SEG_MIN_VERTICES,
        description="Contorno externo del hueso cortical (vs tejido blando).",
    )
    polygon_internal: List[Vertex] = Field(
        ...,
        min_length=SEG_MIN_VERTICES,
        description="Contorno interno del hueso cortical (vs médula).",
    )

    escala_canvas: float = Field(
        default=1.0,
        gt=0,
        description=(
            "Factor de escala aplicado en el canvas del frontend. "
            "Si != 1.0, las coordenadas se dividen por este factor antes de rasterizar."
        ),
    )

    @field_validator("image_type")
    @classmethod
    def _normalize_image_type(cls, v: str) -> str:
        allowed = {"magnitude", "phase", "real", "imaginary"}
        v = v.lower()
        if v not in allowed:
            raise ValueError(f"image_type debe ser uno de: {allowed}")
        return v


class ValidateSegmentationRequest(BaseModel):
    """Request POST /api/v1/segmentation/validate — pre-validación sin persistir."""

    polygon_external: List[Vertex] = Field(..., min_length=SEG_MIN_VERTICES)
    polygon_internal: List[Vertex] = Field(..., min_length=SEG_MIN_VERTICES)
    image_width: int = Field(..., gt=0)
    image_height: int = Field(..., gt=0)
    escala_canvas: float = Field(default=1.0, gt=0)


class SegmentationValidationResult(BaseModel):
    """Resultado de validación pura (sin rasterizar)."""

    valid: bool
    errores: List[str]
    advertencias: List[str]


class SegmentationResponse(BaseModel):
    """Respuesta POST /api/v1/segmentation/cortical."""

    segmentation_id: str                        # prefijo "seg_"
    date: str
    folder: str
    algorithm: str
    image_type: str
    reference_te_us: int

    mask_cortical_url: str                      # /mapas-t2-files/{seg_id}/mask_cortical.npy
    mask_marrow_url: str
    preview_url: str

    area_cortical_px: int
    area_marrow_px: int
    image_width: int
    image_height: int

    polygon_external: List[Vertex]              # coords en píxel original, post-escala
    polygon_internal: List[Vertex]

    created_at: datetime
    parse_object_id: Optional[str] = None


class SegmentationPreviewRequest(BaseModel):
    """Body (opcional) de POST /api/v1/segmentation/{seg_id}/preview."""

    encuadre: Encuadre = Field(
        default="mascara",
        description=(
            "Encuadre de la vista previa. `mascara` (por defecto): la caja "
            "cuadrada de los dos polígonos con 30 % de margen a cada lado, "
            "agrandada sin interpolar. `completa`: la imagen entera."
        ),
    )


class SegmentationPreviewResponse(BaseModel):
    """Respuesta de POST /api/v1/segmentation/{seg_id}/preview."""

    segmentation_id: str
    preview_url: str
    encuadre: Encuadre
    # Caja de la imagen original que ocupa la vista previa (filas y0:y1,
    # columnas x0:x1); None cuando el encuadre es `completa`.
    recorte: Optional[RecorteMascara] = None
