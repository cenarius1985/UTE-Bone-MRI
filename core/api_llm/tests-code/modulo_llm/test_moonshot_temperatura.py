"""
Moonshot rechaza `temperature != 1` en sus modelos de razonamiento.

EL FALLO QUE ESTO ARREGLA
-------------------------
El frontend pide `temperature=0.2` para que el pre-análisis sea lo más
reproducible posible. Contra la API real de Moonshot (2026-07-23):

    HTTP 400 — "invalid temperature: only 1 is allowed for this model"

y el análisis no se generaba. La corrección: un único reintento cuando el 400 es
por la temperatura. Para Moonshot el reintento fija `temperature=1` (no la quita:
el modelo exige exactamente 1). Para el resto de proveedores OpenAI-compat se
quita y el modelo usa la suya.

LO QUE SE DEFIENDE
------------------
- Que un 400 por temperatura NO tumbe el análisis, sino que reintente.
- Que Moonshot reintente con EXACTAMENTE 1, no quitándola.
- Que los modelos que SÍ aceptan 0,2 la conserven (sólo se toca tras el 400).
- Que un 400 por OTRA cosa no dispare el reintento (no enmascarar errores).

Uso:
    pytest tests-code/modulo_llm/test_moonshot_temperatura.py -v
"""

import json

import httpx
import pytest
import respx

from app.services.providers.moonshot import MoonshotProvider
from app.services.providers.deepseek import DeepSeekProvider
from app.services.providers.base import ProviderError


URL = "https://api.moonshot.ai/v1/chat/completions"

_ERROR_TEMP = {
    "error": {
        "message": "invalid temperature: only 1 is allowed for this model",
        "type": "invalid_request_error",
    }
}

_OK = {
    "choices": [{"message": {"content": "análisis"}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    "model": "kimi-k3",
}


def _cuerpos_enviados(route):
    """Los payloads JSON de cada llamada que capturó respx."""
    return [json.loads(call.request.content) for call in route.calls]


@pytest.mark.asyncio
@respx.mock
async def test_reintenta_con_temperatura_1_tras_el_400():
    # Primera respuesta: el 400. Segunda: OK. Es lo que hace la API real.
    route = respx.post(URL).mock(side_effect=[
        httpx.Response(400, json=_ERROR_TEMP),
        httpx.Response(200, json=_OK),
    ])
    prov = MoonshotProvider(api_key="k")

    out = await prov.generate(model="kimi-k3", prompt="hola", temperature=0.2)

    assert out["response"] == "análisis"
    cuerpos = _cuerpos_enviados(route)
    assert len(cuerpos) == 2, "debe haber exactamente un reintento"
    assert cuerpos[0]["temperature"] == 0.2, "el primer intento respeta lo pedido"
    assert cuerpos[1]["temperature"] == 1, "el reintento fija EXACTAMENTE 1"


@pytest.mark.asyncio
@respx.mock
async def test_sin_400_no_reintenta_y_respeta_la_temperatura():
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=_OK))
    prov = MoonshotProvider(api_key="k")

    await prov.generate(model="moonshot-v1-8k", prompt="hola", temperature=0.2)

    cuerpos = _cuerpos_enviados(route)
    assert len(cuerpos) == 1, "sin 400 no hay reintento"
    assert cuerpos[0]["temperature"] == 0.2, "un modelo que la acepta conserva 0,2"


@pytest.mark.asyncio
@respx.mock
async def test_un_400_por_otra_cosa_no_dispara_el_reintento():
    # Un 400 que NO habla de temperatura debe propagarse como error, no
    # enmascararse con un reintento que cambiaría de tema.
    otro_400 = {"error": {"message": "context length exceeded", "type": "invalid_request_error"}}
    route = respx.post(URL).mock(return_value=httpx.Response(400, json=otro_400))
    prov = MoonshotProvider(api_key="k")

    with pytest.raises(ProviderError):
        await prov.generate(model="kimi-k3", prompt="hola", temperature=0.2)
    assert len(route.calls) == 1, "no se reintenta un 400 ajeno a la temperatura"


