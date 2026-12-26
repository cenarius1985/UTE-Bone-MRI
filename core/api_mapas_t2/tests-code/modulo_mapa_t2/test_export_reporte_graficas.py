"""
Las gráficas de distribución en la interfaz: los mismos datos con los que el
informe PDF dibuja histograma, escala logarítmica, acumulada y señal por eco.

LO QUE AQUÍ SE PROTEGE
----------------------
- `GET /t2-map/{id}/distribucion` devuelve, para cada mapa de la sesión (Total,
  Water, Fat), el histograma propio —idéntico al de `/stats`—, la fracción de
  píxeles en bins logarítmicos comunes, la distribución acumulada y la señal
  media por eco de los píxeles ajustados.
- Los datos se comprueban contra lo que hay en disco, sin pasar por el código
  que los produce: los `.npy` del mapa por un lado y los PNG del phantom
  (S0·e^(−TE/T2), T2 = 800 µs) por el otro.
- La sesión es la del informe: Total, Water y Fat de la misma separación, y es
  la misma se pida desde el mapa que se pida.
- Rango degenerado (todos los T2* iguales) o sin píxeles ajustados: no hay
  histograma logarítmico y la respuesta dice por qué; lo demás viaja igual.
- La serie ya no está en disco: la señal por eco falta y el resto sale.
- Con muchos píxeles la acumulada viaja diezmada, con extremos y forma intactos.
- El informe sigue saliendo después de compartir estas funciones.

Como el resto de la suite, ningún módulo de `app` se importa al nivel superior
(los servicios copian `RESULTS_DIR` / `MAPAS_T2_DIR` al importarse; ver conftest).
"""

import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

FECHA_999 = "2026-05-18"
CARPETA_999 = "160000_Paciente-999"
SEG_EXT = [(2, 2), (14, 2), (14, 14), (2, 14)]
SEG_INT = [(7, 7), (9, 7), (9, 9), (7, 9)]
TES = [50, 100, 200, 500, 1000, 2000]
TE_PHANTOM_US = [50, 100, 200, 500, 1000, 2000]

LOG_NO_DISPONIBLE = "No disponible (sin píxeles ajustados, valores ≤ 0 o rango degenerado)"
URL = "/api/v1/t2-map/{}/distribucion"


# ── Helpers ───────────────────────────────────────────────────────────────────


def _esperar(client, url: str, timeout_s: float = 120.0) -> dict:
    """Espera a que un job llegue a un estado terminal y devuelve su respuesta."""
    limite = time.time() + timeout_s
    while time.time() < limite:
        r = client.get(url)
        assert r.status_code == 200, r.text
        cuerpo = r.json()
        estado = cuerpo.get("overall_status") or cuerpo.get("status")
        if estado in ("COMPLETED", "FAILED", "PARTIAL"):
            return cuerpo
        time.sleep(0.1)
    raise AssertionError(f"{url} no terminó en {timeout_s:.0f} s")


def _pixeles_y_mascara(find_job_dir, job_id: str):
    """Los T2* de los píxeles ajustados tal como están en disco, y su máscara
    (válidos, finitos y por debajo del techo de divergencia)."""
    d = find_job_dir(job_id)
    T2 = np.load(d / "T2_map.npy")
    valid = np.load(d / "valid_mask.npy").astype(bool)
    fitted = valid & np.isfinite(T2) & (np.abs(T2) <= 1e9)
    return T2[fitted], fitted


def _mapa_sintetico(build_job_path_fn, job_id, carpeta, fecha, seg_ref, t2, created_at, wf_ref=None):
    """Un mapa T2* mínimo en disco a partir de la imagen `t2`: lo que es NaN
    queda fuera de la máscara válida."""
    d = build_job_path_fn(job_id, fecha, carpeta)
    d.mkdir(parents=True, exist_ok=True)
    nan = np.isnan(t2)
    np.save(d / "T2_map.npy", t2.astype(np.float32))
    np.save(d / "valid_mask.npy", ~nan)
    np.save(d / "R2_map.npy", np.where(nan, np.nan, 0.999).astype(np.float32))
    np.save(d / "T2_std_map.npy", np.where(nan, np.nan, 1.0).astype(np.float32))
    refs = {"segmentation_ref": seg_ref}
    if wf_ref:
        refs["wf_ref"] = wf_ref
    (d / "metadata.json").write_text(json.dumps({
        "tipo": "t2_map", "created_at": created_at,
        "input": {
            "folder": carpeta, "date": fecha, "algoritmo": "cs", "image_type": "magnitude",
            "te_us_list": TE_PHANTOM_US,
        },
        "params": {"modelo": "mono", "threshold_snr": 5.0},
        "refs": refs,
        "stats": {"n_pixels_fitted": int((~nan).sum()), "n_pixels_failed": 0},
    }), encoding="utf-8")
    return job_id


