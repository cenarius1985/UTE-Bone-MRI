"""
Schemas para Etapa 7 — Mapas T2* sobre series water-only y fat-only.

El endpoint lanza DOS jobs en paralelo (water + fat) desde un solo request;
ambos comparten `segmentation_id` y resuelven `date/folder/algorithm` desde
el doc del `wf_id` (no es necesario re-enviarlos).
"""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class T2WithSeparationRequest(BaseModel):
    repeats: int = Field(1,ge=1,le=50)
    seed: int = Field(42,ge=0,le=2147483647)
    """Body de POST /api/v1/t2-map/with-separation."""

    wf_id: str = Field(
        ...,
        description="ID de separación agua/grasa (Etapa 6). El servicio lee "
                    "las series only_water/ y only_fat/ generadas allí.",
    )
    segmentation_id: str = Field(
        ...,
        description="ID de segmentación cortical (Etapa 4). DEBE ser la misma "
                    "máscara usada en Etapa 5 (T2 total) para que los 3 mapas "
                    "sean comparables 1:1 píxel a píxel.",
    )
    modelo: Literal["mono", "tri-cs", "mle-tri-cs"] = "mono"
    threshold_snr: float = Field(default=5.0, ge=0)


class T2WithSeparationLaunchResponse(BaseModel):
    t2_water_id: str         # prefijo "t2w_"
    t2_fat_id: str           # prefijo "t2f_"
    poll_url_water: str
    poll_url_fat: str
    message: str = "Cálculos T2 (water + fat) iniciados."


class T2WithSeparationJobView(BaseModel):
    """Vista por sub-job (water o fat). Subconjunto del T2MapJobResponse."""

    job_id: str
    status: Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]
    t2_map_url: Optional[str] = None
    t2_std_url: Optional[str] = None
    r2_url: Optional[str] = None
    mask_url: Optional[str] = None
    preview_url: Optional[str] = None
    overlay_url: Optional[str] = None
    n_pixels_fit: Optional[int] = None
    n_pixels_failed: Optional[int] = None
    elapsed_s: Optional[float] = None
    error: Optional[str] = None


class T2WithSeparationStatus(BaseModel):
    """Respuesta combinada GET /api/v1/t2-map/with-separation/{t2w_id}/{t2f_id}."""

    t2_water_id: str
    t2_fat_id: str
    water: T2WithSeparationJobView
    fat: T2WithSeparationJobView
    overall_status: Literal["PENDING", "RUNNING", "COMPLETED", "FAILED", "PARTIAL"]
    message: str
