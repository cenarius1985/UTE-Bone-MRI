"""
Tests de Etapa 3 — Alineación obligatoria.

Cubre:
- POST /api/v1/align lanza job en background y devuelve 202 + job_id
- GET /api/v1/align/{job_id} retorna PENDING/RUNNING/COMPLETED/FAILED
- Tras COMPLETED:
    · existe `magnitude_alineadas/` dentro del árbol de la reconstrucción
    · TODOS los PNGs alineados siguen siendo uint16 (defensa contra silent
      downcasting de OpenCV — requisito de la doc Etapa 3)
    · los nombres de archivo se preservan idénticos (te_us metadata intacto)
    · metrics.json se guardó con las métricas reportadas
- Idempotencia: segundo POST /align sin `force` reutiliza la carpeta existente
- 404 para job_id desconocido
- 400 para algoritmo inválido

Usa el `BackgroundTasks` real de FastAPI (TestClient lo ejecuta sincrónicamente
tras el response), así el job se completa antes de que el siguiente request
empiece. No requiere polling real.
"""

import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


# Las fixtures `client` y `shared_results_dir` vienen de conftest.py (session-scoped).
# El árbol incluye al Paciente-777 (140000_Paciente-777) con las 5 imágenes shifteadas.


# ── Helpers ──────────────────────────────────────────────────────────────────


def _wait_completed(client, job_id: str, max_iter: int = 50):
    """
    BackgroundTasks de FastAPI se ejecuta tras el response — pero con TestClient
    el siguiente request ya lo encuentra completado. Aún así, defensivamente
    iteramos por si la implementación cambia a hilos reales.
    """
    for _ in range(max_iter):
        r = client.get(f"/api/v1/align/{job_id}")
        assert r.status_code == 200
        body = r.json()
        if body["status"] in ("COMPLETED", "FAILED"):
            return body
    pytest.fail(f"Job {job_id} no completó tras {max_iter} consultas")


# ── Tests ────────────────────────────────────────────────────────────────────


def test_launch_align_returns_202_and_job_id(client):
    r = client.post(
        "/api/v1/align",
        json={
            "date": "2026-05-18",
            "folder": "140000_Paciente-777",
            "algorithm": "cs",
            "image_type": "magnitude",
        },
    )
    assert r.status_code == 202
    body = r.json()
    assert body["job_id"].startswith("align_")
    assert body["poll_url"].endswith(body["job_id"])


def test_align_job_completes_and_writes_uint16(client, shared_results_dir):
    """
    Smoke crítico: lanza el job, espera COMPLETED, y verifica que cada PNG en
    `magnitude_alineadas/` es uint16 (modo Pillow 'I;16'). Defensa post-write
    de la doc Etapa 3 — implementada como aserción de test, sin modificar
    el código C-V.
    """
    r = client.post(
        "/api/v1/align",
        json={
            "date": "2026-05-18",
            "folder": "140000_Paciente-777",
            "algorithm": "cs",
            "image_type": "magnitude",
            "force": True,
        },
    )
    assert r.status_code == 202
    job_id = r.json()["job_id"]

    body = _wait_completed(client, job_id)
    assert body["status"] == "COMPLETED", body
    assert body["aligned_folder"] is not None
    assert body["metrics"] is not None
    assert body["metrics"]["n_imagenes"] == 5

    # Carpeta destino existe dentro del árbol original
    aligned_dir = (
        shared_results_dir
        / "2026-05-18" / "140000_Paciente-777" / "cs" / "png"
        / "magnitude_alineadas"
    )
    assert aligned_dir.is_dir(), f"Carpeta alineada ausente: {aligned_dir}"

    # POST-WRITE VERIFICATION: cada PNG escrito debe seguir siendo uint16
    aligned_pngs = sorted(aligned_dir.glob("*.png"))
    assert len(aligned_pngs) == 5, (
        f"Esperaba 5 PNGs alineados, encontré {len(aligned_pngs)}"
    )
    offenders = []
    for p in aligned_pngs:
        # Validación con OpenCV (lo que usa el pipeline downstream T2)
        arr = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
        if arr is None or arr.dtype != np.uint16:
            offenders.append((p.name, str(arr.dtype) if arr is not None else "None"))
        # Validación cruzada con Pillow (modo "I;16")
        with Image.open(str(p)) as img:
            if img.mode != "I;16":
                offenders.append((p.name, f"PIL.mode={img.mode}"))
    assert not offenders, (
        "PNGs alineados perdieron bit-depth uint16 (silent downcasting de OpenCV):\n  "
        + "\n  ".join(f"{n} -> {d}" for n, d in offenders)
    )


