"""Tests de bootstrapping del core api_llm."""

from pathlib import Path

import pytest


CORE = Path(__file__).resolve().parents[2]


REQUIRED_DIRS = [
    "app",
    "app/api",
    "app/api/routes",
    "app/core",
    "app/schemas",
    "app/services",
    "tests-code/modulo_llm",
]


@pytest.mark.parametrize("rel", REQUIRED_DIRS)
def test_directory_exists(rel: str):
    p = CORE / rel
    assert p.is_dir(), f"Carpeta requerida ausente: {p}"


REQUIRED_INIT = [
    "app/__init__.py",
    "app/api/__init__.py",
    "app/api/routes/__init__.py",
    "app/core/__init__.py",
    "app/schemas/__init__.py",
    "app/services/__init__.py",
]


@pytest.mark.parametrize("rel", REQUIRED_INIT)
def test_init_exists(rel: str):
    assert (CORE / rel).is_file()


REQUIRED_FILES = [
    "app/main.py",
    "app/core/config.py",
    "app/core/id_utils.py",
    "app/core/storage.py",
    "app/core/auth.py",
    "app/core/llm_job_manager.py",
    "app/schemas/analyze.py",
    "app/schemas/model_info.py",
    "app/schemas/history.py",
    "app/services/ollama_client.py",
    "app/services/llm_service.py",
    "app/services/parse_service.py",
    "app/services/prompt_templates.py",
    "app/api/routes/health.py",
    "app/api/routes/models.py",
    "app/api/routes/analyze.py",
    "app/api/routes/history.py",
    "main.py",
    "Dockerfile",
    "requirements.txt",
]


@pytest.mark.parametrize("rel", REQUIRED_FILES)
def test_required_file_exists(rel: str):
    assert (CORE / rel).is_file(), f"Archivo requerido ausente: {rel}"


def test_dockerfile_exposes_8004():
    df = (CORE / "Dockerfile").read_text(encoding="utf-8")
    assert "EXPOSE 8004" in df


def test_requirements_has_core_deps():
    req = (CORE / "requirements.txt").read_text(encoding="utf-8")
    for dep in ("fastapi", "uvicorn", "httpx", "pydantic", "aiofiles", "pytz"):
        assert dep in req, f"Falta dependencia: {dep}"


def test_app_creates_without_errors():
    from app.main import create_app
    app = create_app()
    assert app.title.startswith("MRI-US")
    routes = {r.path for r in app.routes}
    # Health en raíz y bajo prefix
    assert "/health" in routes
    assert "/api/v1/health" in routes
    assert "/api/v1/ready" in routes
    assert "/api/v1/models" in routes
    assert "/api/v1/analyze" in routes
    assert "/api/v1/analyze/stream" in routes
    assert "/api/v1/analyze/async" in routes
    assert "/api/v1/analyze/{job_id}" in routes
    assert "/api/v1/history" in routes


def test_id_generator_pattern():
    import re
    from app.core.id_utils import gen_id
    job_id = gen_id("llm")
    assert re.match(r"^llm_\d{8}_\d{6}_[0-9a-f]{6}$", job_id)


def test_storage_rejects_traversal():
    from app.core.storage import is_valid_job_id, build_job_path
    assert not is_valid_job_id("../etc/passwd")
    assert not is_valid_job_id("llm_../foo")
    assert not is_valid_job_id("llm_20260519_120000_aaaaaa/extra")
    assert is_valid_job_id("llm_20260519_120000_abc123")

    import pytest as _pt
    with _pt.raises(ValueError):
        build_job_path("../etc/passwd")
