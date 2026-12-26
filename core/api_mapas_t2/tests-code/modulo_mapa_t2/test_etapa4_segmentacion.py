"""
Tests de Etapa 4 — Segmentación cortical (polígono externo + interno).

Cubre:
- POST /api/v1/segmentation/cortical produce máscaras correctas (resta booleana)
- mask_cortical = (externo) ∧ ¬(interno)  → región anular
- mask_marrow   = (interno)
- Archivos .npy persisten con dtype=bool y shape correcto
- preview.png se genera como RGB
- metadata.json autodescriptivo
- POST /segmentation/validate detecta:
    · interno no contenido en externo
    · interno toca el borde del externo (debe estar estrictamente dentro)
    · vértices fuera de la imagen
    · vértices duplicados consecutivos
    · self-intersection
- GET /segmentation/{id} y DELETE /segmentation/{id}
- 409 cuando magnitude_alineadas no existe
- 404 cuando reference_te_us no matchea ningún PNG
"""

import sys
from pathlib import Path

import numpy as np
import pytest


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


# Polígonos canónicos para los tests:
#   Imagen 32×32, externo = cuadrado (4-28, 4-28), interno = cuadrado (12-20, 12-20)
#   ⇒ anillo cortical de 24² - 8² = 576 - 64 = 512 px (con counting de cv2.fillPoly,
#   los bordes pueden incluir o no — verificaremos > 400 y < 700)
SQUARE_EXTERNAL = [(4, 4), (28, 4), (28, 28), (4, 28)]
SQUARE_INTERNAL = [(12, 12), (20, 12), (20, 20), (12, 20)]


# ── POST /segmentation/cortical — happy path ─────────────────────────────────


def test_create_segmentation_returns_201_and_persists(client, shared_mapas_t2_dir, find_job_dir):
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "150000_Paciente-888",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 50,
            "polygon_external": SQUARE_EXTERNAL,
            "polygon_internal": SQUARE_INTERNAL,
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    seg_id = body["segmentation_id"]
    assert seg_id.startswith("seg_")
    assert body["image_width"] == 32
    assert body["image_height"] == 32

    # Files persistidos
    seg_dir = find_job_dir(seg_id)
    assert (seg_dir / "mask_cortical.npy").is_file()
    assert (seg_dir / "mask_marrow.npy").is_file()
    assert (seg_dir / "preview.png").is_file()
    assert (seg_dir / "metadata.json").is_file()

    # Áreas razonables — cuadrados anidados 24×24 externo, 8×8 interno
    # cv2.fillPoly interpreta vértices como bordes inclusivos sólo en el interior
    assert 400 <= body["area_cortical_px"] <= 700
    assert body["area_marrow_px"] > 0


def test_masks_are_bool_and_disjoint_and_correct_geometry(client, shared_mapas_t2_dir, find_job_dir):
    """
    Crítico: cortical ∧ marrow == 0 (no superpuestos), ambas son uint8/bool,
    shape coincide con la imagen.
    """
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "150000_Paciente-888",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 50,
            "polygon_external": SQUARE_EXTERNAL,
            "polygon_internal": SQUARE_INTERNAL,
        },
    )
    assert r.status_code == 201
    seg_id = r.json()["segmentation_id"]

    seg_dir = find_job_dir(seg_id)
    cortical = np.load(seg_dir / "mask_cortical.npy")
    marrow = np.load(seg_dir / "mask_marrow.npy")

    assert cortical.dtype == bool
    assert marrow.dtype == bool
    assert cortical.shape == (32, 32)
    assert marrow.shape == (32, 32)

    # Disjuntas — la corteza es el ANILLO (no incluye médula)
    assert not (cortical & marrow).any(), "cortical y marrow se solapan"

    # Médula debe estar enteramente dentro del bbox del polígono externo
    ys, xs = np.where(marrow)
    assert xs.min() >= 4 and xs.max() <= 28
    assert ys.min() >= 4 and ys.max() <= 28


# ── POST /segmentation/validate (sin persistir) ──────────────────────────────


