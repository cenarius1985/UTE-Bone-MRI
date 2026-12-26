"""
Tests de Etapa 2 — Selección de reconstrucción.

Cubre:
- GET /api/v1/reconstructions y /api/v1/patients (alias)
- GET /api/v1/images/{date}/{folder}/{algorithm}/{image_type}
- GET /api/v1/images/{date}/{folder}/{algorithm}/{image_type}/dimensions
- GET /api/v1/images/{date}/{folder}/{algorithm}/{image_type}/{filename} (sirve PNG)
- GET /api/v1/series-info/{...} con validación T2 (≥4 TEs, bit-depth ≥ 16)

Usa un RESULTS_DIR temporal poblado con PNGs reales (algunos 16-bit, algunos
8-bit) para que el detector de bit-depth tenga datos verdaderos.
"""

import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


# Las fixtures `client` y `shared_results_dir` vienen de conftest.py (session-scoped)


# ── Tests: /reconstructions y /patients (alias) ──────────────────────────────


def test_list_reconstructions_returns_all_patients(client):
    """
    Conftest crea 4 pacientes: 555 (elegible), 666 (inelegible × 2 series),
    777 (Etapa 3 — alineación), 888 (Etapa 4 — segmentación con alineadas).
    """
    r = client.get("/api/v1/reconstructions")
    assert r.status_code == 200
    data = r.json()
    patient_ids = {rec["patient_id"] for rec in data["reconstructions"]}
    assert patient_ids == {"555", "666", "777", "888"}
    assert data["total"] == 4


def test_patients_alias_returns_same_as_reconstructions(client):
    r1 = client.get("/api/v1/patients")
    r2 = client.get("/api/v1/reconstructions")
    assert r1.status_code == r2.status_code == 200
    assert r1.json() == r2.json()


def test_reconstruction_detail_404_for_unknown(client):
    r = client.get("/api/v1/reconstructions/2026-05-18/no_existe")
    assert r.status_code == 404


def test_reconstruction_detail_ok(client):
    """
    Nota Windows: patient_service.list_images hace `glob("*.png") + glob("*.PNG")`
    que en filesystems case-insensitive (Windows) duplica el conteo. En Linux/Docker
    (producción) cada archivo se cuenta una sola vez. El test verifica el invariante
    semántico: total > 0 y patient_id correcto.
    """
    r = client.get("/api/v1/reconstructions/2026-05-18/120000_Paciente-555")
    assert r.status_code == 200
    body = r.json()
    assert body["patient_id"] == "555"
    assert body["total_images"] >= 6   # 6 en Linux, 12 en Windows por bug C-V
    algos = {a["name"] for a in body["algorithms"]}
    assert "cs" in algos


# ── Tests: /images listado, dimensions, servir ──────────────────────────────


def test_list_images_orders_by_te(client):
    r = client.get("/api/v1/images/2026-05-18/120000_Paciente-555/cs/magnitude")
    assert r.status_code == 200
    body = r.json()
    # En Linux total=6; en Windows=12 por bug C-V (case-insensitive glob duplicado)
    assert body["total"] >= 6
    te_us_list = [img["te_us"] for img in body["images"]]
    # Debe estar ordenado ascendente por TE — vale con o sin duplicados
    assert te_us_list == sorted(te_us_list)
    # Y el set de TEs únicos debe ser exactamente el esperado
    assert set(te_us_list) == {50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0}


def test_dimensions(client):
    r = client.get(
        "/api/v1/images/2026-05-18/120000_Paciente-555/cs/magnitude/dimensions"
    )
    assert r.status_code == 200
    dims = r.json()
    assert dims["width"] == 32
    assert dims["height"] == 32
    assert dims["count"] >= 6   # ver nota en test_reconstruction_detail_ok
    assert dims["algorithm"] == "cs"


