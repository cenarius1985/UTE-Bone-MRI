"""
Persistencia en Parse Server (colección `AnalisisLLM`).

Sólo metadatos — el prompt y la respuesta viven en disco bajo
`LLM_ANALYSIS_DIR/{job_id}/`. Esto evita acumular texto largo (potencialmente
con datos del paciente) en MongoDB.

Si Parse no está configurado (env vars vacíos), todas las operaciones son
no-op silenciosos. Los tests sin Parse no fallan.
"""

import hashlib
import logging
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import (
    PARSE_APP_ID,
    PARSE_CLASS_LLM_ANALYSIS,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
)


logger = logging.getLogger(__name__)


def _is_configured() -> bool:
    return bool(PARSE_APP_ID and PARSE_MASTER_KEY and PARSE_SERVER_URL)


def _headers() -> Dict[str, str]:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key": PARSE_MASTER_KEY,
        "Content-Type": "application/json",
    }


def sha256_short(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


async def save_analysis(
    *,
    job_id: str,
    source: str,
    model: str,
    prompt: str,
    consumer_ref: Optional[str] = None,
    tokens_input: Optional[int] = None,
    tokens_output: Optional[int] = None,
    latency_ms: Optional[float] = None,
    status: str = "completed",
    disk_folder: str = "",
) -> Optional[str]:
    """Crea un doc en `AnalisisLLM` y devuelve el objectId, o None si Parse off."""
    if not _is_configured():
        return None

    doc: Dict[str, Any] = {
        "jobId": job_id,
        "source": source,
        "consumerRef": consumer_ref,
        "model": model,
        "promptHash": sha256_short(prompt),
        "tokensInput": tokens_input,
        "tokensOutput": tokens_output,
        "latencyMs": latency_ms,
        "status": status,
        "diskFolder": disk_folder or job_id,
    }
    url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_LLM_ANALYSIS}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as cli:
            r = await cli.post(url, headers=_headers(), json=doc)
            if r.status_code == 201:
                return r.json().get("objectId")
            logger.warning(
                "Parse POST AnalisisLLM falló %d: %s",
                r.status_code, r.text[:200],
            )
    except Exception as exc:
        logger.warning("Parse POST AnalisisLLM exception: %s", exc)
    return None


async def delete_analysis(parse_object_id: str) -> bool:
    if not _is_configured() or not parse_object_id:
        return False
    url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_LLM_ANALYSIS}/{parse_object_id}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as cli:
            r = await cli.delete(url, headers=_headers())
            return r.status_code in (200, 204)
    except Exception as exc:
        logger.warning("Parse DELETE AnalisisLLM exception: %s", exc)
        return False


async def query_history(
    *,
    source: Optional[str] = None,
    consumer_ref: Optional[str] = None,
    limit: int = 50,
    skip: int = 0,
) -> List[Dict[str, Any]]:
    """Consulta paginada de la colección. Lista vacía si Parse off."""
    if not _is_configured():
        return []

    where: Dict[str, Any] = {}
    if source is not None:
        where["source"] = source
    if consumer_ref is not None:
        where["consumerRef"] = consumer_ref

    params: Dict[str, Any] = {
        "limit": min(limit, 200),
        "skip": skip,
        "order": "-createdAt",
    }
    if where:
        import json as _json
        params["where"] = _json.dumps(where)

    url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_LLM_ANALYSIS}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as cli:
            r = await cli.get(url, headers=_headers(), params=params)
            if r.status_code == 200:
                return r.json().get("results", [])
            logger.warning("Parse GET AnalisisLLM falló %d", r.status_code)
    except Exception as exc:
        logger.warning("Parse GET AnalisisLLM exception: %s", exc)
    return []
