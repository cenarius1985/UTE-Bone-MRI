"""
Schemas para selección de paciente/reconstrucción e imágenes.

Copiado/adaptado de `core/api_mapas_t2/app/schemas/patient.py` (independencia de
core). Única diferencia: `ImageInfo.pixel_spacing_mm` — necesario para la
medición de grosor en mm (Etapa 11). Se lee del `*_metadata.json` (PixelSpacing
del DICOM) si existe; null en caso contrario.
"""

from typing import List, Optional
from pydantic import BaseModel


class AlgorithmInfo(BaseModel):
    """Información de un algoritmo disponible en una reconstrucción."""
    name: str                    # "cs" | "rss" | "sense"
    image_types: List[str]       # ["magnitude", "phase", "real"]
    image_count: int             # número de PNGs en magnitude


class ReconstructionInfo(BaseModel):
    """Una reconstrucción disponible (un job de reconstrucción completado)."""
    date: str                    # "2026-03-24"
    folder: str                  # "095252_Paciente-334567"
    patient_id: str              # "334567"
    algorithms: List[AlgorithmInfo]
    total_images: int            # total PNGs en todos los algoritmos
    created_at: str              # ISO timestamp estimado desde el folder


class ReconstructionListResponse(BaseModel):
    total: int
    reconstructions: List[ReconstructionInfo]


class ImageInfo(BaseModel):
    """Información de un archivo PNG individual."""
    filename: str
    te_us: Optional[float] = None   # extraído del nombre de archivo (e.g. TE20us → 20.0)
    width: int
    height: int
    size_bytes: int
    download_url: str    # URL nginx directa: /resultados/{date}/{folder}/{algorithm}/png/{type}/{filename}
    api_url: str         # URL API: /api/v1/images/{date}/{folder}/{algorithm}/{type}/{filename}
    pixel_spacing_mm: Optional[List[float]] = None  # [sx, sy] mm/px desde *_metadata.json; null si no hay


class ImageListResponse(BaseModel):
    date: str
    folder: str
    patient_id: str
    algorithm: str
    image_type: str
    images: List[ImageInfo]
    total: int


class ImageDimensions(BaseModel):
    """Dimensiones de las imágenes de una serie (todas deben ser iguales)."""
    width: int
    height: int
    count: int
    algorithm: str
    image_type: str
