"""
Endpoints de configuración del respaldo remoto Neon Postgres.

GET  /remote/config → estado de la configuración (sin secretos)
PUT  /remote/config → guardar/actualizar credenciales (DSN cifrado)
POST /remote/test   → probar conexión a Neon
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, status

from app.schemas.config import (
    RemoteConfigIn,
    RemoteConfigSecret,
    RemoteConfigStatus,
    TestRequest,
    TestResult,
)
from app.services import config_service, neon_service

router = APIRouter()


@router.get(
    "/remote/config",
    response_model=RemoteConfigStatus,
    summary="Estado de la configuración remota",
    description="Devuelve si el respaldo remoto está configurado/activo (sin exponer el DSN).",
)
async def get_config() -> RemoteConfigStatus:
    try:
        data = await asyncio.to_thread(config_service.get_status)
    except Exception as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"No se pudo leer la configuración: {exc}")
    return RemoteConfigStatus(**data)


@router.get(
    "/remote/config/secret",
    response_model=RemoteConfigSecret,
    summary="Revelar credenciales remotas (admin)",
    description=(
        "Devuelve el host y el connection string EN CLARO para que un "
        "administrador los copie. Restringido a la página admin (AdminGuard). "
        "No usar fuera de ese contexto."
    ),
)
async def reveal_config_secret() -> RemoteConfigSecret:
    try:
        data = await asyncio.to_thread(config_service.reveal_secret)
    except Exception as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"No se pudo leer el secreto: {exc}")
    return RemoteConfigSecret(**data)


@router.put(
    "/remote/config",
    response_model=RemoteConfigStatus,
    summary="Guardar configuración remota",
    description=(
        "Crea/actualiza las credenciales de Neon. El connection string se guarda "
        "cifrado y no se devuelve."
    ),
)
async def put_config(body: RemoteConfigIn) -> RemoteConfigStatus:
    try:
        data = await asyncio.to_thread(
            config_service.save_config,
            body.neon_dsn,
            body.enabled,
            body.updated_by,
        )
    except Exception as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"No se pudo guardar la configuración: {exc}")
    return RemoteConfigStatus(**data)


@router.post(
    "/remote/test",
    response_model=TestResult,
    summary="Probar conexión a Neon Postgres",
    description="Prueba la conexión con el DSN enviado o, si se omite, con el guardado.",
)
async def test_connection(body: TestRequest) -> TestResult:
    dsn = body.neon_dsn or await asyncio.to_thread(config_service.get_decrypted_dsn)
    if not dsn:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "No hay connection string de Neon (envíalo en el body o configúralo primero).",
        )
    ok, msg = await asyncio.to_thread(neon_service.test_connection, dsn)
    return TestResult(success=ok, message=msg)
