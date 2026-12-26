"""
Registro de consumo por usuario — D6 del runbook.

Sin tope de gasto: se mide, se muestra y se conserva el histórico.

EL "REINICIO MENSUAL" ES DE AGREGACIÓN, NO DE BORRADO
------------------------------------------------------
Cada fila lleva `periodo` (YYYY-MM) y las consultas agrupan por ahí. El mes nuevo
arranca en cero porque no hay filas suyas todavía, no porque se haya borrado
nada. Los meses anteriores siguen consultables — borrar para "reiniciar"
perdería justo el histórico que se pidió guardar.

QUÉ ES REAL Y QUÉ ES ESTIMADO
-----------------------------
    tokens              REALES, los reporta el proveedor
    costo_estimado_usd  ESTIMADO: tokens x tabla de precios (ver core/pricing.py)

La distinción no es cosmética. El costo puede ser None si no hay precio
declarado, y ese None debe llegar hasta la UI: presentarlo como 0 lo convertiría
en un gasto medido que nadie midió.

REGISTRAR NO PUEDE ROMPER UN ANÁLISIS
-------------------------------------
`registrar()` no propaga excepciones. Si Parse está caído se pierde el apunte de
consumo, y eso es preferible a perder el análisis que el usuario acaba de
esperar. Se loguea para que la pérdida no sea invisible.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

from app.core import pricing
from app.core.config import (
    PARSE_APP_ID,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
    TIMEZONE,
)

logger = logging.getLogger(__name__)

PARSE_CLASS_USAGE = "LLMUsage"
_TIMEOUT = 15.0


def _headers() -> Dict[str, str]:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key": PARSE_MASTER_KEY,
        "Content-Type": "application/json",
    }


def _url() -> str:
    return f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_USAGE}"


def periodo_actual() -> str:
    """Clave de agregación del mes en curso, en la zona horaria del proyecto."""
    return datetime.now(tz=TIMEZONE).strftime("%Y-%m")


def _where(user_id: Optional[str], periodo: Optional[str] = None) -> Dict[str, Any]:
    """
    Filtro por usuario, y opcionalmente por periodo.

    Igual que en provider_config_service: la fila de SISTEMA se busca por
    `user` inexistente, no omitiendo el campo. Omitirlo devolvería el consumo de
    todos los usuarios mezclado.
    """
    w: Dict[str, Any] = (
        {"user": {"$exists": False}}
        if user_id is None
        else {"user": {"__type": "Pointer", "className": "_User", "objectId": user_id}}
    )
    if periodo:
        w["periodo"] = periodo
    return w


async def registrar(
    *,
    user_id: Optional[str],
    provider: str,
    model: str,
    tokens_input: Optional[int],
    tokens_output: Optional[int],
    job_id: str,
    fallback: bool = False,
) -> None:
    """
    Apunta el consumo de una llamada.

    `provider` y `model` son los que respondieron DE VERDAD. Tras un fallback,
    registrar el proveedor pedido en vez del que atendió imputaría el gasto a
    quien no lo tuvo — y encima al que fallo, que no cobró nada.
    """
    doc: Dict[str, Any] = {
        "provider": provider,
        "model": model,
        "tokens_input": tokens_input,
        "tokens_output": tokens_output,
        "costo_estimado_usd": pricing.costo_estimado_usd(
            provider, model, tokens_input, tokens_output
        ),
        "periodo": periodo_actual(),
        "job_id": job_id,
        "fallback": fallback,
    }
    if user_id is not None:
        doc["user"] = {"__type": "Pointer", "className": "_User", "objectId": user_id}

    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as cli:
            r = await cli.post(_url(), headers=_headers(), json=doc)
            r.raise_for_status()
    except Exception as exc:
        # A propósito no se propaga: ver el docstring del módulo.
        logger.warning("No se pudo registrar el consumo de %s: %s", job_id, exc)


def _agregar(filas: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Suma tokens y costo, en total y por proveedor.

    El costo se suma SÓLO sobre las filas que lo tienen. Se cuenta aparte
    cuántas no lo tienen (`sin_precio`), porque un total bajo puede significar
    "se gastó poco" o "no sabemos el precio de la mitad", y son cosas
    distintas que la UI tiene que poder distinguir.
    """
    total = {"tokens_input": 0, "tokens_output": 0, "costo_estimado_usd": 0.0,
             "llamadas": 0, "sin_precio": 0}
    por_prov: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"tokens_input": 0, "tokens_output": 0,
                 "costo_estimado_usd": 0.0, "llamadas": 0, "sin_precio": 0}
    )

    for f in filas:
        prov = f.get("provider") or "?"
        ti = f.get("tokens_input") or 0
        to = f.get("tokens_output") or 0
        costo = f.get("costo_estimado_usd")

        for destino in (total, por_prov[prov]):
            destino["tokens_input"] += ti
            destino["tokens_output"] += to
            destino["llamadas"] += 1
            if costo is None:
                destino["sin_precio"] += 1
            else:
                destino["costo_estimado_usd"] += costo

    return {"total": total, "por_proveedor": dict(por_prov)}


def consumo(user_id: Optional[str], periodo: Optional[str] = None) -> Dict[str, Any]:
    """Consumo de un mes (por defecto, el actual)."""
    per = periodo or periodo_actual()
    try:
        r = httpx.get(
            _url(), headers=_headers(),
            params={"where": json.dumps(_where(user_id, per)), "limit": 10000},
            timeout=_TIMEOUT,
        )
        r.raise_for_status()
        filas = r.json().get("results", [])
    except Exception as exc:
        logger.warning("No se pudo leer el consumo: %s", exc)
        filas = []

    datos = _agregar(filas)
    datos["periodo"] = per
    datos["hay_tabla_de_precios"] = pricing.hay_precios()
    # Función, no constante: la tabla se recarga cuando cambia el fichero.
    datos["precios_actualizados"] = pricing.ultima_actualizacion()
    return datos


def historico(user_id: Optional[str], meses: int = 12) -> Dict[str, Any]:
    """
    Serie por mes, del más reciente al más antiguo.

    Se leen todas las filas del usuario y se agrupan en memoria. Con el volumen
    de un laboratorio es de sobra; si algún día crece, tocará agregar en Parse.
    """
    try:
        r = httpx.get(
            _url(), headers=_headers(),
            params={"where": json.dumps(_where(user_id)), "limit": 10000},
            timeout=_TIMEOUT,
        )
        r.raise_for_status()
        filas = r.json().get("results", [])
    except Exception as exc:
        logger.warning("No se pudo leer el histórico: %s", exc)
        filas = []

    por_periodo: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for f in filas:
        por_periodo[f.get("periodo") or "?"].append(f)

    serie = [
        {"periodo": per, **_agregar(fs)}
        for per, fs in sorted(por_periodo.items(), reverse=True)[:meses]
    ]
    return {"meses": serie, "hay_tabla_de_precios": pricing.hay_precios()}
