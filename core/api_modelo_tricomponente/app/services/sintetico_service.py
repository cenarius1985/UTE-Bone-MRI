"""
Persistencia de los resultados del banco de pruebas.

EL RIESGO QUE GOBIERNA ESTE FICHERO
-----------------------------------
En Parse conviven análisis de **pacientes reales**. Un fantasma guardado sin
marcar es un dato inventado **indistinguible de una medida** — exactamente el
problema que el runbook del core se pasó ocho etapas eliminando.

Por eso las cuatro garantías del §1 del runbook no se «respetan por convención»:
se comprueban aquí, y si alguna no se cumple **no se escribe nada**.

1. Colección **separada** (`AnalisisSintetico`), nunca `AnalisisT2Star`.
2. `es_sintetico: true` **y** `verdad_conocida` en cada documento.
3. El historial clínico **no** los lista.
4. `paciente_id` con el prefijo reservado `SIM-`.

POR QUÉ EL AISLAMIENTO ES ESTRUCTURAL Y NO UN FILTRO
----------------------------------------------------
La garantía 3 se cumple **porque son colecciones distintas**, no porque se
filtre. Un filtro `where: {es_sintetico: {$ne: true}}` se puede quitar, se puede
olvidar en el próximo endpoint, y falla en documentos que no tengan el campo.
Una colección distinta no se puede olvidar: el historial consulta
`AnalisisT2Star` y ahí no hay sintéticos que devolver.

FALLAR RUIDOSAMENTE, NO EN SILENCIO
-----------------------------------
Las guardas levantan excepción en vez de corregir el documento por su cuenta. Si
alguien intenta guardar un sintético sin verdad conocida, arreglárselo en
silencio produciría exactamente el documento ambiguo que esto existe para
impedir.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import (
    PARSE_APP_ID,
    PARSE_CLASS_ANALYSIS,
    PARSE_CLASS_SINTETICO,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
    PREFIJO_PACIENTE_SINTETICO,
)

logger = logging.getLogger(__name__)


def _headers() -> Dict[str, str]:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key": PARSE_MASTER_KEY,
        "Content-Type": "application/json",
    }


def esta_configurado() -> bool:
    return bool(PARSE_APP_ID and PARSE_MASTER_KEY and PARSE_SERVER_URL)


# ── Las cuatro garantías, comprobadas ────────────────────────────────────────

class GarantiaSinteticoRota(ValueError):
    """
    Se intentó guardar algo que no cumple el aislamiento.

    Es una excepción y no un aviso a propósito: si estas comprobaciones no se
    cumplen, escribir de todas formas mete un dato falso entre los reales, y eso
    no se puede deshacer con una corrección posterior — nadie sabría cuál era.
    """


def paciente_sintetico(analysis_id: str) -> str:
    """Deriva un `paciente_id` con el prefijo reservado."""
    limpio = (analysis_id or "sin-id").strip()
    if limpio.startswith(PREFIJO_PACIENTE_SINTETICO):
        return limpio
    return f"{PREFIJO_PACIENTE_SINTETICO}{limpio}"


def verificar_garantias(doc: Dict[str, Any], clase_destino: str) -> None:
    """
    Comprueba las cuatro garantías **antes** de escribir. Lanza si alguna falla.

    Se comprueba también la clase de destino, que puede parecer paranoia: es la
    garantía que impediría un desastre si alguien pasara la constante equivocada
    por un copiar y pegar, y es la única de las cuatro que no tiene arreglo si se
    escapa.
    """
    if clase_destino != PARSE_CLASS_SINTETICO:
        raise GarantiaSinteticoRota(
            f"Un resultado sintético sólo puede ir a '{PARSE_CLASS_SINTETICO}'; "
            f"se intentó escribir en '{clase_destino}'.")

    if clase_destino == PARSE_CLASS_ANALYSIS:      # cinturón y tirantes
        raise GarantiaSinteticoRota(
            "Jamás se escribe un sintético en la colección clínica.")

    if doc.get("es_sintetico") is not True:
        raise GarantiaSinteticoRota(
            "Falta 'es_sintetico: true'. Sin esa marca el documento es "
            "indistinguible de una medida real.")

    if "verdad_conocida" not in doc:
        raise GarantiaSinteticoRota(
            "Falta 'verdad_conocida'. Un sintético sin su verdad no sirve para "
            "nada y además parece un análisis normal.")

    paciente = str(doc.get("paciente_id") or "")
    if not paciente.startswith(PREFIJO_PACIENTE_SINTETICO):
        raise GarantiaSinteticoRota(
            f"'paciente_id' debe empezar por '{PREFIJO_PACIENTE_SINTETICO}'; "
            f"llegó '{paciente}'.")


# ── Construcción del documento ───────────────────────────────────────────────

def construir_documento(
    analysis_id: str,
    escenario: Optional[str],
    familia: Optional[str],
    semilla: Optional[int],
    verdad: Optional[Dict[str, Any]],
    resultados: Dict[str, Any],
    comparacion: List[Dict[str, Any]],
    evaluacion: Optional[Dict[str, Any]],
    indicadores: Optional[Dict[str, Any]],
    priors: Dict[str, Any],
    serie: Optional[Dict[str, Any]] = None,
    nota: Optional[str] = None,
) -> Dict[str, Any]:
    """
    El documento que se persiste.

    Guarda la **serie completa** además del resumen: sin ella un caso guardado no
    se puede volver a ajustar, y la semilla sólo lo reproduce mientras el
    simulador no cambie. Con la serie dentro, el caso sobrevive a un cambio del
    generador — que es justo cuando más falta hace poder mirar atrás.
    """
    return {
        # ── Las marcas de aislamiento ──
        "es_sintetico": True,
        "paciente_id": paciente_sintetico(analysis_id),
        "verdad_conocida": dict(verdad or {}),

        # ── Identificación del caso ──
        "analysis_id": analysis_id,
        "escenario": escenario,
        "familia": familia,
        "semilla": semilla,
        "nota": nota,

        # ── Qué salió ──
        "resultados": resultados,
        "comparacion": comparacion,
        "evaluacion": evaluacion,
        "indicadores": indicadores,
        "priors_usados": priors,
        "veredicto": (evaluacion or {}).get("resultado"),

        # Reproducibilidad completa, no sólo la semilla.
        "serie": serie,

        "guardado_en": datetime.now(timezone.utc).isoformat(),
    }


# ── CRUD ─────────────────────────────────────────────────────────────────────

def guardar(doc: Dict[str, Any]) -> Optional[str]:
    """Escribe en `AnalisisSintetico`. Devuelve el objectId, o `None` sin Parse."""
    verificar_garantias(doc, PARSE_CLASS_SINTETICO)

    if not esta_configurado():
        logger.info("Parse no configurado — el caso sintético no se persiste.")
        return None

    url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_SINTETICO}"
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, headers=_headers(), json=doc)
            resp.raise_for_status()
            oid = resp.json()["objectId"]
            logger.info("Caso sintético %s guardado (objectId=%s)",
                        doc.get("analysis_id"), oid)
            return oid
    except Exception as exc:
        logger.warning("Error guardando el caso sintético: %s", exc)
        raise


def listar(limit: int = 50, escenario: Optional[str] = None) -> Dict[str, Any]:
    """Lista los casos guardados. Sólo mira `AnalisisSintetico`."""
    if not esta_configurado():
        return {"total": 0, "items": []}

    url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_SINTETICO}"
    params: Dict[str, Any] = {"limit": limit, "order": "-createdAt", "count": 1}
    if escenario:
        params["where"] = json.dumps({"escenario": escenario})

    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.get(url, headers=_headers(), params=params)
            resp.raise_for_status()
            data = resp.json()
            return {"total": data.get("count", 0),
                    "items": data.get("results", [])}
    except Exception as exc:
        logger.warning("Error listando casos sintéticos: %s", exc)
        return {"total": 0, "items": []}


def borrar(object_id: str) -> bool:
    """Borra un caso guardado. Sólo puede tocar `AnalisisSintetico`."""
    if not esta_configurado():
        return False
    url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_SINTETICO}/{object_id}"
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.delete(url, headers=_headers())
            return resp.status_code in (200, 204)
    except Exception as exc:
        logger.warning("Error borrando el caso sintético %s: %s", object_id, exc)
        return False


def contar(clase: str) -> Optional[int]:
    """
    Cuántos documentos hay en una colección. Existe para poder **comprobar** que
    la colección clínica no crece al guardar un sintético, en vez de confiar.
    """
    if not esta_configurado():
        return None
    url = f"{PARSE_SERVER_URL}/classes/{clase}"
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.get(url, headers=_headers(),
                              params={"limit": 0, "count": 1})
            resp.raise_for_status()
            return int(resp.json().get("count", 0))
    except Exception as exc:
        logger.warning("Error contando %s: %s", clase, exc)
        return None