def test_aligned_filenames_preserved(client, shared_results_dir):
    """Los nombres deben copiarse idénticos — el metadata `te_us` está en el nombre."""
    aligned_dir = (
        shared_results_dir
        / "2026-05-18" / "140000_Paciente-777" / "cs" / "png"
        / "magnitude_alineadas"
    )
    aligned_names = {p.name for p in aligned_dir.glob("*.png")}
    expected = {
        "meas_MID00023_TE50us.png",
        "meas_MID00023_TE100us.png",
        "meas_MID00023_TE200us.png",
        "meas_MID00023_TE500us.png",
        "meas_MID00023_TE1000us.png",
    }
    assert aligned_names == expected, (
        f"Nombres no preservados. faltantes={expected - aligned_names}, "
        f"sobrantes={aligned_names - expected}"
    )


def test_metrics_json_written(client, shared_results_dir):
    """metrics.json se persiste con las métricas para evitar recalcular."""
    metrics_path = (
        shared_results_dir
        / "2026-05-18" / "140000_Paciente-777" / "cs" / "png"
        / "magnitude_alineadas" / "metrics.json"
    )
    assert metrics_path.is_file()
    data = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert data["n_imagenes"] == 5
    assert "desplazamiento_promedio" in data
    assert "desplazamiento_max" in data


def test_idempotence_without_force_reuses_existing(client):
    """
    Sin `force`, un segundo POST debe NO recalcular: retorna las métricas previas
    y un job marcado COMPLETED al instante.
    """
    r = client.post(
        "/api/v1/align",
        json={
            "date": "2026-05-18",
            "folder": "140000_Paciente-777",
            "algorithm": "cs",
            "image_type": "magnitude",
            "force": False,
        },
    )
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    # No hace falta esperar — el alignment.py ya marcó COMPLETED antes de devolver
    r2 = client.get(f"/api/v1/align/{job_id}")
    assert r2.status_code == 200
    assert r2.json()["status"] == "COMPLETED"
    # message debe indicar reutilización
    assert "previa" in r2.json()["message"].lower() or r2.json()["metrics"] is not None


def test_align_unknown_job_id_returns_404(client):
    r = client.get("/api/v1/align/align_does_not_exist_aaaaaa")
    assert r.status_code == 404


def test_align_invalid_algorithm_returns_422(client):
    """Pydantic field_validator rechaza algoritmos fuera de cs|rss|sense."""
    r = client.post(
        "/api/v1/align",
        json={
            "date": "2026-05-18",
            "folder": "140000_Paciente-777",
            "algorithm": "invalid",
            "image_type": "magnitude",
        },
    )
    # Pydantic devuelve 422 por validación de Literal["cs","rss","sense"]
    assert r.status_code in (400, 422)


def test_align_folder_not_found(client):
    """Si la carpeta no existe, el job termina FAILED."""
    r = client.post(
        "/api/v1/align",
        json={
            "date": "2026-05-18",
            "folder": "no_existe_xxx",
            "algorithm": "cs",
            "image_type": "magnitude",
            "force": True,
        },
    )
    assert r.status_code == 202
    body = _wait_completed(client, r.json()["job_id"])
    assert body["status"] == "FAILED"
    assert "no encontrada" in body["error"].lower() or "not found" in body["error"].lower()


# ── Verbatim guard ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("rel", [
    "app/core/align_job_manager.py",
    "app/schemas/alignment.py",
    "app/services/alignment_service.py",
    "app/api/routes/alignment.py",
])
def test_etapa3_file_is_byte_identical_to_tricomponent(rel: str):
    REPO_ROOT = Path(__file__).resolve().parents[4]
    new = CORE / rel
    orig = REPO_ROOT / "core" / "api_modelo_tricomponente" / rel
    assert new.is_file() and orig.is_file()
    h_new = hashlib.sha256(new.read_bytes()).hexdigest()
    h_orig = hashlib.sha256(orig.read_bytes()).hexdigest()
    assert h_new == h_orig, f"{rel} difiere de tricomponent (debería ser C-V exacto)."

def test_ute_sorting_and_backend(tmp_path):
    from app.services.alignment_service import _sorted_pngs
    for mid,te in [(1,25000),(2,20000),(3,30)]:
        (tmp_path/f"meas_MID{mid}_UTE2DCS_TE{te}us_TE{te:05}_magnitude.png").touch()
    assert [f.name.split("_")[1] for f in _sorted_pngs(tmp_path)]==["MID3","MID2","MID1"]
