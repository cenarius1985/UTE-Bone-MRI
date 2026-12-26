"""
Personalizado — cualquier endpoint compatible con OpenAI.

Es la puerta a "otro modelo LLM" sin volver a tocar código: el usuario
configura en Ajustes la URL del servidor (`base_url`) y, si el servidor la
exige, su API key. El modelo se elige del catálogo del propio servidor
(`GET /v1/models`) o se escribe a mano si no lo expone.

SIRVE PARA
----------
  · Nubes OpenAI-compatibles:  OpenAI, OpenRouter, Groq, Together, …
  · Backends LOCALES:          llama.cpp/llama-server (p. ej. Bonsai),
                               vLLM, LM Studio, un Ollama con endpoints /v1.

El resto de proveedores fijos (deepseek, moonshot) también aceptan un
`base_url` guardado — así se pueden re-apuntar a un proxy propio sin dejar
de ser "deepseek" a efectos de perfil y precios.

REGLA DE LA URL
---------------
Se guarda y usa TAL CUAL, sólo sin la barra final: debe ser la raíz de la
API, la que antecede a `/chat/completions`. En la práctica eso significa
incluir `/v1` cuando el servidor lo usa (OpenAI, llama-server, OpenRouter),
y no incluirlo cuando la API ya cuelga de la raíz.

API KEY OPCIONAL
----------------
Los backends locales no la exigen. Se envía un placeholder que ignoran; los
servidores que SÍ la exigen lo rechazan con 401, que se traduce por el
mensaje habitual de "clave rechazada" — exactamente lo que corresponde.
"""

from __future__ import annotations

from typing import Optional

from app.services.providers.base import ProviderError
from app.services.providers.openai_compat import OpenAICompatProvider

#: Valor que viaja en el header Authorization cuando no hay clave. Los
#: servidores sin autenticación lo ignoran; los que la exigen devuelven 401
#: y el usuario ve el error correcto en vez de uno críptico de construcción.
_PLACEHOLDER_KEY = "custom-sin-clave"


class CustomProvider(OpenAICompatProvider):
    name = "custom"
    base_url = ""  # se exige al construir: sin URL no hay nada que llamar
    requiere_api_key = False
    #: Margen generoso: los backends locales en CPU (llama.cpp con modelos
    #: grandes) tardan bastante más que una nube.
    timeout_default = 600.0

    def __init__(self, api_key: Optional[str], base_url: Optional[str] = None) -> None:
        if not base_url or not base_url.strip():
            raise ProviderError(
                "custom: falta la URL del servidor (base_url). Guardala en "
                "Ajustes → Personalizado. Debe ser la raíz OpenAI-compatible, "
                "p. ej. http://localhost:8080/v1 o https://openrouter.ai/api/v1."
            )
        super().__init__(api_key or _PLACEHOLDER_KEY, base_url=base_url.strip().rstrip("/"))