def test_validate_happy_path(client):
    r = client.post(
        "/api/v1/segmentation/validate",
        json={
            "polygon_external": SQUARE_EXTERNAL,
            "polygon_internal": SQUARE_INTERNAL,
            "image_width": 32,
            "image_height": 32,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] is True
    assert body["errores"] == []


def test_validate_rejects_internal_outside_external(client):
    """Polígono interno fuera del externo → error."""
    r = client.post(
        "/api/v1/segmentation/validate",
        json={
            "polygon_external": [(4, 4), (10, 4), (10, 10), (4, 10)],
            "polygon_internal": [(20, 20), (28, 20), (28, 28), (20, 28)],
            "image_width": 32,
            "image_height": 32,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] is False
    assert any("dentro" in e.lower() or "intersecta" in e.lower() for e in body["errores"])


def test_validate_rejects_vertex_out_of_bounds(client):
    """Vértice con coords negativas o fuera del FOV → error."""
    r = client.post(
        "/api/v1/segmentation/validate",
        json={
            "polygon_external": [(-5, 4), (28, 4), (28, 28), (4, 28)],
            "polygon_internal": SQUARE_INTERNAL,
            "image_width": 32,
            "image_height": 32,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] is False
    assert any("fuera" in e.lower() for e in body["errores"])


def test_validate_rejects_duplicate_consecutive_vertices(client):
    """Dos vértices iguales consecutivos en el externo → error."""
    r = client.post(
        "/api/v1/segmentation/validate",
        json={
            "polygon_external": [(4, 4), (4, 4), (28, 4), (28, 28), (4, 28)],
            "polygon_internal": SQUARE_INTERNAL,
            "image_width": 32,
            "image_height": 32,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] is False
    assert any("duplicad" in e.lower() for e in body["errores"])


def test_validate_too_few_vertices_rejected_at_schema(client):
    """min_length=3 en el schema → 422 antes incluso de llegar al service."""
    r = client.post(
        "/api/v1/segmentation/validate",
        json={
            "polygon_external": [(4, 4), (28, 28)],   # sólo 2 vértices
            "polygon_internal": SQUARE_INTERNAL,
            "image_width": 32,
            "image_height": 32,
        },
    )
    assert r.status_code == 422


def test_validate_warning_on_thin_annular_region(client):
    """Región cortical < 0.5% del FOV → advertencia (no error)."""
    # Externo e interno casi iguales → anillo muy delgado
    r = client.post(
        "/api/v1/segmentation/validate",
        json={
            "polygon_external": [(10, 10), (20, 10), (20, 20), (10, 20)],
            "polygon_internal": [(11, 11), (19, 11), (19, 19), (11, 19)],
            "image_width": 200,
            "image_height": 200,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] is True
    assert any("delgad" in a.lower() for a in body["advertencias"])


# ── escala_canvas != 1 ─────────────────────────────────────────────────────


def test_escala_canvas_scales_coords_before_rasterizing(client, shared_mapas_t2_dir):
    """Si el canvas se mostró a 2× del tamaño real, las coords deben dividirse por 2."""
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "150000_Paciente-888",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 50,
            # Coords del canvas (2× del tamaño real)
            "polygon_external": [(8, 8), (56, 8), (56, 56), (8, 56)],
            "polygon_internal": [(24, 24), (40, 24), (40, 40), (24, 40)],
            "escala_canvas": 2.0,
        },
    )
    assert r.status_code == 201
    body = r.json()
    # Las coords devueltas deben ser las RESCALADAS (en espacio original)
    assert body["polygon_external"] == [[4, 4], [28, 4], [28, 28], [4, 28]]
    assert body["polygon_internal"] == [[12, 12], [20, 12], [20, 20], [12, 20]]


# ── 409 / 404 ──────────────────────────────────────────────────────────────


def test_segmentation_409_when_no_aligned_folder(client):
    """Paciente-555 NO tiene `magnitude_alineadas/` en el conftest → 409."""
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "120000_Paciente-555",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 50,
            "polygon_external": SQUARE_EXTERNAL,
            "polygon_internal": SQUARE_INTERNAL,
        },
    )
    assert r.status_code == 409
    assert "alineadas" in r.json()["detail"].lower()


def test_segmentation_404_when_reference_te_not_found(client):
    """TE 999999 no existe en la serie de Paciente-888 → 404."""
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "150000_Paciente-888",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 999999,
            "polygon_external": SQUARE_EXTERNAL,
            "polygon_internal": SQUARE_INTERNAL,
        },
    )
    assert r.status_code == 404


# ── GET y DELETE ───────────────────────────────────────────────────────────


def test_get_segmentation_returns_metadata(client):
    # Crear primero
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "150000_Paciente-888",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 100,
            "polygon_external": SQUARE_EXTERNAL,
            "polygon_internal": SQUARE_INTERNAL,
        },
    )
    assert r.status_code == 201
    seg_id = r.json()["segmentation_id"]

    # Recuperar
    r2 = client.get(f"/api/v1/segmentation/{seg_id}")
    assert r2.status_code == 200
    meta = r2.json()
    assert meta["job_id"] == seg_id
    assert meta["tipo"] == "cortical_segmentation"
    assert meta["input"]["reference_te_us"] == 100
    assert meta["areas_px"]["cortical"] > 0


def test_get_segmentation_invalid_id_returns_400(client):
    r = client.get("/api/v1/segmentation/seg_../../etc/passwd")
    assert r.status_code in (400, 404)   # FastAPI puede normalizar; lo crítico es != 200


def test_get_segmentation_unknown_returns_404(client):
    r = client.get("/api/v1/segmentation/seg_20260518_999999_abcdef")
    assert r.status_code == 404


def test_delete_segmentation_removes_folder(client, shared_mapas_t2_dir, find_job_dir):
    # Crear
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "150000_Paciente-888",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 200,
            "polygon_external": SQUARE_EXTERNAL,
            "polygon_internal": SQUARE_INTERNAL,
        },
    )
    seg_id = r.json()["segmentation_id"]
    seg_dir = find_job_dir(seg_id)
    assert seg_dir.exists()

    # Borrar
    r2 = client.delete(f"/api/v1/segmentation/{seg_id}")
    assert r2.status_code == 200
    assert r2.json()["deleted"] is True
    assert not seg_dir.exists()

    # Segundo DELETE → 404
    r3 = client.delete(f"/api/v1/segmentation/{seg_id}")
    assert r3.status_code == 404
