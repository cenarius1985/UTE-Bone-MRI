"""
Endpoints de respaldo remoto de pacientes en Neon Postgres (segunda salida).

POST /remote/pacientes              → upsert idempotente en Neon
GET  /remote/pacientes              → lista los pacientes remotos (cargar desde otro PC)
GET  /remote/pacientes/{codigo}     → obtiene un paciente remoto por codigo_estudio
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, status

from app.schemas.paciente import PacienteRemoteIn, PacienteRemoteList, UpsertResult
from app.services import neon_service

router = APIRouter()


def _map_error(exc: Exception) -> HTTPException:
    if isinstance(exc, neon_service.RemoteNotConfiguredError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    return HTTPException(status.HTTP_502_BAD_GATEWAY, f"Error de Neon Postgres: {exc}")


@router.post(
    "/remote/pacientes",
    response_model=UpsertResult,
    summary="Respaldar un paciente en Neon (idempotente)",
    description=(
        "Escribe el registro en Neon Postgres (segunda salida). Idempotente por "
        "`codigo_estudio`: si ya existe lo actualiza, si no lo inserta. "
        "No modifica MongoDB."
    ),
)
async def write_paciente(body: PacienteRemoteIn) -> UpsertResult:
    try:
        res = await asyncio.to_thread(neon_service.upsert_paciente, body.model_dump())
    except Exception as exc:
        raise _map_error(exc)
    return UpsertResult(
        success=True,
        action=(res or {}).get("action"),
        id=str((res or {}).get("id", "")) or None,
        message="Registro respaldado en Neon Postgres.",
    )


@router.get(
    "/remote/pacientes",
    response_model=PacienteRemoteList,
    summary="Listar pacientes remotos (Neon)",
    description="Lee los registros desde Neon. Permite cargar el registro remoto desde otro PC.",
)
async def list_remote_pacientes() -> PacienteRemoteList:
    try:
        rows = await asyncio.to_thread(neon_service.list_pacientes)
    except Exception as exc:
        raise _map_error(exc)
    return PacienteRemoteList(count=len(rows), pacientes=rows)


@router.get(
    "/remote/pacientes/{codigo_estudio}",
    summary="Obtener un paciente remoto por codigo_estudio",
)
async def get_remote_paciente(codigo_estudio: str):
    try:
        row = await asyncio.to_thread(neon_service.get_paciente, codigo_estudio)
    except Exception as exc:
        raise _map_error(exc)
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe en remoto.")
    return row


@router.delete(
    "/remote/pacientes/{codigo_estudio}",
    summary="Eliminar un paciente remoto (y sus adjuntos) por codigo_estudio",
)
async def delete_remote_paciente(codigo_estudio: str):
    try:
        res = await asyncio.to_thread(neon_service.delete_paciente, codigo_estudio)
    except Exception as exc:
        raise _map_error(exc)
    if not (res or {}).get("deleted"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe en remoto.")
    return {"success": True, "message": "Paciente remoto eliminado."}
