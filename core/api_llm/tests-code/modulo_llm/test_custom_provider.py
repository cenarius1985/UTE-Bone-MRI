"""
Tests del proveedor personalizado (OpenAI-compatible) — PRD de ampliación.

Cubren: registro en la lista de proveedores, validación de base_url, clave
opcional con placeholder, la llamada real (mockeada con respx), el paso del
base_url guardado a los constructores, y las reglas de activación.
"""

from __future__ import annotations

import pytest
import respx
from httpx import Response

from app.core.config import PROVIDERS_SOPORTADOS
from app.services.providers import registry
from app.services.providers.base import ProviderError
from app.services.providers.custom import CustomProvider


BASE = "http://localhost:8080/v1"


# ── Construcción ────────────────────────────────────────────────────────────


def test_custom_en_soportados_y_disponibles():
    assert "custom" in PROVIDERS_SOPORTADOS
    assert "custom" in registry.proveedores_disponibles()


def test_sin_base_url_rechaza_con_mensaje_claro():
    with pytest.raises(ProviderError, match="base_url"):
        CustomProvider(None)
    with pytest.raises(ProviderError, match="base_url"):
        CustomProvider("sk-algo", "   ")


def test_base_url_se_normaliza_sin_barra_final():
    p = CustomProvider(None, f"{BASE}/")
    assert p.base_url == BASE


def test_clave_opcional_usa_placeholder():
    """Sin clave (backend local) el header viaja con un valor ignorable."""
    p = CustomProvider(None, BASE)
    assert p._api_key == "custom-sin-clave"
    assert CustomProvider("sk-real", BASE)._api_key == "sk-real"


# ── Llamada real (mockeada) ─────────────────────────────────────────────────


@pytest.mark.asyncio
@respx.mock
async def test_generate_contra_endpoint_openai_compat():
    respx.post(f"{BASE}/chat/completions").mock(
        return_value=Response(200, json={
            "choices": [{"message": {"content": "Pre-análisis OK"},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 25, "completion_tokens": 9},
            "model": "mi-modelo",
        })
    )
    p = CustomProvider(None, BASE)
    r = await p.generate(model="mi-modelo", prompt="Hola", system=None,
                         temperature=0.2, max_tokens=100)
    assert r["response"] == "Pre-análisis OK"
    assert r["tokens_input"] == 25
    assert r["tokens_output"] == 9
    # El Authorization viaja con el placeholder, no rompe al backend local.
    auth = respx.calls.last.request.headers["Authorization"]
    assert auth == "Bearer custom-sin-clave"


@pytest.mark.asyncio
@respx.mock
async def test_list_models_de_la_url_guardada():
    respx.get(f"{BASE}/models").mock(
        return_value=Response(200, json={
            "data": [{"id": "ternary-bonsai-2-27b"}, {"id": "qwen3:8b"}],
        })
    )
    p = CustomProvider("sk-x", BASE)
    modelos = [m["name"] for m in await p.list_models()]
    assert modelos == ["ternary-bonsai-2-27b", "qwen3:8b"]


# ── Registry: el base_url guardado llega al constructor ─────────────────────


def test_get_provider_custom_pasa_credencial_guardada(monkeypatch):
    monkeypatch.setattr(
        registry.config_svc, "get_credencial",
        lambda user_id, provider: {
            "api_key": None, "base_url": "http://vllm:8001/v1",
        },
    )
    p = registry.get_provider("custom", "usuario-1")
    assert isinstance(p, CustomProvider)
    assert p.base_url == "http://vllm:8001/v1"
    assert p._api_key == "custom-sin-clave"  # sin clave: placeholder


def test_get_provider_remoto_fijo_recibe_base_url_guardado(monkeypatch):
    """Re-apuntar deepseek a un proxy propio sin dejar de ser deepseek."""
    monkeypatch.setattr(
        registry.config_svc, "get_credencial",
        lambda user_id, provider: {
            "api_key": "sk-deep", "base_url": "http://mi-proxy:9000",
        },
    )
    p = registry.get_provider("deepseek", None)
    assert p.name == "deepseek"
    assert p.base_url == "http://mi-proxy:9000"


def test_get_provider_remoto_sin_key_sigue_fallando(monkeypatch):
    monkeypatch.setattr(
        registry.config_svc, "get_credencial",
        lambda user_id, provider: {"api_key": None, "base_url": None},
    )
    with pytest.raises(Exception, match="API key"):
        registry.get_provider("gemini", None)


# ── Configuración: activar custom ───────────────────────────────────────────


def test_set_activo_custom_sin_base_url_rechaza(monkeypatch):
    from app.services import provider_config_service as svc
    monkeypatch.setattr(
        svc, "get_credencial",
        lambda user_id, provider: {"api_key": None, "base_url": None},
    )
    with pytest.raises(svc.ProviderConfigError, match="base_url"):
        svc.set_activo("usuario-1", "custom", "mi-modelo")


def test_set_activo_custom_con_base_url_pasa(monkeypatch):
    from app.services import provider_config_service as svc
    monkeypatch.setattr(
        svc, "get_credencial",
        lambda user_id, provider: {
            "api_key": None, "base_url": "http://llama:8080/v1",
        },
    )
    guardado = {}
    monkeypatch.setattr(svc, "_upsert", lambda clase, where, body: guardado.update(body))
    monkeypatch.setattr(svc, "get_activo", lambda user_id: {
        "provider_activo": "custom", "modelo_activo": "mi-modelo",
        "modo": "remoto", "configurado": True,
    })
    r = svc.set_activo("usuario-1", "custom", "mi-modelo")
    assert r["provider_activo"] == "custom"
    assert guardado["modo"] == "remoto"


def test_guardar_credencial_valida_esquema_de_url(monkeypatch):
    from app.services import provider_config_service as svc
    monkeypatch.setattr(svc, "_upsert", lambda clase, where, body: None)
    monkeypatch.setattr(
        svc, "_doc_provider", lambda user_id, provider: None,
    )
    with pytest.raises(svc.ProviderConfigError, match="http"):
        svc.guardar_credencial("u1", "custom", "sk-x", base_url="vllm:8000")
