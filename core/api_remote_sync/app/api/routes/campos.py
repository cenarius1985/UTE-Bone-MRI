"""
Endpoints de sincronizacion de definiciones de campos dinamicos con Neon.

POST /remote/campos                     → upsert idempotente (LWW por updated_at)
GET  /remote/campos?solo_activos=       → lista definiciones remotas
PUT  /remote/campos/{field_key}/toggle  → activar/desactivar en remoto

Runbook campos-dinamicos, Etapa 9. Mismo patron de errores que pacientes:
sin configuracion → 422; error Neon → 502.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Query, status

from app.schemas.campos import CampoRemoteIn, CampoRemoteList, CampoUpsertResult
from app.services import neon_service

router = APIRouter()


def _map_error(exc: Exception) -> HTTPException:
    if isinstance(exc, neon_service.RemoteNotConfiguredError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    return HTTPException(status.HTTP_502_BAD_GATEWAY, f"Error de Neon Postgres: {exc}")


@router.post(
    "/remote/campos",
    response_model=CampoUpsertResult,
    summary="Replicar una definicion de campo en Neon (idempotente, LWW)",
)
async def write_campo(body: CampoRemoteIn) -> CampoUpsertResult:
    try:
        res = await asyncio.to_thread(neon_service.campo_upsert, body.model_dump())
    except Exception as exc:
        raise _map_error(exc)
    action = (res or {}).get("action")
    return CampoUpsertResult(
        success=True,
        action=action,
        id=str((res or {}).get("id", "")) or None,
        message=(
            "Definicion mas reciente ya existia en remoto (no se piso)."
            if action == "skipped_older" else "Definicion replicada en Neon."
        ),
    )


@router.get(
    "/remote/campos",
    response_model=CampoRemoteList,
    summary="Listar definiciones de campos remotas (Neon)",
)
async def list_remote_campos(
    solo_activos: bool = Query(False),
) -> CampoRemoteList:
    try:
        rows = await asyncio.to_thread(neon_service.campo_list, solo_activos)
    except Exception as exc:
        raise _map_error(exc)
    return CampoRemoteList(count=len(rows), campos=rows)


@router.put(
    "/remote/campos/{field_key}/toggle",
    summary="Activar/desactivar una definicion remota",
)
async def toggle_remote_campo(field_key: str):
    try:
        res = await asyncio.to_thread(neon_service.campo_toggle, field_key)
    except Exception as exc:
        raise _map_error(exc)
    return {"success": True, "campo": res}