def _bloque(valores) -> np.ndarray:
    """Imagen 16×16: NaN fuera, los 36 `valores` en el bloque central 6×6."""
    t2 = np.full((16, 16), np.nan, np.float32)
    t2[4:10, 4:10] = np.asarray(valores, dtype=np.float32).reshape(6, 6)
    return t2


def _separacion(build_job_path_fn, wf_id, fecha, carpeta, created_at, seg):
    """El job hmrGC en disco (sólo metadata: alcanza para saber cuál es)."""
    d = build_job_path_fn(wf_id, fecha, carpeta)
    d.mkdir(parents=True, exist_ok=True)
    (d / "metadata.json").write_text(json.dumps({
        "job_id": wf_id, "tipo": "wf_separation", "created_at": created_at,
        "input": {
            "folder": carpeta, "date": fecha, "algoritmo": "cs", "image_type": "magnitude",
            "te_us_list": TE_PHANTOM_US,
        },
        "refs": {"segmentation_ref": seg},
        "stats": {"n_echoes": len(TE_PHANTOM_US), "Ny": 16, "Nx": 16},
    }), encoding="utf-8")


# ── Fixture: un mapa T2 calculado de verdad sobre el phantom 999 ─────────────


@pytest.fixture(scope="module")
def mapa_total_999(client):
    """Segmentación + ajuste reales del phantom 999 (sin separación)."""
    r_seg = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": FECHA_999, "folder": CARPETA_999, "algorithm": "cs", "image_type": "magnitude",
            "reference_te_us": 50, "polygon_external": SEG_EXT, "polygon_internal": SEG_INT,
        },
    )
    assert r_seg.status_code == 201, r_seg.text
    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": FECHA_999, "folder": CARPETA_999, "algorithm": "cs", "image_type": "magnitude",
            "segmentation_id": r_seg.json()["segmentation_id"],
            "modelo": "mono", "threshold_snr": 3.0,
        },
    )
    assert r.status_code == 202, r.text
    job_id = r.json()["job_id"]
    final = _esperar(client, f"/api/v1/t2-map/{job_id}")
    assert final["status"] == "COMPLETED", final.get("error") or final
    return job_id


# ══ 1. Un mapa calculado: las cuatro series, como están en disco ══════════════


def test_un_mapa_calculado_trae_las_cuatro_series_como_estan_en_disco(
    client, find_job_dir, shared_results_dir, mapa_total_999,
):
    r = client.get(URL.format(mapa_total_999))
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["t2_map_id"] == mapa_total_999
    assert cuerpo["log_no_disponible"] is None
    assert cuerpo["nota_senal"]
    # Sin separación la sesión es sólo el Total.
    assert [(s["serie"], s["t2_map_id"]) for s in cuerpo["series"]] == [("total", mapa_total_999)]

    s = cuerpo["series"][0]
    assert s["label"] == "Total"
    px, fitted = _pixeles_y_mascara(find_job_dir, mapa_total_999)
    n = px.size
    assert n > 0

    # El histograma es el mismo de /stats, píxel por píxel.
    stats = client.get(f"/api/v1/t2-map/{mapa_total_999}/stats").json()
    assert s["histograma"] == stats["histogram"]
    assert sum(s["histograma"]["counts"]) == n
    assert s["n_pixels"] == n == stats["n_pixels_fitted"]
    assert s["t2_median_us"] == pytest.approx(float(np.median(px)))

    # Acumulada: los T2* ordenados y el porcentaje que llevan acumulado.
    acum = s["acumulada"]
    assert acum["t2_us"] == np.round(np.sort(px), 3).tolist()
    assert acum["porcentaje"] == np.round(np.arange(1, n + 1) / n * 100.0, 3).tolist()

    # Logarítmico: 50 bins comunes entre el mínimo y el máximo reales; cada
    # serie reparte todos sus píxeles.
    log = s["log"]
    assert len(log["centros_us"]) == 50 == len(log["fraccion"])
    assert sum(log["fraccion"]) == pytest.approx(1.0, abs=1e-4)
    bordes = np.logspace(np.log10(px.min()), np.log10(px.max()), 51)
    bordes[0], bordes[-1] = px.min(), px.max()
    esperado = np.histogram(px, bins=bordes)[0] / n
    assert np.allclose(log["fraccion"], esperado, atol=1e-6)
    centros = np.sqrt(bordes[:-1] * bordes[1:])
    assert np.allclose(log["centros_us"], centros, atol=5e-3)
    assert bordes[0] <= centros[0] < centros[-1] <= bordes[-1]

    # Señal por eco: la media de los píxeles ajustados en los PNG del phantom,
    # leídos con PIL (el ajuste los lee con OpenCV: dos lectores, mismos números).
    d = shared_results_dir / FECHA_999 / CARPETA_999 / "cs" / "png" / "magnitude_alineadas"
    serie = np.stack(
        [np.asarray(Image.open(d / f"meas_MID00023_TE{te}us.png")).astype(float) for te in TES],
        axis=-1,
    )
    assert serie.shape[:2] == fitted.shape
    esperada = serie[fitted].mean(axis=0)
    desvio = serie[fitted].std(axis=0)
    senal = s["senal_por_eco"]
    assert senal is not None, "la serie del phantom está en disco: la señal tiene que viajar"
    assert senal["te_us"] == TES
    assert np.allclose(senal["media"], esperada, atol=0.01)
    assert np.allclose(senal["std"], desvio, atol=0.01)
    # Y es la del phantom: S0·e^(−TE/T2), T2 = 800 µs.
    assert senal["media"][0] == pytest.approx(50000.0 * np.exp(-TES[0] / 800.0), rel=0.02)
    media = np.asarray(senal["media"])
    decai = np.exp(-(np.asarray(TES) - TES[0]) / 800.0)
    assert np.allclose(media / media[0], decai, rtol=0.02)


