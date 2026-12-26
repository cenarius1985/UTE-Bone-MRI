"""
Proveedor local: Ollama.

DELEGA, NO REIMPLEMENTA
-----------------------
Toda la lógica sigue en `app/services/ollama_client.py`, intacta. Esta clase es
sólo el adaptador que la expone bajo el contrato común de `base.py`.

El runbook decía "mover ollama_client.py → providers/ollama.py". No se movió, y
la razón es concreta: `tests-code/modulo_llm/test_ollama_client.py` importa
`app.services.ollama_client` directamente, y la Etapa 3 exige que los tests
pasen SIN modificarse. Mover el fichero los habría roto, y tocarlos para que
pasaran habría vaciado de sentido la comprobación.

Además la separación resultante es correcta por sí misma: `ollama_client` es el
cliente HTTP de Ollama, y esto es su adaptación a una interfaz que no es suya.
Son dos responsabilidades distintas.
"""

from __future__ import annotations

from typing import Any, AsyncIterator, Dict, List, Optional

from app.services import ollama_client
from app.services.providers.base import ProviderError


class OllamaProvider:
    """Adaptador de `ollama_client` al contrato LLMProvider."""

    name = "ollama"
    requiere_api_key = False

    def __init__(self, api_key: Optional[str] = None) -> None:
        # Acepta api_key para que el registry pueda construir todos los
        # proveedores igual, pero el local no la usa. Ignorarla en silencio
        # sería raro, así que se rechaza explícitamente.
        if api_key:
            raise ProviderError("El proveedor local (ollama) no usa API key.")

    async def ping(self) -> bool:
        return await ollama_client.ping()

    async def list_models(self) -> List[Dict[str, Any]]:
        return await ollama_client.list_models()

    async def is_model_loaded(self, model: str) -> bool:
        """No está en el contrato: es específico de Ollama (modelos en RAM)."""
        return await ollama_client.is_model_loaded(model)

    async def generate(self, **kwargs: Any) -> Dict[str, Any]:
        # El local no tiene modo de razonamiento que activar: se descarta el
        # `extra` del perfil en vez de pasarlo y provocar un TypeError.
        kwargs.pop("extra", None)
        # Sin traducir excepciones: las de ollama_client YA heredan de las del
        # contrato (ver el comentario de su jerarquía). Envolverlas aquí
        # rompería los `except OllamaUnreachable` de analyze.py.
        return await ollama_client.generate(**kwargs)

    def generate_stream(self, **kwargs: Any) -> AsyncIterator[Dict[str, Any]]:
        kwargs.pop("extra", None)
        # Se devuelve el async generator tal cual, sin envolverlo en otro
        # `async for`: hacerlo añadiría una capa que puede tragarse la
        # cancelación y romper el corte limpio del SSE.
        return ollama_client.generate_stream(**kwargs)
