"""
Endpoints para archivos adjuntos de pacientes (MRI / US × 5 categorías).

POST   /registro/pacientes/{paciente_id}/archivos           → subir archivo (binario)
POST   /registro/pacientes/{paciente_id}/archivos/url       → adjuntar por enlace externo
GET    /registro/pacientes/{paciente_id}/archivos           → listar archivos
GET    /registro/pacientes/archivos/{file_id}/download      → descargar (upload) / redirigir (url)
DELETE /registro/pacientes/archivos/{file_id}               → eliminar archivo

Extensiones permitidas: dcm, jpg, jpeg, pdf, docx, xlsx, xls, png, dat
Grupos:     mri | us
Categorías: resultados | imagenes | datos_crudos | analisis | otros
"""

from __future__ import annotations

import asyncio
import logging
import mimetypes
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, RedirectResponse, Response

from app.schemas.patient_files import (
    EXTENSIONES_PERMITIDAS,
    CategoriaArchivo,
    GrupoArchivo,
    PacienteArchivoListResponse,
    PacienteArchivoResponse,
    PacienteArchivoUrlRequest,
)
from app.services import patient_files_service as svc
from app.services import registro_paciente_service as paciente_svc

logger = logging.getLogger(__name__)
router = APIRouter()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _extension_from_filename(filename: str) -> str:
    """Extrae la extensión en minúsculas sin el punto, '' si no tiene."""
    if "." not in filename:
        return ""
    return filename.rsplit(".", 1)[-1].lower().strip()


def _validate_extension(ext: str) -> None:
    if ext not in EXTENSIONES_PERMITIDAS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Extensión '.{ext}' no permitida. "
                f"Permitidas: {', '.join(sorted(EXTENSIONES_PERMITIDAS))}."
            ),
        )


# ── POST upload ───────────────────────────────────────────────────────────────

@router.post(
    "/registro/pacientes/{paciente_id}/archivos",
    response_model=PacienteArchivoResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Subir archivo adjunto a un paciente",
    description=(
        "Sube un archivo adjunto clasificado por grupo (mri|us) y categoría "
        "(resultados|imagenes|datos_crudos|analisis|otros). El binario se guarda "
        "en disco y los metadatos en Parse (colección `PacienteArchivo`)."
    ),
    tags=["Archivos Paciente"],
)
async def upload_patient_file(
    paciente_id: str,
    grupo: GrupoArchivo = Form(..., description="mri | us"),
    categoria: CategoriaArchivo = Form(..., description="resultados | imagenes | datos_crudos | analisis | otros"),
    archivo: UploadFile = File(..., description="Archivo a subir"),
) -> PacienteArchivoResponse:
    # 1. Validar paciente
    paciente = await asyncio.to_thread(paciente_svc.get_paciente, paciente_id)
    if paciente is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Paciente '{paciente_id}' no encontrado.",
        )

    # 2. Validar extensión
    ext = _extension_from_filename(archivo.filename or "")
    _validate_extension(ext)

    # 3. Construir ruta destino (con prefijo timestamp para evitar colisiones)
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    safe_name = f"{timestamp}_{archivo.filename}"
    relative_path = svc.build_relative_path(
        codigo_estudio=paciente.codigo_estudio,
        grupo=grupo.value,
        categoria=categoria.value,
        filename=safe_name,
    )

    abs_path = svc.PATIENT_FILES_ROOT / relative_path
    abs_path.parent.mkdir(parents=True, exist_ok=True)

    # 4. Escribir binario a disco en streaming
    size_bytes = 0
    try:
        with abs_path.open("wb") as out:
            while True:
                chunk = await archivo.read(1024 * 1024)  # 1 MB
                if not chunk:
                    break
                out.write(chunk)
                size_bytes += len(chunk)
    except Exception as exc:
        # Limpiar si falló mid-stream
        try:
            if abs_path.exists():
                abs_path.unlink()
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error guardando archivo: {exc}",
        )

    # 5. Determinar MIME type
    mime_type = archivo.content_type or mimetypes.guess_type(archivo.filename or "")[0] or "application/octet-stream"

    # 6. Persistir metadatos en Parse
    try:
        meta = await asyncio.to_thread(
            svc.save_file_metadata,
            paciente_id=paciente_id,
            codigo_estudio=paciente.codigo_estudio,
            grupo=grupo.value,
            categoria=categoria.value,
            nombre_original=archivo.filename or safe_name,
            storage_path=relative_path,
            extension=ext,
            mime_type=mime_type,
            size_bytes=size_bytes,
        )
    except Exception as exc:
        # Rollback del archivo en disco si falla Parse
        try:
            if abs_path.exists():
                abs_path.unlink()
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error persistiendo metadatos en Parse: {exc}",
        )

    return meta


