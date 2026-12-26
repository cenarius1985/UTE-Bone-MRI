"""
Fixtures para tests de api_remote_sync (era Convex → hoy Neon Postgres).

- Env vars a nivel de módulo (antes de importar app.core.config).
- `psycopg`/`boto3` NO se importan nunca: los tests monkeypatlean
  `neon_service._connect` con un FakeConn cuyo cursor enruta SQL canónico
  y registra cada statement para inspección, y las helpers S3
  (_s3_presign_put/_s3_presign_get/_s3_delete) por fakes que graban.
"""

import os
import sys
from pathlib import Path

import pytest

# Core importable
_CORE = Path(__file__).resolve().parents[2]
if str(_CORE) not in sys.path:
    sys.path.insert(0, str(_CORE))

# Env a nivel de módulo
os.environ["REMOTE_CONFIG_SECRET"] = "test-secret-123"
os.environ["PARSE_APP_ID"] = "test-app"
os.environ["PARSE_MASTER_KEY"] = "test-master"
# Sin fallback por entorno: la config la ponen los fixtures.
os.environ.pop("NEON_DATABASE_URL", None)


# ── Falso driver Postgres ───────────────────────────────────────────────────────

class FakeStore:
    """Enruta SQL por sustrato canónico y devuelve respuestas editables."""

    def __init__(self):
        self.statements = []  # [(sql, params)]
        self.dsn = None
        # Respuestas configurables desde cada test
        self.pacientes_rows = [
            {"id": "doc_123", "codigo_estudio": "abc-123", "edad": 30, "sexo": "M"},
        ]
        self.paciente_upsert_return = {"id": "doc_123", "inserted": True}
        self.paciente_delete_return = [{"id": "doc_123"}]
        self.archivo_s3_keys = []  # storage_keys a devolver en delete_paciente
        self.campos_rows = [
            {"id": "campo_1", "field_key": "frax_score", "orden": 1, "activo": True},
        ]
        self.campo_existing = []  # [{"id": ..., "updated_at": ...}] o []
        self.campo_upsert_return = {"id": "campo_1", "inserted": True}
        self.campo_toggle_return = {"id": "campo_1", "field_key": "frax_score", "activo": False}
        self.archivos_rows = [
            {"id": "arch_1", "codigo_estudio": "abc-123", "grupo": "mri",
             "categoria": "otros", "tipo": "url", "nombre_original": "enlace.pdf",
             "external_url": "https://example.com/enlace.pdf", "storage_key": None},
        ]
        self.archivo_existing = []  # fila del SELECT id, storage_key (registrar)
        self.archivo_insert_return = [{"id": "arch_new"}]
        self.archivo_download_row = None  # {"tipo": ..., "external_url": ..., "storage_key": ...}
        self.archivo_delete_return = [{"storage_key": "paciente-archivos/abc"}]
        self.s3_deleted = []

    def route(self, sql, params):
        s = sql.strip()
        self.statements.append((s, params))

        # test_connection
        if s == "SELECT 1":
            return [{"?column?": 1}]

        # ── pacientes ────────────────────────────────────────────────────────
        if "SELECT storage_key FROM paciente_archivos" in s:
            return [{"storage_key": k} for k in self.archivo_s3_keys]
        if s.startswith("DELETE FROM paciente_archivos WHERE codigo_estudio"):
            return []
        if s.startswith("DELETE FROM pacientes"):
            return self.paciente_delete_return
        if s.startswith("INSERT INTO pacientes"):
            return [self.paciente_upsert_return]
        if "FROM pacientes WHERE codigo_estudio = %s" in s:
            cod = params[0]
            return [r for r in self.pacientes_rows if r["codigo_estudio"] == cod]
        if s.startswith("SELECT * FROM pacientes"):
            return self.pacientes_rows

        # ── campos ───────────────────────────────────────────────────────────
        if "SELECT id, updated_at FROM campos_paciente" in s:
            return self.campo_existing
        if s.startswith("INSERT INTO campos_paciente"):
            return [self.campo_upsert_return]
        if s.startswith("UPDATE campos_paciente"):
            return [self.campo_toggle_return]
        if s.startswith("SELECT * FROM campos_paciente"):
            return self.campos_rows

        # ── archivos ─────────────────────────────────────────────────────────
        if "SELECT id, storage_key FROM paciente_archivos" in s:
            return self.archivo_existing
        if s.startswith("DELETE FROM paciente_archivos WHERE id"):
            return self.archivo_delete_return
        if s.startswith("INSERT INTO paciente_archivos"):
            return self.archivo_insert_return
        if s.startswith("UPDATE paciente_archivos"):
            return [{"id": "arch_1"}]
        if "SELECT tipo, external_url, storage_key FROM paciente_archivos" in s:
            return [self.archivo_download_row] if self.archivo_download_row else []
        if s.startswith("SELECT * FROM paciente_archivos"):
            return self.archivos_rows

        raise AssertionError(f"SQL sin ruta en FakeStore: {s[:80]!r}")


class FakeCursor:
    def __init__(self, store):
        self._store = store

    def execute(self, sql, params=None):
        self._result = self._store.route(sql, params)

    def fetchone(self):
        return self._result[0] if self._result else None

    def fetchall(self):
        return self._result

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConn:
    def __init__(self, store):
        self._store = store

    def cursor(self, row_factory=None):
        return FakeCursor(self._store)

    def commit(self):
        pass

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# ── Fixtures ────────────────────────────────────────────────────────────────────

@pytest.fixture
def fake_db(monkeypatch):
    """Inyecta el driver falso + helpers S3 falsos en neon_service."""
    from app.services import neon_service

    store = FakeStore()

    def fake_connect(dsn):
        store.dsn = dsn
        return FakeConn(store)

    monkeypatch.setattr(neon_service, "_connect", fake_connect)
    monkeypatch.setattr(
        neon_service, "_s3_presign_put",
        lambda key, content_type, expires=600: f"https://fake-s3.neon.tech/data/{key}?PUT",
    )
    monkeypatch.setattr(
        neon_service, "_s3_presign_get",
        lambda key, expires=3600: f"https://fake-s3.neon.tech/data/{key}?GET",
    )
    monkeypatch.setattr(neon_service, "_s3_delete", lambda key: store.s3_deleted.append(key))
    return store


@pytest.fixture
def configured(monkeypatch):
    """Simula que hay configuración remota válida (sin tocar Parse)."""
    from app.services import config_service
    monkeypatch.setattr(
        config_service, "get_connection",
        lambda: ("postgresql://user:pass@fake.neon.tech/neondb", "fake.neon.tech/neondb"),
    )


@pytest.fixture
def not_configured(monkeypatch):
    from app.services import config_service
    monkeypatch.setattr(config_service, "get_connection", lambda: (None, None))


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import create_app
    return TestClient(create_app())


@pytest.fixture
def paciente_payload():
    return {
        "codigo_estudio": "abc-123",
        "sitio_anatomico": "Tibia",
        "sexo": "M",
        "edad": 30,
        "peso_kg": 70.0,
        "talla_cm": 175.0,
        "imc": 22.9,
        "nivel_deporte": "Moderado",
        "dias_ejercicio_semana": 3,
        "horas_ejercicio_dia": 1.0,
        "condicion_riesgo": ["Ninguna"],
        "toma_farmaco": False,
        "fecha_adquisicion": "2026-05-30",
    }
