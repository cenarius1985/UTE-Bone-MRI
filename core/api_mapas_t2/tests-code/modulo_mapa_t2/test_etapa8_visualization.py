"""
Tests de Etapa 8 — Overlay regenerable + stats + comparison + export Excel.

Cubre:
- GET /t2-map/{id}/stats devuelve mean/median/percentiles + histograma
- POST /t2-map/{id}/overlay regenera in-place con vmin/vmax custom
- POST /t2-map/{id}/overlay maneja colormap distinto (magma) y alpha custom
- GET /t2-map/comparison con 3 IDs retorna tabla comparativa
- GET /t2-map/{id}/export-excel devuelve .xlsx multi-hoja válido
- Validación de id (anti path-traversal)
- 404 / 400 según corresponda
"""

import io
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from openpyxl import load_workbook
from PIL import Image


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


# Reusamos los polígonos y phantom de Etapa 5 (Paciente-999)
SEG_EXT = [(2, 2), (14, 2), (14, 14), (2, 14)]
SEG_INT = [(7, 7), (9, 7), (9, 9), (7, 9)]


# ── Fixture: un t2_map_id COMPLETED listo para visualizar ───────────────────


@pytest.fixture(scope="module")
def t2_map_id_completed(client):
    """Crea seg + lanza job T2 (Etapa 5) y espera COMPLETED."""
    r_seg = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 50,
            "polygon_external": SEG_EXT,
            "polygon_internal": SEG_INT,
        },
    )
    seg_id = r_seg.json()["segmentation_id"]

    r_t2 = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_id,
            "modelo": "mono",
            "threshold_snr": 3.0,
        },
    )
    job_id = r_t2.json()["job_id"]

    deadline = time.time() + 30
    while time.time() < deadline:
        r = client.get(f"/api/v1/t2-map/{job_id}")
        if r.json()["status"] == "COMPLETED":
            break
        time.sleep(0.1)
    return job_id


# ── /t2-map/{id}/stats ──────────────────────────────────────────────────────


def test_stats_returns_valid_distribution(client, t2_map_id_completed):
    r = client.get(f"/api/v1/t2-map/{t2_map_id_completed}/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["t2_map_id"] == t2_map_id_completed
    assert body["n_pixels_fitted"] > 0
    # T2_true = 800 µs → mediana debe estar cerca
    assert 640.0 <= body["t2_median_us"] <= 960.0
    # Percentiles ordenados
    p05, p25, p75, p95 = body["t2_p05_us"], body["t2_p25_us"], body["t2_p75_us"], body["t2_p95_us"]
    assert p05 <= p25 <= p75 <= p95
    # Histograma
    h = body["histogram"]
    assert len(h["bins_us"]) == len(h["counts"]) + 1   # bins = N+1 edges
    assert sum(h["counts"]) == body["n_pixels_fitted"]


def test_stats_with_custom_hist_bins(client, t2_map_id_completed):
    r = client.get(
        f"/api/v1/t2-map/{t2_map_id_completed}/stats",
        params={"hist_bins": 20},
    )
    assert r.status_code == 200
    assert len(r.json()["histogram"]["counts"]) == 20


@pytest.mark.parametrize("hist_bins", [10, 250])
def test_stats_rejects_hist_bins_out_of_range(client, t2_map_id_completed, hist_bins):
    """hist_bins debe estar en [16, 200]."""
    r = client.get(
        f"/api/v1/t2-map/{t2_map_id_completed}/stats",
        params={"hist_bins": hist_bins},
    )
    assert r.status_code == 422


def test_stats_404_for_unknown_id(client):
    r = client.get("/api/v1/t2-map/t2_20260518_999999_aaaaaa/stats")
    assert r.status_code == 404


def test_stats_400_for_invalid_id_format(client):
    """Anti path-traversal — IDs que no cumplen el patrón deben rechazarse."""
    r = client.get("/api/v1/t2-map/not-a-valid-id/stats")
    assert r.status_code == 400


# ── POST /t2-map/{id}/overlay ───────────────────────────────────────────────


def test_overlay_regenerate_default_params(client, t2_map_id_completed, shared_mapas_t2_dir, find_job_dir):
    """POST sin body usa percentiles 5-95 automáticos."""
    r = client.post(f"/api/v1/t2-map/{t2_map_id_completed}/overlay", json={})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["overlay_url"].endswith("T2_overlay.png")
    assert body["colorbar_url"].endswith("T2_colorbar.png")
    assert body["params"]["colormap"] == "viridis"
    assert body["params"]["alpha"] == 0.65
    assert body["params"]["vmin_us"] is not None
    assert body["params"]["vmax_us"] > body["params"]["vmin_us"]

    # Archivos generados
    job_dir = find_job_dir(t2_map_id_completed)
    assert (job_dir / "T2_overlay.png").is_file()
    assert (job_dir / "T2_colorbar.png").is_file()
    with Image.open(job_dir / "T2_overlay.png") as img:
        assert img.mode == "RGB"


def test_overlay_with_custom_vmin_vmax_and_colormap(client, t2_map_id_completed):
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/overlay",
        json={
            "vmin_us": 500.0,
            "vmax_us": 1200.0,
            "colormap": "magma",
            "alpha": 0.8,
        },
    )
    assert r.status_code == 200
    p = r.json()["params"]
    assert p["vmin_us"] == 500.0
    assert p["vmax_us"] == 1200.0
    assert p["colormap"] == "magma"
    assert p["alpha"] == 0.8


