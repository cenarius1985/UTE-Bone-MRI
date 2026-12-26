import asyncio
import pytest
from app.services import provider_config_service as config, llm_service
from app.services.providers import registry
from app.services.providers.base import ProviderError


def test_no_server(monkeypatch):
    monkeypatch.setattr(registry, "OLLAMA_URL", "")
    with pytest.raises(ProviderError, match="Modelo de IA"):
        registry.get_provider("ollama")


@pytest.mark.parametrize("port", [11434, 1234])
def test_external_server(monkeypatch, port):
    url = f"http://host.docker.internal:{port}/v1"
    monkeypatch.setattr(config, "get_credencial", lambda user, provider: {"api_key": None, "base_url": url})
    assert registry.get_provider("custom", "u").base_url == url


def test_destination_change_cannot_reuse_secret(monkeypatch):
    monkeypatch.setattr(config, "_doc_provider", lambda *args: {"api_key_cifrada": "test", "base_url": "https://old/v1"})
    with pytest.raises(config.ProviderConfigError, match="clave anterior"):
        config.guardar_credencial("u", "custom", api_key=None, base_url="http://host.docker.internal:1234/v1")


def test_no_implicit_retry(monkeypatch):
    class Broken:
        async def generate(self, **kwargs):
            raise ProviderError("Servidor sin conexión")
    monkeypatch.setattr(llm_service, "LLM_MODEL", "")
    monkeypatch.setattr(llm_service, "_abrir_proveedor", lambda *a, **kw: (Broken(), "custom", "test", None))
    monkeypatch.setattr(registry, "get_provider_local", lambda: pytest.fail("Unexpected fallback"))
    with pytest.raises(ProviderError, match="sin conexión"):
        asyncio.run(llm_service._generar_con_fallback(params=None, user_id="u", prompt="test", system=None, gen_params={}))
