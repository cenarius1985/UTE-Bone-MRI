"""
Endpoints de respaldo remoto de adjuntos de paciente en Neon (segunda salida).

POST   /remote/pacientes/{codigo}/archivos/upload-url  → URL pre-firmada de subida a S3
POST   /remote/pacientes/{codigo}/archivos             → registrar metadata (upsert)
GET    /remote/pacientes/{codigo}/archivos             → listar adjuntos remotos
GET    /remote/pacientes/archivos/{archivo_id}/download → URL de descarga/redirección
DELETE /remote/pacientes/archivos/{archivo_id}          → eliminar adjunto (+ binario)

Flujo de subida de binario (no pasa por el microservicio):
  1) POST .../archivos/upload-url            → { upload_url, storage_key }
  2) PUT <upload_url> (binario, navegador)   → S3 responde 200 sin body
  3) POST .../archivos { tipo:'upload', storage_key, ... }  → registra el doc
Para tipo='url' no hay subida: solo el paso 3 con external_url.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Query, status

from app.schemas.archivo import (
    ArchivoDeleteResult,
    ArchivoDownloadUrl,
    ArchivoRegistrarResult,
    ArchivoRemoteIn,
    ArchivoRemoteList,
    ArchivoUploadUrlResult,
    UploadUrlIn,
)
from app.services import neon_service

router = APIRouter()


def _map_error(exc: Exception) -> HTTPException:
    if isinstance(exc, neon_service.RemoteNotConfiguredError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    return HTTPException(status.HTTP_502_BAD_GATEWAY, f"Error de Neon Postgres: {exc}")


# ── Subida directa (upload URL pre-firmada) ────────────────────────────────────

@router.post(
    "/remote/pacientes/{codigo_estudio}/archivos/upload-url",
    response_model=ArchivoUploadUrlResult,
    summary="Generar URL de subida directa a Neon Object Storage (S3)",
    description=(
        "Devuelve una URL pre-firmada (PUT) y la `storage_key` nueva. El "
        "navegador hace PUT del binario a esa URL y luego registra la metadata "
        "con la storage_key en POST .../archivos."
    ),
)
async def generate_upload_url(
    codigo_estudio: str,
    body: UploadUrlIn | None = None,
) -> ArchivoUploadUrlResult:
    meta = body or UploadUrlIn()
    try:
        res = await asyncio.to_thread(
            neon_service.archivo_upload_url,
            codigo_estudio,
            meta.extension,
            meta.content_type,
        )
    except Exception as exc:
        raise _map_error(exc)
    return ArchivoUploadUrlResult(**res)


# ── Registrar metadata (upsert) ───────────────────────────────────────────────

@router.post(
    "/remote/pacientes/{codigo_estudio}/archivos",
    response_model=ArchivoRegistrarResult,
    summary="Registrar un adjunto remoto (idempotente)",
    description=(
        "Registra la metadata de un adjunto en Neon (segunda salida). "
        "tipo='upload' requiere `storage_key`; tipo='url' requiere `external_url`. "
        "Idempotente por (codigo_estudio, grupo, categoria, nombre_original)."
    ),
)
async def registrar_archivo(codigo_estudio: str, body: ArchivoRemoteIn) -> ArchivoRegistrarResult:
    payload = {**body.model_dump(), "codigo_estudio": codigo_estudio}
    try:
        res = await asyncio.to_thread(neon_service.archivo_registrar, payload)
    except Exception as exc:
        raise _map_error(exc)
    return ArchivoRegistrarResult(
        success=True,
        action=(res or {}).get("action"),
        id=str((res or {}).get("id", "")) or None,
        message="Adjunto respaldado en Neon.",
    )


# ── Listar ────────────────────────────────────────────────────────────────────

@router.get(
    "/remote/pacientes/{codigo_estudio}/archivos",
    response_model=ArchivoRemoteList,
    summary="Listar adjuntos remotos de un paciente (Neon)",
)
async def list_remote_archivos(
    codigo_estudio: str,
    grupo: str | None = Query(None, description="mri | us"),
    categoria: str | None = Query(None),
) -> ArchivoRemoteList:
    try:
        rows = await asyncio.to_thread(
            neon_service.archivo_list, codigo_estudio, grupo, categoria
        )
    except Exception as exc:
        raise _map_error(exc)
    return ArchivoRemoteList(count=len(rows), archivos=rows)


# ── Descargar (devuelve URL) ──────────────────────────────────────────────────

@router.get(
    "/remote/pacientes/archivos/{archivo_id}/download",
    response_model=ArchivoDownloadUrl,
    summary="Obtener la URL de descarga/redirección de un adjunto remoto",
    description=(
        "Devuelve {tipo, url}: para 'upload' una URL pre-firmada del objeto en "
        "Neon Object Storage; para 'url' el enlace externo tal cual."
    ),
)
async def download_remote_archivo(archivo_id: str) -> ArchivoDownloadUrl:
    try:
        res = await asyncio.to_thread(neon_service.archivo_download_url, archivo_id)
    except Exception as exc:
        raise _map_error(exc)
    if not res:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Adjunto remoto no encontrado.")
    return ArchivoDownloadUrl(tipo=res.get("tipo", ""), url=res.get("url"))


# ── Eliminar ──────────────────────────────────────────────────────────────────

@router.delete(
    "/remote/pacientes/archivos/{archivo_id}",
    response_model=ArchivoDeleteResult,
    summary="Eliminar un adjunto remoto (y su binario si es upload)",
)
async def delete_remote_archivo(archivo_id: str) -> ArchivoDeleteResult:
    try:
        res = await asyncio.to_thread(neon_service.archivo_eliminar, archivo_id)
    except Exception as exc:
        raise _map_error(exc)
    deleted = bool((res or {}).get("deleted", False))
    if not deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Adjunto remoto no encontrado.")
    return ArchivoDeleteResult(success=True, deleted=True, message="Adjunto remoto eliminado.")
