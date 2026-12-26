"""
Resolución nombre → proveedor, con la credencial del usuario que llama.

Es el único sitio que sabe qué proveedores existen y de dónde sale su API key.
`llm_service` pide "dame el proveedor X para el usuario Y" y no se entera del
resto.

POR QUÉ NO SE CACHEAN LAS INSTANCIAS
------------------------------------
Se construye una por llamada. Cachearlas obligaría a invalidar la caché cada vez
que un usuario cambia su clave, y una instancia con la credencial vieja falla de
la peor forma: con un 401 que parece un problema del proveedor. Construir un
objeto que sólo guarda un string no cuesta nada; equivocarse de clave sí.
"""

from __future__ import annotations

import logging
from typing import Dict, Optional

from app.core.config import OLLAMA_URL, PROVIDER_CUSTOM, PROVIDER_LOCAL, PROVIDERS_SOPORTADOS
from app.services import provider_config_service as config_svc
from app.services.providers.base import LLMProvider, ProviderAuthError, ProviderError
from app.services.providers.claude import ClaudeProvider
from app.services.providers.custom import CustomProvider
from app.services.providers.deepseek import DeepSeekProvider
from app.services.providers.gemini import GeminiProvider
from app.services.providers.moonshot import MoonshotProvider
from app.services.providers.ollama import OllamaProvider

logger = logging.getLogger(__name__)


#: Constructores por nombre. Seis proveedores, cuatro clientes: DeepSeek y
#: Moonshot comparten `openai_compat`; Gemini y Claude tienen API propia;
#: `custom` ES el genérico openai_compat apuntando donde el usuario diga.
#: Todos reciben (api_key, base_url): los fijos ignoran el base_url salvo
#: que el usuario haya guardado uno (re-apuntar un proveedor a un proxy).
_CONSTRUCTORES: Dict[str, object] = {
    "ollama": lambda api_key, base_url=None: OllamaProvider(api_key),
    "deepseek": lambda api_key, base_url=None: DeepSeekProvider(api_key, base_url),
    "moonshot": lambda api_key, base_url=None: MoonshotProvider(api_key, base_url),
    "gemini": lambda api_key, base_url=None: GeminiProvider(api_key),
    "claude": lambda api_key, base_url=None: ClaudeProvider(api_key),
    "custom": lambda api_key, base_url=None: CustomProvider(api_key, base_url),
}


def proveedores_disponibles() -> list[str]:
    """Los que están implementados ahora mismo, no los que se van a soportar."""
    return sorted(_CONSTRUCTORES)


def get_provider(provider: str, user_id: Optional[str] = None) -> LLMProvider:
    """
    Devuelve el proveedor listo para usar, con la credencial de ese usuario.

    Args:
        provider: nombre ('ollama', 'gemini', …, 'custom').
        user_id:  usuario dueño de la credencial. None = fila de SISTEMA.

    Raises:
        ProviderError:     nombre desconocido o aún no implementado.
        ProviderAuthError: es remoto y ese usuario no tiene clave guardada.
    """
    if provider not in PROVIDERS_SOPORTADOS:
        raise ProviderError(
            f"Proveedor desconocido: {provider!r}. "
            f"Soportados: {', '.join(PROVIDERS_SOPORTADOS)}."
        )

    constructor = _CONSTRUCTORES.get(provider)
    if constructor is None:
        # Distinto de "desconocido": está previsto, todavía no implementado.
        raise ProviderError(
            f"El proveedor {provider!r} aún no está implementado. "
            f"Disponibles: {', '.join(proveedores_disponibles())}."
        )

    if provider == PROVIDER_LOCAL:
        if not OLLAMA_URL:
            raise ProviderError("Configura y activa un modelo en Administración → Modelo de IA.")
        return constructor(None, None)

    # Una sola lectura de Parse trae clave y URL juntas.
    cred = config_svc.get_credencial(user_id, provider)
    api_key, base_url = cred["api_key"], cred["base_url"]

    if provider == PROVIDER_CUSTOM:
        # La clase custom valida su base_url con un mensaje propio; la clave
        # es opcional (los backends locales no la piden).
        return constructor(api_key, base_url)

    if not api_key:
        raise ProviderAuthError(
            f"No hay API key guardada para {provider}. "
            f"Configurala en Ajustes antes de usarlo."
        )

    return constructor(api_key, base_url)


def get_provider_local() -> LLMProvider:
    """
    El proveedor local, sin pasar por la configuración del usuario.

    Lo usará el fallback de la Etapa 5: si el remoto falla, el local tiene que
    poder levantarse aunque la config del usuario esté rota — que es
    precisamente uno de los motivos por los que el remoto puede haber fallado.
    """
    return get_provider(PROVIDER_LOCAL)
