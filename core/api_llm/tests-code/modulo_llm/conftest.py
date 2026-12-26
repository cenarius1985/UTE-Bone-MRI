"""
Fixtures comunes para tests del core api_llm.

Antes de importar la app modificamos las env vars críticas para apuntar
LLM_ANALYSIS_DIR a un tmp_path por sesión — así los tests no escriben en
el volumen real del contenedor.
"""

import os
import sys
import tempfile
from pathlib import Path

import pytest

# Asegurar que el core es importable cuando pytest se corre desde la raíz del repo
_CORE = Path(__file__).resolve().parents[2]
if str(_CORE) not in sys.path:
    sys.path.insert(0, str(_CORE))

# IMPORTANTE: las env vars se setean a NIVEL DE MÓDULO (no en fixture).
# Las fixtures autouse corren DESPUÉS de la colección de tests, y a esa altura
# `app.core.config` ya capturó los defaults — los tests fallarían porque
# `OLLAMA_URL` apuntaría a `http://ollama:11434` en vez del mock.
_TMPDIR = tempfile.mkdtemp(prefix="llm_analysis_test_")
os.environ["LLM_ANALYSIS_DIR"] = _TMPDIR
os.environ["OLLAMA_URL"] = "http://ollama-test:11434"
os.environ["LLM_MODEL"] = "test-model:latest"
os.environ["PARSE_APP_ID"] = ""
os.environ["PARSE_MASTER_KEY"] = ""
os.environ["LLM_INTERNAL_API_KEY"] = ""


@pytest.fixture
def client():
    """TestClient de FastAPI con las env vars ya parcheadas."""
    from fastapi.testclient import TestClient
    from app.main import create_app
    app = create_app()
    return TestClient(app)


@pytest.fixture
def sample_ollama_generate_response():
    """Respuesta típica de Ollama /api/generate non-streaming."""
    return {
        "model": "test-model:latest",
        "created_at": "2026-05-19T18:00:00Z",
        "response": "Análisis simulado del mapa T2 cortical.",
        "done": True,
        "done_reason": "stop",
        "total_duration": 8_500_000_000,
        "prompt_eval_count": 120,
        "eval_count": 47,
    }


@pytest.fixture
def sample_ollama_stream_frames():
    """Lista de frames NDJSON tal como los emite Ollama en streaming."""
    return [
        {"model": "test-model:latest", "response": "El", "done": False},
        {"model": "test-model:latest", "response": " mapa", "done": False},
        {"model": "test-model:latest", "response": " T2", "done": False},
        {"model": "test-model:latest", "response": ".", "done": False},
        {
            "model": "test-model:latest",
            "response": "",
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 120,
            "eval_count": 4,
        },
    ]
