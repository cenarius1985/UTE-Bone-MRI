"""
Anthropic / Claude — API propia, NO compatible con OpenAI.

Las dos particularidades que ya se anotaron en el runbook, confirmadas al
implementar:

  1. El prompt de sistema va en el campo `system` de primer nivel, NO como un
     mensaje con rol `system`. Mandarlo como mensaje da error de validación.
  2. El streaming es por EVENTOS CON NOMBRE (`content_block_delta`,
     `message_delta`, …), no deltas sueltos como OpenAI. Hay que mirar el tipo
     de cada evento en vez de asumir que todo trae texto.

Además `max_tokens` es OBLIGATORIO en esta API; los demás proveedores lo tratan
como opcional. Se aplica un valor por defecto si no viene, o la llamada falla.

Y una tercera, encontrada al probar contra la API real: los modelos NUEVOS
rechazan `temperature` y `top_p` con un 400 "is deprecated for this model"
(comprobado con claude-opus-4-8; los anteriores sí los aceptan). Se detecta ese
400 y se reintenta sin ellos, en vez de mantener una lista de qué modelo acepta
qué — esa lista envejecería igual que los IDs.

Modelos comprobados contra la API real (2026-07-21):
    claude-opus-4-8   ← el más capaz
    claude-opus-4-7 · claude-sonnet-5 · claude-sonnet-4-6 · claude-opus-4-6
    claude-opus-4-5-20251101 · claude-haiku-4-5-20251001
    claude-sonnet-4-5-20250929 · claude-opus-4-1-20250805 · claude-fable-5
"""

from __future__ import annotations

import json
import logging
from typing import Any, AsyncIterator, Dict, List, Optional

import httpx

from app.services.providers.base import (
    ProviderAuthError,
    ProviderError,
    ProviderModelError,
    ProviderUnreachable,
)

logger = logging.getLogger(__name__)

#: La API lo exige. Se usa sólo si el llamante no especifica uno.
MAX_TOKENS_POR_DEFECTO = 4096


