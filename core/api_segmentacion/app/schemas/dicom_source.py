"""
Schemas de los endpoints de la fuente DICOM (Etapa 5 de la 3ª actualización).

Descubrimiento (sujetos / archivos), inspección del volumen (ejes + spacing) y
materialización del corte elegido como job `src_`. Ver runbook
docs/runbooks/contexto-segmentacion-fuente-dicom-t1-localizer.md.
"""

from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.source import PixelSpacingSource, SliceAxis


# ── Descubrimiento ───────────────────────────────────────────────────────────


class DicomSubject(BaseModel):
    codigo_estudio: str
    paciente_id: Optional[str] = None
    sitio_anatomico: Optional[str] = None
    n_dicom: int


class DicomSubjectsResponse(BaseModel):
    total: int
    subjects: List[DicomSubject]


class DicomFile(BaseModel):
    file_id: str
    paciente_id: Optional[str] = None
    codigo_estudio: Optional[str] = None
    grupo: Optional[str] = None
    categoria: Optional[str] = None
    nombre_original: Optional[str] = None
    size_bytes: Optional[int] = None
    created_at: Optional[str] = None


class DicomFilesResponse(BaseModel):
    total: int
    files: List[DicomFile]


# ── Inspección del archivo / volumen ─────────────────────────────────────────


class AxisInfo(BaseModel):
    n_cortes: int
    pixel_spacing: Optional[List[float]] = None   # [row, col] mm/px del plano del eje


class DicomFileInfo(BaseModel):
    file_id: str
    es_3d: bool
    modality: Optional[str] = None
    nombre_original: Optional[str] = None
    # 2D (localizer)
    image_shape: Optional[List[int]] = None        # [H, W]
    pixel_spacing: Optional[List[float]] = None     # [row, col] (in-plane)
    # 3D (volumen)
    volumen_shape: Optional[List[int]] = None       # [Z, Y, X]
    spacing_between_slices: Optional[float] = None
    ejes: Optional[Dict[str, AxisInfo]] = None      # axial / coronal / sagital


# ── Materialización del corte → job src_ ─────────────────────────────────────


class MaterializeRequest(BaseModel):
    """Corte a materializar. eje/indice se ignoran para un localizer 2D."""
    eje: SliceAxis = "axial"
    indice: int = Field(0, ge=0)


class MaterializeResponse(BaseModel):
    src_id: str
    image_url: str
    preview_url: str
    pixel_spacing_mm: Optional[List[float]] = None
    pixel_spacing_source: PixelSpacingSource
    es_3d: bool
    corte: Optional[dict] = None
    image_shape: Optional[List[int]] = None
