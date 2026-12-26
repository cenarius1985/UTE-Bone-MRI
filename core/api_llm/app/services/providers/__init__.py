"""
Proveedores LLM detrás de un contrato común.

    base.py      el contrato (LLMProvider) y sus excepciones
    ollama.py    proveedor local — adapta app/services/ollama_client.py
    registry.py  nombre → instancia, con la credencial del usuario

Etapa 4 añadirá gemini, moonshot, deepseek y claude. Ninguno debería obligar a
tocar `llm_service`: si hace falta, el contrato está mal.
"""

from app.services.providers.base import (  # noqa: F401
    LLMProvider,
    ProviderAuthError,
    ProviderError,
    ProviderModelError,
    ProviderUnreachable,
)
