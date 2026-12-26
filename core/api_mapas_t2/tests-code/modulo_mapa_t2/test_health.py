"""
Smoke tests del endpoint health (Etapa 1).

Usa fastapi.testclient (no requiere levantar uvicorn) para validar que la
factory FastAPI funciona y los dos endpoints de health responden 200 con
el JSON documentado.
"""

import sys
from pathlib import Path

import pytest


# Asegurar que `app.main` es importable cuando se corre fuera del contenedor
CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from app.main import app

    return TestClient(app)


def test_health_root(client):
    """`GET /health` debe responder 200 + status ok (mismo patrón que tricomponent)."""
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert "service" in data
    assert "version" in data


def test_health_under_api_prefix(client):
    """`GET /api/v1/health` debe responder igual que el root."""
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["version"] == "1.0.0"


def test_docs_available_under_api_prefix(client):
    """OpenAPI debe estar bajo /api/v1/docs y /api/v1/openapi.json."""
    r = client.get("/api/v1/openapi.json")
    assert r.status_code == 200
    spec = r.json()
    assert spec["info"]["title"].startswith("MRI-US")
    assert "Mapas T2" in spec["info"]["title"]


def test_cors_open(client):
    """CORS configurado: preflight permite cualquier origen.

    Con `allow_credentials=True`, FastAPI refleja el Origin del request en lugar
    de devolver "*" — esto es comportamiento correcto del spec CORS. Aceptamos
    ambos: o "*" (sin credentials) o eco del origin (con credentials).
    """
    origin = "http://example.com"
    r = client.options(
        "/api/v1/health",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
        },
    )
    assert r.status_code in (200, 204)
    acao = r.headers.get("access-control-allow-origin")
    assert acao in ("*", origin), (
        f"CORS allow-origin debe ser '*' o el origin del request; got {acao!r}"
    )


def test_only_completed_etapas_exposed(client):
    """
    Gate de etapa: sólo endpoints de las etapas ya implementadas deben aparecer
    en el OpenAPI. Si una ruta de etapa futura se cuela, este test falla.

    Estado actual: TODAS las 10 etapas activas (1-10).
    """
    r = client.get("/api/v1/openapi.json")
    spec = r.json()
    paths = set(spec.get("paths", {}).keys())

    # Todas las etapas implementadas — no quedan rutas prohibidas
    forbidden_prefixes: tuple = ()
    leaks = [p for p in paths if p.startswith(forbidden_prefixes)]
    assert not leaks, (
        f"Endpoints de etapas futuras expuestos prematuramente: {leaks}."
    )
