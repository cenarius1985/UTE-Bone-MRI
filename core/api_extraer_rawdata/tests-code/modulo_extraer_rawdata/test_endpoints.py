"""
Tests de la capa HTTP (Etapa 3): flujo async POST /extract → polling → resultados.

Se procesa una adquisición VD/VE sintética.
"""

import os
import time


def _wait_for_job(client, job_id: str, timeout_s: float = 180.0) -> dict:
    """Hace polling de GET /jobs/{id} hasta done/error o timeout."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = client.get(f"/api/v1/jobs/{job_id}")
        assert r.status_code == 200
        body = r.json()
        if body["status"] in ("done", "error"):
            return body
        time.sleep(0.05)
    raise AssertionError(f"El job {job_id} no terminó en {timeout_s}s")


def test_data_folders_ok(client):
    r = client.get("/api/v1/data/folders")
    assert r.status_code == 200
    body = r.json()
    assert "folders" in body
    assert "data_dir" in body


def test_job_inexistente_404(client):
    r = client.get("/api/v1/jobs/no-existe")
    assert r.status_code == 404


def test_extract_flujo_completo(client, sample_data_dir):
    # 1. Lanzar extracción
    r = client.post(
        "/api/v1/extract",
        json={"input_path": sample_data_dir, "job_name": "pac_endpoint"},
    )
    assert r.status_code == 202
    launched = r.json()
    job_id = launched["job_id"]
    # El worker puede tomar el job antes de serializar la respuesta (proceso asíncrono).
    assert launched["status"] in ("queued", "running")
    assert launched["output_path"].endswith("_pac_endpoint")

    # 2. Polling hasta done
    final = _wait_for_job(client, job_id)
    assert final["status"] == "done"
    assert final["progress"] == 100
    assert final["n_extracted"] == 1
    assert final["n_failed"] == 0

    # 3. Derivar date / extraction_id desde output_path
    output_path = final["output_path"].replace("\\", "/")
    parts = output_path.split("/")
    extraction_id = parts[-1]
    date = parts[-2]

    # 4. GET /results lista la extracción
    r = client.get("/api/v1/results")
    assert r.status_code == 200
    ids = [e["extraction_id"] for e in r.json()]
    assert extraction_id in ids

    # 5. Detalle de la extracción
    r = client.get(f"/api/v1/results/{date}/{extraction_id}")
    assert r.status_code == 200
    detail = r.json()
    assert len(detail["files"]) == 1
    assert detail["backend"] == os.getenv("RAWDATA_BACKEND", "cpu")
    assert detail["files"][0]["channel_ids"] == list(range(16))
    assert detail["files"][0]["shape"] == [8, 16, 10]

    # 6. metadata.json vía /files
    r = client.get(f"/api/v1/files/{date}/{extraction_id}/metadata")
    assert r.status_code == 200
    assert r.json()["status"] == "done"

    # 7. Descargar el .npy generado
    npy_name = detail["files"][0]["output_file"]
    r = client.get(f"/api/v1/files/{date}/{extraction_id}/{npy_name}")
    assert r.status_code == 200
    assert len(r.content) > 0


def test_extract_carpeta_inexistente_termina_en_error(client):
    r = client.post(
        "/api/v1/extract",
        json={"input_path": "/data/no/existe", "job_name": "fallo"},
    )
    assert r.status_code == 202
    final = _wait_for_job(client, r.json()["job_id"])
    assert final["status"] == "error"
    assert final["error_msg"]


def test_files_directory_traversal_bloqueado(client):
    # Intento de path traversal → 400 (o 404), nunca 200 con contenido externo.
    r = client.get("/api/v1/files/2026-05-30/..%2f..%2f..%2fetc/passwd")
    assert r.status_code in (400, 404)
