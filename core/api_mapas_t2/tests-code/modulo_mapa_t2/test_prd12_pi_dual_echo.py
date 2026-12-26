"""
Tests PRD 12 — Índice de porosidad dual-eco por píxel (mapas T2).

Cubre:
- POST /t2-map/{id}/pi-overlay sobre un mapa TOTAL real (Etapa 5, Paciente-999):
  PI = 100·exp(-ΔTE/T2) del fantasma mono sintético, TEs anclados al eco más
  cercano, archivos PI_* en disco, NaN fuera de valid_mask, metadata con `pi`.
- TE corto y TE largo que anclan al MISMO eco → 400.
- te_largo ≤ te_corto → 400.
- id inexistente → 404; id malformado → 400.
- Serie water (t2w_ fabricado con series_dir): usa only_water y la misma
  anatomía que el overlay T2.
- Rango de color: por defecto la escala natural del PI, 0–100 % (`escala`);
  `auto` = p5–p95 del propio mapa; `vmin_pi`/`vmax_pi` = rango manual. Los
  píxeles sobre 100 % se cuentan (`n_sobre_100`) y el PI guardado dice con
  qué escala se pintó.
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


# Mismos polígonos que Etapa 5/8 (Paciente-999)
SEG_EXT = [(2, 2), (14, 2), (14, 14), (2, 14)]
SEG_INT = [(7, 7), (9, 7), (9, 9), (7, 9)]


@pytest.fixture(scope="module")
def t2_map_id_completed(client):
    """Crea seg + lanza job T2 (Etapa 5) sobre Paciente-999 y espera COMPLETED."""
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


# ── Mapa TOTAL (serie magnitude_alineadas del fantasma) ──────────────────────


def test_pi_total_fantasma_valores_y_anclaje(client, t2_map_id_completed, find_job_dir):
    """
    Fantasma Etapa 5: S(te) = S0·exp(-te/800 µs). El PI CRUDO dual-eco con
    ecos reales da PI = 100·exp(-(2000-50)/800) ≈ 8.75 % (ruido 0.5 %).
    TE 30 ancla a 50; TE 1900 ancla a 2000 (ecos: 50..2000).
    """
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 30, "te_largo_us": 1900},
    )
    assert r.status_code == 200, r.text
    body = r.json()

    assert body["te_corto_efectivo_us"] == 50
    assert body["te_largo_efectivo_us"] == 2000
    # PI teórico 8.75 % ± ruido → banda holgada pero informativa
    assert 6.0 < body["stats"]["pi_mean"] < 12.0
    assert body["stats"]["n_pixels"] > 0
    assert body["fuente"] != ""

    # Archivos generados en la carpeta del job
    job = find_job_dir(t2_map_id_completed)
    assert (job / "PI_map.npy").exists()
    assert (job / "PI_overlay.png").exists()
    assert (job / "PI_colorbar.png").exists()

    # Máscara respetada: NaN fuera de valid_mask, finito dentro
    pi = np.load(job / "PI_map.npy")
    vm = np.load(job / "valid_mask.npy").astype(bool)
    assert np.isnan(pi[~vm]).all()
    assert np.isfinite(pi[vm]).all()

    # Trazabilidad en metadata.json
    meta = json.loads((job / "metadata.json").read_text(encoding="utf-8"))
    assert meta["pi"]["te_corto_efectivo_us"] == 50
    assert meta["pi"]["te_largo_efectivo_us"] == 2000


def test_pi_reejecucion_cambia_tes_sin_reajuste(client, t2_map_id_completed):
    """Recalcular con otros TEs (100 → 1000) devuelve otros efectivos y PI mayor."""
    r1 = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 30, "te_largo_us": 1900},
    )
    r2 = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 100, "te_largo_us": 1000},
    )
    assert r1.status_code == 200 and r2.status_code == 200
    b1, b2 = r1.json(), r2.json()
    assert b2["te_corto_efectivo_us"] == 100
    assert b2["te_largo_efectivo_us"] == 1000
    # ΔTE menor ⇒ PI mayor (100·exp(-900/800) ≈ 32.5 %)
    assert b2["stats"]["pi_mean"] > b1["stats"]["pi_mean"]


def test_pi_tes_anclan_al_mismo_eco_400(client, t2_map_id_completed):
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 50, "te_largo_us": 55},
    )
    assert r.status_code == 400
    assert "MISMO eco" in r.json()["detail"]


def test_pi_largo_menor_o_igual_que_corto_400(client, t2_map_id_completed):
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 500, "te_largo_us": 100},
    )
    assert r.status_code == 400


def test_pi_id_inexistente_404(client):
    r = client.post(
        "/api/v1/t2-map/t2_20990101_000000_deadbe/pi-overlay",
        json={"te_corto_us": 30, "te_largo_us": 2000},
    )
    assert r.status_code == 404


def test_pi_id_malformado_400(client):
    r = client.post(
        "/api/v1/t2-map/no_es_un_id/pi-overlay",
        json={"te_corto_us": 30, "te_largo_us": 2000},
    )
    assert r.status_code == 400


# ── Serie water (t2w_ con series_dir de la separación) ───────────────────────


def test_pi_water_usa_serie_separada(
    client, shared_mapas_t2_dir, build_job_path_fn,
):
    """Job t2w_ fabricado: su metadata apunta a only_water/ con señales flat."""
    wf_water = Path(shared_mapas_t2_dir) / "wf_testpi" / "only_water"
    wf_water.mkdir(parents=True, exist_ok=True)
    h = w = 16
    Image.fromarray(
        np.full((h, w), 40000, dtype=np.uint16), mode="I;16",
    ).save(wf_water / "meas_TE50us.png")
    Image.fromarray(
        np.full((h, w), 4000, dtype=np.uint16), mode="I;16",
    ).save(wf_water / "meas_TE2000us.png")

    job_id = "t2w_20260101_000000_aabbcc"
    job_dir = build_job_path_fn(job_id, "2026-05-18", "160000_Paciente-999")
    job_dir.mkdir(parents=True, exist_ok=True)
    mask = np.zeros((h, w), dtype=bool)
    mask[4:12, 4:12] = True
    np.save(job_dir / "valid_mask.npy", mask)
    (job_dir / "metadata.json").write_text(json.dumps({
        "tipo": "t2_water_on_separation",
        "serie": "water",
        "input": {
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algoritmo": "cs",
            "series_dir": "wf_testpi/only_water",
        },
    }), encoding="utf-8")

    r = client.post(
        f"/api/v1/t2-map/{job_id}/pi-overlay",
        json={"te_corto_us": 50, "te_largo_us": 2000},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    # Señales flat 4000/40000 → PI exacto 10 % en toda la máscara
    assert body["stats"]["pi_mean"] == pytest.approx(10.0, abs=0.05)
    assert body["stats"]["pi_p05"] == pytest.approx(10.0, abs=0.05)

    # NaN fuera de la máscara fabricada
    pi = np.load(job_dir / "PI_map.npy")
    assert np.isnan(pi[~mask]).all()
    assert np.isfinite(pi[mask]).all()


# ── GET /t2-map/{id}/pi-info — rejilla de TEs + PI previo (selector) ─────────


def test_pi_info_rejilla_y_previo_persistido(client, t2_map_id_completed):
    """Order-independiente: la rejilla es siempre la del fantasma; el PI previo
    refleja la ÚLTIMA generación (sea de este test o de uno anterior)."""
    r0 = client.get(f"/api/v1/t2-map/{t2_map_id_completed}/pi-info")
    assert r0.status_code == 200, r0.text
    assert r0.json()["tes_us"] == [50, 100, 200, 500, 1000, 2000]

    # Generar con TEs distintos → el previo debe quedar con ESTOS efectivos
    r1 = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 100, "te_largo_us": 1000},
    )
    assert r1.status_code == 200
    r2 = client.get(f"/api/v1/t2-map/{t2_map_id_completed}/pi-info")
    prev = r2.json()["pi_previo"]
    assert prev is not None
    assert prev["te_corto_efectivo_us"] == 100
    assert prev["te_largo_efectivo_us"] == 1000
    assert prev["overlay_url"].endswith("PI_overlay.png")
    assert prev["stats"]["n_pixels"] > 0
    assert prev["params"]["generated_at"]


def test_pi_info_fallback_escaneo_serie(client, shared_mapas_t2_dir, build_job_path_fn):
    """Job sin te_us_list en metadata → la rejilla sale de escanear la serie."""
    job_id = "t2w_20260101_000000_ccccdd"
    job_dir = build_job_path_fn(job_id, "2026-05-18", "160000_Paciente-999")
    job_dir.mkdir(parents=True, exist_ok=True)
    np.save(job_dir / "valid_mask.npy", np.zeros((16, 16), dtype=bool))

    from app.core.config import MAPAS_T2_DIR
    serie = Path(MAPAS_T2_DIR) / "wf_testpi2" / "only_water"
    serie.mkdir(parents=True, exist_ok=True)
    for te in (40, 80, 160):
        Image.fromarray(
            np.full((16, 16), 30000, dtype=np.uint16), mode="I;16",
        ).save(serie / f"meas_TE{te}us.png")
    (job_dir / "metadata.json").write_text(json.dumps({
        "tipo": "t2_water_on_separation",
        "input": {"series_dir": "wf_testpi2/only_water"},
    }), encoding="utf-8")

    r = client.get(f"/api/v1/t2-map/{job_id}/pi-info")
    assert r.status_code == 200
    assert r.json()["tes_us"] == [40, 80, 160]


def test_pi_info_id_invalido_404_400(client):
    assert client.get("/api/v1/t2-map/t2_20990101_000000_deadbe/pi-info").status_code == 404
    assert client.get("/api/v1/t2-map/mal_id/pi-info").status_code == 400


def test_pi_info_prefiere_rejilla_canonica_del_recon(client, build_job_path_fn):
    """La rejilla del selector es la del RECON (png/magnitude, como analisis-t2),
    no la te_us_list del ajuste ni los nombres desplazados de series derivadas:
    Paciente-555 tiene 6 ecos en png/magnitude; el metadata dice sólo 2."""
    job_id = "t2_20260101_000000_eeeeff"
    job_dir = build_job_path_fn(job_id, "2026-05-18", "120000_Paciente-555")
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "metadata.json").write_text(json.dumps({
        "tipo": "t2_no_separation",
        "input": {
            "date": "2026-05-18",
            "folder": "120000_Paciente-555",
            "algoritmo": "cs",
            "te_us_list": [50, 100],
        },
    }), encoding="utf-8")

    r = client.get(f"/api/v1/t2-map/{job_id}/pi-info")
    assert r.status_code == 200
    # Los 6 ecos del png/magnitude, no los 2 del te_us_list
    assert r.json()["tes_us"] == [50, 100, 200, 500, 1000, 2000]


def test_pi_reporta_rejilla_canonica_con_nombres_truncados(
    client, shared_mapas_t2_dir, shared_results_dir, build_job_path_fn,
):
    """Serie water con nombres TRUNCADOS (49/1999, bug viejo de astype(int)) y
    recon con rejilla canónica (Paciente-555: 50..2000): los efectivos se
    REPORTAN alineados al protocolo (50→2000) aunque el archivo diga 49/1999."""
    wf_water = Path(shared_mapas_t2_dir) / "wf_testpi3" / "only_water"
    wf_water.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.full((16, 16), 40000, dtype=np.uint16), mode="I;16").save(
        wf_water / "water_only_TE00049us.png")
    Image.fromarray(np.full((16, 16), 4000, dtype=np.uint16), mode="I;16").save(
        wf_water / "water_only_TE001999us.png")

    # Anatomía alineada 16×16 para Paciente-555 (mismos TEs que su png/magnitude)
    alineadas = (
        Path(shared_results_dir) / "2026-05-18" / "120000_Paciente-555"
        / "cs" / "png" / "magnitude_alineadas"
    )
    alineadas.mkdir(parents=True, exist_ok=True)
    for te in (50, 100, 200, 500, 1000, 2000):
        Image.fromarray(np.full((16, 16), 30000, dtype=np.uint16), mode="I;16").save(
            alineadas / f"meas_TE{te}us.png")

    job_id = "t2w_20260101_000000_99aa11"
    job_dir = build_job_path_fn(job_id, "2026-05-18", "120000_Paciente-555")
    job_dir.mkdir(parents=True, exist_ok=True)
    mask = np.zeros((16, 16), dtype=bool)
    mask[4:12, 4:12] = True
    np.save(job_dir / "valid_mask.npy", mask)
    (job_dir / "metadata.json").write_text(json.dumps({
        "tipo": "t2_water_on_separation",
        "serie": "water",
        "input": {
            "date": "2026-05-18",
            "folder": "120000_Paciente-555",
            "algoritmo": "cs",
            "series_dir": "wf_testpi3/only_water",
        },
    }), encoding="utf-8")

    r = client.post(
        f"/api/v1/t2-map/{job_id}/pi-overlay",
        json={"te_corto_us": 50, "te_largo_us": 2000},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    # Reporta la rejilla del protocolo, no el nombre truncado del archivo
    assert body["te_corto_efectivo_us"] == 50
    assert body["te_largo_efectivo_us"] == 2000
    # El valor del PI sigue saliendo de los archivos reales (4000/40000 = 10 %)
    assert body["stats"]["pi_mean"] == pytest.approx(10.0, abs=0.05)


def test_pi_figura_publicacion_4x_con_colorbar(client, t2_map_id_completed, find_job_dir):
    """PI_figura.png: composición única ≥1000 px (matriz 16×16 × un alto factor
    de dpi no aplica aquí — se valida que exista y sea mayor que la matriz)."""
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 30, "te_largo_us": 1900},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["figura_url"].endswith("PI_figura.png")
    job = find_job_dir(t2_map_id_completed)
    fig_path = job / "PI_figura.png"
    assert fig_path.exists()
    with Image.open(fig_path) as im:
        w, h = im.size
    # La matriz es 16×16; la figura debe salir claramente mayor (título+colorbar)
    assert w >= 16 * 4 and h >= 16 * 4
    # y mayor que el overlay crudo (que es exactamente la matriz)
    with Image.open(job / "PI_overlay.png") as ov:
        assert w > ov.size[0]


# ── Rango de color del mapa ──────────────────────────────────────────────────


def test_pi_por_defecto_se_pinta_en_la_escala_0_100(client, t2_map_id_completed, find_job_dir):
    """Sin rango pedido, el mapa sale en la escala natural del PI (0–100 %), la
    misma para todos los mapas — no en un rango estirado al propio mapa."""
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 30, "te_largo_us": 1900},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["params"]["vmin_pi"] == 0.0
    assert body["params"]["vmax_pi"] == 100.0
    assert body["params"]["escala"] == "0-100"
    # El fantasma da PI ≈ 8,75 %: un rango automático sería mucho más angosto.
    assert body["stats"]["pi_p95"] < 20.0
    assert body["stats"]["n_sobre_100"] == 0
    job = find_job_dir(t2_map_id_completed)
    meta = json.loads((job / "metadata.json").read_text(encoding="utf-8"))
    assert meta["pi"]["escala"] == "0-100"
    assert (meta["pi"]["vmin"], meta["pi"]["vmax"]) == (0.0, 100.0)


def test_pi_escala_auto_p5_p95_del_propio_mapa(client, t2_map_id_completed):
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 30, "te_largo_us": 1900, "escala": "auto"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    s = body["stats"]
    assert body["params"]["escala"] == "auto"
    assert body["params"]["vmin_pi"] == pytest.approx(s["pi_p05"], abs=1e-3)
    assert body["params"]["vmax_pi"] == pytest.approx(s["pi_p95"], abs=1e-3)
    assert body["params"]["vmax_pi"] < 20.0


def test_pi_rango_manual_manda_sobre_la_escala(client, t2_map_id_completed):
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 30, "te_largo_us": 1900, "vmin_pi": 5, "vmax_pi": 12},
    )
    assert r.status_code == 200, r.text
    p = r.json()["params"]
    assert (p["vmin_pi"], p["vmax_pi"], p["escala"]) == (5.0, 12.0, "manual")


def test_pi_un_solo_lado_se_completa_con_la_escala_elegida(client, t2_map_id_completed):
    """Sólo vmax: el mínimo sale del rango elegido (0 en la escala fija)."""
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 30, "te_largo_us": 1900, "vmax_pi": 12},
    )
    assert r.status_code == 200, r.text
    p = r.json()["params"]
    assert (p["vmin_pi"], p["vmax_pi"], p["escala"]) == (0.0, 12.0, "0-100")


def test_pi_escala_invalida_422(client, t2_map_id_completed):
    r = client.post(
        f"/api/v1/t2-map/{t2_map_id_completed}/pi-overlay",
        json={"te_corto_us": 30, "te_largo_us": 1900, "escala": "0-200"},
    )
    assert r.status_code == 422


def test_pi_cuenta_los_pixeles_sobre_100(
    client, shared_mapas_t2_dir, build_job_path_fn,
):
    """El PI pasa de 100 % cuando el eco largo supera al corto (ruido en una zona
    de señal cancelada). En la escala 0–100 esos píxeles se pintan como 100: se
    cuentan, y el VALOR guardado no se recorta — la saturación es sólo del color."""
    serie = Path(shared_mapas_t2_dir) / "wf_testpi4" / "only_water"
    serie.mkdir(parents=True, exist_ok=True)
    corto = np.full((16, 16), 40000, dtype=np.float32)
    largo = np.full((16, 16), 4000, dtype=np.float32)
    largo[5, 5] = 44000       # 110 % → satura en 100
    largo[5, 6] = 40000       # exactamente 100 %: NO cuenta
    np.save(serie / "water_only_TE00050us.npy", corto)
    np.save(serie / "water_only_TE002000us.npy", largo)

    job_id = "t2w_20260101_000000_b1c2d3"
    job_dir = build_job_path_fn(job_id, "2026-05-18", "160000_Paciente-999")
    job_dir.mkdir(parents=True, exist_ok=True)
    mask = np.zeros((16, 16), dtype=bool)
    mask[4:12, 4:12] = True
    np.save(job_dir / "valid_mask.npy", mask)
    (job_dir / "metadata.json").write_text(json.dumps({
        "tipo": "t2_water_on_separation",
        "serie": "water",
        "input": {
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algoritmo": "cs",
            "series_dir": "wf_testpi4/only_water",
        },
    }), encoding="utf-8")

    r = client.post(
        f"/api/v1/t2-map/{job_id}/pi-overlay",
        json={"te_corto_us": 50, "te_largo_us": 2000},
    )
    assert r.status_code == 200, r.text
    assert r.json()["stats"]["n_sobre_100"] == 1
    assert r.json()["stats"]["n_pixels"] == 64
    pi = np.load(job_dir / "PI_map.npy")
    assert pi[5, 5] == pytest.approx(110.0)
    assert pi[5, 6] == pytest.approx(100.0)
    # Sale de los .npy de la serie, no de un PNG
    assert r.json()["fuente"]["formato"] == "npy"


def test_pi_previo_reporta_la_escala_y_normaliza_la_antigua(
    client, shared_mapas_t2_dir, build_job_path_fn,
):
    """El PI guardado dice con qué escala se pintó; los anteriores al registro
    sólo cuentan como escala fija si el rango es exactamente 0–100."""
    job_id = "t2w_20260101_000000_c2d3e4"
    job_dir = build_job_path_fn(job_id, "2026-05-18", "160000_Paciente-999")
    job_dir.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.zeros((16, 16), dtype=np.uint8)).save(job_dir / "PI_overlay.png")
    base = {
        "te_corto_us": 30, "te_largo_us": 2000,
        "te_corto_efectivo_us": 50, "te_largo_efectivo_us": 2000,
        "stats": {"n_pixels": 4},
    }

    def previo(pi_extra):
        (job_dir / "metadata.json").write_text(
            json.dumps({
                "tipo": "t2_no_separation",
                "input": {
                    "date": "2026-05-18", "folder": "160000_Paciente-999",
                    "algoritmo": "cs",
                },
                "pi": {**base, **pi_extra},
            }),
            encoding="utf-8",
        )
        r = client.get(f"/api/v1/t2-map/{job_id}/pi-info")
        assert r.status_code == 200, r.text
        return r.json()["pi_previo"]["params"]["escala"]

    assert previo({"vmin": 0, "vmax": 100, "escala": "0-100"}) == "0-100"
    assert previo({"vmin": 7.1, "vmax": 9.8, "escala": "auto"}) == "auto"
    assert previo({"vmin": 7.1, "vmax": 9.8}) == "auto"        # anterior al registro
    assert previo({"vmin": 0, "vmax": 100}) == "0-100"        # ídem
