"""
Endpoints CRUD para las definiciones de campos dinamicos del registro.

POST /registro/campos/seed               → sembrar nucleo (idempotente)
PUT  /registro/campos/reorder            → reordenar (lista completa de field_keys)
GET  /registro/campos                    → listar definiciones (orden asc)
POST /registro/campos                    → crear campo dinamico
PUT  /registro/campos/{field_key}        → editar definicion
PUT  /registro/campos/{field_key}/toggle → activar/desactivar
DELETE /registro/campos/{field_key}      → borrar (solo dinamicos sin datos)

Las rutas fijas (seed/reorder) van ANTES de {field_key} — FastAPI resuelve
en orden de definicion.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import Response

from app.schemas.campos_paciente import (
    CampoPacienteCreate,
    CampoPacienteListResponse,
    CampoPacienteResponse,
    CampoPacienteUpdate,
    ImportRequest,
    ImportResumen,
    ReorderRequest,
    SeedResponse,
)
from app.services import campos_paciente_service as svc

router = APIRouter()

_TAG = "Campos Paciente"


def _map_error(exc: Exception) -> HTTPException:
    if isinstance(exc, svc.CampoNoEncontrado):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, svc.CampoDuplicado):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, svc.CampoConDatos):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, svc.CampoProtegido):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Error al hablar con Parse Server: {exc}",
    )


@router.post(
    "/registro/campos/seed",
    response_model=SeedResponse,
    summary="Sembrar las definiciones del nucleo (idempotente)",
    tags=[_TAG],
)
async def seed_nucleo() -> SeedResponse:
    try:
        return await asyncio.to_thread(svc.seed_nucleo)
    except Exception as exc:
        raise _map_error(exc)


@router.post(
    "/registro/campos/import",
    response_model=ImportResumen,
    summary="Importar definiciones desde el remoto (pull, last-write-wins)",
    tags=[_TAG],
)
async def import_campos(body: ImportRequest) -> ImportResumen:
    try:
        return await asyncio.to_thread(svc.import_defs, body.campos)
    except Exception as exc:
        raise _map_error(exc)


@router.put(
    "/registro/campos/reorder",
    response_model=CampoPacienteListResponse,
    summary="Reordenar campos (lista completa en el orden deseado)",
    tags=[_TAG],
)
async def reorder(body: ReorderRequest) -> CampoPacienteListResponse:
    try:
        return await asyncio.to_thread(svc.reorder, body.field_keys)
    except Exception as exc:
        raise _map_error(exc)


@router.get(
    "/registro/campos",
    response_model=CampoPacienteListResponse,
    summary="Listar definiciones de campos",
    tags=[_TAG],
)
async def list_campos(
    solo_activos: bool = Query(False, description="Solo campos activos (para el formulario)"),
) -> CampoPacienteListResponse:
    try:
        return await asyncio.to_thread(svc.list_campos, solo_activos)
    except Exception as exc:
        raise _map_error(exc)


@router.post(
    "/registro/campos",
    response_model=CampoPacienteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear campo dinamico",
    tags=[_TAG],
)
async def create_campo(body: CampoPacienteCreate) -> CampoPacienteResponse:
    try:
        return await asyncio.to_thread(svc.create_campo, body)
    except Exception as exc:
        raise _map_error(exc)


@router.put(
    "/registro/campos/{field_key}/toggle",
    response_model=CampoPacienteResponse,
    summary="Activar/desactivar un campo",
    tags=[_TAG],
)
async def toggle_activo(field_key: str) -> CampoPacienteResponse:
    try:
        return await asyncio.to_thread(svc.toggle_activo, field_key)
    except Exception as exc:
        raise _map_error(exc)


@router.put(
    "/registro/campos/{field_key}",
    response_model=CampoPacienteResponse,
    summary="Editar definicion de un campo",
    tags=[_TAG],
)
async def update_campo(field_key: str, body: CampoPacienteUpdate) -> CampoPacienteResponse:
    try:
        return await asyncio.to_thread(svc.update_campo, field_key, body)
    except Exception as exc:
        raise _map_error(exc)


@router.delete(
    "/registro/campos/{field_key}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Borrar campo dinamico (sin datos; el nucleo solo se desactiva)",
    tags=[_TAG],
)
async def delete_campo(field_key: str):
    try:
        await asyncio.to_thread(svc.delete_campo, field_key)
    except Exception as exc:
        raise _map_error(exc)
