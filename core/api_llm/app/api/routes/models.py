"""
Catálogo de modelos — D8 del runbook.

Devuelve los modelos de TODOS los proveedores que ese usuario tenga
configurados, más cuál tiene activo.

Un proveedor sin clave se lista igualmente, **deshabilitado y con el motivo**.
Esconderlo dejaría a la UI sin poder decir qué falta, que es justo lo que el
usuario necesita para arreglarlo.

La forma de la respuesta cambia respecto de la versión anterior (que devolvía
`{active, available}` sólo de Ollama). Se comprobó antes de tocarla que ningún
componente del frontend la consumía todavía.
"""

import asyncio
import logging
from typing import Any, Dict, List

from fastapi import APIRouter, Depends

from app.core.config import PROVIDER_LOCAL, PROVIDERS_SOPORTADOS
from app.core.identity import Identidad, resolve_identity
from app.services import provider_config_service as config_svc
from app.services.providers import perfiles, registry

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/models", tags=["Modelos"])


async def _estado_de(provider: str, user_id) -> Dict[str, Any]:
    """Modelos de un proveedor, o el motivo por el que no se pueden listar."""
    entrada: Dict[str, Any] = {
        "provider": provider,
        "disponible": False,
        "modelos": [],
        "modelo_alto": perfiles.modelo_alto(provider),
        "razon": None,
    }
    try:
        p = registry.get_provider(provider, user_id)
    except Exception as exc:
        # Sin clave, o aún no implementado. Es información útil para la UI, no
        # un error que haya que esconder.
        entrada["razon"] = str(exc)[:200]
        return entrada

    try:
        entrada["modelos"] = [m.get("name") for m in await p.list_models()]
        entrada["disponible"] = True
    except Exception as exc:
        # Clave caducada, cuota agotada, API caída… El proveedor está
        # configurado pero no responde, y eso se dice.
        entrada["razon"] = str(exc)[:200]
    return entrada


@router.get("")
async def list_models(identidad: Identidad = Depends(resolve_identity)):
    """
    Catálogo por proveedor + selección activa del usuario.

    Los proveedores se consultan EN PARALELO: en serie, con cuatro remotos y uno
    lento, la pantalla de Ajustes tardaría la suma de todos.
    """
    user_id = identidad.clave_config

    resultados: List[Dict[str, Any]] = list(
        await asyncio.gather(*(_estado_de(p, user_id) for p in PROVIDERS_SOPORTADOS))
    )

    try:
        activo = config_svc.get_activo(user_id)
    except Exception as exc:
        logger.warning("No se pudo leer la config activa: %s", exc)
        activo = {
            "provider_activo": PROVIDER_LOCAL, "modelo_activo": None,
            "modo": "local", "configurado": False,
        }

    return {"activo": activo, "proveedores": resultados}
