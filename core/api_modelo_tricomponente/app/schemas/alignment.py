"""
Schemas para el servicio de alineación de imágenes (Etapa 3).
"""

from datetime import datetime
from enum import Enum
from typing import Literal, Optional

from app.core.config import ReconstructionAlgorithm
from pydantic import BaseModel, field_validator


class AlignStatus(str, Enum):
    PENDING   = "PENDING"
    RUNNING   = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED    = "FAILED"


class AlignRequest(BaseModel):
    """Parámetros para lanzar una alineación de serie de imágenes."""
    date: str
    folder: str
    algorithm: ReconstructionAlgorithm
    image_type: str = "magnitude"
    force: bool = False  # re-alinear aunque la carpeta _alineadas ya exista

    @field_validator("image_type")
    @classmethod
    def validate_image_type(cls, v: str) -> str:
        allowed = {"magnitude", "phase", "real", "imaginary"}
        if v.lower() not in allowed:
            raise ValueError(f"image_type debe ser uno de: {allowed}")
        return v.lower()


class AlignMetrics(BaseModel):
    """Métricas globales del proceso de alineación."""
    desplazamiento_promedio: float
    desplazamiento_max: float
    n_imagenes: int


class AlignLaunchResponse(BaseModel):
    """Respuesta 202 al lanzar una alineación."""
    job_id: str
    poll_url: str
    message: str = "Alineación iniciada."


class AlignJobResponse(BaseModel):
    """Estado completo de un job de alineación (polling)."""
    job_id: str
    status: AlignStatus
    poll_url: str
    created_at: datetime
    completed_at: Optional[datetime] = None
    aligned_folder: Optional[str] = None  # URL nginx para la carpeta alineada
    metrics: Optional[AlignMetrics] = None
    error: Optional[str] = None
    message: str
