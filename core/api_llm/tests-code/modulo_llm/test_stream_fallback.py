"""
El fallback a local en STREAMING.

EL FALLO QUE ESTO ARREGLA
-------------------------
«Para todos los modelos el último recurso es el local.» El modo no-stream lo
cumplía; el de streaming NO: cuando el proveedor remoto fallaba —por ejemplo, el
400 de temperatura de Moonshot— `run_stream` emitía el error crudo al usuario en
vez de reintentar en local. El pre-análisis usa streaming, así que el fallback
no llegaba a actuar justo donde importa.

LA REGLA QUE NO ES OBVIA
------------------------
El fallback sólo puede actuar **si aún no se ha emitido ni un token**. Reabrir el
stream desde el local es seguro únicamente si el usuario no ha visto texto
todavía. Si ya llegaron tokens y luego el remoto se corta, reiniciar desde el
local duplicaría y mezclaría dos respuestas: un informe corrupto es peor que un
error honesto. Estos tests fijan las dos caras.

Uso:
    pytest tests-code/modulo_llm/test_stream_fallback.py -v
"""

import pytest

from app.schemas.analyze import AnalyzeRequest
from app.services import llm_service
from app.services.providers.base import ProviderError


class _ProvFalla:
    """Remoto que revienta al abrir el stream, ANTES de emitir nada."""
    async def generate_stream(self, **_):
        raise ProviderError("moonshot: HTTP 400 — only 1 is allowed")
        yield  # pragma: no cover  (lo hace generador)


class _ProvFallaTarde:
    """Remoto que emite un token y LUEGO se corta."""
    async def generate_stream(self, **_):
        yield {"response": "medio ", "done": False}
        raise ProviderError("se cortó a media respuesta")


class _ProvVacio:
    """
    Remoto que cierra el stream limpio pero SIN contenido — el caso de kimi-k3
    razonando hasta agotar el presupuesto. No lanza: simplemente no yield-ea
    ninguna respuesta con texto.
    """
    async def generate_stream(self, **_):
        yield {"response": "", "done": True}


class _ProvLocal:
    """Local que responde bien."""
    async def generate_stream(self, **_):
        yield {"response": "análisis ", "done": False}
        yield {"response": "local", "done": False}
        yield {"response": "", "done": True}


async def _correr(monkeypatch, remoto):
    """Ejecuta run_stream con un remoto dado y el local siempre disponible."""
    monkeypatch.setattr(llm_service, "_abrir_proveedor",
                        lambda *a, **k: (remoto, "moonshot", "kimi-k3", None))
    monkeypatch.setattr(llm_service.registry, "get_provider_local",
                        lambda *a, **k: _ProvLocal())
    # Aísla de la contabilidad y la persistencia: no son lo que se prueba aquí.
    async def _noop(*a, **k):
        return None
    monkeypatch.setattr(llm_service.usage_service, "registrar", _noop)

    req = AnalyzeRequest(prompt="hola", persist=False)
    eventos = []
    async for ev in llm_service.run_stream(req, source="frontend"):
        eventos.append(ev)
    return eventos


@pytest.mark.asyncio
async def test_cae_a_local_si_el_remoto_falla_antes_del_primer_token(monkeypatch):
    eventos = await _correr(monkeypatch, _ProvFalla())

    tokens = "".join(d["t"] for nombre, d in eventos if nombre == "token")
    done = [d for nombre, d in eventos if nombre == "done"]
    errores = [d for nombre, d in eventos if nombre == "error"]

    assert tokens == "análisis local", "debió completarse con el modelo local"
    assert not errores, "no debe emitir error: para eso está el fallback"
    assert done, "debe cerrar con 'done'"
    assert done[0]["fallback"] is True
    assert done[0]["fallback_desde"] == "moonshot"
    assert done[0]["provider"] == llm_service.PROVIDER_LOCAL


@pytest.mark.asyncio
async def test_cae_a_local_si_el_remoto_cierra_vacio_sin_lanzar(monkeypatch):
    # El caso que se colaba: kimi razona 90s, cierra el stream limpio (sin
    # excepción) pero sin escribir nada. Antes el análisis se guardaba vacío y
    # el usuario se quedaba en "Esperando primer token...". Ahora cae a local.
    eventos = await _correr(monkeypatch, _ProvVacio())

    tokens = "".join(d["t"] for nombre, d in eventos if nombre == "token")
    done = [d for nombre, d in eventos if nombre == "done"]
    errores = [d for nombre, d in eventos if nombre == "error"]

    assert tokens == "análisis local", "un cierre vacío debe caer a local"
    assert not errores
    assert done and done[0]["fallback"] is True
    assert done[0]["provider"] == llm_service.PROVIDER_LOCAL


@pytest.mark.asyncio
async def test_no_cae_a_local_si_ya_habia_emitido_texto(monkeypatch):
    # Aquí el remoto ya mandó "medio " y luego se corta. Reiniciar en local
    # duplicaría la respuesta, así que se prefiere el error honesto.
    eventos = await _correr(monkeypatch, _ProvFallaTarde())

    tokens = "".join(d["t"] for nombre, d in eventos if nombre == "token")
    errores = [d for nombre, d in eventos if nombre == "error"]

    assert tokens == "medio ", "lo ya emitido se conserva, no se mezcla con local"
    assert errores, "tras ver texto, un corte se reporta como error, no se reinicia"
    assert "análisis local" not in tokens, "el local NO debe entrar a mitad de stream"


@pytest.mark.asyncio
async def test_si_el_remoto_va_bien_no_toca_el_local(monkeypatch):
    eventos = await _correr(monkeypatch, _ProvLocal())  # hace de remoto que sí va

    tokens = "".join(d["t"] for nombre, d in eventos if nombre == "token")
    done = [d for nombre, d in eventos if nombre == "done"]

    assert tokens == "análisis local"
    assert done[0]["fallback"] is False, "sin fallo no hay fallback"
    assert done[0]["provider"] == "moonshot"
