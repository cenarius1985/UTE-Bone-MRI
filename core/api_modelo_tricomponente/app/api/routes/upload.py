"""
Endpoints de carga masiva con progreso en tiempo real (SSE).

POST   /carga/upload/sesion              → crear sesion
POST   /carga/upload/chunk/{session_id}  → enviar chunk de archivo
GET    /carga/upload/progreso/{session_id} → SSE con progreso
GET    /carga/upload/sesion/{session_id}  → estado actual de la sesion
POST   /carga/upload/finalizar/{session_id} → finalizar y organizar
"""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse

from app.schemas.upload import (
    ChunkAck,
    FinalizeResult,
    UploadSessionCreate,
    UploadSessionResponse,
)
from app.services import upload_service

logger = logging.getLogger(__name__)
router = APIRouter()

_SSE_INTERVAL = 0.4   # segundos entre eventos SSE


@router.post(
    "/carga/upload/sesion",
    response_model=UploadSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Iniciar sesion de carga masiva",
    description=(
        "Crea una sesion de carga vinculada a un paciente y codigo_estudio. "
        "El scan_result debe estar en estado 'listo' (todos los TEs asignados). "
        "Retorna session_id que se usa en los siguientes endpoints."
    ),
    tags=["Carga Masiva"],
)
async def create_session(body: UploadSessionCreate) -> UploadSessionResponse:
    if body.scan_result.estado != "listo":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"El ScanResult debe estar en estado 'listo'. Estado actual: {body.scan_result.estado}",
        )
    return await upload_service.create_session(body)


@router.post(
    "/carga/upload/chunk/{session_id}",
    response_model=ChunkAck,
    summary="Enviar chunk de un archivo",
    description=(
        "Sube un fragmento (chunk) de un archivo. "
        "Llamar repetidamente hasta completar el archivo. "
        "nombre_original debe coincidir con el nombre en el ScanResult."
    ),
    tags=["Carga Masiva"],
)
async def upload_chunk(
    session_id:      str,
    nombre_original: str       = Form(..., description="Nombre original del archivo (ej: datos.dat)"),
    archivo:         UploadFile = File(..., description="Chunk binario del archivo"),
) -> ChunkAck:
    ext = nombre_original.rsplit(".", 1)[-1].lower() if "." in nombre_original else ""
    if ext not in {"dat", "npz", "dcm"}:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Extension '{ext}' no permitida. Solo .dat, .npz, .dcm.",
        )
    chunk = await archivo.read()
    if not chunk:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chunk vacio recibido.",
        )
    try:
        return await upload_service.receive_chunk(session_id, nombre_original, chunk)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.get(
    "/carga/upload/sesion/{session_id}",
    response_model=UploadSessionResponse,
    summary="Estado de una sesion de carga",
    tags=["Carga Masiva"],
)
async def get_session(session_id: str) -> UploadSessionResponse:
    session = upload_service.get_session(session_id)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sesion '{session_id}' no encontrada.",
        )
    return session.to_response()


@router.get(
    "/carga/upload/progreso/{session_id}",
    summary="Progreso de carga en tiempo real (SSE)",
    description=(
        "Server-Sent Events: emite eventos con el porcentaje de progreso "
        "cada 400 ms hasta que la sesion se complete, falle o el cliente desconecte."
    ),
    tags=["Carga Masiva"],
    response_class=StreamingResponse,
)
async def progress_sse(session_id: str):
    async def event_gen():
        try:
            while True:
                session = upload_service.get_session(session_id)
                if not session:
                    data = json.dumps({"error": "session_not_found"})
                    yield f"data: {data}\n\n"
                    break
                payload = {
                    "progreso_pct": session.progreso_pct,
                    "estado":       session.estado.value,
                    "mensaje":      session.mensaje,
                }
                yield f"data: {json.dumps(payload)}\n\n"
                if session.estado.value in ("completada", "error", "cancelada"):
                    break
                await asyncio.sleep(_SSE_INTERVAL)
        except asyncio.CancelledError:
            pass  # cliente desconecto

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/carga/upload/finalizar/{session_id}",
    response_model=FinalizeResult,
    summary="Finalizar carga y organizar archivos",
    description=(
        "Verifica que todos los archivos esten recibidos y ejecuta el organizador "
        "que copia los archivos a reconstruccion_radial/data/{codigo_estudio}/. "
        "El codigo_estudio queda disponible como input_path para reconstruction-api."
    ),
    tags=["Carga Masiva"],
)
async def finalize_upload(session_id: str) -> FinalizeResult:
    try:
        return await upload_service.finalize_session(session_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        logger.exception("Error al finalizar sesion %s", session_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error interno al organizar archivos: {e}",
        )
