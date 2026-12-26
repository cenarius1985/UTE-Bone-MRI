"""
Endpoints de parámetros avanzados de la secuencia (Etapas S2/S3 del runbook
actualizacion-secuencia.md).

GET /sequence/defaults  → catálogo (defectos + rangos + notas, unidades de
                          display) para el panel
GET /sequence/profile   → perfil guardado o defectos (409 si el guardado ya
                          no valida contra los rangos actuales)
PUT /sequence/profile   → valida y persiste

El perfil vive en /secuencias/parametros_perfil.json (volumen rw del host →
sobrevive rebuilds y restarts; nginx lo sirve como archivo estático — sólo
números de parámetros, cero PHI).

Imagen: python:3.11-slim — sintaxis moderna OK (a diferencia de
reconstruction-api, que es 3.8).
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.core.config import SEQUENCES_DIR, TIMEZONE
from app.services.generation import run_sequence  # noqa: F401  (setup sys.path → src/)

from parametros import catalogo, parametros_efectivos

router = APIRouter()

_PERFIL_FILE = os.path.join(SEQUENCES_DIR, "parametros_perfil.json")


class ProfileResponse(BaseModel):
    origen: str          # "guardado" | "defectos"
    valores: dict
    updated_at: Optional[str] = None


def _leer_perfil_guardado() -> dict | None:
    """Lee el JSON del perfil; None si no existe o está corrupto."""
    if not os.path.isfile(_PERFIL_FILE):
        return None
    try:
        with open(_PERFIL_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


@router.get(
    "/sequence/defaults",
    summary="Catálogo de parámetros avanzados",
    description=(
        "Defectos + rangos + etiquetas + notas de los 17 parámetros del "
        "diseño de secuencia, EN UNIDADES DE DISPLAY (ms/µs/mT/m). El panel "
        "del frontend (S4) se renderiza de aquí: un solo origen de verdad."
    ),
    tags=["Parámetros Secuencia"],
)
async def get_defaults() -> dict:
    return {"defectos": parametros_efectivos(), "campos": catalogo()}


@router.get(
    "/sequence/profile",
    response_model=ProfileResponse,
    summary="Perfil de parámetros persistente",
    description="El último perfil guardado (PUT) o los defectos si nunca se guardó.",
    tags=["Parámetros Secuencia"],
)
async def get_profile() -> ProfileResponse:
    guardado = _leer_perfil_guardado()
    if guardado is None:
        return ProfileResponse(
            origen="defectos",
            valores=parametros_efectivos(),
            updated_at=None,
        )
    try:
        valores = parametros_efectivos(guardado.get("valores"))
    except ValueError as exc:
        # El perfil quedó viejo respecto de los rangos actuales: decirlo
        # claro (409) en vez de caer en silencio a defectos.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"El perfil guardado ya no valida contra los rangos actuales "
                f"({exc}). Corrígelo con PUT /sequence/profile o bórralo en "
                f"{_PERFIL_FILE} para volver a defectos."
            ),
        )
    return ProfileResponse(
        origen="guardado",
        valores=valores,
        updated_at=guardado.get("updated_at"),
    )


@router.put(
    "/sequence/profile",
    response_model=ProfileResponse,
    summary="Guardar el perfil de parámetros",
    description=(
        "Valida (422 con campo y motivo si algo está fuera de rango) y "
        "persiste. Sobrevive rebuilds: /secuencias es un volumen del host."
    ),
    tags=["Parámetros Secuencia"],
)
async def put_profile(valores: dict) -> ProfileResponse:
    try:
        validados = parametros_efectivos(valores)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    os.makedirs(SEQUENCES_DIR, exist_ok=True)
    payload = {
        "valores": validados,
        "updated_at": datetime.now(tz=TIMEZONE).isoformat(),
    }
    with open(_PERFIL_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return ProfileResponse(
        origen="guardado",
        valores=validados,
        updated_at=payload["updated_at"],
    )
