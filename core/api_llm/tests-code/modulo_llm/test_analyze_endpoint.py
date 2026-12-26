"""Tests E2E del endpoint POST /api/v1/analyze (sync, async, stream)."""

import json

import httpx
import pytest
import respx


OLLAMA = "http://ollama-test:11434"


def test_health_endpoint_works(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert "service" in body


def test_analyze_requires_x_source_header(client):
    r = client.post("/api/v1/analyze", json={"prompt": "Hola"})
    assert r.status_code == 422   # Header faltante


def test_analyze_rejects_invalid_x_source(client):
    r = client.post(
        "/api/v1/analyze",
        headers={"X-Source": "hacker"},
        json={"prompt": "Hola"},
    )
    assert r.status_code == 400
    assert "X-Source" in r.json()["detail"]


@respx.mock
def test_analyze_sync_happy_path(client, sample_ollama_generate_response):
    respx.post(f"{OLLAMA}/api/generate").mock(
        return_value=httpx.Response(200, json=sample_ollama_generate_response),
    )
    r = client.post(
        "/api/v1/analyze",
        headers={"X-Source": "core:mapas-t2"},
        json={
            "prompt": "Analizá este T2 cortical",
            "context": {"consumer_ref": "t2_20260519_120000_abc123"},
            "params": {"temperature": 0.2, "max_tokens": 400},
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["response"] == "Análisis simulado del mapa T2 cortical."
    assert body["tokens_input"] == 120
    assert body["tokens_output"] == 47
    assert body["job_id"].startswith("llm_")
    assert body["persisted"] is True


@respx.mock
def test_analyze_persists_on_disk(client, sample_ollama_generate_response):
    import os
    from pathlib import Path
    respx.post(f"{OLLAMA}/api/generate").mock(
        return_value=httpx.Response(200, json=sample_ollama_generate_response),
    )
    r = client.post(
        "/api/v1/analyze",
        headers={"X-Source": "script"},
        json={"prompt": "X", "persist": True},
    )
    assert r.status_code == 200
    job_id = r.json()["job_id"]
    job_dir = Path(os.environ["LLM_ANALYSIS_DIR"]) / job_id
    assert job_dir.is_dir()
    assert (job_dir / "prompt.txt").is_file()
    assert (job_dir / "response.txt").is_file()
    assert (job_dir / "metadata.json").is_file()
    meta = json.loads((job_dir / "metadata.json").read_text(encoding="utf-8"))
    assert meta["source"] == "script"
    assert meta["status"] == "completed"


@respx.mock
def test_analyze_persist_false_skips_disk(client, sample_ollama_generate_response):
    import os
    from pathlib import Path
    respx.post(f"{OLLAMA}/api/generate").mock(
        return_value=httpx.Response(200, json=sample_ollama_generate_response),
    )
    r = client.post(
        "/api/v1/analyze",
        headers={"X-Source": "script"},
        json={"prompt": "Y", "persist": False},
    )
    assert r.status_code == 200
    job_id = r.json()["job_id"]
    job_dir = Path(os.environ["LLM_ANALYSIS_DIR"]) / job_id
    assert not job_dir.exists()
    assert r.json()["persisted"] is False


# NOTA sobre X-Source en este fichero
# -----------------------------------
# Estos tests usaban "frontend" y pasaron a "script" al introducirse la
# identidad por usuario (D7): un llamante "frontend" DEBE identificarse con su
# sesion de Parse, porque las credenciales de proveedor son por usuario, y sin
# cabecera recibe 401.
#
# No estan probando identidad sino el mapeo de errores de Ollama y el streaming,
# asi que se usa "script", que se resuelve como SISTEMA y no necesita Parse. Eso
# los mantiene hermeticos. La regla nueva se prueba aparte, en
# test_frontend_sin_sesion_es_401.

@respx.mock
def test_analyze_returns_503_when_ollama_down(client):
    respx.post(f"{OLLAMA}/api/generate").mock(side_effect=httpx.ConnectError("down"))
    r = client.post(
        "/api/v1/analyze",
        headers={"X-Source": "script"},
        json={"prompt": "x"},
    )
    assert r.status_code == 503


@respx.mock
def test_analyze_returns_404_when_model_missing(client):
    respx.post(f"{OLLAMA}/api/generate").mock(
        return_value=httpx.Response(404, text="model not found"),
    )
    r = client.post(
        "/api/v1/analyze",
        headers={"X-Source": "script"},
        json={"prompt": "x"},
    )
    assert r.status_code == 404


@respx.mock
def test_analyze_stream_emits_sse_events(client, sample_ollama_stream_frames):
    body = "\n".join(json.dumps(f) for f in sample_ollama_stream_frames) + "\n"
    respx.post(f"{OLLAMA}/api/generate").mock(
        return_value=httpx.Response(200, text=body),
    )
    with client.stream(
        "POST", "/api/v1/analyze/stream",
        headers={"X-Source": "script"},
        json={"prompt": "X"},
    ) as r:
        assert r.status_code == 200
        text = "".join(chunk for chunk in r.iter_text())

    # Verifica que vienen eventos token y un done
    assert "event: token" in text
    assert "event: done" in text
    assert '"t": "El"' in text


@respx.mock
def test_analyze_async_returns_202_and_polls(client, sample_ollama_generate_response):
    respx.post(f"{OLLAMA}/api/generate").mock(
        return_value=httpx.Response(200, json=sample_ollama_generate_response),
    )
    r = client.post(
        "/api/v1/analyze/async",
        headers={"X-Source": "core:tricomponent"},
        json={"prompt": "X", "persist": False},
    )
    assert r.status_code == 202
    body = r.json()
    assert body["job_id"].startswith("llm_")
    assert body["poll_url"] == f"/api/v1/analyze/{body['job_id']}"

    # Poll
    r2 = client.get(body["poll_url"])
    assert r2.status_code == 200
    assert r2.json()["status"] in ("RUNNING", "COMPLETED", "PENDING")


def test_get_unknown_job_404(client):
    r = client.get("/api/v1/analyze/llm_20260519_000000_000000")
    assert r.status_code == 404


def test_get_invalid_job_id_400(client):
    r = client.get("/api/v1/analyze/foo-bar")
    assert r.status_code == 400


@respx.mock
def test_delete_removes_disk_and_memory(client, sample_ollama_generate_response):
    import os
    from pathlib import Path
    respx.post(f"{OLLAMA}/api/generate").mock(
        return_value=httpx.Response(200, json=sample_ollama_generate_response),
    )
    r = client.post(
        "/api/v1/analyze",
        headers={"X-Source": "script"},
        json={"prompt": "X"},
    )
    job_id = r.json()["job_id"]
    job_dir = Path(os.environ["LLM_ANALYSIS_DIR"]) / job_id
    assert job_dir.is_dir()

    r2 = client.delete(f"/api/v1/analyze/{job_id}")
    assert r2.status_code == 204
    assert not job_dir.exists()


def test_history_empty_returns_empty_page(client):
    r = client.get("/api/v1/history?source=does-not-exist")
    assert r.status_code == 200
    assert r.json()["items"] == []


# ── PUT /analyze/{job_id}/response — edición humana ──────────────────────────


@respx.mock
def test_put_response_marks_edited(client, sample_ollama_generate_response):
    """Genera un análisis, lo edita vía PUT, verifica que metadata refleja edited."""
    import os, json
    from pathlib import Path
    respx.post(f"{OLLAMA}/api/generate").mock(
        return_value=httpx.Response(200, json=sample_ollama_generate_response),
    )
    # 1. Generar
    r = client.post(
        "/api/v1/analyze",
        headers={"X-Source": "script"},
        json={"prompt": "X"},
    )
    assert r.status_code == 200
    job_id = r.json()["job_id"]

    # 2. Editar
    r2 = client.put(
        f"/api/v1/analyze/{job_id}/response",
        json={"response": "Texto corregido por humano.", "edited_by": "test", "note": "fix alucinación"},
    )
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["edited"] is True
    assert body["response"] == "Texto corregido por humano."
    assert body["edited_by"] == "test"

    # 3. Disco refleja el cambio
    job_dir = Path(os.environ["LLM_ANALYSIS_DIR"]) / job_id
    assert (job_dir / "response.txt").read_text(encoding="utf-8") == "Texto corregido por humano."
    meta = json.loads((job_dir / "metadata.json").read_text(encoding="utf-8"))
    assert meta["edited"] is True
    assert meta["edited_by"] == "test"
    assert meta["edit_note"] == "fix alucinación"

    # 4. GET /analyze/{id} ahora trae edited + response actualizado
    r3 = client.get(f"/api/v1/analyze/{job_id}")
    assert r3.status_code == 200
    j = r3.json()
    assert j["edited"] is True
    assert j["response"] == "Texto corregido por humano."


def test_put_response_rejects_invalid_job_id(client):
    r = client.put(
        "/api/v1/analyze/not-a-real-id/response",
        json={"response": "x"},
    )
    assert r.status_code == 400


def test_put_response_404_when_job_missing(client):
    r = client.put(
        "/api/v1/analyze/llm_20260519_000000_aaaaaa/response",
        json={"response": "x"},
    )
    assert r.status_code == 404


def test_put_response_rejects_empty(client):
    r = client.put(
        "/api/v1/analyze/llm_20260519_000000_aaaaaa/response",
        json={"response": "   "},   # whitespace-only
    )
    assert r.status_code == 422   # Pydantic validation


def test_frontend_sin_sesion_es_401(client):
    """
    Un llamante 'frontend' sin sesion de Parse no puede analizar.

    No es una restriccion cosmetica: las API keys de los proveedores son POR
    USUARIO, asi que sin saber quien llama no hay forma de elegir la credencial
    correcta. Antes de la identidad esto devolvia 200 usando siempre el modelo
    local.
    """
    r = client.post(
        "/api/v1/analyze",
        headers={"X-Source": "frontend"},
        json={"prompt": "x"},
    )
    assert r.status_code == 401
    assert "X-Parse-Session-Token" in r.json()["detail"]
