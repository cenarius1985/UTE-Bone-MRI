"""
DeepSeek — API compatible con OpenAI.

Modelos comprobados contra la API real (2026-07-21):
    deepseek-v4-pro     ← el más capaz
    deepseek-v4-flash

No se cablearon de memoria: se consultaron con `GET /models`. La lista de arriba
es un apunte de cuándo se verificó, no la fuente de verdad — para eso está
`list_models()`, y la verificación de deriva (D9) comprueba que el ID de
`PERFIL_ALTO` siga existiendo.
"""

from app.services.providers.openai_compat import OpenAICompatProvider


class DeepSeekProvider(OpenAICompatProvider):
    name = "deepseek"
    base_url = "https://api.deepseek.com"
    # Los modelos de razonamiento tardan; con menos margen se cortan solos.
    timeout_default = 600.0