def test_overlay_rejects_invalid_colormap(client, t2_map_id_completed):
    """colormap está restringido por Pydantic Literal — 422."""
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/overlay",
        json={"colormap": "no_existe"},
    )
    assert r.status_code == 422


def test_overlay_rejects_vmax_le_vmin(client, t2_map_id_completed):
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/overlay",
        json={"vmin_us": 1000.0, "vmax_us": 500.0},
    )
    assert r.status_code == 400


def test_overlay_404_for_unknown_id(client):
    r = client.post(
        "/api/v1/t2-map/t2_20260518_999999_aaaaaa/overlay",
        json={},
    )
    assert r.status_code == 404


# ── GET /t2-map/comparison ──────────────────────────────────────────────────


def test_comparison_with_only_total(client, t2_map_id_completed):
    """Pasar sólo t2_id (los otros 2 quedan None) — ok."""
    r = client.get(
        "/api/v1/t2-map/comparison",
        params={"t2_id": t2_map_id_completed},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["t2_id"] == t2_map_id_completed
    assert body["t2_water_id"] is None
    assert body["t2_fat_id"] is None
    # Una fila por métrica; cada una con campo "total" presente
    by_metric = {row["metrica"]: row for row in body["rows"]}
    assert "t2_median_us" in by_metric
    assert by_metric["t2_median_us"]["total"] is not None
    assert by_metric["t2_median_us"]["water"] is None


def test_comparison_requires_at_least_one_id(client):
    r = client.get("/api/v1/t2-map/comparison")
    assert r.status_code == 400


def test_comparison_404_for_unknown_id(client):
    r = client.get(
        "/api/v1/t2-map/comparison",
        params={"t2_id": "t2_20260518_999999_aaaaaa"},
    )
    assert r.status_code == 404


# ── GET /t2-map/{id}/export-excel ───────────────────────────────────────────


def test_export_excel_returns_valid_multi_sheet_workbook(client, t2_map_id_completed):
    from app.core.identidad import nombre_archivo

    r = client.get(f"/api/v1/t2-map/{t2_map_id_completed}/export-excel")
    assert r.status_code == 200
    assert "spreadsheetml" in r.headers["content-type"]
    # El nombre lleva el id del análisis y el del sujeto de prueba (Paciente-999).
    esperado = nombre_archivo(t2_map_id_completed, "999", "xlsx")
    assert f'filename="{esperado}"' in r.headers.get("content-disposition", "")

    wb = load_workbook(io.BytesIO(r.content))
    # Las cuatro hojas originales siguen ahí; el libro ahora trae además las de
    # datos cruzados (distribución, percentiles, píxeles de la sesión…).
    assert {"Resumen", "T2_pixels", "Histograma", "Mask", "Diccionario"} <= set(wb.sheetnames)

    # Hoja Resumen contiene t2_map_id
    resumen = wb["Resumen"]
    valores = {row[0].value: row[1].value for row in resumen.iter_rows(min_row=2, max_col=2)}
    assert valores.get("t2_map_id") == t2_map_id_completed
    assert "t2_median_us" in valores

    # Hoja T2_pixels tiene >0 filas (header + datos) y las columnas de
    # trazabilidad al R2* de origen (vacías en un mapa sin separación).
    pixels = wb["T2_pixels"]
    n_data_rows = pixels.max_row - 1
    assert n_data_rows > 0
    cabecera = [c.value for c in pixels[1]]
    assert {"t2_map_id", "id_sujeto", "x", "y", "T2_us", "R2s_origen_s_inv", "dif_T2_vs_origen_pct"} <= set(cabecera)

    # Hoja Histograma tiene bins
    hist = wb["Histograma"]
    assert hist.max_row > 1  # header + ≥1 bin


def test_export_excel_404_for_unknown_id(client):
    r = client.get("/api/v1/t2-map/t2_20260518_999999_aaaaaa/export-excel")
    assert r.status_code == 404


# ── Path safety ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("bad_id", [
    "../etc/passwd",
    "t2_../bad",
    "t2_20260518_000000_abcdef.exe",
])
def test_visualization_endpoints_reject_path_traversal(client, bad_id):
    """Todos los endpoints de Etapa 8 deben rechazar IDs con caracteres inválidos."""
    for url in (
        f"/api/v1/t2-map/{bad_id}/stats",
        f"/api/v1/t2-map/{bad_id}/export-excel",
    ):
        r = client.get(url)
        assert r.status_code in (400, 404), f"{url} no rechazó id={bad_id}"
    r = client.post(f"/api/v1/t2-map/{bad_id}/overlay", json={})
    assert r.status_code in (400, 404)


