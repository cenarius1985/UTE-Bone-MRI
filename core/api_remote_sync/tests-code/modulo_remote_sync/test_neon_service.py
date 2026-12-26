"""Tests del servicio Neon Postgres (pacientes, campos LWW, archivos S3)."""

import pytest


# ── Pacientes ──────────────────────────────────────────────────────────────────

def test_upsert_paciente_inserta(configured, fake_db, paciente_payload):
    from app.services import neon_service

    res = neon_service.upsert_paciente(paciente_payload)
    assert res == {"action": "created", "id": "doc_123"}

    sql, params = fake_db.statements[0]
    assert "INSERT INTO pacientes" in sql
    assert "ON CONFLICT (codigo_estudio) DO UPDATE" in sql
    assert "origen" in sql  # NOT NULL en Neon: 'mri-us' en el INSERT
    assert params[1] == "abc-123"  # params[0] = uuid nuevo; 1ª columna = codigo


def test_upsert_paciente_actualiza(configured, fake_db, paciente_payload):
    from app.services import neon_service

    fake_db.paciente_upsert_return = {"id": "doc_123", "inserted": False}
    res = neon_service.upsert_paciente(paciente_payload)
    assert res["action"] == "updated"


def test_list_y_get_paciente(configured, fake_db):
    from app.services import neon_service

    rows = neon_service.list_pacientes()
    assert isinstance(rows, list) and rows[0]["codigo_estudio"] == "abc-123"
    assert rows[0]["_id"] == "doc_123"  # alias compatibilidad frontend (era doc Convex)

    found = neon_service.get_paciente("abc-123")
    assert found and found["codigo_estudio"] == "abc-123"

    missing = neon_service.get_paciente("no-existe")
    assert missing is None


def test_delete_paciente_borra_archivos_y_s3(configured, fake_db):
    from app.services import neon_service

    fake_db.archivo_s3_keys = ["files/kg123", "paciente-archivos/abc"]
    res = neon_service.delete_paciente("abc-123")
    assert res["deleted"] is True
    # Borra los binarios S3 y las dos tablas (archivos antes que pacientes)
    assert sorted(fake_db.s3_deleted) == ["files/kg123", "paciente-archivos/abc"]
    sqls = [s for s, _ in fake_db.statements]
    assert any(s.startswith("DELETE FROM paciente_archivos WHERE codigo_estudio") for s in sqls)
    assert any(s.startswith("DELETE FROM pacientes") for s in sqls)


# ── Campos dinámicos (LWW por updated_at) ──────────────────────────────────────

def _campo_payload(**over):
    base = {
        "field_key": "frax_score", "label": "FRAX", "tipo_campo": "numero",
        "requerido": False, "orden": 1, "seccion": "otros", "activo": True,
        "es_nucleo": False, "storage": "campos_extra", "origen": "proyecto-informatico",
        "updated_at": "2026-09-19T12:00:00.000Z",
    }
    base.update(over)
    return base


def test_campo_upsert_crea(configured, fake_db):
    from app.services import neon_service

    res = neon_service.campo_upsert(_campo_payload())
    assert res == {"action": "created", "id": "campo_1"}


def test_campo_upsert_lww_skipped_older(configured, fake_db):
    from app.services import neon_service

    # El remoto es MÁS NUEVO → no se pisa (misma semántica que Convex)
    fake_db.campo_existing = [{"id": "campo_1", "updated_at": "2026-09-19T18:00:00.000Z"}]
    res = neon_service.campo_upsert(_campo_payload(updated_at="2026-09-19T12:00:00.000Z"))
    assert res == {"action": "skipped_older", "id": "campo_1"}
    # Solo hizo el SELECT de verificación: ningún INSERT/UPDATE
    assert len(fake_db.statements) == 1


def test_campo_upsert_lww_pisa_si_mas_reciente(configured, fake_db):
    from app.services import neon_service

    fake_db.campo_existing = [{"id": "campo_1", "updated_at": "2026-09-01T00:00:00.000Z"}]
    fake_db.campo_upsert_return = {"id": "campo_1", "inserted": False}
    res = neon_service.campo_upsert(_campo_payload())
    assert res["action"] == "updated"
    sql = fake_db.statements[-1][0]
    assert "ON CONFLICT (field_key) DO UPDATE" in sql