@pytest.mark.asyncio
@respx.mock
async def test_el_stream_tambien_reintenta():
    # El pre-análisis usa streaming, así que es la ruta que de verdad importa.
    sse = (
        'data: {"choices":[{"delta":{"content":"análisis"}}]}\n\n'
        'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":5}}\n\n'
        'data: [DONE]\n\n'
    )
    route = respx.post(URL).mock(side_effect=[
        httpx.Response(400, json=_ERROR_TEMP),
        httpx.Response(200, text=sse,
                       headers={"content-type": "text/event-stream"}),
    ])
    prov = MoonshotProvider(api_key="k")

    trozos = []
    async for ev in prov.generate_stream(model="kimi-k3", prompt="hola", temperature=0.2):
        if ev.get("response"):
            trozos.append(ev["response"])

    assert "".join(trozos) == "análisis"
    cuerpos = _cuerpos_enviados(route)
    assert len(cuerpos) == 2
    assert cuerpos[0]["stream"] is True and cuerpos[0]["temperature"] == 0.2
    assert cuerpos[1]["temperature"] == 1


@pytest.mark.asyncio
@respx.mock
async def test_el_stream_vacio_por_razonamiento_lanza_no_se_cuelga():
    # Un modelo de razonamiento puede gastar TODO el max_tokens pensando y
    # terminar sin escribir contenido. Antes el stream cerraba en silencio y el
    # usuario se quedaba en "Esperando primer token...". Ahora lanza, para que el
    # llamante (run_stream) caiga a local.
    sse = (
        'data: {"choices":[{"delta":{"reasoning_content":"pensando..."},'
        '"finish_reason":null}]}\n\n'
        'data: {"choices":[{"delta":{},"finish_reason":"length"}],'
        '"usage":{"prompt_tokens":900,"completion_tokens":800}}\n\n'
        'data: [DONE]\n\n'
    )
    respx.post(URL).mock(return_value=httpx.Response(
        200, text=sse, headers={"content-type": "text/event-stream"}))
    prov = MoonshotProvider(api_key="k")

    with pytest.raises(ProviderError, match="max_tokens|sin producir"):
        async for _ in prov.generate_stream(model="kimi-k3", prompt="hola",
                                             temperature=1, max_tokens=800):
            pass


@pytest.mark.asyncio
@respx.mock
async def test_un_stream_con_contenido_no_lanza():
    # Contrapartida: si SÍ hay contenido, no se toca aunque tambien venga
    # reasoning_content antes.
    sse = (
        'data: {"choices":[{"delta":{"reasoning_content":"pienso"}}]}\n\n'
        'data: {"choices":[{"delta":{"content":"respuesta"}}]}\n\n'
        'data: [DONE]\n\n'
    )
    respx.post(URL).mock(return_value=httpx.Response(
        200, text=sse, headers={"content-type": "text/event-stream"}))
    prov = MoonshotProvider(api_key="k")

    trozos = [ev["response"] async for ev in prov.generate_stream(
        model="kimi-k3", prompt="hola", temperature=1) if ev.get("response")]
    assert "".join(trozos) == "respuesta"


@pytest.mark.asyncio
@respx.mock
async def test_el_caso_general_quita_la_temperatura_no_la_fija():
    # Otro proveedor OpenAI-compat (deepseek) usa el comportamiento por defecto:
    # ante un 400 por temperatura, la QUITA en vez de fijarla en 1.
    url = "https://api.deepseek.com/chat/completions"
    route = respx.post(url).mock(side_effect=[
        httpx.Response(400, json=_ERROR_TEMP),
        httpx.Response(200, json=_OK),
    ])
    prov = DeepSeekProvider(api_key="k")

    await prov.generate(model="deepseek-v4", prompt="hola", temperature=0.2)

    cuerpos = _cuerpos_enviados(route)
    assert len(cuerpos) == 2
    assert "temperature" not in cuerpos[1], "el caso general la quita, no la fija"
