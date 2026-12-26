"""
Perfil de "modo alto" por proveedor — D5 del runbook.

Usar siempre el modelo más capaz no es un booleano: cada proveedor tiene su
propio modelo tope y su propia forma de pedir más razonamiento. Por eso es una
tabla y no un flag.

IDs VERIFICADOS CONTRA LA API REAL el 2026-07-21
------------------------------------------------
No se escribieron de memoria: se consultó el endpoint de modelos de cada
proveedor. Haberlos supuesto habría fallado en los cuatro casos — los nombres
que uno esperaría (deepseek-reasoner, gemini-2.5-pro, moonshot-v1-128k) no son
los modelos tope actuales.

    deepseek   deepseek-v4-pro          (junto a deepseek-v4-flash)
    moonshot   kimi-k3                  (junto a kimi-k2.x y moonshot-v1-*)
    gemini     gemini-3.1-pro-preview   (el pro más nuevo del listado)
    claude     claude-opus-4-8          (Opus es el nivel más capaz)

Sobre Claude: el primer intento puso `claude-sonnet-4-5`, que NO existe — el ID
real lleva fecha (`claude-sonnet-4-5-20250929`). Otro recordatorio de que estos
nombres no se adivinan.

⚠️ Esta tabla ENVEJECE. Es un punto de partida, no una fuente de verdad: la
verificación de deriva (D9, Etapa 7) comprueba que estos IDs sigan existiendo,
y es la que debe cazar cuando dejen de hacerlo.

CÓMO SE ACTIVA EL RAZONAMIENTO — medido, no supuesto (2026-07-21)

  deepseek-v4-pro          razona POR DEFECTO (530 tokens de razonamiento en
                           una pregunta corta). No hay nada que activar.
  gemini-3.1-pro-preview   razona POR DEFECTO (725 tokens). Ojo: fijar
                           `thinkingConfig.thinkingBudget` lo BAJÓ a 627 — es
                           un techo, no un impulso. Se deja sin tocar.
  claude-opus-4-8          NO razona por defecto: thinking_tokens = 0. Hay que
                           pedirlo explícitamente.
  kimi-k3                  sin verificar (cuota agotada).

Para Claude, `thinking.type: "enabled"` NO está soportado en este modelo — la
propia API responde que hay que usar `"adaptive"`. Y `adaptive` no admite
`budget_tokens` ni `effort`: cualquiera de los dos da 400 "Extra inputs are not
permitted". Con `{"type": "adaptive"}` a secas la respuesta pasa a traer un
bloque `thinking` además del `text`, y thinking_tokens sube de 0 a 187.

Que Gemini y DeepSeek razonen solos es cómodo pero frágil: si algún día dejan
de hacerlo, nada fallaría y las respuestas serían peores en silencio. Por eso
la verificación de deriva (D9) mira los contadores.

SOBRE LOS ALIAS
---------------
Se fijan IDs explícitos y no alias tipo `gemini-pro-latest`. Un alias es cómodo
pero puede pasar a apuntar a otra versión sin avisar, y entonces se analiza con
un modelo distinto del que se cree, sin ningún error de por medio. Es uno de los
modos de deriva silenciosa de D9.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class PerfilModelo:
    """Cómo pedirle a un proveedor su mejor esfuerzo."""

    #: ID exacto del modelo. Explícito, nunca un alias.
    modelo: str
    #: Techo de salida. Los modos de razonamiento consumen mucho más que un
    #: chat normal, así que 2048 (el default global) se queda corto.
    max_tokens: int = 8192
    #: Parámetros extra propios del proveedor para activar más razonamiento.
    extra: Dict[str, Any] = field(default_factory=dict)
    #: True si el ID se comprobó contra la API real.
    verificado: bool = False


PERFIL_ALTO: Dict[str, PerfilModelo] = {
    # Razonan por defecto: `extra` vacío no es un olvido, es lo correcto.
    "deepseek": PerfilModelo(modelo="deepseek-v4-pro", max_tokens=8192, verificado=True),
    "gemini": PerfilModelo(modelo="gemini-3.1-pro-preview", max_tokens=8192, verificado=True),
    "moonshot": PerfilModelo(modelo="kimi-k3", max_tokens=8192, verificado=False),
    # Claude hay que pedírselo.
    "claude": PerfilModelo(
        modelo="claude-opus-4-8",
        max_tokens=8192,
        extra={"thinking": {"type": "adaptive"}},
        verificado=True,
    ),
}


def modelo_alto(provider: str) -> Optional[str]:
    """Modelo tope de un proveedor, o None si no hay perfil (p. ej. ollama)."""
    perfil = PERFIL_ALTO.get(provider)
    return perfil.modelo if perfil else None


def perfil(provider: str) -> Optional[PerfilModelo]:
    return PERFIL_ALTO.get(provider)