def test_campo_list_y_toggle(configured, fake_db):
    from app.services import neon_service

    rows = neon_service.campo_list(solo_activos=True)
    assert rows[0]["field_key"] == "frax_score" and rows[0]["_id"] == "campo_1"
    sql = fake_db.statements[0][0]
    assert "WHERE activo = TRUE" in sql

    toggled = neon_service.campo_toggle("frax_score")
    assert toggled["activo"] is False


# ── Archivos (S3 pre-firmado + metadata) ───────────────────────────────────────

def test_archivo_upload_url(configured, fake_db):
    from app.services import neon_service

    res = neon_service.archivo_upload_url("abc-123", extension="pdf", content_type="application/pdf")
    assert res["upload_url"].startswith("https://fake-s3.neon.tech/data/paciente-archivos/")
    assert res["storage_key"].startswith("paciente-archivos/") and res["storage_key"].endswith(".pdf")


def test_archivo_registrar_crea(configured, fake_db):
    from app.services import neon_service

    res = neon_service.archivo_registrar({
        "codigo_estudio": "abc-123", "grupo": "mri", "categoria": "otros",
        "tipo": "url", "nombre_original": "x.pdf", "external_url": "https://e.com/x.pdf",
        "storage_key": None, "size_bytes": None,  # None se omite (ausencia ≠ null)
    })
    assert res == {"action": "created", "id": "arch_new"}
    sql, params = fake_db.statements[-1]
    assert sql.startswith("INSERT INTO paciente_archivos")
    assert "external_url" in sql and "storage_key" not in sql.lower().split("values")[0]


def test_archivo_registrar_actualiza_y_borra_binario_viejo(configured, fake_db):
    from app.services import neon_service

    fake_db.archivo_existing = [{"id": "arch_1", "storage_key": "files/kg-viejo"}]
    res = neon_service.archivo_registrar({
        "codigo_estudio": "abc-123", "grupo": "mri", "categoria": "otros",
        "tipo": "upload", "nombre_original": "x.pdf",
        "storage_key": "paciente-archivos/nuevo",
    })
    assert res == {"action": "updated", "id": "arch_1"}
    assert fake_db.s3_deleted == ["files/kg-viejo"]


def test_archivo_list_y_download(configured, fake_db):
    from app.services import neon_service

    rows = neon_service.archivo_list("abc-123", grupo="mri")
    assert rows and rows[0]["tipo"] == "url"
    assert rows[0]["_id"] == "arch_1"  # alias frontend

    # download tipo url → enlace externo
    fake_db.archivo_download_row = {
        "tipo": "url", "external_url": "https://example.com/enlace.pdf", "storage_key": None,
    }
    d = neon_service.archivo_download_url("arch_1")
    assert d["tipo"] == "url" and d["url"] == "https://example.com/enlace.pdf"

    # download tipo upload → URL pre-firmada S3
    fake_db.archivo_download_row = {
        "tipo": "upload", "external_url": None, "storage_key": "paciente-archivos/abc",
    }
    d2 = neon_service.archivo_download_url("arch_1")
    assert d2["tipo"] == "upload" and "?GET" in d2["url"]


def test_archivo_eliminar(configured, fake_db):
    from app.services import neon_service

    res = neon_service.archivo_eliminar("arch_1")
    assert res["deleted"] is True
    assert fake_db.s3_deleted == ["paciente-archivos/abc"]

    fake_db.archivo_delete_return = []
    res2 = neon_service.archivo_eliminar("no-existe")
    assert res2["deleted"] is False


# ── Sin configuración ──────────────────────────────────────────────────────────

def test_sin_configuracion_lanza_error(not_configured):
    from app.services import neon_service

    with pytest.raises(neon_service.RemoteNotConfiguredError):
        neon_service.upsert_paciente({"codigo_estudio": "x"})


def test_archivo_sin_config(not_configured):
    from app.services import neon_service

    with pytest.raises(neon_service.RemoteNotConfiguredError):
        neon_service.archivo_upload_url("abc-123")
