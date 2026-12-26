"""
Endpoints de parámetros editables del pipeline (Etapas R2/R3 del runbook
actualizacion-reconstruccion-radial.md).

GET /params/defaults  → catálogo (defectos + rangos + notas) para el panel
GET /params/profile   → perfil guardado o defectos (409 si el guardado ya
                        no valida contra los rangos actuales)
PUT /params/profile   → valida y persiste el perfil en /results (volumen rw
                        del host → sobrevive rebuilds y restarts)

El perfil vive en /results/parametros_perfil.json. Nota: nginx sirve /results
como /resultados/, así que el archivo es legible por URL — contiene sólo
números de parámetros, cero PHI; documentado en el runbook §3.3.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.core.config import RESULTS_DIR, TIMEZONE
from app.services import reconstruction as _recon  # noqa: F401  (setup sys.path)
from src.parametros import catalogo, parametros_efectivos
from src.parametros_cartesiana import (
    catalogo_cartesiana,
    parametros_efectivos_cartesiana,
)

router = APIRouter()

_PERFIL_FILE = os.path.join(RESULTS_DIR, "parametros_perfil.json")


class ProfileResponse(BaseModel):
    origen: str          # "guardado" | "defectos"
    valores: dict
    # OJO: la imagen es Python 3.8 — sintaxis `str | None` rompe pydantic aquí.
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
    "/params/defaults",
    summary="Catálogo de parámetros editables",
    description=(
        "Defectos + rangos + etiquetas + notas de todos los parámetros del "
        "pipeline. El panel del frontend se renderiza de aquí: un solo origen "
        "de verdad para backend y frontend."
    ),
    tags=["Parámetros"],
)
async def get_defaults(tipo: Optional[str] = None) -> dict:
    """Catálogo según el tipo: radial (defecto) o cartesiana."""
    if tipo == "cartesiana":
        return {
            "defectos": parametros_efectivos_cartesiana(),
            "campos": catalogo_cartesiana(),
        }
    return {"defectos": parametros_efectivos(), "campos": catalogo()}


@router.get(
    "/params/profile",
    response_model=ProfileResponse,
    summary="Perfil de parámetros persistente",
    description=(
        "El último perfil guardado (PUT) o los defectos si nunca se guardó "
        "ninguno. El panel abre con estos valores."
    ),
    tags=["Parámetros"],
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
        # claro (409) en vez de caer en silencio a defectos — el usuario
        # tiene que saber que su perfil dejó de aplicar.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"El perfil guardado ya no valida contra los rangos actuales "
                f"({exc}). Corrígelo con PUT /params/profile o bórralo en "
                f"{_PERFIL_FILE} para volver a defectos."
            ),
        )
    return ProfileResponse(
        origen="guardado",
        valores=valores,
        updated_at=guardado.get("updated_at"),
    )


@router.put(
    "/params/profile",
    response_model=ProfileResponse,
    summary="Guardar el perfil de parámetros",
    description=(
        "Valida (422 con campo y motivo si algo está fuera de rango) y "
        "persiste. Sobrevive rebuilds: /results es un volumen del host."
    ),
    tags=["Parámetros"],
)
async def put_profile(valores: dict) -> ProfileResponse:
    try:
        validados = parametros_efectivos(valores)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    os.makedirs(RESULTS_DIR, exist_ok=True)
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