class ClaudeProvider:
    name = "claude"
    requiere_api_key = True
    base_url = "https://api.anthropic.com/v1"
    #: Requerida por Anthropic; fija la forma del request y de la respuesta.
    api_version = "2023-06-01"
    timeout_default = 600.0

    def __init__(self, api_key: Optional[str], base_url: Optional[str] = None) -> None:
        if not api_key:
            raise ProviderAuthError("claude: falta la API key.")
        self._api_key = api_key
        if base_url:
            self.base_url = base_url

    # ── Interno ──────────────────────────────────────────────────────────────

    def _headers(self) -> Dict[str, str]:
        return {
            "x-api-key": self._api_key,
            "anthropic-version": self.api_version,
            "Content-Type": "application/json",
        }

    def _payload(
        self, *, model: str, prompt: str, system: Optional[str],
        temperature: Optional[float], top_p: Optional[float],
        max_tokens: Optional[int], stop: Optional[List[str]], stream: bool,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        p: Dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            # Obligatorio en esta API, a diferencia del resto.
            "max_tokens": max_tokens or MAX_TOKENS_POR_DEFECTO,
            "stream": stream,
        }
        if system:
            p["system"] = system          # campo propio, NO un mensaje
        if temperature is not None:
            p["temperature"] = temperature
        if top_p is not None:
            p["top_p"] = top_p
        if stop:
            p["stop_sequences"] = stop
        # Parametros del perfil alto, p. ej. thinking. Van al final para que el
        # perfil pueda sobrescribir un default si hiciera falta.
        if extra:
            p.update(extra)
        return p

    @staticmethod
    def _param_deprecado(r: httpx.Response) -> bool:
        """
        ¿El 400 se debe a que rechazan `temperature` o `top_p`?

        Anthropic los rechaza por DOS motivos distintos, ambos vistos contra la
        API real con claude-opus-4-8:

          · "`temperature` is deprecated for this model"
          · "`temperature` may only be set to 1 when thinking is enabled or in
            adaptive mode"  ← al activar el razonamiento del perfil alto

        La primera versión de esto sólo buscaba "deprecated" y el segundo caso
        se le escapaba: el análisis caía al modelo local sin que nada explicara
        por qué, con lo que se pagaba Claude y respondía Ollama.

        Por eso se detecta por el NOMBRE DEL PARÁMETRO y no por el motivo
        concreto: los motivos cambian con cada versión de la API, los
        parámetros no. Si el 400 habla de temperature o top_p, se quitan y se
        reintenta; llega antes de generar, así que no cuesta tokens.
        """
        if r.status_code != 400:
            return False
        try:
            msg = (r.json().get("error") or {}).get("message", "")
        except Exception:
            msg = r.text
        msg = msg.lower()
        return "temperature" in msg or "top_p" in msg

    def _revisar(self, r: httpx.Response) -> None:
        if r.status_code == 200:
            return
        cuerpo = r.text[:300]
        if r.status_code in (401, 403):
            raise ProviderAuthError(
                f"claude: API key rechazada ({r.status_code}). Revisala en Ajustes. {cuerpo}"
            )
        if r.status_code == 404:
            raise ProviderModelError(f"claude: modelo no encontrado. {cuerpo}")
        if r.status_code == 429:
            raise ProviderError(f"claude: límite de uso (429). {cuerpo}")
        raise ProviderError(f"claude: HTTP {r.status_code}. {cuerpo}")

    # ── Contrato ─────────────────────────────────────────────────────────────

    async def ping(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=15.0) as cli:
                r = await cli.get(f"{self.base_url}/models", headers=self._headers())
            return r.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> List[Dict[str, Any]]:
        try:
            async with httpx.AsyncClient(timeout=30.0) as cli:
                r = await cli.get(f"{self.base_url}/models", headers=self._headers())
        except httpx.HTTPError as exc:
            raise ProviderUnreachable(f"claude: {exc}") from exc
        self._revisar(r)
        return [{"name": m.get("id")} for m in r.json().get("data", []) if m.get("id")]

    async def generate(
        self, *, model: str, prompt: str, system: Optional[str] = None,
        temperature: Optional[float] = None, top_p: Optional[float] = None,
        max_tokens: Optional[int] = None, stop: Optional[List[str]] = None,
        timeout_s: Optional[float] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        payload = self._payload(
            model=model, prompt=prompt, system=system, temperature=temperature,
            top_p=top_p, max_tokens=max_tokens, stop=stop, stream=False, extra=extra,
        )
        try:
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_default) as cli:
                r = await cli.post(f"{self.base_url}/messages",
                                   headers=self._headers(), json=payload)
                if self._param_deprecado(r):
                    # Reintento sin los parámetros de muestreo. Se avisa: el
                    # resultado ya no responde a la temperatura pedida, y eso
                    # el llamante tiene derecho a saberlo.
                    logger.warning(
                        "claude/%s rechaza temperature/top_p (deprecados); "
                        "se reintenta sin ellos.", model,
                    )
                    payload.pop("temperature", None)
                    payload.pop("top_p", None)
                    r = await cli.post(f"{self.base_url}/messages",
                                       headers=self._headers(), json=payload)
        except httpx.HTTPError as exc:
            raise ProviderUnreachable(f"claude: {exc}") from exc
        self._revisar(r)

        data = r.json()
        # `content` es una lista de bloques; sólo interesan los de texto.
        texto = "".join(
            b.get("text", "") for b in (data.get("content") or [])
            if b.get("type") == "text"
        )
        uso = data.get("usage") or {}
        return {
            "response": texto,
            "tokens_input": uso.get("input_tokens"),
            "tokens_output": uso.get("output_tokens"),
            "model": data.get("model", model),
        }

    async def generate_stream(
        self, *, model: str, prompt: str, system: Optional[str] = None,
        temperature: Optional[float] = None, top_p: Optional[float] = None,
        max_tokens: Optional[int] = None, stop: Optional[List[str]] = None,
        timeout_s: Optional[float] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        payload = self._payload(
            model=model, prompt=prompt, system=system, temperature=temperature,
            top_p=top_p, max_tokens=max_tokens, stop=stop, stream=True, extra=extra,
        )
        tokens_in: Optional[int] = None
        try:
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_default) as cli:
                # Un solo intento en el camino feliz. Sólo se reabre el stream
                # si el primero fue rechazado por parámetro deprecado, y ese
                # rechazo es un 400 que llega ANTES de generar: no factura
                # tokens ni deja una generación a medias.
                for intento in (1, 2):
                    async with cli.stream(
                        "POST", f"{self.base_url}/messages",
                        headers=self._headers(), json=payload,
                    ) as r:
                        # Hay que LEER antes de mirar el cuerpo: sobre una
                        # respuesta en streaming, tocar .json()/.text sin haber
                        # llamado a aread() lanza ResponseNotRead. Por eso se
                        # filtra primero por status_code, que sí está disponible
                        # sin consumir el cuerpo.
                        if intento == 1 and r.status_code == 400:
                            await r.aread()
                        if intento == 1 and self._param_deprecado(r):
                            logger.warning(
                                "claude/%s rechaza temperature/top_p en streaming; "
                                "se reintenta sin ellos.", model,
                            )
                            payload.pop("temperature", None)
                            payload.pop("top_p", None)
                            continue

                        if r.status_code != 200:
                            await r.aread()
                            self._revisar(r)

                        async for linea in r.aiter_lines():
                            if not linea or not linea.startswith("data:"):
                                continue
                            try:
                                ev = json.loads(linea[len("data:"):].strip())
                            except json.JSONDecodeError:
                                continue

                            tipo = ev.get("type")

                            # Eventos con nombre: hay que discriminar por tipo,
                            # no asumir que todos traen texto.
                            if tipo == "message_start":
                                uso = (ev.get("message") or {}).get("usage") or {}
                                tokens_in = uso.get("input_tokens")
                            elif tipo == "content_block_delta":
                                delta = ev.get("delta") or {}
                                if delta.get("type") == "text_delta":
                                    t = delta.get("text") or ""
                                    if t:
                                        yield {"response": t, "done": False}
                            elif tipo == "message_delta":
                                # Los tokens de salida sólo se conocen al final.
                                uso = ev.get("usage") or {}
                                yield {
                                    "response": "", "done": False,
                                    "tokens_input": tokens_in,
                                    "tokens_output": uso.get("output_tokens"),
                                }
                            elif tipo == "message_stop":
                                yield {"response": "", "done": True}
                                return
                        return
        except httpx.HTTPError as exc:
            raise ProviderUnreachable(f"claude: {exc}") from exc
