"""
Esquemas para el respaldo remoto de adjuntos de paciente en Neon.

Los campos espejan la tabla `paciente_archivos` de Neon (Postgres). Dos
estrategias, igual que en local:
  tipo='upload' → binario en Neon Object Storage (S3, storage_key).
  tipo='url'    → enlace externo (external_url), sin binario.

El `codigo_estudio` se toma de la ruta (path), no del body.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class ArchivoRemoteIn(BaseModel):
    """Metadata de un adjunto a registrar en `paciente_archivos`."""
    grupo: str = Field(..., description="mri | us")
    categoria: str = Field(..., description="resultados | imagenes | datos_crudos | analisis | otros")
    tipo: str = Field(..., description="upload | url")
    nombre_original: str
    external_url: Optional[str] = Field(None, description="Enlace externo (tipo='url').")
    storage_key: Optional[str] = Field(
        None,
        description="Clave S3 del binario en Neon Object Storage (tipo='upload'). "
                    "La entrega POST .../archivos/upload-url.",
    )
    extension: Optional[str] = None
    mime_type: Optional[str] = None
    size_bytes: Optional[int] = None


class UploadUrlIn(BaseModel):
    """Metadatos opcionales para generar la storage_key/URL de subida."""
    extension: Optional[str] = Field(None, description="Extensión sin punto (pdf, png, …).")
    content_type: Optional[str] = Field(None, description="MIME type del binario a subir.")


class ArchivoUploadUrlResult(BaseModel):
    """URL pre-firmada (PUT) + storage_key para subir el binario directo a S3."""
    upload_url: str = Field(..., description="PUT el binario aquí (sin body de respuesta).")
    storage_key: str = Field(..., description="Clave S3 nueva; enviarla luego en POST .../archivos.")


class ArchivoRegistrarResult(BaseModel):
    success: bool
    action: Optional[str] = Field(None, description="'created' | 'updated'")
    id: Optional[str] = None
    message: str = ""


class ArchivoRemoteList(BaseModel):
    count: int
    archivos: list[dict] = Field(default_factory=list)


class ArchivoDownloadUrl(BaseModel):
    tipo: str = Field(..., description="upload | url | drive")
    url: Optional[str] = Field(
        None, description="URL pre-firmada S3 (upload) o enlace externo (url/drive)."
    )


class ArchivoDeleteResult(BaseModel):
    success: bool
    deleted: bool = False
    message: str = ""
