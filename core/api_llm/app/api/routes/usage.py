"""
Consumo de LLM por usuario — D6 del runbook.

Sin tope de gasto: sólo se mide y se muestra. Cada usuario ve su propio consumo,
igual que sus credenciales.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.core.identity import Identidad, resolve_identity
from app.services import usage_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/usage", tags=["Consumo"])


@router.get("")
async def consumo_mes(
    identidad: Identidad = Depends(resolve_identity),
    periodo: Optional[str] = Query(
        default=None,
        description="Mes en formato YYYY-MM. Por defecto, el actual.",
        pattern=r"^\d{4}-\d{2}$",
    ),
):
    """
    Consumo del mes, total y desglosado por proveedor.

    `costo_estimado_usd` es una ESTIMACIÓN: tokens por una tabla de precios que
    puede estar desactualizada o incompleta. Los tokens sí son reales. El campo
    `sin_precio` dice cuántas llamadas no se pudieron valorar — sin él, un total
    bajo se confunde con "se gastó poco".
    """
    return usage_service.consumo(identidad.clave_config, periodo)


@router.get("/history")
async def historico(
    identidad: Identidad = Depends(resolve_identity),
    meses: int = Query(default=12, ge=1, le=60),
):
    """
    Serie mensual, del mes más reciente hacia atrás.

    Los meses pasados no se borran nunca: el "reinicio" mensual es de
    agregación, no de purga.
    """
    return usage_service.historico(identidad.clave_config, meses)
