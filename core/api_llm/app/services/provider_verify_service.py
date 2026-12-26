"""
Verificación de deriva de proveedores — D9 del runbook.

Las APIs de terceros cambian sin avisar: se deprecan IDs de modelo, se renombran
campos, cambia el formato de streaming. Esto responde "¿sigue funcionando todo,
o algo cambió?" sin esperar a que reviente un análisis real.

QUÉ SE BUSCA DE VERDAD
----------------------
No todos los fallos avisan. Un 401 o un 404 rompen el análisis y se ven solos;
esos casi no necesitan test. Lo que hay que cazar son los que degradan EN
SILENCIO, porque el análisis termina bien y el resultado parece correcto:

    · renombran los contadores de tokens   → el costo se registra como 0
    · ignoran el parámetro de razonamiento → el "modo alto" deja de aplicarse
    · un alias apunta a otra versión       → responde otro modelo del que se cree

Por eso existe el estado `degradado`: responde, pero ya no como se espera. Sin
ese estado intermedio, todo lo silencioso saldría como `ok`.

Ya ocurrió durante la Etapa 4, con datos reales: el chunk de `usage` de DeepSeek
venía con `choices`, contra la convención de OpenAI, y el streaming reportaba
tokens None sin ningún error. Esa es exactamente la clase de cosa que esto tiene
que detectar.

REUTILIZA LOS CLIENTES DE providers/
------------------------------------
No reimplementa las llamadas. Si lo hiciera, verificaría un camino distinto del
que se usa en producción, y podría dar `ok` sobre código que nadie ejecuta.

NO ES UN TEST DE tests-code/
----------------------------
Necesita red y credenciales, y gasta dinero. La suite del repo corre sin ninguna
de las tres cosas; mezclarlas la haría fallar en cualquier máquina sin claves.
Es una herramienta de diagnóstico.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from app.core.config import PROVIDER_CUSTOM, PROVIDER_LOCAL
from app.services import provider_config_service as config_svc
from app.services.providers import perfiles, registry
from app.services.providers.base import ProviderAuthError

logger = logging.getLogger(__name__)

#: Prompt trivial y barato: la verificación debe poder correrse a menudo.
PROMPT_SONDA = "Responde unicamente con la palabra OK."
#: Suficiente para que un modelo de razonamiento llegue a responder. Con menos
#: se gasta el presupuesto pensando y devuelve vacío — comprobado en la Etapa 4.
MAX_TOKENS_SONDA = 512

OK, DEGRADADO, ROTO = "ok", "degradado", "roto"


def _check(nombre: str, estado: str, detalle: str = "") -> Dict[str, Any]:
    return {"check": nombre, "estado": estado, "detalle": detalle}


def _peor(estados: List[str]) -> str:
    """`roto` manda sobre `degradado`, y `degradado` sobre `ok`."""
    if ROTO in estados:
        return ROTO
    if DEGRADADO in estados:
        return DEGRADADO
    return OK


async def verificar(provider: str, user_id: Optional[str]) -> Dict[str, Any]:
    """
    Corre las comprobaciones de D9 sobre un proveedor.

    Returns:
        {"provider", "estado", "modelo_probado", "checks": [...], "elapsed_s"}
    """
    t0 = time.perf_counter()
    checks: List[Dict[str, Any]] = []
    perfil = perfiles.perfil(provider)
    modelo = perfil.modelo if perfil else None

    # custom no tiene PERFIL_ALTO: el modelo es el que el usuario tenga
    # activo. Verificar SIN modelo no dice nada útil, así que se pide elegir.
    if provider == PROVIDER_CUSTOM and not modelo:
        try:
            activo = config_svc.get_activo(user_id)
            modelo = activo.get("modelo_activo") or None
        except Exception as exc:
            checks.append(_check("config", ROTO, str(exc)[:200]))
            return _resultado(provider, modelo, checks, t0)
        if not modelo:
            checks.append(_check(
                "config", DEGRADADO,
                "custom sin modelo activo: elegí un modelo en Ajustes antes "
                "de usarlo (los análisis caen al modelo local con aviso).",
            ))
            return _resultado(provider, modelo, checks, t0)

    # ── 1. Auth: ¿se puede abrir el proveedor con la clave guardada? ─────────
    try:
        p = registry.get_provider(provider, user_id)
        checks.append(_check("auth", OK, "credencial disponible"))
    except ProviderAuthError as exc:
        checks.append(_check("auth", ROTO, str(exc)[:200]))
        return _resultado(provider, modelo, checks, t0)
    except Exception as exc:
        checks.append(_check("auth", ROTO, f"no se pudo construir: {exc}"[:200]))
        return _resultado(provider, modelo, checks, t0)

    # El local no tiene perfil alto ni catálogo remoto que validar.
    if provider == PROVIDER_LOCAL:
        try:
            vivo = await p.ping()
            checks.append(_check("ping", OK if vivo else ROTO,
                                 "responde" if vivo else "no responde"))
        except Exception as exc:
            checks.append(_check("ping", ROTO, str(exc)[:200]))
        return _resultado(provider, modelo, checks, t0)

    # ── 2. Catálogo: ¿el modelo de PERFIL_ALTO sigue existiendo? ─────────────
    try:
        disponibles = [m.get("name") for m in await p.list_models()]
        if not modelo:
            checks.append(_check("catalogo", DEGRADADO,
                                 "no hay modelo declarado en PERFIL_ALTO"))
        elif modelo in disponibles:
            checks.append(_check("catalogo", OK, f"{modelo} presente ({len(disponibles)} modelos)"))
        elif provider == PROVIDER_CUSTOM:
            # El modelo de custom lo escribe el usuario: que no aparezca en el
            # catálogo es una SOSPECHA (degradado), no un veredicto — hay
            # backends que listan alias distintos o nada.
            checks.append(_check(
                "catalogo", DEGRADADO,
                f"{modelo} no figura en el catálogo de {len(disponibles)} "
                f"modelos; si el ID es correcto puede funcionar igual.",
            ))
        else:
            checks.append(_check(
                "catalogo", ROTO,
                f"{modelo} YA NO EXISTE en el catálogo. Disponibles: "
                f"{', '.join(str(m) for m in disponibles[:8])}",
            ))
    except Exception as exc:
        if provider == PROVIDER_CUSTOM:
            # Backends locales sin endpoint /models: se puede analizar igual
            # si el modelo escrito a mano es correcto — el round-trip lo dirá.
            checks.append(_check(
                "catalogo", DEGRADADO,
                f"no se pudo listar modelos ({str(exc)[:120]}); los backends "
                f"locales a veces no lo exponen. Se prueba el modelo a mano.",
            ))
        else:
            checks.append(_check("catalogo", ROTO, str(exc)[:200]))

    if not modelo:
        return _resultado(provider, modelo, checks, t0)

    # ── 3. Round-trip: texto donde se espera, tokens reales, modelo correcto ──
    try:
        r = await p.generate(model=modelo, prompt=PROMPT_SONDA, system=None,
                             max_tokens=MAX_TOKENS_SONDA)

        texto = (r.get("response") or "").strip()
        checks.append(_check("respuesta", OK if texto else DEGRADADO,
                             f"{texto[:40]!r}" if texto else
                             "respondió sin texto: puede haber cambiado dónde viene"))

        ti, to = r.get("tokens_input"), r.get("tokens_output")
        if ti is None or to is None:
            # EL CASO QUE JUSTIFICA TODA ESTA ETAPA: no falla, pero el control
            # de costos se quedaría en cero sin que nada avisara.
            checks.append(_check(
                "tokens", DEGRADADO,
                f"contadores ausentes (entrada={ti}, salida={to}). El consumo "
                f"se registraría como cero: puede que hayan renombrado el campo.",
            ))
        elif ti <= 0 or to <= 0:
            checks.append(_check("tokens", DEGRADADO, f"contadores en cero ({ti}/{to})"))
        else:
            checks.append(_check("tokens", OK, f"entrada={ti} salida={to}"))

        devuelto = r.get("model")
        if devuelto and devuelto != modelo:
            # Un alias que pasó a apuntar a otra versión.
            checks.append(_check(
                "modelo", DEGRADADO,
                f"se pidió {modelo} y respondió {devuelto}",
            ))
        else:
            checks.append(_check("modelo", OK, str(devuelto or modelo)))

    except Exception as exc:
        checks.append(_check("respuesta", ROTO, str(exc)[:250]))

    # ── 4. Streaming: ¿llega el primer fragmento con la forma esperada? ──────
    try:
        recibido, tokens_stream = "", False
        async for frame in p.generate_stream(
            model=modelo, prompt=PROMPT_SONDA, system=None,
            max_tokens=MAX_TOKENS_SONDA,
        ):
            recibido += frame.get("response", "") or ""
            if frame.get("tokens_output") is not None:
                tokens_stream = True
        if recibido.strip():
            estado = OK if tokens_stream else DEGRADADO
            detalle = (f"{recibido.strip()[:30]!r}" if tokens_stream else
                       "llega texto pero SIN contadores: el consumo en streaming "
                       "se registraría como cero")
            checks.append(_check("streaming", estado, detalle))
        else:
            checks.append(_check("streaming", DEGRADADO,
                                 "no llegó texto: puede haber cambiado el formato"))
    except Exception as exc:
        checks.append(_check("streaming", ROTO, str(exc)[:250]))

    return _resultado(provider, modelo, checks, t0)


def _resultado(provider, modelo, checks, t0) -> Dict[str, Any]:
    return {
        "provider": provider,
        "modelo_probado": modelo,
        "estado": _peor([c["estado"] for c in checks]),
        "checks": checks,
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }
