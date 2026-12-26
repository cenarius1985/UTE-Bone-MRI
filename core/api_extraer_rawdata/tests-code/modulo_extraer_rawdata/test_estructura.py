"""
Tests de estructura y arranque del servicio (Etapa 1 + 2).
"""

from pathlib import Path

_CORE = Path(__file__).resolve().parents[2]


def test_archivos_clave_existen():
    for rel in [
        "Dockerfile",
        "requirements.txt",
        "main.py",
        "app/main.py",
        "app/core/config.py",
        "app/schemas/job.py",
        "app/schemas/extraction.py",
        "app/services/extraction.py",
        "science/extraer_rawdata.py",
    ]:
        assert (_CORE / rel).is_file(), f"Falta {rel}"


def test_health_endpoints(client):
    for url in ("/health", "/api/v1/health"):
        r = client.get(url)
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["version"] == "1.0.0"


def test_config_valores():
    from app.core import config
    assert config.PORT == 8005
    assert config.API_PREFIX == "/api/v1"
    assert config.NPY_SUFFIX == "_kspace_data_Python.npy"


def test_schemas_importan():
    from app.schemas.extraction import ExtractRequest
    from app.schemas.job import JobStatus

    req = ExtractRequest(input_path="pac_01", job_name='a/b:c?')
    assert req.job_name == "a_b_c_"          # sanitizado
    assert req.last_measurement_only is True
    assert JobStatus.DONE.value == "done"
