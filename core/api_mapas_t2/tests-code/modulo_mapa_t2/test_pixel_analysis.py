"""
Tests de la feature "selección por decaimiento rápido" — Etapa 3.

Análisis T2* pixel-wise sobre una máscara ARBITRARIA (POST /api/v1/pixel-analysis).
Reutiliza el fixture sintético Paciente-999 (magnitude_alineadas con decaimiento
mono-exponencial T2_true ≈ 800 µs) y valida:

- 202 + pixel_analysis_id con prefijo "px_"
- Job COMPLETED, persiste pixel_table.npy (N,5) + anatomy.npy + metadata.json
- La mediana de T2 en la tabla recupera 800 µs con ±20%
- Formato de máscara "coords" y "polygons"
- Máscara vacía → FAILED
- magnitude_alineadas ausente → FAILED
- id inexistente → 404 ; máscara inválida → 422
"""

import sys
import time
from pathlib import Path

import numpy as np
import pytest


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


# Polígonos para Paciente-999 (imagen 16×16) — mismo anillo que test de Etapa 5
EXT_999 = [[2, 2], [14, 2], [14, 14], [2, 14]]
INT_999 = [[7, 7], [9, 7], [9, 9], [7, 9]]


def _wait_completed(client, pid: str, timeout_s: float = 60.0):
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        r = client.get(f"/api/v1/pixel-analysis/{pid}")
        assert r.status_code == 200
        last = r.json()
        if last["status"] in ("COMPLETED", "FAILED"):
            return last
        time.sleep(0.1)
    pytest.fail(f"Job {pid} no completó en {timeout_s}s. Último estado: {last}")


def _launch_999(client, mask: dict):
    return client.post(
        "/api/v1/pixel-analysis",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "mask": mask,
            "modelo": "mono",
            "threshold_snr": 3.0,
        },
    )


# ── Happy path ───────────────────────────────────────────────────────────────


def test_launch_returns_202_with_px_prefix(client):
    r = _launch_999(client, {
        "format": "polygons",
        "polygon_external": EXT_999,
        "polygon_internal": INT_999,
    })
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["pixel_analysis_id"].startswith("px_")
    assert body["poll_url"].endswith(body["pixel_analysis_id"])


def test_pipeline_completes_persists_table_and_recovers_t2(client, find_job_dir):
    r = _launch_999(client, {
        "format": "polygons",
        "polygon_external": EXT_999,
        "polygon_internal": INT_999,
    })
    pid = r.json()["pixel_analysis_id"]
    final = _wait_completed(client, pid)
    assert final["status"] == "COMPLETED", final

    assert final["n_pixels_total"] > 0
    assert final["n_pixels_mask"] > final["n_pixels_total"] - 1  # mask ⊇ convergidos
    assert final["pixel_table_url"].endswith(f"/{pid}/pixel_table.npy")

    # T2 mediana ≈ 800 µs ± 20%
    assert 640.0 <= final["t2_median_us"] <= 960.0, final

    out_dir = find_job_dir(pid)
    for f in ("pixel_table.npy", "anatomy.npy", "metadata.json", "fiable_map.npy"):
        assert (out_dir / f).is_file(), f"Falta {f}"

    table = np.load(out_dir / "pixel_table.npy")
    assert table.ndim == 2 and table.shape[1] == 5  # x, y, T2_us, T2_std_us, R2
    assert table.shape[0] == final["n_pixels_total"]
    # Coordenadas dentro de la imagen 16×16
    assert table[:, 0].max() < 16 and table[:, 1].max() < 16
    # T2 en un rango físico razonable
    assert np.all(table[:, 2] > 0)


def test_coords_mask_format(client):
    coords = [[3, 3], [4, 4], [12, 12], [5, 10]]  # todos in-bounds y distintos
    r = _launch_999(client, {"format": "coords", "coords": coords})
    pid = r.json()["pixel_analysis_id"]
    final = _wait_completed(client, pid)
    assert final["status"] == "COMPLETED", final
    assert final["n_pixels_mask"] == 4
    assert final["n_pixels_total"] > 0


# ── Errores ──────────────────────────────────────────────────────────────────


def test_empty_mask_fails(client):
    """Coords fuera de la imagen → máscara vacía → FAILED."""
    r = _launch_999(client, {"format": "coords", "coords": [[100, 100], [200, 5]]})
    assert r.status_code == 202
    final = _wait_completed(client, r.json()["pixel_analysis_id"])
    assert final["status"] == "FAILED"
    assert "píxel" in final["error"].lower() or "pixel" in final["error"].lower()


def test_no_aligned_folder_uses_raw(client):
    """Sin alineadas el análisis de píxeles debe declarar que leyó las crudas."""
    r = client.post(
        "/api/v1/pixel-analysis",
        json={
            "date": "2026-05-18",
            "folder": "120000_Paciente-555",
            "algorithm": "cs",
            "image_type": "magnitude",
            "mask": {"format": "coords", "coords": [[16, 16], [17, 17]]},
            "modelo": "mono",
        },
    )
    assert r.status_code == 202
    final = _wait_completed(client, r.json()["pixel_analysis_id"])
    assert final["status"] == "COMPLETED"
    assert final["usar_alineadas_efectivo"] is False