def test_el_informe_sigue_saliendo_con_las_mismas_funciones(client, mapa_total_999):
    """El informe toma del mismo módulo los bordes logarítmicos y la señal
    media: lo que se ve en la web es lo que se imprime."""
    r = client.get(f"/api/v1/t2-map/{mapa_total_999}/report-pdf")
    assert r.status_code == 200, r.text
    assert r.content[:5] == b"%PDF-"


# ══ 2. La sesión del informe: Total, Water, Fat ═══════════════════════════════


def test_la_sesion_es_la_del_informe_total_water_fat(client, build_job_path_fn):
    fecha, carpeta = "2026-09-24", "101000_Paciente-7001"
    seg = "seg_20260924_095900_abc123"
    sep = "wf_20260924_100100_111111"
    total = "t2_20260924_100000_aaaaaa"
    agua, grasa = "t2w_20260924_100200_bbbbbb", "t2f_20260924_100201_cccccc"
    rangos = {total: (1000, 9000), agua: (500, 3000), grasa: (8000, 20000)}

    def nuevo(job_id, wf_ref=None):
        lo, hi = rangos[job_id]
        return _mapa_sintetico(
            build_job_path_fn, job_id, carpeta, fecha, seg,
            _bloque(np.linspace(lo, hi, 36)), "2026-09-24T10:00:00", wf_ref,
        )

    try:
        _separacion(build_job_path_fn, sep, fecha, carpeta, "2026-09-24T10:01:00", seg)
        nuevo(total)
        nuevo(agua, sep)
        nuevo(grasa, sep)

        for pedido in (total, agua, grasa):
            r = client.get(URL.format(pedido))
            assert r.status_code == 200, r.text
            cuerpo = r.json()
            assert cuerpo["t2_map_id"] == pedido
            assert cuerpo["log_no_disponible"] is None
            assert [(s["serie"], s["label"], s["t2_map_id"]) for s in cuerpo["series"]] == [
                ("total", "Total", total), ("water", "Water", agua), ("fat", "Fat", grasa),
            ]
            for s in cuerpo["series"]:
                lo, hi = rangos[s["t2_map_id"]]
                assert s["n_pixels"] == 36
                assert sum(s["histograma"]["counts"]) == 36
                assert s["acumulada"]["t2_us"][0] == pytest.approx(lo, abs=5e-3)
                assert s["acumulada"]["t2_us"][-1] == pytest.approx(hi, abs=5e-3)
                assert s["acumulada"]["porcentaje"][-1] == 100.0
                assert len(s["log"]["fraccion"]) == 50
                assert sum(s["log"]["fraccion"]) == pytest.approx(1.0, abs=1e-4)
                # La reconstrucción no está en disco: la señal por eco no se inventa.
                assert s["senal_por_eco"] is None
    finally:
        # El sujeto sintético no se queda en el directorio compartido de la sesión.
        shutil.rmtree(build_job_path_fn(total, fecha, carpeta).parents[1], ignore_errors=True)


# ══ 3. Rango degenerado o sin píxeles: se dice, no se rompe ═══════════════════


