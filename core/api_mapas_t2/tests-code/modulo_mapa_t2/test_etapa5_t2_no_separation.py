"""
Tests de Etapa 5 — Cálculo de mapa T2* SIN separación agua/grasa (pixel-wise).

Cubre:
- POST /api/v1/t2-map/no-separation devuelve 202 + job_id con prefijo "t2_"
- Job se completa, persiste 7 archivos (T2_map.npy + T2_std + R2 + valid_mask
  + converged_map + T2_map.png + T2_overlay.png) + metadata.json
- T2_map.npy:
    · dtype=float32
    · NaN fuera de la máscara cortical
    · Valores en la región cortical recuperan T2_true=800 µs con ±20%
- T2_overlay.png se genera como RGB (anatomía + colorización)
- 501 NotImplemented para modelos tri-cs / mle-tri-cs (no aplicables pixel-wise)
- 404/FAILED para segmentation_id inexistente
- 409/FAILED para magnitude_alineadas no presente
"""

import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


# Polígonos para Paciente-999 (imagen 16×16, círculo de tejido en centro)
EXT_999 = [(2, 2), (14, 2), (14, 14), (2, 14)]
INT_999 = [(7, 7), (9, 7), (9, 9), (7, 9)]


# ── Helper compartido ────────────────────────────────────────────────────────


def _wait_completed(client, job_id: str, timeout_s: float = 60.0):
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        r = client.get(f"/api/v1/t2-map/{job_id}")
        assert r.status_code == 200
        last = r.json()
        if last["status"] in ("COMPLETED", "FAILED"):
            return last
        time.sleep(0.1)
    pytest.fail(f"Job {job_id} no completó en {timeout_s}s. Último estado: {last}")


@pytest.fixture(scope="module")
def seg_999(client):
    """Crea una segmentación para Paciente-999 reutilizable en varios tests."""
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 50,
            "polygon_external": EXT_999,
            "polygon_internal": INT_999,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["segmentation_id"]


# ── Happy path ───────────────────────────────────────────────────────────────


def test_launch_t2_returns_202_with_t2_prefix(client, seg_999):
    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_999,
            "modelo": "mono",
            "threshold_snr": 3.0,
        },
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["job_id"].startswith("t2_")
    assert body["poll_url"].endswith(body["job_id"])


def test_t2_pipeline_completes_and_persists_files(client, seg_999, shared_mapas_t2_dir, find_job_dir):
    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_999,
            "modelo": "mono",
            "threshold_snr": 3.0,
        },
    )
    assert r.status_code == 202
    job_id = r.json()["job_id"]

    final = _wait_completed(client, job_id)
    assert final["status"] == "COMPLETED", final
    assert final["n_pixels_fit"] is not None and final["n_pixels_fit"] > 0
    # URL jerárquica: /mapas-t2-files/{date}/{folder}/{job_id}/T2_map.npy
    assert final["t2_map_url"].endswith(f"/{job_id}/T2_map.npy")
    assert final["t2_map_url"].startswith("/mapas-t2-files/")

    out_dir = find_job_dir(job_id)
    expected_files = (
        "T2_map.npy",
        "T2_std_map.npy",
        "R2_map.npy",
        "valid_mask.npy",
        "converged_map.npy",
        "fiable_map.npy",
        "T2_map.png",
        "T2_overlay.png",
        "metadata.json",
    )
    for f in expected_files:
        assert (out_dir / f).is_file(), f"Falta archivo: {f}"


def test_t2_map_recovers_true_t2_within_tolerance(client, seg_999, shared_mapas_t2_dir, find_job_dir):
    """
    Crítico end-to-end: el conftest creó la serie con T2_true = 800 µs. Verificamos
    que el T2_map en el círculo cortical (anillo entre polígonos externo e interno)
    recupera ese valor con ±20%.
    """
    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_999,
            "modelo": "mono",
            "threshold_snr": 3.0,
        },
    )
    job_id = r.json()["job_id"]
    final = _wait_completed(client, job_id)
    assert final["status"] == "COMPLETED"

    out_dir = find_job_dir(job_id)
    T2 = np.load(out_dir / "T2_map.npy")
    valid_mask = np.load(out_dir / "valid_mask.npy")
    converged = np.load(out_dir / "converged_map.npy")

    # dtype y shape
    assert T2.dtype == np.float32
    assert T2.shape == (16, 16)
    assert valid_mask.dtype == bool

    # NaN fuera de la máscara
    outside = T2[~valid_mask]
    assert np.all(np.isnan(outside)), "Hay valores no-NaN fuera de valid_mask"

    # Píxeles convergidos: T2 ≈ 800 µs ± 20%
    fitted_t2 = T2[converged]
    assert fitted_t2.size > 0, "Ningún píxel convergió — pipeline degenerado"
    median = float(np.median(fitted_t2))
    assert 640.0 <= median <= 960.0, (
        f"T2 mediana recuperada {median:.1f} µs fuera de tolerancia ±20% de 800 µs. "
        f"n_fitted={fitted_t2.size}, range=[{fitted_t2.min():.0f}, {fitted_t2.max():.0f}]"
    )


