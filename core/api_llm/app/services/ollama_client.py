"""
Cliente HTTP asíncrono contra Ollama.

ÚNICO punto de acoplamiento al motor de inferencia. Si mañana cambiamos a vLLM
o llama.cpp directo, sólo este archivo se reescribe — el resto del core no se
entera.

API Ollama que usamos:
  POST /api/generate     — generación single-turn (stream NDJSON o agregada)
  GET  /api/tags         — listar modelos descargados
  POST /api/show         — info de un modelo específico
"""

import json
import logging
from typing import AsyncIterator, Dict, List, Optional

import httpx

from app.services.providers.base import (
    ProviderError,
    ProviderModelError,
    ProviderUnreachable,
)
from app.core.config import (
    CONNECT_TIMEOUT_S,
    DEFAULT_TIMEOUT_S,
    OLLAMA_URL,
)


logger = logging.getLogger(__name__)


# ── Errores ──────────────────────────────────────────────────────────────────


# Heredan de las excepciones del contrato de proveedores (providers/base.py).
#
# Es lo único que se toca de este módulo en el refactor, y no cambia nada de su
# comportamiento: sólo amplía la jerarquía. Se hace así en vez de traducirlas en
# el adaptador porque `api/routes/analyze.py` las captura por tipo para mapear
# los códigos HTTP (503 / 404 / 502). Traducirlas habría hecho que esos `except`
# dejaran de casar y todo cayera al genérico — un cambio de comportamiento
# observable, que es justo lo que esta etapa no puede permitirse.
#
# Con la herencia, `except OllamaUnreachable` sigue funcionando igual, y además
# `except ProviderUnreachable` ya cubre a Ollama, que es lo que necesitarán los
# proveedores remotos.
class OllamaError(ProviderError):
    pass


class OllamaUnreachable(OllamaError, ProviderUnreachable):
    pass


class OllamaModelError(OllamaError, ProviderModelError):
    pass


# ── Helpers ──────────────────────────────────────────────────────────────────


def _timeout(total: Optional[float] = None) -> httpx.Timeout:
    return httpx.Timeout(
        timeout=total or DEFAULT_TIMEOUT_S,
        connect=CONNECT_TIMEOUT_S,
    )


def _build_options(
    *,
    temperature: Optional[float],
    top_p: Optional[float],
    max_tokens: Optional[int],
    stop: Optional[List[str]],
) -> Dict:
    """Mapea parámetros a la sección `options` de Ollama."""
    opts: Dict = {}
    if temperature is not None:
        opts["temperature"] = temperature
    if top_p is not None:
        opts["top_p"] = top_p
    if max_tokens is not None:
        opts["num_predict"] = max_tokens
    if stop:
        opts["stop"] = stop
    return opts


# ── Operaciones públicas ─────────────────────────────────────────────────────


async def ping() -> bool:
    """Devuelve True si Ollama responde a /api/tags en < CONNECT_TIMEOUT_S."""
    try:
        async with httpx.AsyncClient(timeout=_timeout(15.0)) as cli:
            r = await cli.get(f"{OLLAMA_URL}/api/tags")
            return r.status_code == 200
    except Exception as exc:
        logger.warning("Ollama ping failed: %s", exc)
        return False


async def list_models() -> List[Dict]:
    """
    Lista los modelos descargados localmente en Ollama. Devuelve una lista de
    dicts normalizados; vacía si Ollama no responde.
    """
    try:
        async with httpx.AsyncClient(timeout=_timeout(30.0)) as cli:
            r = await cli.get(f"{OLLAMA_URL}/api/tags")
            r.raise_for_status()
            data = r.json()
    except Exception as exc:
        logger.warning("Ollama /api/tags falló: %s", exc)
        return []

    out: List[Dict] = []
    for m in data.get("models", []):
        size_bytes = m.get("size") or 0
        out.append({
            "name": m.get("name", ""),
            "size_gb": round(size_bytes / (1024**3), 2) if size_bytes else None,
            "digest": m.get("digest"),
            "modified_at": m.get("modified_at"),
        })
    return out


