"""
Tests del pull de definiciones (Etapa 10/14): import_defs con last-write-wins.
Parse mockeado via monkeypatch de _find_doc / httpx / field_key_tiene_datos.
"""

import pytest

from app.schemas.campos_paciente import CampoImportIn
from app.services import campos_paciente_service as svc


class _Resp:
    status_code = 200
    def raise_for_status(self): pass
    def json(self): return {"objectId": "nuevo"}


class _Client:
    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def post(self, *a, **k): return _Resp()
    def put(self, *a, **k): return _Resp()


def _imp(**kw):
    base = dict(field_key="x", label="X", tipo_campo="numero",
                updated_at="2026-07-23T12:00:00Z")
    base.update(kw)
    return CampoImportIn(**base)


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setattr(svc.httpx, "Client", _Client)
    monkeypatch.setattr(svc, "field_key_tiene_datos", lambda fk: False)


def test_crea_si_no_existe(monkeypatch):
    monkeypatch.setattr(svc, "_find_doc", lambda fk: None)
    r = svc.import_defs([_imp()])
    assert r.creados == ["x"] and not r.actualizados


def test_lww_remoto_viejo_omitido(monkeypatch):
    monkeypatch.setattr(svc, "_find_doc", lambda fk: {
        "objectId": "1", "tipo_campo": "numero", "updated_at": "2026-07-23T13:00:00Z"})
    r = svc.import_defs([_imp(updated_at="2026-07-23T12:00:00Z")])
    assert r.omitidos == ["x"]


def test_lww_formatos_mixtos_empate_omitido(monkeypatch):
    monkeypatch.setattr(svc, "_find_doc", lambda fk: {
        "objectId": "1", "tipo_campo": "numero", "updated_at": "2026-07-23T12:00:00+00:00"})
    r = svc.import_defs([_imp(updated_at="2026-07-23T12:00:00Z")])
    assert r.omitidos == ["x"]


def test_remoto_nuevo_actualiza(monkeypatch):
    monkeypatch.setattr(svc, "_find_doc", lambda fk: {
        "objectId": "1", "tipo_campo": "numero", "updated_at": "2026-07-23T10:00:00Z"})
    r = svc.import_defs([_imp()])
    assert r.actualizados == ["x"]


def test_cambio_tipo_sobre_nucleo_conflicto(monkeypatch):
    monkeypatch.setattr(svc, "_find_doc", lambda fk: {
        "objectId": "1", "tipo_campo": "texto", "es_nucleo": True,
        "updated_at": "2026-07-23T10:00:00Z"})
    r = svc.import_defs([_imp()])
    assert len(r.conflictos) == 1 and not r.actualizados


def test_cambio_tipo_con_datos_conflicto(monkeypatch):
    monkeypatch.setattr(svc, "_find_doc", lambda fk: {
        "objectId": "1", "tipo_campo": "texto", "updated_at": "2026-07-23T10:00:00Z"})
    monkeypatch.setattr(svc, "field_key_tiene_datos", lambda fk: True)
    r = svc.import_defs([_imp()])
    assert len(r.conflictos) == 1


def test_tipo_invalido_conflicto(monkeypatch):
    monkeypatch.setattr(svc, "_find_doc", lambda fk: None)
    r = svc.import_defs([_imp(tipo_campo="rarisimo")])
    assert len(r.conflictos) == 1 and not r.creados
