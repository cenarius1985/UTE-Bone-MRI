"""
Base para proveedores con API compatible con OpenAI.

DeepSeek y Moonshot/Kimi exponen `/chat/completions` con el mismo esquema de
mensajes, el mismo streaming SSE y el mismo bloque `usage`. Un solo cliente
cubre ambos y deja la puerta abierta a añadir otros sin código nuevo.

Gemini y Claude NO son compatibles y tienen su propio módulo.

TRADUCCIÓN AL CONTRATO
----------------------
Hacia fuera se emite la forma de `providers/base.py` (heredada de Ollama):
`{"response": ..., "tokens_input": ..., "tokens_output": ...}` en no-streaming, y
`{"response": <fragmento>, "done": bool}` en streaming. Los proveedores se
adaptan al contrato, no al revés.

TOKENS EN STREAMING
-------------------
Por defecto, en modo streaming la API OpenAI-compatible NO envía `usage`. Hay
que pedirlo con `stream_options: {"include_usage": true}`, y llega en el ÚLTIMO
chunk. Sin eso, el control de costos de la Etapa 6 registraría cero para todos
los análisis en streaming — que es justo el fallo silencioso que la
verificación de deriva (D9) tiene que cazar.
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


class OpenAICompatProvider:
    """Cliente genérico. Las subclases sólo declaran name, base_url y defaults."""

    name = "openai-compat"
    requiere_api_key = True
    base_url = ""
    #: Segundos. Los remotos con razonamiento extendido tardan bastante más que
    #: un modelo local pequeño, pero tampoco deben colgarse indefinidamente.
    timeout_default = 300.0

    def __init__(self, api_key: Optional[str], base_url: Optional[str] = None) -> None:
        if not api_key:
            raise ProviderAuthError(f"{self.name}: falta la API key.")
        self._api_key = api_key
        if base_url:
            self.base_url = base_url

    # ── Interno ──────────────────────────────────────────────────────────────

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def _mensajes(self, prompt: str, system: Optional[str]) -> List[Dict[str, str]]:
        msgs: List[Dict[str, str]] = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.append({"role": "user", "content": prompt})
        return msgs

    def _payload(
        self,
        *,
        model: str,
        prompt: str,
        system: Optional[str],
        temperature: Optional[float],
        top_p: Optional[float],
        max_tokens: Optional[int],
        stop: Optional[List[str]],
        stream: bool,
    ) -> Dict[str, Any]:
        p: Dict[str, Any] = {
            "model": model,
            "messages": self._mensajes(prompt, system),
            "stream": stream,
        }
        if temperature is not None:
            p["temperature"] = temperature
        if top_p is not None:
            p["top_p"] = top_p
        if max_tokens is not None:
            p["max_tokens"] = max_tokens
        if stop:
            p["stop"] = stop
        if stream:
            # Sin esto no llega `usage` y el coste se registraría como cero.
            p["stream_options"] = {"include_usage": True}
        return p

    @staticmethod
    def _es_400_temperatura(r: httpx.Response) -> bool:
        """
        ¿El 400 se debe a que el modelo rechaza la `temperature` enviada?

        Es la misma idea que en el proveedor de Claude: se detecta por el NOMBRE
        del parámetro y no por el motivo exacto, porque los motivos cambian con
        cada versión de la API y el parámetro no. Visto contra la API real de
        Moonshot con un modelo de razonamiento:

            "invalid temperature: only 1 is allowed for this model"

        El frontend pide `temperature=0.2` para que el análisis sea reproducible,
        pero algunos modelos (los de razonamiento) sólo aceptan 1. Sin este
        arreglo el pre-análisis caía con un 400 y no se generaba nada.
        """
        if r.status_code != 400:
            return False
        try:
            msg = (r.json().get("error") or {}).get("message", "")
        except Exception:
            msg = r.text
        return "temperature" in msg.lower()

    def _ajustar_payload_temperatura(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Cómo rehacer el payload cuando el modelo rechazó la `temperature`.

        Por defecto se QUITA (junto con `top_p`) y se deja que el modelo use la
        suya. Los proveedores que exigen un valor concreto —Moonshot pide
        exactamente 1— sobrescriben esto. El reintento ocurre antes de generar
        nada, así que no gasta tokens.
        """
        p = dict(payload)
        p.pop("temperature", None)
        p.pop("top_p", None)
        return p

    def _msg_sin_contenido(self, razon, tokens_salida) -> str:
        """
        Mensaje para cuando el modelo termina sin escribir nada. Casi siempre es
        un modelo de razonamiento que gastó el `max_tokens` pensando: con un
        prompt largo, kimi-k3 necesita ~3000 tokens sólo de razonamiento antes de
        empezar a responder, así que con 800 no llega. El texto lo dice para que
        el arreglo sea subir `max_tokens`, no adivinar.
        """
        detalle = f" (tokens de salida: {tokens_salida})" if tokens_salida else ""
        if razon == "length":
            return (f"{self.name}: el modelo agotó max_tokens razonando y no "
                    f"llegó a responder{detalle}. Subí max_tokens.")
        return (f"{self.name}: el modelo terminó sin producir texto{detalle}. "
                f"Si es un modelo de razonamiento, suele ser falta de max_tokens.")

    def _revisar_respuesta(self, r: httpx.Response) -> None:
        """Traduce los códigos HTTP a excepciones del contrato."""
        if r.status_code == 200:
            return
        cuerpo = r.text[:300]
        if r.status_code in (401, 403):
            raise ProviderAuthError(
                f"{self.name}: API key rechazada ({r.status_code}). "
                f"Revisala en Ajustes. Detalle: {cuerpo}"
            )
        if r.status_code == 404:
            raise ProviderModelError(f"{self.name}: modelo no encontrado. {cuerpo}")
        if r.status_code == 429:
            raise ProviderError(
                f"{self.name}: límite de uso o cuota agotada (429). {cuerpo}"
            )
        raise ProviderError(f"{self.name}: HTTP {r.status_code}. {cuerpo}")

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
            raise ProviderUnreachable(f"{self.name}: {exc}") from exc
        self._revisar_respuesta(r)
        return [{"name": m.get("id")} for m in r.json().get("data", []) if m.get("id")]

    async def generate(
        self,
        *,
        model: str,
        prompt: str,
        system: Optional[str] = None,
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        max_tokens: Optional[int] = None,
        stop: Optional[List[str]] = None,
        timeout_s: Optional[float] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        payload = self._payload(
            model=model, prompt=prompt, system=system, temperature=temperature,
            top_p=top_p, max_tokens=max_tokens, stop=stop, stream=False,
        )
        # Parametros del perfil alto (D5). Vacio para estos proveedores: razonan
        # por defecto (ver perfiles.py). Se acepta igual para que anadir uno que
        # si lo necesite no obligue a tocar el contrato.
        if extra:
            payload.update(extra)
        try:
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_default) as cli:
                r = await cli.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(), json=payload,
                )
                # Un único reintento si el modelo rechaza la temperatura pedida.
                # Ocurre antes de generar, así que no cuesta tokens.
                if self._es_400_temperatura(r):
                    r = await cli.post(
                        f"{self.base_url}/chat/completions",
                        headers=self._headers(),
                        json=self._ajustar_payload_temperatura(payload),
                    )
        except httpx.HTTPError as exc:
            raise ProviderUnreachable(f"{self.name}: {exc}") from exc
        self._revisar_respuesta(r)

        data = r.json()
        try:
            texto = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError) as exc:
            raise ProviderError(
                f"{self.name}: respuesta con forma inesperada. "
                f"Puede que la API haya cambiado. Recibido: {str(data)[:200]}"
            ) from exc

        uso = data.get("usage") or {}

        # Los modelos de razonamiento gastan presupuesto PENSANDO antes de
        # escribir. Si max_tokens es corto, se lo comen entero y devuelven texto
        # vacío con finish_reason='length' — sin error. Medido contra la API
        # real: deepseek-v4-pro con max_tokens=32 gastó 27 tokens de
        # razonamiento y devolvió "". Un análisis vacío sin explicación es peor
        # que un fallo, así que se convierte en fallo.
        razon = (data.get("choices") or [{}])[0].get("finish_reason")
        if not texto and razon == "length":
            raise ProviderError(
                f"{self.name}: el modelo agotó max_tokens razonando y no llegó a "
                f"responder (tokens de salida: {uso.get('completion_tokens')}). "
                f"Subí max_tokens."
            )

        return {
            "response": texto,
            # None, no 0: un cero se sumaría al control de costos como si fuera
            # un dato medido.
            "tokens_input": uso.get("prompt_tokens"),
            "tokens_output": uso.get("completion_tokens"),
            "model": data.get("model", model),
        }

    async def generate_stream(
        self,
        *,
        model: str,
        prompt: str,
        system: Optional[str] = None,
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        max_tokens: Optional[int] = None,
        stop: Optional[List[str]] = None,
        timeout_s: Optional[float] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        payload = self._payload(
            model=model, prompt=prompt, system=system, temperature=temperature,
            top_p=top_p, max_tokens=max_tokens, stop=stop, stream=True,
        )
        # Parametros del perfil alto (D5). Vacio para estos proveedores: razonan
        # por defecto (ver perfiles.py). Se acepta igual para que anadir uno que
        # si lo necesite no obligue a tocar el contrato.
        if extra:
            payload.update(extra)
        try:
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_default) as cli:
              # Hasta dos intentos: el segundo sólo si el primero devolvió un 400
              # por la temperatura. El 400 llega antes de emitir un solo token, así
              # que reabrir el stream con el payload ajustado es seguro — no hay
              # nada a medio escribir que se duplique.
              for intento in range(2):
                async with cli.stream(
                    "POST", f"{self.base_url}/chat/completions",
                    headers=self._headers(), json=payload,
                ) as r:
                    if r.status_code != 200:
                        await r.aread()
                        if intento == 0 and self._es_400_temperatura(r):
                            payload = self._ajustar_payload_temperatura(payload)
                            continue
                        self._revisar_respuesta(r)

                    # ¿Llegó a emitir contenido? Un modelo de razonamiento puede
                    # gastar TODO el max_tokens pensando (`reasoning_content`, que
                    # se filtra) y terminar sin escribir ni una palabra. El modo
                    # no-stream ya lo detecta y lanza; el stream lo hacía en
                    # SILENCIO —terminaba «completado» con texto vacío— y el
                    # usuario se quedaba en «Esperando primer token…» para
                    # siempre. Se raspa aquí para que el llamante caiga a local.
                    emitido = False
                    razon = None
                    tokens_salida = None

                    async for linea in r.aiter_lines():
                        if not linea or not linea.startswith("data:"):
                            continue
                        datos = linea[len("data:"):].strip()
                        if datos == "[DONE]":
                            if not emitido:
                                raise ProviderError(self._msg_sin_contenido(razon, tokens_salida))
                            yield {"response": "", "done": True}
                            return
                        try:
                            chunk = json.loads(datos)
                        except json.JSONDecodeError:
                            continue

                        # `usage` se lee de CUALQUIER chunk que lo traiga, no
                        # sólo del que viene sin choices.
                        #
                        # La convención de OpenAI es mandarlo en un chunk final
                        # con `choices: []`, y así estaba escrito. Pero DeepSeek
                        # lo manda en un chunk que SÍ trae choices (con
                        # finish_reason), así que se perdía y el streaming
                        # reportaba tokens None — comprobado contra la API real.
                        # Es exactamente el fallo silencioso que dejaría el
                        # control de costos en cero sin que nada avisara.
                        uso = chunk.get("usage")
                        if uso:
                            tokens_salida = uso.get("completion_tokens")
                            yield {
                                "response": "", "done": False,
                                "tokens_input": uso.get("prompt_tokens"),
                                "tokens_output": uso.get("completion_tokens"),
                            }

                        choices = chunk.get("choices") or []
                        if not choices:
                            continue

                        razon = choices[0].get("finish_reason") or razon

                        # Sólo `content`. Los modelos de razonamiento mandan
                        # además `reasoning_content`, que es su pensamiento
                        # interno y no debe acabar en el informe.
                        delta = (choices[0].get("delta") or {}).get("content") or ""
                        if delta:
                            emitido = True
                            yield {"response": delta, "done": False}

                    # El stream terminó sin `[DONE]`. Si no salió ni un carácter,
                    # es el mismo caso vacío de arriba y hay que señalarlo, no
                    # cerrar en silencio.
                    if not emitido:
                        raise ProviderError(self._msg_sin_contenido(razon, tokens_salida))

                # Stream consumido con contenido: no debe reintentarse. Sólo se
                # llega a un segundo intento por el `continue` del 400 de arriba.
                return
        except httpx.HTTPError as exc:
            raise ProviderUnreachable(f"{self.name}: {exc}") from exc