def test_overlay_is_rgb_png(client, seg_999, shared_mapas_t2_dir, find_job_dir):
    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_999,
            "modelo": "mono",
            "threshold_snr": 3.0,
        },
    )
    job_id = r.json()["job_id"]
    _wait_completed(client, job_id)

    # Encuadre por defecto en la máscara: en el fantasma de 16×16 la caja es la
    # imagen completa, agrandada ×32 (512/16) sin interpolar.
    overlay_path = find_job_dir(job_id) / "T2_overlay.png"
    with Image.open(overlay_path) as img:
        assert img.mode == "RGB"
        assert img.size == (512, 512)


def test_metadata_json_contains_required_fields(client, seg_999, shared_mapas_t2_dir, find_job_dir):
    import json

    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_999,
            "modelo": "mono",
            "threshold_snr": 3.0,
        },
    )
    job_id = r.json()["job_id"]
    _wait_completed(client, job_id)

    meta = json.loads(
        (find_job_dir(job_id) / "metadata.json").read_text(encoding="utf-8")
    )
    assert meta["job_id"] == job_id
    assert meta["tipo"] == "t2_no_separation"
    assert meta["refs"]["segmentation_ref"] == seg_999
    assert "te_us_list" in meta["input"]
    assert meta["motor_ajuste"] == "Julia"
    assert meta["files"]["fiable"] == "fiable_map.npy"
    assert meta["stats"]["n_pixels_fitted"] > 0


# ── Errores y modelos no implementados ───────────────────────────────────────


@pytest.mark.parametrize("modelo", ["tri-cs", "mle-tri-cs"])
def test_tri_models_rejected_by_schema(client, seg_999, modelo):
    """El esquema admite mono y mono-fat. Los tri-* se rechazan antes de lanzar el job."""
    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_999,
            "modelo": modelo,
        },
    )
    assert r.status_code == 422
    assert any(e["loc"][-1]=="modelo" and e["type"]=="literal_error" for e in r.json()["detail"])


def test_unknown_segmentation_id_fails_job(client):
    """seg_id que no existe → job FAILED con mensaje claro."""
    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": "seg_20260518_999999_abcdef",
            "modelo": "mono",
        },
    )
    assert r.status_code == 202
    final = _wait_completed(client, r.json()["job_id"])
    assert final["status"] == "FAILED"
    assert "segmentaci" in final["error"].lower() or "no encontrad" in final["error"].lower()


def test_no_aligned_folder_fails_job(client, seg_999):
    """Paciente-555 NO tiene magnitude_alineadas → job FAILED."""
    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "120000_Paciente-555",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_999,    # cualquier seg válido — falla antes de cargarlo
            "modelo": "mono",
        },
    )
    assert r.status_code == 202
    final = _wait_completed(client, r.json()["job_id"])
    assert final["status"] == "FAILED"
    assert "alineadas" in final["error"].lower()


def test_unknown_job_id_returns_404(client):
    r = client.get("/api/v1/t2-map/t2_20260518_999999_aaaaaa")
    assert r.status_code == 404


def test_invalid_algorithm_returns_422(client, seg_999):
    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "invalid",
            "image_type": "magnitude",
            "segmentation_id": seg_999,
            "modelo": "mono",
        },
    )
    assert r.status_code == 422


def test_mono_fat_api(client,seg_999,find_job_dir):
    r=client.post("/api/v1/t2-map/no-separation",json=dict(
        date="2026-05-18",folder="160000_Paciente-999",algorithm="cs",
        image_type="magnitude",segmentation_id=seg_999,modelo="mono-fat"))
    assert r.status_code==202,r.text
    jid=r.json()["job_id"]
    final=_wait_completed(client,jid)
    assert final["status"]=="COMPLETED",final
    assert final["motor_ajuste"]=="Julia"
    for key,filename in [("fat_fraction_url","fat_fraction_map.npy"),("fiable_url","fiable_map.npy")]:
        assert final[key].endswith("/"+filename)
        assert (find_job_dir(jid)/filename).is_file()