async def is_model_loaded(model: str) -> bool:
    """True si Ollama tiene el modelo cargado en RAM (vía /api/ps)."""
    try:
        async with httpx.AsyncClient(timeout=_timeout(10.0)) as cli:
            r = await cli.get(f"{OLLAMA_URL}/api/ps")
            if r.status_code != 200:
                return False
            for m in r.json().get("models", []):
                if m.get("name") == model:
                    return True
    except Exception:
        pass
    return False


async def generate(
    *,
    model: str,
    prompt: str,
    system: Optional[str] = None,
    temperature: Optional[float] = None,
    top_p: Optional[float] = None,
    max_tokens: Optional[int] = None,
    stop: Optional[List[str]] = None,
    timeout_s: Optional[float] = None,
) -> Dict:
    """
    Generación NO-streaming (agregada). Devuelve dict:
        {
          "response":          str,
          "tokens_input":      int | None,
          "tokens_output":     int | None,
          "total_duration_ns": int | None,
          "model":             str,
        }
    """
    body = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": _build_options(
            temperature=temperature, top_p=top_p,
            max_tokens=max_tokens, stop=stop,
        ),
    }
    if system:
        body["system"] = system

    try:
        async with httpx.AsyncClient(timeout=_timeout(timeout_s)) as cli:
            r = await cli.post(f"{OLLAMA_URL}/api/generate", json=body)
    except httpx.ConnectError as exc:
        raise OllamaUnreachable(f"No se pudo conectar a Ollama en {OLLAMA_URL}: {exc}") from exc
    except httpx.RequestError as exc:
        raise OllamaUnreachable(f"Ollama request error: {exc}") from exc

    if r.status_code == 404:
        raise OllamaModelError(
            f"Modelo '{model}' no encontrado en Ollama. "
            "Comprueba el modelo en tu servidor de IA."
        )
    if r.status_code >= 400:
        raise OllamaError(f"Ollama {r.status_code}: {r.text[:300]}")

    data = r.json()
    return {
        "response": data.get("response", ""),
        "tokens_input": data.get("prompt_eval_count"),
        "tokens_output": data.get("eval_count"),
        "total_duration_ns": data.get("total_duration"),
        "model": data.get("model", model),
        "done_reason": data.get("done_reason"),
    }


async def generate_stream(
    *,
    model: str,
    prompt: str,
    system: Optional[str] = None,
    temperature: Optional[float] = None,
    top_p: Optional[float] = None,
    max_tokens: Optional[int] = None,
    stop: Optional[List[str]] = None,
    timeout_s: Optional[float] = None,
) -> AsyncIterator[Dict]:
    """
    Generación STREAMING. Yields dicts NDJSON tal como los emite Ollama:

      {"response": "El", "done": false, ...}
      {"response": " mapa", "done": false, ...}
      ...
      {"response": "", "done": true, "prompt_eval_count": N, "eval_count": M, ...}

    El último frame trae los conteos totales de tokens y la latencia agregada.
    """
    body = {
        "model": model,
        "prompt": prompt,
        "stream": True,
        "options": _build_options(
            temperature=temperature, top_p=top_p,
            max_tokens=max_tokens, stop=stop,
        ),
    }
    if system:
        body["system"] = system

    try:
        async with httpx.AsyncClient(timeout=_timeout(timeout_s)) as cli:
            async with cli.stream("POST", f"{OLLAMA_URL}/api/generate", json=body) as r:
                if r.status_code == 404:
                    raise OllamaModelError(
                        f"Modelo '{model}' no encontrado en Ollama."
                    )
                if r.status_code >= 400:
                    text = (await r.aread()).decode("utf-8", errors="replace")
                    raise OllamaError(f"Ollama {r.status_code}: {text[:300]}")
                async for line in r.aiter_lines():
                    if not line:
                        continue
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError:
                        logger.debug("línea NDJSON no parseable, ignorada: %r", line[:80])
                        continue
    except httpx.ConnectError as exc:
        raise OllamaUnreachable(f"No se pudo conectar a Ollama en {OLLAMA_URL}: {exc}") from exc
    except httpx.RequestError as exc:
        raise OllamaUnreachable(f"Ollama request error: {exc}") from exc
