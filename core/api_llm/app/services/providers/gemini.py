"""
Google Gemini — API propia, NO compatible con OpenAI.

Diferencias que obligan a un cliente aparte:
  · El prompt de sistema va en `systemInstruction`, no como mensaje de rol.
  · Los mensajes son `contents: [{role, parts: [{text}]}]`.
  · Los parámetros de muestreo van dentro de `generationConfig`.
  · El streaming es `:streamGenerateContent?alt=sse`.
  · Los contadores están en `usageMetadata`, con otros nombres.
  · La clave va en la cabecera `x-goog-api-key`.

Modelos comprobados contra la API real (2026-07-21), filtrando por los que
soportan `generateContent`. Hay muchos; los relevantes aquí:
    gemini-3.1-pro-preview   ← el pro más nuevo
    gemini-3-pro-preview · gemini-2.5-pro · gemini-pro-latest

Sobre `gemini-pro-latest`: es un ALIAS. Cómodo, pero puede pasar a apuntar a otra
versión sin avisar, y entonces se estaría analizando con un modelo distinto del
que se cree. Es justo uno de los modos de deriva silenciosa que describe D9, así
que en PERFIL_ALTO se fija un ID explícito.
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


def _tokens_salida(uso: Dict[str, Any]) -> Optional[int]:
    """
    Tokens de salida = respuesta + razonamiento.

    Gemini los cuenta SEPARADOS: `candidatesTokenCount` es sólo el texto final y
    `thoughtsTokenCount` el razonamiento interno. Medido contra la API real:
    para un "responde OK", candidates=1 y thoughts=93 — y el propio
    `totalTokenCount` (101) confirma que se suman, porque 7 + 1 + 93 = 101.

    Devolver sólo `candidatesTokenCount` subestimaría el gasto ~94 veces, y el
    control de costos de la Etapa 6 daría cifras tranquilizadoras y falsas. El
    razonamiento se factura, así que cuenta.

    Los otros proveedores ya los incluyen en su contador de salida (DeepSeek en
    `completion_tokens`, Claude en `output_tokens`), así que sólo Gemini
    necesita esta suma.
    """
    cand = uso.get("candidatesTokenCount")
    pens = uso.get("thoughtsTokenCount")
    if cand is None and pens is None:
        return None
    return (cand or 0) + (pens or 0)


class GeminiProvider:
    name = "gemini"
    requiere_api_key = True
    base_url = "https://generativelanguage.googleapis.com/v1beta"
    timeout_default = 600.0

    def __init__(self, api_key: Optional[str], base_url: Optional[str] = None) -> None:
        if not api_key:
            raise ProviderAuthError("gemini: falta la API key.")
        self._api_key = api_key
        if base_url:
            self.base_url = base_url

    # ── Interno ──────────────────────────────────────────────────────────────

    def _headers(self) -> Dict[str, str]:
        return {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}

    @staticmethod
    def _id_limpio(model: str) -> str:
        """La API lista los modelos como 'models/x' pero la ruta ya lleva el prefijo."""
        return model[len("models/"):] if model.startswith("models/") else model

    def _payload(
        self, *, prompt: str, system: Optional[str], temperature: Optional[float],
        top_p: Optional[float], max_tokens: Optional[int], stop: Optional[List[str]],
    ) -> Dict[str, Any]:
        cfg: Dict[str, Any] = {}
        if temperature is not None:
            cfg["temperature"] = temperature
        if top_p is not None:
            cfg["topP"] = top_p
        if max_tokens is not None:
            cfg["maxOutputTokens"] = max_tokens
        if stop:
            cfg["stopSequences"] = stop

        p: Dict[str, Any] = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
        if system:
            p["systemInstruction"] = {"parts": [{"text": system}]}
        if cfg:
            p["generationConfig"] = cfg
        return p

    def _revisar(self, r: httpx.Response) -> None:
        if r.status_code == 200:
            return
        cuerpo = r.text[:300]
        # Gemini devuelve **400 INVALID_ARGUMENT** cuando la clave es inválida,
        # no 401 ni 403 — comprobado contra la API real. Sin este caso, un
        # problema de credenciales se reportaba como error genérico y el usuario
        # no sabía que lo que tenía que arreglar era su clave.
        if r.status_code == 400 and "api key not valid" in cuerpo.lower():
            raise ProviderAuthError(
                f"gemini: API key inválida. Revisala en Ajustes. {cuerpo}"
            )
        if r.status_code in (401, 403):
            raise ProviderAuthError(
                f"gemini: API key rechazada ({r.status_code}). Revisala en Ajustes. {cuerpo}"
            )
        if r.status_code == 404:
            raise ProviderModelError(f"gemini: modelo no encontrado. {cuerpo}")
        if r.status_code == 429:
            raise ProviderError(f"gemini: cuota agotada (429). {cuerpo}")
        raise ProviderError(f"gemini: HTTP {r.status_code}. {cuerpo}")

    @staticmethod
    def _texto(data: Dict[str, Any]) -> str:
        """Concatena las partes de texto del primer candidato."""
        try:
            partes = data["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError):
            return ""
        return "".join(p.get("text", "") for p in partes)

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
            raise ProviderUnreachable(f"gemini: {exc}") from exc
        self._revisar(r)
        salida = []
        for m in r.json().get("models", []):
            if "generateContent" in (m.get("supportedGenerationMethods") or []):
                salida.append({"name": self._id_limpio(m.get("name", ""))})
        return [m for m in salida if m["name"]]

    async def generate(
        self, *, model: str, prompt: str, system: Optional[str] = None,
        temperature: Optional[float] = None, top_p: Optional[float] = None,
        max_tokens: Optional[int] = None, stop: Optional[List[str]] = None,
        timeout_s: Optional[float] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        mid = self._id_limpio(model)
        url = f"{self.base_url}/models/{mid}:generateContent"
        payload = self._payload(
            prompt=prompt, system=system, temperature=temperature,
            top_p=top_p, max_tokens=max_tokens, stop=stop,
        )
        # Parametros del perfil alto (D5). Vacio para estos proveedores: razonan
        # por defecto (ver perfiles.py). Se acepta igual para que anadir uno que
        # si lo necesite no obligue a tocar el contrato.
        if extra:
            payload.update(extra)
        try:
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_default) as cli:
                r = await cli.post(url, headers=self._headers(), json=payload)
        except httpx.HTTPError as exc:
            raise ProviderUnreachable(f"gemini: {exc}") from exc
        self._revisar(r)

        data = r.json()
        uso = data.get("usageMetadata") or {}
        texto = self._texto(data)

        # Mismo fallo silencioso que en openai_compat: los modelos con
        # razonamiento gastan el presupuesto pensando y devuelven texto vacío
        # con finishReason=MAX_TOKENS, sin error. Medido: gemini-3.1-pro-preview
        # con maxOutputTokens=32 devolvió "".
        razon = (data.get("candidates") or [{}])[0].get("finishReason")
        if not texto and razon == "MAX_TOKENS":
            raise ProviderError(
                f"gemini: el modelo agotó maxOutputTokens razonando y no llegó a "
                f"responder (salida: {uso.get('candidatesTokenCount')}). Subí max_tokens."
            )

        return {
            "response": texto,
            "tokens_input": uso.get("promptTokenCount"),
            "tokens_output": _tokens_salida(uso),
            "model": mid,
        }

    async def generate_stream(
        self, *, model: str, prompt: str, system: Optional[str] = None,
        temperature: Optional[float] = None, top_p: Optional[float] = None,
        max_tokens: Optional[int] = None, stop: Optional[List[str]] = None,
        timeout_s: Optional[float] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        mid = self._id_limpio(model)
        url = f"{self.base_url}/models/{mid}:streamGenerateContent?alt=sse"
        payload = self._payload(
            prompt=prompt, system=system, temperature=temperature,
            top_p=top_p, max_tokens=max_tokens, stop=stop,
        )
        # Parametros del perfil alto (D5). Vacio para estos proveedores: razonan
        # por defecto (ver perfiles.py). Se acepta igual para que anadir uno que
        # si lo necesite no obligue a tocar el contrato.
        if extra:
            payload.update(extra)
        try:
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_default) as cli:
                async with cli.stream("POST", url, headers=self._headers(), json=payload) as r:
                    if r.status_code != 200:
                        await r.aread()
                        self._revisar(r)

                    async for linea in r.aiter_lines():
                        if not linea or not linea.startswith("data:"):
                            continue
                        try:
                            chunk = json.loads(linea[len("data:"):].strip())
                        except json.JSONDecodeError:
                            continue

                        texto = self._texto(chunk)
                        if texto:
                            yield {"response": texto, "done": False}

                        # `usageMetadata` llega en el último chunk, acumulado.
                        uso = chunk.get("usageMetadata")
                        if uso:
                            yield {
                                "response": "", "done": False,
                                "tokens_input": uso.get("promptTokenCount"),
                                # Igual que en generate(): suma el razonamiento,
                                # o el streaming reportaría un gasto mucho menor
                                # que el mismo análisis en modo síncrono.
                                "tokens_output": _tokens_salida(uso),
                            }
                    yield {"response": "", "done": True}
        except httpx.HTTPError as exc:
            raise ProviderUnreachable(f"gemini: {exc}") from exc