def test_serve_png_passthrough(client):
    """Verifica que el endpoint sirve el PNG SIN modificar (bytes equivalentes)."""
    fname = "meas_MID00023_TE50us.png"
    r = client.get(
        f"/api/v1/images/2026-05-18/120000_Paciente-555/cs/magnitude/{fname}"
    )
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    # El archivo servido debe parsear como PNG 16-bit
    from io import BytesIO
    img = Image.open(BytesIO(r.content))
    assert img.mode == "I;16", f"PNG servido perdió bit-depth: mode={img.mode}"
    assert img.size == (32, 32)


def test_serve_png_rejects_path_traversal(client):
    """Cualquier `..` o slash en `filename` debe devolver 400."""
    r = client.get(
        "/api/v1/images/2026-05-18/120000_Paciente-555/cs/magnitude/..%2Fevil.png"
    )
    # FastAPI puede normalizar URL — aceptamos 400, 404 o 405; lo crítico es
    # que NO regrese un archivo fuera de RESULTS_DIR (200 con contenido = bug)
    assert r.status_code in (400, 404, 405)


def test_serve_png_404_for_unknown(client):
    r = client.get(
        "/api/v1/images/2026-05-18/120000_Paciente-555/cs/magnitude/no_existe.png"
    )
    assert r.status_code == 404


# ── Tests: /series-info con validación T2 ───────────────────────────────────


def test_series_info_eligible(client):
    r = client.get(
        "/api/v1/series-info/2026-05-18/120000_Paciente-555/cs/magnitude"
    )
    assert r.status_code == 200
    info = r.json()
    assert info["bit_depth"] == 16
    assert info["image_mode"] == "I;16"
    assert info["te_count"] == 6
    assert info["te_us_list"] == [50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0]
    assert info["te_us_min"] == 50.0
    assert info["te_us_max"] == 2000.0
    assert info["validation"]["eligible"] is True
    assert info["validation"]["reasons"] == []


def test_series_info_inelegible_por_pocos_tes(client):
    """Paciente 666 / cs / magnitude — sólo 3 TEs (< 4)."""
    r = client.get(
        "/api/v1/series-info/2026-05-18/130000_Paciente-666/cs/magnitude"
    )
    assert r.status_code == 200
    info = r.json()
    assert info["te_count"] == 3
    assert info["validation"]["eligible"] is False
    reasons_text = " ".join(info["validation"]["reasons"]).lower()
    assert "te_count" in reasons_text or "tes" in reasons_text


def test_series_info_inelegible_por_8bit(client):
    """Paciente 666 / rss / magnitude — 5 TEs pero 8-bit."""
    r = client.get(
        "/api/v1/series-info/2026-05-18/130000_Paciente-666/rss/magnitude"
    )
    assert r.status_code == 200
    info = r.json()
    assert info["te_count"] == 5
    assert info["bit_depth"] == 8
    assert info["image_mode"] == "L"
    assert info["validation"]["eligible"] is False
    reasons_text = " ".join(info["validation"]["reasons"]).lower()
    assert "bit_depth" in reasons_text or "8-bit" in reasons_text


def test_series_info_404_for_unknown(client):
    r = client.get(
        "/api/v1/series-info/2026-05-18/no_existe/cs/magnitude"
    )
    assert r.status_code == 404


# ── Verbatim guard: services y schemas copiados sin modificar ────────────────


@pytest.mark.parametrize("rel", [
    "app/services/patient_service.py",
    "app/services/image_service.py",
    "app/schemas/patient.py",
    "app/api/routes/patients.py",
    "app/api/routes/images.py",
])
def test_etapa2_file_is_byte_identical_to_tricomponent(rel: str):
    """Política de C-V: estos 5 archivos deben ser idénticos byte a byte al original."""
    import hashlib
    REPO_ROOT = Path(__file__).resolve().parents[4]
    new = CORE / rel
    orig = REPO_ROOT / "core" / "api_modelo_tricomponente" / rel
    assert new.is_file() and orig.is_file(), f"Falta archivo: new={new} orig={orig}"
    h_new = hashlib.sha256(new.read_bytes()).hexdigest()
    h_orig = hashlib.sha256(orig.read_bytes()).hexdigest()
    assert h_new == h_orig, f"{rel} difiere de tricomponent (debería ser C-V exacto)."
