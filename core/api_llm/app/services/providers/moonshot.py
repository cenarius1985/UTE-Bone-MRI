"""
Moonshot / Kimi — API compatible con OpenAI.

Modelos comprobados contra la API real (2026-07-21):
    kimi-k3             ← el más capaz
    kimi-k2.7-code · kimi-k2.7-code-highspeed · kimi-k2.6 · kimi-k2.5
    moonshot-v1-128k · moonshot-v1-32k · moonshot-v1-8k · moonshot-v1-auto

OJO CON EL DOMINIO
------------------
Existen dos: `api.moonshot.ai` y `api.moonshot.cn`. En este despliegue responde
el primero; el `.cn` no. No son intercambiables y la cuenta suele estar dada de
alta en uno solo, así que `base_url` es configurable por si a otro usuario le
toca el otro.
"""

from typing import Any, Dict

from app.services.providers.openai_compat import OpenAICompatProvider


class MoonshotProvider(OpenAICompatProvider):
    name = "moonshot"
    base_url = "https://api.moonshot.ai/v1"
    timeout_default = 600.0

    def _ajustar_payload_temperatura(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Los modelos de razonamiento de Moonshot exigen `temperature` EXACTAMENTE
        1 — no un valor libre, no ausente:

            "invalid temperature: only 1 is allowed for this model"

        Así que aquí no se quita como en el caso general: se fija en 1. Se hace
        sólo tras el 400, de modo que los modelos que sí aceptan la 0,2 pedida
        (los `moonshot-v1-*`) la conservan y el análisis sigue siendo lo más
        reproducible posible en cada modelo.
        """
        p = dict(payload)
        p["temperature"] = 1
        p.pop("top_p", None)   # con temperatura fija, el top_p sobra y puede chocar
        return p
