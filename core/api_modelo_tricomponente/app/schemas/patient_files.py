"""
Schemas para los archivos adjuntos de pacientes (MRI / US × categoría).

Cada archivo queda en disco bajo ANALYSIS_DIR/patient_files/{codigo_estudio}/
{grupo}/{categoria}/{timestamp}_{nombre}. Los metadatos viven en la colección
Parse `PacienteArchivo` (una fila por archivo) para permitir CRUD sin crecer
el documento del paciente.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class GrupoArchivo(str, Enum):
    MRI = "mri"
    US  = "us"


class CategoriaArchivo(str, Enum):
    RESULTADOS   = "resultados"
    IMAGENES     = "imagenes"
    DATOS_CRUDOS = "datos_crudos"
    ANALISIS     = "analisis"
    OTROS        = "otros"


class TipoArchivo(str, Enum):
    """Estrategia de adjunto: binario subido a disco o enlace externo."""
    UPLOAD = "upload"
    URL    = "url"


# Extensiones permitidas (minúsculas sin punto). Validadas en el endpoint de upload.
EXTENSIONES_PERMITIDAS = {"dcm", "jpg", "jpeg", "pdf", "docx", "xlsx", "xls", "png", "dat"}


class PacienteArchivoResponse(BaseModel):
    """Metadatos de un archivo adjunto al paciente."""
    object_id:        str
    paciente_id:      str = Field(..., description="objectId del paciente en Parse")
    codigo_estudio:   str
    grupo:            str = Field(..., description="mri | us")
    categoria:        str = Field(..., description="resultados | imagenes | datos_crudos | analisis | otros")
    tipo:             str = Field("upload", description="upload (binario en disco) | url (enlace externo)")
    nombre_original:  str
    # Para tipo='url' estos campos pueden ser null (no hay binario en disco).
    storage_path:     Optional[str] = Field(None, description="Ruta relativa dentro de ANALYSIS_DIR/patient_files/ (solo upload)")
    external_url:     Optional[str] = Field(None, description="Enlace externo (solo tipo='url')")
    extension:        Optional[str] = None
    mime_type:        Optional[str] = None
    size_bytes:       Optional[int] = None
    download_url:     str = Field(..., description="URL relativa para descargar (upload) o redirigir (url)")
    created_at:       Optional[str] = None


class PacienteArchivoUrlRequest(BaseModel):
    """Payload para adjuntar un archivo por enlace externo (tipo='url')."""
    grupo:      GrupoArchivo
    categoria:  CategoriaArchivo
    url:        str = Field(..., description="Enlace externo http(s):// al archivo")
    nombre:     Optional[str] = Field(None, description="Nombre a mostrar; si se omite se deriva de la URL")


class PacienteArchivoListResponse(BaseModel):
    total:     int
    archivos:  List[PacienteArchivoResponse]