def test_unknown_id_returns_404(client):
    r = client.get("/api/v1/pixel-analysis/px_20260518_999999_aaaaaa")
    assert r.status_code == 404


def test_invalid_mask_returns_422(client):
    """format='polygons' sin polygon_external → 422 (validador del schema)."""
    r = _launch_999(client, {"format": "polygons"})
    assert r.status_code == 422


# ── Selección por percentil (Etapa 4) ─────────────────────────────────────────


@pytest.fixture(scope="module")
def px_999(client):
    """Un análisis pixel-wise COMPLETED reutilizable para los tests de /select."""
    r = _launch_999(client, {
        "format": "polygons",
        "polygon_external": EXT_999,
        "polygon_internal": INT_999,
    })
    pid = r.json()["pixel_analysis_id"]
    final = _wait_completed(client, pid)
    assert final["status"] == "COMPLETED", final
    return pid, final["n_pixels_total"]


def test_select_default_20pct_and_overlay(client, px_999, find_job_dir):
    from PIL import Image

    pid, n_total = px_999
    r = client.get(f"/api/v1/pixel-analysis/{pid}/select")  # default percentile=20
    assert r.status_code == 200, r.text
    body = r.json()

    assert body["percentile"] == 20.0
    assert body["order"] == "asc"
    assert body["n_total"] == n_total
    # n_selected ≈ ceil(20% del total)
    import math
    assert body["n_selected"] == min(max(1, math.ceil(n_total * 0.20)), n_total)
    assert len(body["pixels"]) == body["n_selected"]
    assert body["threshold_t2_us"] is not None

    # Overlay generado y RGB
    assert body["overlay_url"].endswith(f"/{pid}/select_p20_overlay.png")
    overlay_path = find_job_dir(pid) / "select_p20_overlay.png"
    assert overlay_path.is_file()
    with Image.open(overlay_path) as img:
        assert img.mode == "RGB"


def test_select_asc_is_sorted_by_t2(client, px_999):
    pid, _ = px_999
    r = client.get(f"/api/v1/pixel-analysis/{pid}/select?percentile=50")
    body = r.json()
    t2s = [p["t2_us"] for p in body["pixels"]]
    assert t2s == sorted(t2s), "asc debe entregar los píxeles ordenados por T2"
    # Todos los seleccionados por debajo (o igual) del umbral
    assert all(t <= body["threshold_t2_us"] + 1e-6 for t in t2s)


def test_select_100pct_returns_all(client, px_999):
    pid, n_total = px_999
    r = client.get(f"/api/v1/pixel-analysis/{pid}/select?percentile=100")
    body = r.json()
    assert body["n_selected"] == n_total


def test_select_desc_picks_slowest(client, px_999):
    pid, _ = px_999
    asc = client.get(f"/api/v1/pixel-analysis/{pid}/select?percentile=10&order=asc").json()
    desc = client.get(f"/api/v1/pixel-analysis/{pid}/select?percentile=10&order=desc").json()
    # El umbral asc (más rápidos) no puede superar al de desc (más lentos)
    assert asc["threshold_t2_us"] <= desc["pixels"][0]["t2_us"] + 1e-6


def test_select_invalid_percentile_422(client, px_999):
    pid, _ = px_999
    assert client.get(f"/api/v1/pixel-analysis/{pid}/select?percentile=0").status_code == 422
    assert client.get(f"/api/v1/pixel-analysis/{pid}/select?percentile=150").status_code == 422


def test_select_unknown_id_404(client):
    r = client.get("/api/v1/pixel-analysis/px_20260518_999999_aaaaaa/select?percentile=20")
    assert r.status_code == 404


# ── DELETE (Etapa 10) ─────────────────────────────────────────────────────────


def test_delete_removes_job_and_dir(client, find_job_dir):
    r = _launch_999(client, {
        "format": "polygons",
        "polygon_external": EXT_999,
        "polygon_internal": INT_999,
    })
    pid = r.json()["pixel_analysis_id"]
    _wait_completed(client, pid)
    out_dir = find_job_dir(pid)
    assert out_dir is not None and out_dir.exists()

    d = client.delete(f"/api/v1/pixel-analysis/{pid}")
    assert d.status_code == 200, d.text
    body = d.json()
    assert body["disk_deleted"] is True
    assert body["job_removed"] is True
    assert not out_dir.exists()

    # Ya no existe → GET 404
    assert client.get(f"/api/v1/pixel-analysis/{pid}").status_code == 404


def test_delete_unknown_id_404(client):
    r = client.delete("/api/v1/pixel-analysis/px_20260518_999999_aaaaaa")
    assert r.status_code == 404


def test_delete_invalid_id_400(client):
    r = client.delete("/api/v1/pixel-analysis/not-a-valid-id")
    assert r.status_code == 400
