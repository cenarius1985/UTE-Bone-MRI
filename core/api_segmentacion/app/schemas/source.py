"""
Schemas de la "fuente de imagen" del protocolo de segmentación.

Etapa 1 de la 3ª actualización — fuente DICOM (T1 3D multiframe + localizer 2D).
Ver runbook docs/runbooks/contexto-segmentacion-fuente-dicom-t1-localizer.md.

El protocolo de segmentación (metaheurístico y manual) es **agnóstico a la fuente**:
sólo necesita (1) una imagen 2D de 16-bit en coords 1:1 y (2) un pixel_spacing. Hasta
ahora la única fuente era la reconstrucción radial UTE; esta capa añade la fuente
DICOM, que materializa el corte elegido como un job `src_` (imagen preparada) que
desemboca en el mismo punto de convergencia (input_resolver, Etapa 6).

Esta etapa define SÓLO el contrato de datos — la lógica de carga/materialización vive
en dicom_service / patient_dicom_service / input_resolver (Etapas 2-6).
"""

from typing import List, Literal, Optional

from pydantic import BaseModel, Field


# Discriminador de fuente de imagen. Default "reconstruction" → 100% retrocompatible
# con el flujo UTE existente.
SourceType = Literal["reconstruction", "dicom"]

# Ejes de reformateo de un volumen 3D.
SliceAxis = Literal["axial", "coronal", "sagital"]

# Procedencia del pixel_spacing usado en área/grosor.
PixelSpacingSource = Literal["dicom_header", "fov_nx_manual", "none"]


class DicomSourceInfo(BaseModel):
    """Procedencia DICOM de una imagen preparada (job `src_`).

    Se desnormaliza en el metadata.json del `src_` y, más adelante (Etapa 10), en las
    colecciones Parse, para trazar de qué archivo/sujeto salió la imagen segmentada.
    """
    grupo: str = "mri"                        # PacienteArchivo.grupo
    categoria: str = "imagenes"               # PacienteArchivo.categoria
    codigo_estudio: Optional[str] = None      # UUID del Paciente (= sujeto_id DICOM)
    paciente_id: Optional[str] = None         # objectId del Paciente
    file_id: Optional[str] = None             # objectId de PacienteArchivo
    nombre_original: Optional[str] = None
    modality: Optional[str] = None
    es_3d: bool = False


class SliceInfo(BaseModel):
    """Corte elegido de un volumen 3D. Para el localizer 2D queda en `null`."""
    eje: SliceAxis = "axial"
    indice: int = Field(0, ge=0)
    n_cortes: int = Field(1, ge=1)
    volumen_shape: Optional[List[int]] = None   # [Z, Y, X] del volumen de origen


class SrcJobMetadata(BaseModel):
    """`metadata.json` del job `src_` (imagen DICOM preparada).

    Es la fuente de verdad de la procedencia DICOM y del pixel_spacing real; la consume
    el input_resolver (Etapa 6) y los servicios de área/grosor (Etapa 7).
    """
    job_id: str
    tipo: str = "imagen_dicom_preparada"
    created_at: str
    source: DicomSourceInfo
    corte: Optional[SliceInfo] = None                 # null para 2D (localizer)
    pixel_spacing_mm: Optional[List[float]] = None    # [row, col] mm/px del plano del corte
    pixel_spacing_source: PixelSpacingSource = "dicom_header"
    image_shape: Optional[List[int]] = None           # [H, W] del corte materializado
    bit_depth: int = 16