def test_stats_mapa_divergido_no_finitos_a_null_sin_500(
    client, build_job_path_fn,
):
    """Regresión 17-10: np.std sobre T2 ~1e18 desborda a inf y la serialización
    JSON moría con HTTP 500 ("Out of range float values"). Los stats no
    finitos deben viajar como None.

    Limpieza 2026-11-11: los divergidos (T2 ~1e19, FINITOS — el saneo
    inf→None no los veía) ahora se EXCLUYEN de las stats y se reportan en
    n_pixels_diverged: un mapa 100 % divergido viaja todo en None con la
    causa visible, en vez de un mean=2e19 serializable."""
    import json as _json

    job_id = "t2_20260101_000000_ab12cd"
    job_dir = build_job_path_fn(job_id, "2026-05-18", "160000_Paciente-999")
    job_dir.mkdir(parents=True, exist_ok=True)
    mask = np.zeros((16, 16), dtype=bool)
    mask[4:12, 4:12] = True
    T2 = np.full((16, 16), np.nan, dtype=np.float32)
    # Ajuste "divergido": finito pero con dispersión enorme → np.std desborda a inf
    T2[4:8, 4:12] = 1.0e19
    T2[8:12, 4:12] = 3.0e19
    np.save(job_dir / "T2_map.npy", T2)
    np.save(job_dir / "valid_mask.npy", mask)

    r = client.get(f"/api/v1/t2-map/{job_id}/stats")
    assert r.status_code == 200, r.text
    body = r.json()
    # 100 % divergido: nada medible, la causa a la vista.
    assert body["n_pixels_fitted"] == 0
    assert body["n_pixels_diverged"] == 64   # bloque 8×8: 32 a 1e19 + 32 a 3e19
    assert body["t2_mean_us"] is None
    assert body["t2_std_us"] is None
    assert body["histogram"]["counts"] == []
    # JSON serializable de punta a punta (ya lo fue al llegar aquí)
    _json.dumps(body)

    # ── Caso MIXTO (el del job real t2w_20260912_165333_bcff07): píxeles
    #    buenos en ms + algunos 1e18 → stats limpias y divergidos contados.
    job_id2 = "t2_20260101_000000_cd34ef"
    job_dir2 = build_job_path_fn(job_id2, "2026-05-18", "160000_Paciente-999")
    job_dir2.mkdir(parents=True, exist_ok=True)
    T2b = np.full((16, 16), np.nan, dtype=np.float32)
    T2b[4:8, 4:12] = 40_000.0            # 32 píxeles sanos (~40 ms)
    T2b[8:12, 4:12] = 1.0e18             # 32 divergidos
    np.save(job_dir2 / "T2_map.npy", T2b)
    np.save(job_dir2 / "valid_mask.npy", mask)

    r2 = client.get(f"/api/v1/t2-map/{job_id2}/stats")
    assert r2.status_code == 200, r2.text
    b2 = r2.json()
    assert b2["n_pixels_fitted"] == 32
    assert b2["n_pixels_diverged"] == 32
    assert b2["t2_mean_us"] == pytest.approx(40_000.0)
    assert b2["t2_p95_us"] == pytest.approx(40_000.0)
    assert max(b2["histogram"]["bins_us"]) < 1e6   # sin 1e18 en los bins
    _json.dumps(b2)
