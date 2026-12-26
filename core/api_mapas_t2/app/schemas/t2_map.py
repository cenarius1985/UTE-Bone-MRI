"""
Schemas para Etapa 5 — Cálculo de mapa T2* SIN separación agua/grasa.

Reutilizado en Etapa 7 (con separación) — los responses tienen el mismo shape.
"""

from datetime import datetime
from typing import Literal, Optional

from app.core.config import ReconstructionAlgorithm
from pydantic import BaseModel, Field


T2_MIN_SNR_THRESHOLD: float = 0.0


class T2MapNoSeparationRequest(BaseModel):
    repeats: int = Field(1,ge=1,le=50)
    seed: int = Field(42,ge=0,le=2147483647)
    """Body de POST /api/v1/t2-map/no-separation."""

    date: str
    folder: str
    algorithm: ReconstructionAlgorithm
    image_type: str = "magnitude"

    segmentation_id: str = Field(
        ...,
        description=(
            "ID de segmentación cortical (Etapa 4) — OBLIGATORIO. "
            "El cálculo pixel-wise sólo recorre `mask_cortical & valid_mask`."
        ),
    )
    modelo: Literal["mono", "mono-fat"] = "mono"
    # ``mono``     → Rician puro (3 params: S0, T2, σ). Asume tejido sin grasa.
    # ``mono-fat`` → Rician + contaminación partial-volume grasa a 0.55 T
    #                (4 params: S0, T2_water, σ, fat_fraction; T2_fat=80 ms,
    #                Δf=82 Hz; cancelación cada ~6.1 ms). Recomendado para
    #                hueso cortical sin separación previa agua/grasa cuando
    #                la grilla TE cubre al menos un cruce out-of-phase.
    threshold_snr: float = Field(
        default=5.0,
        ge=T2_MIN_SNR_THRESHOLD,
        description="SNR mínimo del primer eco para considerar el píxel ajustable.",
    )
    downsampling: int = Field(
        default=1,
        ge=1,
        le=8,
        description="Para acelerar en dev. Producción debe ser 1.",
    )


class T2MapLaunchResponse(BaseModel):
    """Respuesta 202 al lanzar un cálculo T2 pixel-wise."""

    job_id: str
    poll_url: str
    message: str = "Cálculo de mapa T2 iniciado."


class T2MapJobResponse(BaseModel):
    """Estado completo de un job (polling)."""

    job_id: str
    status: Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]
    poll_url: str
    created_at: datetime
    completed_at: Optional[datetime] = None

    # Resultados (sólo cuando status=COMPLETED)
    motor_ajuste: Optional[str] = None
    fiable_url: Optional[str] = None
    fat_fraction_url: Optional[str] = None
    t2_map_url: Optional[str] = None
    t2_std_url: Optional[str] = None
    r2_url: Optional[str] = None
    mask_url: Optional[str] = None
    preview_url: Optional[str] = None
    overlay_url: Optional[str] = None

    n_pixels_fit: Optional[int] = None
    n_pixels_failed: Optional[int] = None
    elapsed_s: Optional[float] = None
    modelo: Optional[str] = None
    parse_object_id: Optional[str] = None
    error: Optional[str] = None
    message: str
