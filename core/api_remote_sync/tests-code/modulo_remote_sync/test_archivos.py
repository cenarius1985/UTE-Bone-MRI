"""Tests de archivos remotos (Neon Object Storage + Postgres): servicio + endpoints."""

import pytest


# ── Servicio neon_service.archivo_* ───────────────────────────────────────────

def test_archivo_upload_url(configured, fake_db):
    from app.services import neon_service

    res = neon_service.archivo_upload_url("abc-123", extension="pdf")
    assert res["upload_url"].startswith("https://")
    assert res["storage_key"].startswith("paciente-archivos/")


def test_archivo_registrar_omite_none(configured, fake_db):
    from app.services import neon_service

    res = neon_service.archivo_registrar({
        "codigo_estudio": "abc-123", "grupo": "mri", "categoria": "otros",
        "tipo": "url", "nombre_original": "x.pdf",
        "external_url": "https://e.com/x.pdf",
        "storage_key": None, "size_bytes": None,  # deben omitirse
    })
    assert res["action"] == "created"
    sql, params = fake_db.statements[-1]
    assert sql.startswith("INSERT INTO paciente_archivos")
    assert "storage_key" not in sql and "size_bytes" not in sql
    assert params[-1] == "https://e.com/x.pdf"


def test_archivo_list_y_download(configured, fake_db):
    from app.services import neon_service

    rows = neon_service.archivo_list("abc-123", grupo="mri")
    assert rows and rows[0]["tipo"] == "url"

    fake_db.archivo_download_row = {
        "tipo": "url", "external_url": "https://example.com/enlace.pdf", "storage_key": None,
    }
    d = neon_service.archivo_download_url("arch_1")
    assert d["tipo"] == "url" and d["url"].startswith("https://")


def test_archivo_eliminar(configured, fake_db):
    from app.services import neon_service

    res = neon_service.archivo_eliminar("arch_1")
    assert res["deleted"] is True


def test_archivo_sin_config(not_configured):
    from app.services import neon_service

    with pytest.raises(neon_service.RemoteNotConfiguredError):
        neon_service.archivo_upload_url("abc-123")


# ── Endpoints ─────────────────────────────────────────────────────────────────

def test_post_upload_url(client, configured, fake_db):
    r = client.post(
        "/api/v1/remote/pacientes/abc-123/archivos/upload-url",
        json={"extension": "pdf", "content_type": "application/pdf"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["upload_url"].startswith("https://")
    assert body["storage_key"].startswith("paciente-archivos/")
    assert body["storage_key"].endswith(".pdf")


def test_post_registrar(client, configured, fake_db):
    r = client.post("/api/v1/remote/pacientes/abc-123/archivos", json={
        "grupo": "us", "categoria": "otros", "tipo": "url",
        "nombre_original": "enlace.pdf", "external_url": "https://example.com/enlace.pdf",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is True and body["id"] == "arch_new"
    # codigo viene del path, no del body (se agrega al final del payload)
    sql, params = fake_db.statements[-1]
    assert "abc-123" in params


def test_get_list(client, configured, fake_db):
    r = client.get("/api/v1/remote/pacientes/abc-123/archivos?grupo=mri")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 1 and body["archivos"][0]["tipo"] == "url"


def test_get_download(client, configured, fake_db):
    fake_db.archivo_download_row = {
        "tipo": "url", "external_url": "https://example.com/enlace.pdf", "storage_key": None,
    }
    r = client.get("/api/v1/remote/pacientes/archivos/arch_1/download")
    assert r.status_code == 200
    assert r.json()["tipo"] == "url"


def test_delete(client, configured, fake_db):
    r = client.delete("/api/v1/remote/pacientes/archivos/arch_1")
    assert r.status_code == 200
    assert r.json()["deleted"] is True


def test_registrar_sin_config_422(client, not_configured):
    r = client.post("/api/v1/remote/pacientes/abc-123/archivos", json={
        "grupo": "us", "categoria": "otros", "tipo": "url",
        "nombre_original": "x.pdf", "external_url": "https://e.com/x.pdf",
    })
    assert r.status_code == 422
    assert "no está configurado" in r.json()["detail"].lower()
