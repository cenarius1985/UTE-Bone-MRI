"""
Endpoints del perfil de priors persistente (Etapa P2 del runbook
actualizacion-core-analisis-t2.md, 2026-08-15).

GET  /api/v1/priors/active → valores del último perfil guardado, o los
                             defectos de priors.py si nunca se guardó uno.
PUT  /api/v1/priors/active → valida con los MISMOS rangos que el análisis y
                             guarda un perfil nuevo (el historial de cambios
                             queda en la colección PriorsConfig).

El análisis NUNCA lee el perfil implícitamente: el frontend lo carga y lo
manda explícito en cada request — `priors_usados` por análisis sigue siendo
la única verdad de qué se usó. El perfil sólo decide con qué valores ARRANCA
el panel del análisis siguiente.
"""

import asyncio
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

import sys
from pathlib import Path

# priors.py vive en src/ (módulos científicos) — mismo ajuste de path que
# extraction_service.
SCIENTIFIC_SRC = Path(__file__).parent.parent.parent / "src"
if str(SCIENTIFIC_SRC) not in sys.path:
    sys.path.insert(0, str(SCIENTIFIC_SRC))

from priors import priors_efectivos  # noqa: E402

from app.services import parse_service  # noqa: E402

from app.schemas.engine import Engine

router = APIRouter()


def profile(values):
    result = priors_efectivos(values)
    if values.get("engine") is not None:
        result["engine"] = Engine.model_validate(values["engine"]).model_dump()
    return result


class PriorsProfileResponse(BaseModel):
    """Perfil activo: de dónde salió y los valores validados."""
    origen: Literal["guardado", "defectos"]  # guardado en Parse | defectos de priors.py
    valores: Dict[str, Any]                   # shape de priors_efectivos()
    updated_at: Optional[str] = None          # createdAt del doc guardado (si aplica)


@router.get(
    "/priors/active",
    response_model=PriorsProfileResponse,
    summary="Perfil de priors activo (último guardado o defectos)",
    description=(
        "Devuelve los valores con los que ARRANCA el panel de priors del "
        "próximo análisis: el último perfil guardado vía PUT, o los defectos "
        "canónicos de `priors.py` si nunca se guardó uno. Sin Parse "
        "configurado responde los defectos sin error. El análisis en sí "
        "siempre lleva valores explícitos en el request."
    ),
    responses={200: {"description": "Perfil activo"}},
)
async def get_priors_active() -> PriorsProfileResponse:
    guardado = await asyncio.to_thread(parse_service.get_priors_profile)
    if guardado:
        try:
            valores = profile(guardado)
            return PriorsProfileResponse(origen="guardado", valores=valores)
        except ValueError as exc:
            # Un perfil guardado que ya no valida (p.ej. se estrecharon los
            # rangos): caer a defectos y decirlo, nunca devolver valores
            # inválitos como si fueran el perfil.
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"El perfil guardado ya no valida con los rangos actuales "
                    f"({exc}). Se ignoró; corrija el perfil con PUT "
                    f"/priors/active o use los defectos."
                ),
            )
    return PriorsProfileResponse(origen="defectos", valores=priors_efectivos({}))


@router.put(
    "/priors/active",
    response_model=PriorsProfileResponse,
    summary="Guardar el perfil de priors (pasa a ser el default del siguiente análisis)",
    description=(
        "Valida los valores con los MISMOS rangos que usa el análisis "
        "(422 si algo fuera de rango) y guarda un perfil nuevo en la colección "
        "PriorsConfig — el historial de cambios queda en la colección y el GET "
        "toma siempre el último. Requiere Parse Server configurado."
    ),
    responses={
        200: {"description": "Perfil guardado"},
        422: {"description": "Algún valor fuera de rango"},
        503: {"description": "Parse Server no configurado: no hay dónde persistir"},
    },
)
async def put_priors_active(valores: Dict[str, Any]) -> PriorsProfileResponse:
    try:
        validados = profile(valores)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        )

    if not parse_service._is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Parse Server no configurado: no hay dónde persistir el perfil.",
        )

    oid = await asyncio.to_thread(parse_service.save_priors_profile, validados)
    if oid is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Parse Server rechazó el guardado del perfil (ver logs).",
        )
    return PriorsProfileResponse(origen="guardado", valores=validados)