def test_rango_degenerado_o_sin_pixeles_no_tiene_log_y_lo_dice(client, build_job_path_fn):
    fecha, carpeta = "2026-09-25", "101000_Paciente-7002"
    seg = "seg_20260925_095900_abc123"
    clavado = "t2_20260925_100000_aaaaaa"       # 36 píxeles con el MISMO T2*
    vacio = "t2_20260925_100001_bbbbbb"         # ningún píxel ajustado
    try:
        _mapa_sintetico(
            build_job_path_fn, clavado, carpeta, fecha, seg,
            _bloque(np.full(36, 10000.0)), "2026-09-25T10:00:00",
        )
        _mapa_sintetico(
            build_job_path_fn, vacio, carpeta, fecha, seg,
            np.full((16, 16), np.nan, np.float32), "2026-09-25T10:00:01",
        )

        r = client.get(URL.format(clavado))
        assert r.status_code == 200, r.text
        cuerpo = r.json()
        assert cuerpo["log_no_disponible"] == LOG_NO_DISPONIBLE
        (s,) = cuerpo["series"]
        assert s["n_pixels"] == 36
        assert s["t2_median_us"] == pytest.approx(10000.0)
        # El histograma es el de /stats también aquí (un solo valor: un pico).
        stats_mapa = client.get(f"/api/v1/t2-map/{clavado}/stats").json()
        assert s["histograma"] == stats_mapa["histogram"]
        assert sum(s["histograma"]["counts"]) == 36
        assert s["log"] is None
        assert s["acumulada"]["t2_us"] == [10000.0] * 36
        assert s["acumulada"]["porcentaje"][-1] == 100.0
        assert s["senal_por_eco"] is None
        assert cuerpo["nota_senal"]

        r = client.get(URL.format(vacio))
        assert r.status_code == 200, r.text
        cuerpo = r.json()
        assert cuerpo["log_no_disponible"] == LOG_NO_DISPONIBLE
        (s,) = cuerpo["series"]
        assert s["n_pixels"] == 0
        assert s["histograma"] is None and s["log"] is None and s["acumulada"] is None
        assert s["senal_por_eco"] is None
    finally:
        shutil.rmtree(build_job_path_fn(clavado, fecha, carpeta).parents[1], ignore_errors=True)


# ══ 4. Muchos píxeles: la acumulada viaja diezmada ═══════════════════════════


def test_la_acumulada_con_muchos_pixeles_viaja_diezmada_sin_perder_la_forma(
    client, build_job_path_fn,
):
    from app.services.distribucion_service import MAX_PUNTOS_ACUMULADA

    fecha, carpeta = "2026-09-26", "101000_Paciente-7003"
    job_id = "t2_20260926_100000_aaaaaa"
    lado = 64                                   # 4096 píxeles, todos distintos
    valores = np.linspace(500.0, 50000.0, lado * lado).reshape(lado, lado).astype(np.float32)
    try:
        _mapa_sintetico(build_job_path_fn, job_id, carpeta, fecha, "seg_x", valores, "2026-09-26T10:00:00")

        r = client.get(URL.format(job_id))
        assert r.status_code == 200, r.text
        (s,) = r.json()["series"]
        assert s["n_pixels"] == lado * lado > MAX_PUNTOS_ACUMULADA
        acum = s["acumulada"]
        assert MAX_PUNTOS_ACUMULADA // 2 <= len(acum["t2_us"]) <= MAX_PUNTOS_ACUMULADA
        assert len(acum["porcentaje"]) == len(acum["t2_us"])
        assert acum["t2_us"][0] == pytest.approx(500.0, abs=5e-3)        # el mínimo, siempre
        assert acum["t2_us"][-1] == pytest.approx(50000.0, abs=5e-3)     # el máximo, siempre
        assert acum["porcentaje"][-1] == 100.0
        # Cada punto guardado es un píxel real con su porcentaje real.
        ordenados = np.sort(valores.astype(float).ravel())
        for t2_us, pct in zip(acum["t2_us"], acum["porcentaje"]):
            rango = int(np.argmin(np.abs(ordenados - t2_us)))
            assert t2_us == pytest.approx(ordenados[rango], abs=5e-3)
            assert pct == pytest.approx((rango + 1) / ordenados.size * 100.0, abs=5e-3)
        assert all(b > a for a, b in zip(acum["porcentaje"], acum["porcentaje"][1:]))
        # El resto de las series no se toca.
        assert sum(s["log"]["fraccion"]) == pytest.approx(1.0, abs=1e-4)
        assert sum(s["histograma"]["counts"]) == lado * lado
    finally:
        shutil.rmtree(build_job_path_fn(job_id, fecha, carpeta).parents[1], ignore_errors=True)


# ══ 5. Errores ════════════════════════════════════════════════════════════════


def test_id_invalido_es_400_y_mapa_inexistente_es_404(client, mapa_total_999):
    r = client.get(URL.format("t2_20260101_000000_abcdef"))
    assert r.status_code == 404, r.text
    r = client.get(URL.format("no-es-un-id"))
    assert r.status_code == 400, r.text
