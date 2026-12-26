"""
Contrato común de proveedores LLM.

Existe para que `llm_service` no sepa contra quién habla. Hoy sólo hay Ollama;
en la Etapa 4 entran Gemini, Moonshot/Kimi, DeepSeek y Claude, y ninguno de
ellos debería obligar a tocar el servicio.

FORMA DE LOS DATOS
------------------
El contrato se define sobre lo que YA devolvía `ollama_client`, no sobre un
formato ideal inventado. El motivo es que la Etapa 3 no puede cambiar nada
observable: si el contrato pidiera otra forma, adaptarlo sería una reescritura
disfrazada de refactor. Los proveedores remotos se adaptarán a esto, que es el
sentido correcto de la dependencia.

`generate_stream` emite dicts con clave `response` (el fragmento de texto) y
`done`, igual que el NDJSON de Ollama. Cada proveedor traduce su propio formato
a ese.
"""

from __future__ import annotations

from typing import Any, AsyncIterator, Dict, List, Optional, Protocol, runtime_checkable


class ProviderError(Exception):
    """Fallo de un proveedor. Cada implementación puede especializarla."""


class ProviderUnreachable(ProviderError):
    """No se pudo contactar al proveedor (red, caído, timeout de conexión)."""


class ProviderAuthError(ProviderError):
    """
    Credenciales rechazadas.

    Separada de las demás a propósito: es el único fallo que el usuario puede
    arreglar solo, y merece un mensaje distinto de "el proveedor está caído".
    """


class ProviderModelError(ProviderError):
    """El modelo pedido no existe o no está disponible en ese proveedor."""


@runtime_checkable
class LLMProvider(Protocol):
    """
    Lo que `llm_service` necesita de un proveedor. Nada más.

    Deliberadamente pequeño: cuantos más métodos tenga, más difícil es añadir
    un proveedor nuevo y más probable que alguno los implemente a medias.
    """

    #: Identificador estable: 'ollama', 'gemini', 'moonshot', 'deepseek', 'claude'.
    name: str

    #: ¿Necesita API key? False sólo para el local.
    requiere_api_key: bool

    async def ping(self) -> bool:
        """¿Responde? No debe lanzar: un proveedor caído devuelve False."""
        ...

    async def list_models(self) -> List[Dict[str, Any]]:
        """Modelos disponibles. Al menos `{"name": str}` por entrada."""
        ...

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
    ) -> Dict[str, Any]:
        """
        Generación no-streaming.

        Devuelve al menos:
            {"response": str, "tokens_input": int|None, "tokens_output": int|None}

        `tokens_*` NO es opcional por capricho: son la base del control de costos
        de la Etapa 6. Un proveedor que no los reporte debe devolverlos como None
        explícitamente, nunca como 0 — un 0 se sumaría al gasto como si fuera un
        dato real.
        """
        ...

    def generate_stream(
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
    ) -> AsyncIterator[Dict[str, Any]]:
        """
        Generación en streaming.

        Emite dicts con `response` (fragmento) y `done`. Formato heredado de
        Ollama; cada proveedor traduce el suyo a este.
        """
        ...
