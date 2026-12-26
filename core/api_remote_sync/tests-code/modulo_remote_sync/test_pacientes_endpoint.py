"""Tests de los endpoints de pacientes remotos (Neon Postgres)."""


def test_post_paciente_ok(client, configured, fake_db, paciente_payload):
    r = client.post("/api/v1/remote/pacientes", json=paciente_payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is True
    assert body["action"] == "created"
    assert body["id"] == "doc_123"


def test_post_paciente_validacion(client, configured):
    # codigo_estudio vacío → 422 de validación Pydantic (min_length=1)
    r = client.post("/api/v1/remote/pacientes", json={"codigo_estudio": ""})
    assert r.status_code == 422


def test_post_sin_configuracion_422(client, not_configured, paciente_payload):
    r = client.post("/api/v1/remote/pacientes", json=paciente_payload)
    assert r.status_code == 422
    assert "no está configurado" in r.json()["detail"].lower()


def test_list_pacientes_remotos(client, configured, fake_db):
    r = client.get("/api/v1/remote/pacientes")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 1
    assert body["pacientes"][0]["codigo_estudio"] == "abc-123"


def test_get_paciente_remoto(client, configured, fake_db):
    r = client.get("/api/v1/remote/pacientes/abc-123")
    assert r.status_code == 200
    assert r.json()["codigo_estudio"] == "abc-123"

    r404 = client.get("/api/v1/remote/pacientes/no-existe")
    assert r404.status_code == 404


def test_delete_paciente_remoto(client, configured, fake_db):
    r = client.delete("/api/v1/remote/pacientes/abc-123")
    assert r.status_code == 200
    assert r.json()["success"] is True
