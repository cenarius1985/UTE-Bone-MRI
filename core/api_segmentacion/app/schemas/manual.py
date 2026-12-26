"""
Schemas del modo de segmentación MANUAL (Etapas 4-5 — área/manual).

El usuario dibuja dos polígonos (contorno externo del hueso + contorno interno =
frontera con la médula) sobre la primera imagen, tal como en mapas_t2
(`POST /segmentation/cortical` + `CorticalSegmentationCanvas`). El backend
rasteriza con `cv2.fillPoly` y produce directamente una máscara **confirmada**
(`modo="manual"`), que converge al mismo job `mask_` que el flujo metaheurístico.
"""

from typing import List, Optional
from pydantic import BaseModel, Field, model_validator

from app.schemas.source import SourceType


# [x, y] en coordenadas de píxel de la imagen ORIGINAL
Point = List[float]


class ManualSegRequest(BaseModel):
    """Segmentación manual por dos polígonos (Etapa 4).

    Fuente de imagen (Etapa 1, 3ª actualización):
      - source_type="reconstruction" (default): requiere date/folder/algorithm/filename.
      - source_type="dicom": requiere src_id (corte DICOM ya materializado, job src_).
    """
    # ── Fuente de imagen ──
    source_type: SourceType = "reconstruction"
    src_id: Optional[str] = None                   # job src_ (cuando source_type="dicom")

    # ── Direccionamiento de la reconstrucción UTE (cuando source_type="reconstruction") ──
    date: Optional[str] = None
    folder: Optional[str] = None
    algorithm: Optional[str] = None
    image_type: str = "magnitude"
    filename: Optional[str] = None                 # primera imagen de la reconstrucción

    polygon_external: List[Point] = Field(..., min_length=3)   # borde exterior del hueso
    polygon_internal: List[Point] = Field(..., min_length=3)   # borde interior (médula)
    escala_canvas: float = Field(1.0, gt=0)        # canvas→original; 1.0 si es 1:1

    analysis_id: Optional[str] = None
    sujeto_id: Optional[str] = None

    @model_validator(mode="after")
    def _check_source(self) -> "ManualSegRequest":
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


class ManualValidateRequest(BaseModel):
    """Validación de la geometría de los polígonos antes de rasterizar (Etapa 5)."""
    polygon_external: List[Point] = Field(..., min_length=3)
    polygon_internal: List[Point] = Field(..., min_length=3)
    image_width: int = Field(..., gt=0)
    image_height: int = Field(..., gt=0)
    escala_canvas: float = Field(1.0, gt=0)


class ManualValidateResponse(BaseModel):
    valid: bool
    errores: List[str] = []
    advertencias: List[str] = []
