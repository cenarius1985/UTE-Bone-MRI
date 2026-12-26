"""
Tests de Etapa 6 — Separación agua/grasa con hmrGC.

Entrada de hmrGC: los ecos COMPLEJOS de la reconstrucción, alineados con su fase
(`numpy/complex_fase_alineadas/`). Ningún PNG participa.

Estructura:
  - Tests RÁPIDOS (sin hmrGC instalado):
      · Endpoints responden, schemas validan
      · 422 para algoritmo inválido
      · 404 para job_id desconocido
      · Job FAILED si falta la serie compleja alineada (entrada de hmrGC)
      · Job FAILED si segmentation_id inválido
      · Si hmrGC no está instalado, job FAILED con WFImportError claro
      · image_io_service: save_png16_global preserva escala global
      · collage_service: produce PNG 2×3 + resumen sin tocar hmrGC

  - Tests del PIPELINE COMPLETO (skip si hmrGC no disponible):
      · happy path con phantom complejo multi-eco
      · todos los .npy y series persisten
      · collage_wf.png se genera
      · POST /collage regenera in-place
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


HMRGC_AVAILABLE = False
try:
    import hmrGC  # type: ignore[import-not-found]   # noqa: F401
    HMRGC_AVAILABLE = True
except ImportError:
    HMRGC_AVAILABLE = False


SEG_EXT_999 = [(2, 2), (14, 2), (14, 14), (2, 14)]
SEG_INT_999 = [(7, 7), (9, 7), (9, 9), (7, 9)]


@pytest.fixture(scope="module")
def seg_999_for_wf(client):
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 50,
            "polygon_external": SEG_EXT_999,
            "polygon_internal": SEG_INT_999,
        },
    )
    assert r.status_code == 201
    return r.json()["segmentation_id"]


def _wait_completed(client, job_id, timeout_s=30.0):
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        r = client.get(f"/api/v1/wf-separation/{job_id}")
        assert r.status_code == 200
        last = r.json()
        if last["status"] in ("COMPLETED", "FAILED"):
            return last
        time.sleep(0.1)
    pytest.fail(f"WF job {job_id} no completó en {timeout_s}s. Último: {last}")


# ── Tests RÁPIDOS — independientes de hmrGC ─────────────────────────────────


def test_launch_wf_returns_202_with_wf_prefix(client, seg_999_for_wf):
    r = client.post(
        "/api/v1/wf-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_999_for_wf,
        },
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["job_id"].startswith("wf_")
    assert body["poll_url"].endswith(body["job_id"])


def test_unknown_wf_job_returns_404(client):
    r = client.get("/api/v1/wf-separation/wf_20260518_999999_aaaaaa")
    assert r.status_code == 404


def test_invalid_algorithm_returns_422(client, seg_999_for_wf):
    r = client.post(
        "/api/v1/wf-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "invalid",
            "image_type": "magnitude",
            "segmentation_id": seg_999_for_wf,
        },
    )
    assert r.status_code == 422


def test_job_fails_if_no_aligned_folder(client, seg_999_for_wf):
    """Paciente-555 sin la serie compleja alineada → job FAILED con mensaje claro.

    hmrGC sólo trabaja con los ecos complejos (.npy) alineados con su fase;
    los PNG alineados no son una entrada."""
    r = client.post(
        "/api/v1/wf-separation",
        json={
            "date": "2026-05-18",
            "folder": "120000_Paciente-555",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_999_for_wf,
        },
    )
    assert r.status_code == 202
    final = _wait_completed(client, r.json()["job_id"])
    assert final["status"] == "FAILED"
    assert "alineadas" in final["error"].lower()


def test_job_fails_if_segmentation_unknown(client):
    r = client.post(
        "/api/v1/wf-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": "seg_20260518_999999_abcdef",
        },
    )
    assert r.status_code == 202
    final = _wait_completed(client, r.json()["job_id"])
    assert final["status"] == "FAILED"
    # Si hmrGC NO está instalado, falla antes en la validación de seg_id
    # con WFSegmentationNotFoundError. Si SÍ está, también.
    # Si llegara a fallar por ImportError primero, el flujo de carga de mask
    # va antes — entonces siempre debe mencionar la segmentación.
    assert "segmentaci" in final["error"].lower() or "no encontrad" in final["error"].lower()


@pytest.mark.skipif(HMRGC_AVAILABLE, reason="hmrGC SÍ está disponible — este test cubre el fallback")
def test_job_fails_when_hmrgc_missing_in_dev(client, seg_999_for_wf):
    """
    Cuando hmrGC NO está instalado (env de dev típico Windows), el job debe
    fallar con un mensaje accionable que indique cómo instalarlo. En el
    contenedor de producción está siempre disponible vía requirements.txt.
    """
    r = client.post(
        "/api/v1/wf-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_999_for_wf,
        },
    )
    assert r.status_code == 202
    final = _wait_completed(client, r.json()["job_id"])
    assert final["status"] == "FAILED"
    err = final["error"].lower()
    assert "hmrgc" in err and "pip" in err


# ── image_io_service — preservación de normalización GLOBAL ─────────────────


def test_save_png16_global_preserves_global_range(tmp_path):
    """
    Crítico: dos ecos del mismo stack con valores muy distintos deben mantener
    la relación de intensidad cuando se rescalan al mismo vmin/vmax global.
    """
    from app.services.image_io_service import compute_global_range, save_png16_global

    rng = np.random.default_rng(0)
    # Stack 3 ecos: el primero decae rápido (~max=100), los otros progresivamente más bajos
    e0 = rng.uniform(50, 100, (8, 8))
    e1 = rng.uniform(20, 50, (8, 8))
    e2 = rng.uniform(5, 20, (8, 8))
    stack = np.stack([e0, e1, e2], axis=0)
    vmin, vmax = compute_global_range(stack)
    assert vmin < e2.min() + 1e-6 and vmax >= e0.max() - 1e-6

    out0 = tmp_path / "e0.png"
    out1 = tmp_path / "e1.png"
    out2 = tmp_path / "e2.png"
    save_png16_global(e0, vmin, vmax, out0)
    save_png16_global(e1, vmin, vmax, out1)
    save_png16_global(e2, vmin, vmax, out2)

    a0 = np.asarray(Image.open(out0))
    a1 = np.asarray(Image.open(out1))
    a2 = np.asarray(Image.open(out2))
    # Modo I;16 → dtype uint16
    assert a0.dtype == np.uint16 and a1.dtype == np.uint16 and a2.dtype == np.uint16
    # La relación de medias debe preservarse (e0 > e1 > e2)
    assert a0.mean() > a1.mean() > a2.mean(), (
        f"Normalización global rompió el orden: {a0.mean():.0f} > {a1.mean():.0f} > {a2.mean():.0f}"
    )


# ── collage_service — funciona sin hmrGC ────────────────────────────────────


def test_collage_service_produces_png_and_resumen(tmp_path):
    """Generar collage con datos sintéticos (sin invocar hmrGC)."""
    from app.services.collage_service import generate_wf_collage

    Ny, Nx, Ne = 16, 16, 4
    rng = np.random.default_rng(42)
    W = (rng.normal(50, 5, (Ny, Nx)) + 0j).astype(np.complex64)
    F = (rng.normal(20, 3, (Ny, Nx)) + 0j).astype(np.complex64)
    df = rng.normal(0, 50, (Ny, Nx)).astype(np.float32)
    R2s = rng.uniform(0, 100, (Ny, Nx)).astype(np.float32)
    PDFF = rng.uniform(0, 100, (Ny, Nx)).astype(np.float32)
    TE_s = np.array([50, 100, 200, 500], dtype=float) * 1e-6

    collage_path, resumen_path = generate_wf_collage(
        tmp_path, W=W, F=F, df=df, R2s=R2s, PDFF=PDFF, TE_s=TE_s,
    )
    assert collage_path.is_file()
    assert resumen_path.is_file()

    # PNG 2×3 → 2*Ny × 3*Nx
    img = Image.open(collage_path)
    assert img.mode == "L"
    assert img.size == (3 * Nx, 2 * Ny)

    txt = resumen_path.read_text(encoding="utf-8")
    assert "Número de ecos: 4" in txt
    assert "Agua |W|" in txt
    assert "PDFF (%)" in txt


# ── PIPELINE REAL — sólo si hmrGC está instalado ────────────────────────────


@pytest.fixture(scope="module")
def hmrgc_phantom_dir(shared_results_dir):
    """
    Crea un phantom multi-eco para hmrGC. La señal es agua-pura con decaimiento
    R2* y una fase que crece con el TE, para que hmrGC tenga gradiente.
    Imagen 16×16, 6 TEs.

    Lo que hmrGC lee es la serie compleja alineada con fase
    (`numpy/complex_fase_alineadas/`). El PNG alineado queda sólo para ver.
    """
    base = Path(shared_results_dir) / "2026-05-18" / "170000_Paciente-A1" / "cs"
    aligned = base / "png" / "magnitude_alineadas"
    aligned.mkdir(parents=True, exist_ok=True)
    complejos = base / "numpy" / "complex_fase_alineadas"
    complejos.mkdir(parents=True, exist_ok=True)

    H, W_ = 16, 16
    TE_s = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0]) * 1e-3   # 1-6 ms en seg
    T2s_true = 30.0e-3
    S0 = 40000.0
    rng = np.random.default_rng(7)

    for te in TE_s:
        signal = S0 * np.exp(-te / T2s_true)
        arr = np.full((H, W_), signal, dtype=np.float64)
        arr += rng.normal(0, signal * 0.005, arr.shape)
        arr = np.clip(arr, 1, 65535).astype(np.uint16)
        te_us = int(te * 1e6)
        Image.fromarray(arr, mode="I;16").save(
            aligned / f"meas_MID00099_TE{te_us}us.png"
        )
        # El eco sin cuantizar, con fase: +20 Hz de desaparidad y 0.3 rad al
        # inicio. Es una IMAGEN 16×16 (hmrGC ajusta por píxel), no un escalar.
        fase = 0.3 + 2 * np.pi * 20.0 * te
        np.save(
            complejos / f"meas_MID00099_TE{te_us}us_complex.npy",
            np.full((H, W_), signal * np.exp(1j * fase), dtype=np.complex64),
        )

    return "170000_Paciente-A1"


@pytest.mark.skipif(not HMRGC_AVAILABLE, reason="hmrGC no instalado en este entorno")
def test_wf_pipeline_completes_with_real_hmrgc(client, shared_mapas_t2_dir, hmrgc_phantom_dir, find_job_dir):
    """
    Pipeline end-to-end con hmrGC real. Verifica que los 5 mapas y las series
    por eco se generan correctamente.
    """
    # Segmentación sobre el phantom
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": hmrgc_phantom_dir,
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 1000,
            "polygon_external": [(2, 2), (14, 2), (14, 14), (2, 14)],
            "polygon_internal": [(7, 7), (9, 7), (9, 9), (7, 9)],
        },
    )
    assert r.status_code == 201
    seg_id = r.json()["segmentation_id"]

    # Lanzar wf-separation
    r2 = client.post(
        "/api/v1/wf-separation",
        json={
            "date": "2026-05-18",
            "folder": hmrgc_phantom_dir,
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_id,
        },
    )
    assert r2.status_code == 202
    job_id = r2.json()["job_id"]
    final = _wait_completed(client, job_id, timeout_s=120.0)
    assert final["status"] == "COMPLETED", final
    assert final["n_echoes"] == 6

    out_dir = find_job_dir(job_id)
    for f in (
        "water_complex.npy", "fat_complex.npy", "df_hz.npy",
        "R2s_s_inv.npy", "PDFF_percent.npy", "PDFF_percent.png",
        "residuo_ajuste.npy",
        "collage_wf.png", "collage_wf_resumen.txt", "metadata.json",
    ):
        assert (out_dir / f).is_file(), f"Falta {f}"

    # La separación registra que entraron complejos con fase, y deja de cada
    # eco su copia compleja junto a la de magnitud.
    meta = json.loads((out_dir / "metadata.json").read_text(encoding="utf-8"))
    assert meta["input"]["entrada_hmrgc"]["tipo"] == "complejo"
    assert meta["input"]["entrada_hmrgc"]["fase_preservada"] is True
    assert meta["stats"]["residuo_ajuste"] is not None
    for serie in ("only_water", "only_fat"):
        copias = sorted((out_dir / serie / "complejo").glob("*_TE*.npy"))
        assert len(copias) == 6, f"{serie}: {len(copias)} ecos complejos, no 6"
        for p in copias:
            assert np.load(p).dtype == np.complex64, f"{p.name} no es complex64"

    # 6 PNGs por eco en each serie
    only_water = list((out_dir / "only_water").glob("water_only_TE*.png"))
    only_fat = list((out_dir / "only_fat").glob("fat_only_TE*.png"))
    assert len(only_water) == 6
    assert len(only_fat) == 6
    # Todas las PNGs por eco deben ser 16-bit
    for p in only_water + only_fat:
        with Image.open(p) as im:
            assert im.mode == "I;16", f"{p.name} no es 16-bit: {im.mode}"


@pytest.mark.skipif(not HMRGC_AVAILABLE, reason="hmrGC no instalado en este entorno")
def test_collage_regenerate_endpoint(client, shared_mapas_t2_dir, hmrgc_phantom_dir, find_job_dir):
    """
    POST /wf-separation/{wf_id}/collage debe re-leer .npy y regenerar el PNG
    in-place.
    """
    # Setup (reuso del test anterior — re-lanzar para tener un wf_id fresco)
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": hmrgc_phantom_dir,
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 1000,
            "polygon_external": [(2, 2), (14, 2), (14, 14), (2, 14)],
            "polygon_internal": [(7, 7), (9, 7), (9, 9), (7, 9)],
        },
    )
    seg_id = r.json()["segmentation_id"]
    r2 = client.post(
        "/api/v1/wf-separation",
        json={
            "date": "2026-05-18",
            "folder": hmrgc_phantom_dir,
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_id,
        },
    )
    wf_id = r2.json()["job_id"]
    _wait_completed(client, wf_id, timeout_s=120.0)

    # Borrar el collage y regenerar
    collage_path = find_job_dir(wf_id) / "collage_wf.png"
    collage_path.unlink()
    assert not collage_path.exists()

    r3 = client.post(f"/api/v1/wf-separation/{wf_id}/collage")
    assert r3.status_code == 200
    assert collage_path.exists()
    body = r3.json()
    assert body["collage_url"].endswith("collage_wf.png")
    # El collage sale encuadrado en la caja de la segmentación, la URL es la
    # ruta real del job en disco y el encuadre queda registrado.
    caja = {"y0": 0, "y1": 16, "x0": 0, "x1": 16}
    assert body["encuadre"] == "mascara"
    assert body["recorte"] == caja
    assert f"/{hmrgc_phantom_dir}/{wf_id}/collage_wf.png" in body["collage_url"]
    meta = json.loads((find_job_dir(wf_id) / "metadata.json").read_text(encoding="utf-8"))
    assert meta["collage"] == {"encuadre": "mascara", "recorte": caja}


def test_collage_regenerate_404_for_unknown(client):
    r = client.post("/api/v1/wf-separation/wf_20260518_999999_aaaaaa/collage")
    assert r.status_code == 404
