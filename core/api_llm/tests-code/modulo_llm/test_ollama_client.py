"""Tests del cliente Ollama (httpx mockeado con respx)."""

import json

import httpx
import pytest
import respx

from app.services import ollama_client
from app.services.ollama_client import OllamaModelError, OllamaUnreachable


OLLAMA = "http://ollama-test:11434"


@pytest.mark.asyncio
@respx.mock
async def test_ping_ok():
    respx.get(f"{OLLAMA}/api/tags").mock(return_value=httpx.Response(200, json={"models": []}))
    assert await ollama_client.ping() is True


@pytest.mark.asyncio
@respx.mock
async def test_ping_unreachable():
    respx.get(f"{OLLAMA}/api/tags").mock(side_effect=httpx.ConnectError("nope"))
    assert await ollama_client.ping() is False


@pytest.mark.asyncio
@respx.mock
async def test_list_models_normalizes_size():
    respx.get(f"{OLLAMA}/api/tags").mock(return_value=httpx.Response(200, json={
        "models": [
            {"name": "qwen2.5:7b-instruct-q4_K_M", "size": int(4.7 * 1024**3), "digest": "abc"},
            {"name": "phi3.5:3.8b-mini-instruct-q4_K_M", "size": int(2.4 * 1024**3)},
        ]
    }))
    out = await ollama_client.list_models()
    assert len(out) == 2
    assert out[0]["size_gb"] == 4.7
    assert out[1]["size_gb"] == 2.4


@pytest.mark.asyncio
@respx.mock
async def test_generate_returns_normalized_dict(sample_ollama_generate_response):
    respx.post(f"{OLLAMA}/api/generate").mock(
        return_value=httpx.Response(200, json=sample_ollama_generate_response),
    )
    out = await ollama_client.generate(model="test-model:latest", prompt="hola")
    assert out["response"] == "Análisis simulado del mapa T2 cortical."
    assert out["tokens_input"] == 120
    assert out["tokens_output"] == 47
    assert out["model"] == "test-model:latest"


@pytest.mark.asyncio
@respx.mock
async def test_generate_404_model_not_found():
    respx.post(f"{OLLAMA}/api/generate").mock(
        return_value=httpx.Response(404, text="model 'foo' not found"),
    )
    with pytest.raises(OllamaModelError):
        await ollama_client.generate(model="foo", prompt="x")


@pytest.mark.asyncio
@respx.mock
async def test_generate_unreachable():
    respx.post(f"{OLLAMA}/api/generate").mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(OllamaUnreachable):
        await ollama_client.generate(model="x", prompt="y")


@pytest.mark.asyncio
@respx.mock
async def test_generate_stream_yields_frames(sample_ollama_stream_frames):
    body = "\n".join(json.dumps(f) for f in sample_ollama_stream_frames) + "\n"
    respx.post(f"{OLLAMA}/api/generate").mock(
        return_value=httpx.Response(200, text=body),
    )
    frames = []
    async for f in ollama_client.generate_stream(model="test-model:latest", prompt="x"):
        frames.append(f)
    assert len(frames) == 5
    assert frames[0]["response"] == "El"
    assert frames[-1]["done"] is True
    assert frames[-1]["eval_count"] == 4