# ── POST por URL (enlace externo) ─────────────────────────────────────────────

@router.post(
    "/registro/pacientes/{paciente_id}/archivos/url",
    response_model=PacienteArchivoResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Adjuntar un archivo por enlace externo (tipo='url')",
    description=(
        "Registra un adjunto como enlace externo (no descarga el binario). Útil "
        "para archivos enormes alojados en otro servidor. Valida que la URL sea "
        "http(s):// y deriva la extensión si está en la whitelist."
    ),
    tags=["Archivos Paciente"],
)
async def add_patient_file_url(
    paciente_id: str,
    body: PacienteArchivoUrlRequest,
) -> PacienteArchivoResponse:
    # 1. Validar paciente
    paciente = await asyncio.to_thread(paciente_svc.get_paciente, paciente_id)
    if paciente is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Paciente '{paciente_id}' no encontrado.",
        )

    # 2. Registrar metadata (valida http(s):// dentro del servicio)
    try:
        meta = await asyncio.to_thread(
            svc.add_file_url,
            paciente_id=paciente_id,
            codigo_estudio=paciente.codigo_estudio,
            grupo=body.grupo.value,
            categoria=body.categoria.value,
            url=body.url,
            nombre=body.nombre,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error persistiendo metadatos en Parse: {exc}",
        )

    return meta


# ── GET list ──────────────────────────────────────────────────────────────────

@router.get(
    "/registro/pacientes/{paciente_id}/archivos",
    response_model=PacienteArchivoListResponse,
    summary="Listar archivos adjuntos de un paciente",
    tags=["Archivos Paciente"],
)
async def list_patient_files(
    paciente_id: str,
    grupo: Optional[GrupoArchivo] = Query(None),
    categoria: Optional[CategoriaArchivo] = Query(None),
) -> PacienteArchivoListResponse:
    paciente = await asyncio.to_thread(paciente_svc.get_paciente, paciente_id)
    if paciente is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Paciente '{paciente_id}' no encontrado.",
        )
    return await asyncio.to_thread(
        svc.list_files,
        codigo_estudio=paciente.codigo_estudio,
        grupo=grupo.value if grupo else None,
        categoria=categoria.value if categoria else None,
    )


# ── GET download ──────────────────────────────────────────────────────────────

@router.get(
    "/registro/pacientes/archivos/{file_id}/download",
    summary="Descargar archivo adjunto",
    tags=["Archivos Paciente"],
    responses={
        200: {"content": {"application/octet-stream": {}}},
        302: {"description": "Redirección al enlace externo (tipo='url')"},
        404: {"description": "Archivo no encontrado"},
    },
)
async def download_patient_file(file_id: str):
    meta = await asyncio.to_thread(svc.get_file, file_id)
    if meta is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Archivo '{file_id}' no encontrado.")

    # Adjuntos por enlace externo: redirigir al host externo (no hay binario en disco).
    if meta.tipo == "url":
        if not meta.external_url:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Enlace externo no disponible para '{file_id}'.",
            )
        return RedirectResponse(url=meta.external_url, status_code=status.HTTP_302_FOUND)

    if not meta.storage_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ruta de archivo no disponible para '{file_id}'.",
        )

    try:
        abs_path = svc.resolve_storage_path(meta.storage_path)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Ruta de archivo inválida.")

    if not abs_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Archivo físico no encontrado para '{file_id}'.",
        )

    return FileResponse(
        path=str(abs_path),
        media_type=meta.mime_type or "application/octet-stream",
        filename=meta.nombre_original,
    )


# ── DELETE ────────────────────────────────────────────────────────────────────

@router.delete(
    "/registro/pacientes/archivos/{file_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Eliminar archivo adjunto",
    description="Borra el archivo físico en disco y el documento en Parse.",
    tags=["Archivos Paciente"],
)
async def delete_patient_file(file_id: str):
    deleted = await asyncio.to_thread(svc.delete_file, file_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Archivo '{file_id}' no encontrado.",
        )
