"""
Lo que se lleva el usuario: Excel general, Excel del análisis, informe PDF y la
identidad que viaja con cada análisis.

LO QUE AQUÍ SE PROTEGE
----------------------
- El Excel general (todos los sujetos) descarga un libro legible, se filtra por
  sujeto y por el día de CREACIÓN del análisis, y responde 404 cuando no hay
  nada y 400 cuando el filtro está mal escrito.
- La hoja `Distribucion` reproduce EXACTO el histograma del gráfico «Distribución
  T2* (µs) — histogramas superpuestos»: mismos bins, mismos conteos.
- La hoja `Sujetos` es la que resuelve el cruce: `id_sujeto` ==
  `Paciente.codigo_estudio`, con la ficha al lado. La lista completa de
  registrados —para ver a quién le falta un análisis— sólo va en el libro sin
  filtros.
- El informe sale en tamaño oficio (legal: 8,5 × 14 in), se descarga como
  `<id_análisis>_<id_sujeto>.pdf` y con `inline=1` se abre en el navegador.
- `update_metadata` añade una clave sin pisar las demás y nunca deja un JSON a
  medias (el job desaparecería del historial).
- El historial y lo que se guarda en Mongo (mapas y separaciones) llevan el id
  del sujeto y lo que entró a hmrGC. Se prueba con el transporte capturado:
  sin Mongo.

Ningún módulo de `app` se importa al nivel superior: los servicios copian
`RESULTS_DIR` / `MAPAS_T2_DIR` al importarse, y tienen que ver los directorios
temporales de la sesión (ver conftest).
"""

import io
import json
import re
import shutil
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from openpyxl import load_workbook
from PIL import Image


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


FECHA_999 = "2026-05-18"
CARPETA_999 = "160000_Paciente-999"
ID_SUJETO_999 = "999"
SEG_EXT = [(2, 2), (14, 2), (14, 14), (2, 14)]
SEG_INT = [(7, 7), (9, 7), (9, 9), (7, 9)]

# Un sujeto real: la carpeta de la reconstrucción es `<hora>_<codigo_estudio>`.
SUJETO_TIBIA = "TIBIA-20000921234058"
CARPETA_TIBIA = f"221657_{SUJETO_TIBIA}"
FECHA_TIBIA = "2026-09-21"
TE_PHANTOM_US = [50, 100, 200, 500, 1000, 2000]

# Registrado en `Paciente`, todavía sin ningún análisis.
SUJETO_SIN_ANALISIS = "TIBIA-20001005120000"

# Fichas de `Paciente` como las trae el backend (ya sin las claves internas de
# Parse; las fechas anidadas, en texto).
FICHAS = [
    {
        "codigo_estudio": SUJETO_TIBIA, "sexo": "F", "edad": 41, "sitio_anatomico": "tibia",
        "condicion_riesgo": [],
    },
    {
        "codigo_estudio": ID_SUJETO_999, "sexo": "M", "edad": 30, "sitio_anatomico": "tibia",
        "medidas_us": {"fecha": "2026-05-18T16:00:00.000Z", "ecografia": 4.1},
    },
    {
        "codigo_estudio": SUJETO_SIN_ANALISIS, "sexo": "M", "edad": 27, "sitio_anatomico": "peroné",
    },
]


# ── Módulos de la app, importados DESPUÉS de parchear los directorios ─────────


@pytest.fixture(scope="module", autouse=True)
def _modulos(client):
    global update_metadata, excel_general, reporte_de_analisis, TIMEZONE
    global ALTO_IN, ANCHO_IN, parse_service, StatsNotFoundError
    global PARSE_CLASS_T2MAP, PARSE_CLASS_WF, PARSE_CLASS_SEGMENTATION, PARSE_CLASS_PACIENTE
    global mapas_de_la_sesion, sesiones_de, listar_mapas, separacion_de_la_sesion

    from app.core.config import (
        PARSE_CLASS_PACIENTE, PARSE_CLASS_SEGMENTATION, PARSE_CLASS_T2MAP, PARSE_CLASS_WF,
        TIMEZONE,
    )
    from app.core.storage import update_metadata
    from app.services import parse_service
    from app.services.export_service import (
        listar_mapas, mapas_de_la_sesion, separacion_de_la_sesion, sesiones_de,
)
    from app.services.export_service import excel_general
    from app.services.reporte_service import ALTO_IN, ANCHO_IN, reporte_de_analisis
    from app.services.stats_service import StatsNotFoundError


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


def _paginas_pdf(data: bytes):
    """(nº de páginas, [(ancho, alto) en puntos] de cada MediaBox)."""
    n = len(re.findall(rb"/Type\s*/Page\b", data))
    cajas = [
        (float(w), float(h))
        for w, h in re.findall(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]", data)
    ]
    return n, cajas


def _libro(resp):
    assert "spreadsheetml" in resp.headers["content-type"], resp.headers.get("content-type")
    return load_workbook(io.BytesIO(resp.content))


def _filas(ws):
    """Filas de una hoja como diccionarios {cabecera: valor}."""
    cabecera = [c.value for c in ws[1]]
    return [dict(zip(cabecera, [c.value for c in fila])) for fila in ws.iter_rows(min_row=2)]


def _ids(ws):
    return {str(f["id_sujeto"]) for f in _filas(ws)}


def _leer_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class _Mapa:
    def __init__(self, t2_map_id: str, job_dir: Path):
        self.t2_map_id = t2_map_id
        self.job_dir = job_dir

    @property
    def meta(self) -> dict:
        return _leer_json(self.job_dir / "metadata.json")


class _Captura:
    """Reemplaza el POST a Parse y se queda con los documentos."""

    def __init__(self):
        self.docs = []

    def post(self, clase, doc):
        self.docs.append((clase, doc))
        return "objeto-de-prueba"


def _job_en_disco(build_job_path_fn, job_id: str, fecha: str, carpeta: str) -> Path:
    """Un job sintético con SOLO metadata: alcanza para el historial, y los
    libros de Excel lo ignoran (no tiene T2_map.npy)."""
    d = build_job_path_fn(job_id, fecha, carpeta)
    d.mkdir(parents=True, exist_ok=True)
    (d / "metadata.json").write_text(json.dumps({
        "input": {"folder": carpeta, "date": fecha, "algoritmo": "cs", "image_type": "magnitude"},
        "refs": {}, "stats": {"n_pixels_fitted": 100, "n_echoes": 16},
        "created_at": f"{fecha}T22:00:00",
    }), encoding="utf-8")
    return d


def _segmentar_y_ajustar(client, fecha: str, carpeta: str) -> str:
    r_seg = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": fecha, "folder": carpeta, "algorithm": "cs", "image_type": "magnitude",
            "reference_te_us": 50, "polygon_external": SEG_EXT, "polygon_internal": SEG_INT,
        },
    )
    assert r_seg.status_code == 201, r_seg.text
    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": fecha, "folder": carpeta, "algorithm": "cs", "image_type": "magnitude",
            "segmentation_id": r_seg.json()["segmentation_id"],
            "modelo": "mono", "threshold_snr": 3.0,
        },
    )
    assert r.status_code == 202, r.text
    job_id = r.json()["job_id"]
    final = _esperar(client, f"/api/v1/t2-map/{job_id}")
    assert final["status"] == "COMPLETED", final.get("error") or final
    return job_id


# ── Fixtures: dos mapas T2 listos para exportar ───────────────────────────────


@pytest.fixture(scope="module")
def mapa_total_999(client, find_job_dir):
    """Mapa T2 total del phantom Paciente-999 (sin separación)."""
    job_id = _segmentar_y_ajustar(client, FECHA_999, CARPETA_999)
    return _Mapa(job_id, find_job_dir(job_id))


@pytest.fixture(scope="module")
def mapa_total_tibia(client, shared_results_dir, find_job_dir):
    """Lo mismo, con el nombre REAL de una reconstrucción del estudio:
    `221657_TIBIA-20000921234058`."""
    d = shared_results_dir / FECHA_TIBIA / CARPETA_TIBIA / "cs" / "png" / "magnitude_alineadas"
    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(921)
    for te in TE_PHANTOM_US:
        senal = 50000.0 * np.exp(-te / 800.0)
        img = np.full((16, 16), senal) + rng.normal(0, senal * 0.005, (16, 16))
        Image.fromarray(np.clip(img, 1, 65535).astype(np.uint16)).save(
            d / f"meas_MID00023_TE{te}us.png"
        )
    job_id = _segmentar_y_ajustar(client, FECHA_TIBIA, CARPETA_TIBIA)
    return _Mapa(job_id, find_job_dir(job_id))


@pytest.fixture
def con_fichas(monkeypatch):
    """`Paciente` con dos fichas: un sujeto real registrado y el phantom 999."""
    monkeypatch.setattr(parse_service, "listar_pacientes", lambda: [dict(f) for f in FICHAS])


@pytest.fixture
def parse_capturado(monkeypatch):
    """Parse «configurado», con el POST capturado en vez de enviado."""
    cap = _Captura()
    monkeypatch.setattr(parse_service, "_is_configured", lambda: True)
    monkeypatch.setattr(parse_service, "_post", cap.post)
    return cap


# ══ 1. Excel general (todos los sujetos) ═════════════════════════════════════


def test_sin_filtros_descarga_un_libro_con_las_hojas_de_datos(client, mapa_total_999):
    r = client.get("/api/v1/t2-map/export-excel-general")
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"].startswith("attachment")
    assert re.search(
        r'filename="mapas_t2_todos_\d{8}-\d{4}\.xlsx"', r.headers["content-disposition"],
    ), r.headers["content-disposition"]

    wb = _libro(r)
    assert {
        "Sujetos", "Mapas", "Distribucion", "Distribucion_comun", "Distribucion_log",
        "Percentiles", "Pixeles_T2", "Diccionario",
    } <= set(wb.sheetnames)
    # Toda hoja de datos lleva el id del sujeto.
    for hoja in ("Sujetos", "Mapas", "Distribucion", "Percentiles", "Pixeles_T2"):
        assert ID_SUJETO_999 in _ids(wb[hoja]), hoja

    # El diccionario dice con qué se cruza.
    diccionario = {(f["Hoja"], f["Concepto"]): f["Descripción"] for f in _filas(wb["Diccionario"])}
    assert "Paciente.codigo_estudio" in diccionario[("(todas)", "id_sujeto")]
    assert "Sujetos" in diccionario[("(todas)", "id_sujeto")]


def test_por_sujeto_solo_trae_a_ese_sujeto(client, mapa_total_999, mapa_total_tibia, con_fichas):
    r = client.get("/api/v1/t2-map/export-excel-general", params={"id_sujeto": ID_SUJETO_999})
    assert r.status_code == 200, r.text
    assert re.search(
        rf'filename="mapas_t2_todos_{ID_SUJETO_999}_\d{{8}}-\d{{4}}\.xlsx"',
        r.headers["content-disposition"],
    ), r.headers["content-disposition"]

    wb = _libro(r)
    for hoja in ("Sujetos", "Mapas", "Distribucion", "Percentiles", "Pixeles_T2"):
        assert _ids(wb[hoja]) == {ID_SUJETO_999}, hoja
    # El otro registrado NO aparece con cero análisis: quedó fuera por el filtro.
    (fila,) = _filas(wb["Sujetos"])
    assert fila["n_mapas_t2"] >= 1
    assert mapa_total_999.t2_map_id in json.loads(fila["t2_map_ids"])
    assert fila["paciente.sexo"] == "M"
    assert fila["paciente.edad"] == 30
    # Un valor anidado viaja como texto JSON, legible en la celda.
    assert json.loads(fila["paciente.medidas_us"]) == {
        "fecha": "2026-05-18T16:00:00.000Z", "ecografia": 4.1,
    }


def test_por_sujeto_con_el_nombre_real_del_estudio(client, mapa_total_999, mapa_total_tibia, con_fichas):
    r = client.get("/api/v1/t2-map/export-excel-general", params={"id_sujeto": SUJETO_TIBIA})
    assert r.status_code == 200, r.text
    assert f'filename="mapas_t2_todos_{SUJETO_TIBIA}_' in r.headers["content-disposition"]
    wb = _libro(r)
    for hoja in ("Sujetos", "Mapas", "Distribucion", "Percentiles", "Pixeles_T2"):
        assert _ids(wb[hoja]) == {SUJETO_TIBIA}, hoja
    (fila,) = [
        f for f in _filas(wb["Mapas"]) if f["t2_map_id"] == mapa_total_tibia.t2_map_id
    ]
    assert fila["carpeta_reconstruccion"] == CARPETA_TIBIA
    assert fila["hora_reconstruccion"] == "22:16:57"
    assert fila["serie"] == "Total"


def test_sin_filtros_se_ve_a_quien_le_falta_un_analisis(client, mapa_total_999, mapa_total_tibia, con_fichas):
    r = client.get("/api/v1/t2-map/export-excel-general")
    assert r.status_code == 200, r.text
    sujetos = {f["id_sujeto"]: f for f in _filas(_libro(r)["Sujetos"])}
    assert set(sujetos) == {ID_SUJETO_999, SUJETO_TIBIA, SUJETO_SIN_ANALISIS}
    # Registrado, sin análisis todavía: con su ficha y el contador en cero.
    sin_analisis = sujetos[SUJETO_SIN_ANALISIS]
    assert sin_analisis["n_mapas_t2"] == 0
    assert sin_analisis["paciente.sexo"] == "M"
    assert sin_analisis["paciente.edad"] == 27
    assert sin_analisis["paciente.sitio_anatomico"] == "peroné"
    assert json.loads(sin_analisis["t2_map_ids"]) == []
    assert json.loads(sin_analisis["carpetas_reconstruccion"]) == []
    assert sin_analisis["n_mapas_total"] == 0
    assert sin_analisis["n_sesiones"] == 0
    # La fila del sujeto real, con su análisis y su adquisición.
    real = sujetos[SUJETO_TIBIA]
    assert real["paciente.sexo"] == "F"
    assert real["paciente.edad"] == 41
    assert real["paciente.condicion_riesgo"] == "[]"
    assert mapa_total_tibia.t2_map_id in json.loads(real["t2_map_ids"])
    assert json.loads(real["carpetas_reconstruccion"]) == [CARPETA_TIBIA]
    assert real["n_mapas_t2"] >= 1
    assert real["n_mapas_total"] >= 1
    assert real["n_mapas_water"] == 0
    assert real["n_mapas_fat"] == 0
    assert real["n_sesiones"] >= 1


@pytest.mark.parametrize("params", [
    {"id_sujeto": "NADIE-20000101000000"},
    {"fecha_desde": "2099-01-01"},
    {"fecha_hasta": "2000-01-01"},
    {"fecha_desde": "2099-01-01", "fecha_hasta": "2099-12-31"},
])
def test_sin_analisis_para_los_filtros_es_404_y_lo_dice(client, mapa_total_999, params):
    r = client.get("/api/v1/t2-map/export-excel-general", params=params)
    assert r.status_code == 404, r.text
    assert "No hay análisis" in r.json()["detail"]


@pytest.mark.parametrize("params, fragmento", [
    ({"fecha_desde": "2026-12-31", "fecha_hasta": "2026-01-01"}, "posterior"),
    ({"fecha_desde": "09-12-2026"}, "YYYY-MM-DD"),
    ({"fecha_hasta": "ayer"}, "YYYY-MM-DD"),
    ({"fecha_desde": "2026-13-01"}, "no es una fecha válida"),
    ({"fecha_desde": "2026-02-30"}, "no es una fecha válida"),
])
def test_fechas_mal_escritas_o_invertidas_es_400(client, mapa_total_999, params, fragmento):
    r = client.get("/api/v1/t2-map/export-excel-general", params=params)
    assert r.status_code == 400, r.text
    assert fragmento in r.json()["detail"]


def test_el_rango_de_fechas_mira_el_dia_de_creacion_del_analisis(client, mapa_total_999):
    """La reconstrucción es del 2026-05-18; el análisis se creó hoy. El filtro va
    por la creación, no por la fecha de la reconstrucción. Las fechas se cuentan
    en la zona horaria de `created_at` (America/Santiago)."""
    hoy = datetime.now(TIMEZONE).date()
    ayer = (hoy - timedelta(days=1)).isoformat()
    manana = (hoy + timedelta(days=1)).isoformat()

    r = client.get("/api/v1/t2-map/export-excel-general", params={"fecha_desde": ayer, "fecha_hasta": manana})
    assert r.status_code == 200, r.text
    assert ID_SUJETO_999 in _ids(_libro(r)["Mapas"])

    # Nada creado antes de ayer en un directorio recién creado.
    r = client.get("/api/v1/t2-map/export-excel-general", params={"fecha_hasta": ayer})
    assert r.status_code == 404, r.text


def test_un_sujeto_vacio_no_filtra_por_nada(client, mapa_total_999):
    r = client.get("/api/v1/t2-map/export-excel-general", params={"id_sujeto": ""})
    assert r.status_code == 200, r.text
    assert 'filename="mapas_t2_todos_' in r.headers["content-disposition"]


def test_el_servicio_del_excel_general_levanta_el_mismo_error(client, mapa_total_999):
    with pytest.raises(StatsNotFoundError, match="No hay análisis"):
        excel_general(id_sujeto="NADIE-20000101000000")


# ══ 2. El histograma del gráfico, en tabla ════════════════════════════════════


def test_la_hoja_distribucion_reproduce_el_histograma_del_grafico(client, mapa_total_999):
    """Los bins y conteos EXACTOS con los que se dibujan las barras de
    «Distribución T2* (µs) — histogramas superpuestos», cruzados por id_sujeto."""
    id_ = mapa_total_999.t2_map_id
    stats = client.get(f"/api/v1/t2-map/{id_}/stats", params={"hist_bins": 50}).json()

    r = client.get(f"/api/v1/t2-map/{id_}/export-excel")
    assert r.status_code == 200, r.text
    filas = _filas(_libro(r)["Distribucion"])

    bordes = stats["histogram"]["bins_us"]
    assert len(filas) == len(stats["histogram"]["counts"]) == 50
    assert [f["count"] for f in filas] == stats["histogram"]["counts"]
    assert [f["bin_left_us"] for f in filas] == pytest.approx(bordes[:-1], rel=1e-12)
    assert [f["bin_right_us"] for f in filas] == pytest.approx(bordes[1:], rel=1e-12)
    assert sum(f["count"] for f in filas) == stats["n_pixels_fitted"]
    # Cada fila identifica el sujeto, la adquisición, el análisis y la serie.
    assert {f["id_sujeto"] for f in filas} == {ID_SUJETO_999}
    assert {f["carpeta_reconstruccion"] for f in filas} == {CARPETA_999}
    assert {f["t2_map_id"] for f in filas} == {id_}
    assert {f["serie"] for f in filas} == {"Total"}
    # Los bordes son crecientes y cubren de mínimo a máximo.
    assert all(a["bin_left_us"] < b["bin_left_us"] for a, b in zip(filas, filas[1:]))
    assert all(a["bin_right_us"] == pytest.approx(b["bin_left_us"]) for a, b in zip(filas, filas[1:]))
    assert sum(f["fraccion"] for f in filas) == pytest.approx(1.0)


def test_las_otras_dos_hojas_de_distribucion_usan_bins_comunes(client, mapa_total_999):
    """Sobre LOS MISMOS bins (lineal y log): una columna por serie, para
    superponer en Excel sin rehacer el histograma."""
    id_ = mapa_total_999.t2_map_id
    n_ajustados = client.get(f"/api/v1/t2-map/{id_}/stats").json()["n_pixels_fitted"]
    r = client.get(f"/api/v1/t2-map/{id_}/export-excel")
    wb = _libro(r)

    for hoja, escala in (("Distribucion_comun", "lineal"), ("Distribucion_log", "log")):
        filas = _filas(wb[hoja])
        assert len(filas) == 50, hoja
        assert {f["escala"] for f in filas} == {escala}
        assert {f["id_sujeto"] for f in filas} == {ID_SUJETO_999}
        assert {f["t2_map_id_total"] for f in filas} == {id_}
        assert "Water_count" not in filas[0]          # esta sesión no tiene agua/grasa
        assert sum(f["Total_count"] for f in filas) == n_ajustados
        assert sum(f["Total_fraccion"] for f in filas) == pytest.approx(1.0)
        assert all(a["bin_left_us"] < b["bin_left_us"] for a, b in zip(filas, filas[1:]))


def test_las_hojas_de_la_mascara_y_el_histograma_llevan_al_sujeto(client, mapa_total_999):
    id_ = mapa_total_999.t2_map_id
    r = client.get(f"/api/v1/t2-map/{id_}/export-excel")
    wb = _libro(r)

    for hoja in ("T2_pixels", "Histograma", "Mask"):
        filas = _filas(wb[hoja])
        assert len(filas) > 0, hoja
        assert {str(f["id_sujeto"]) for f in filas} == {ID_SUJETO_999}, hoja
    # `Histograma` (la hoja histórica) es el mismo histograma, con menos columnas.
    histograma = _filas(wb["Histograma"])
    assert [f["count"] for f in histograma] == [f["count"] for f in _filas(wb["Distribucion"])]
    assert {f["t2_map_id"] for f in histograma} == {id_}
    # La máscara: los vértices de los polígonos de la segmentación.
    mascara = _filas(wb["Mask"])
    assert [f["vertex_idx"] for f in mascara] == list(range(len(SEG_EXT)))
    assert [f["external_x"] for f in mascara] == [v[0] for v in SEG_EXT]
    assert {f["area_cortical_px"] for f in mascara} == {mascara[0]["area_cortical_px"]}
    assert mascara[0]["area_cortical_px"] > 0


def test_la_tabla_de_pixeles_es_lo_que_reportan_los_stats(client, mapa_total_999):
    id_ = mapa_total_999.t2_map_id
    stats = client.get(f"/api/v1/t2-map/{id_}/stats").json()
    r = client.get(f"/api/v1/t2-map/{id_}/export-excel")
    filas = _filas(_libro(r)["T2_pixels"])

    t2 = np.array([f["T2_us"] for f in filas], dtype=float)
    assert len(filas) == stats["n_pixels_fitted"]
    # /stats resume sobre el mapa float32; la tabla lleva cada píxel tal cual.
    assert np.median(t2) == pytest.approx(stats["t2_median_us"], rel=1e-6)
    assert np.mean(t2) == pytest.approx(stats["t2_mean_us"], rel=1e-6)
    assert min(t2) == pytest.approx(stats["histogram"]["bins_us"][0], rel=1e-9)
    assert max(t2) == pytest.approx(stats["histogram"]["bins_us"][-1], rel=1e-9)
    # Cada píxel con su posición, su incertidumbre y su R².
    assert all(0 <= f["R2"] <= 1 for f in filas)
    assert all(f["T2_std_us"] > 0 for f in filas)


def test_un_mapa_de_rango_degenerado_no_rompe_ni_su_libro_ni_el_de_todos(client, build_job_path_fn, mapa_total_999):
    """Todos los píxeles con el MISMO T2* (p. ej. todos clavados en un tope del
    ajuste): sin rango no hay bins comunes —la hoja lo dice—, pero su libro, su
    informe y el Excel de TODOS los sujetos tienen que salir igual."""
    job_id = "t2_20260921_230000_badc0d"
    carpeta = "230000_Paciente-2468"
    d = build_job_path_fn(job_id, FECHA_TIBIA, carpeta)
    d.mkdir(parents=True)
    T2 = np.full((16, 16), np.nan, np.float32)
    T2[4:10, 4:10] = 100000.0
    nan = np.isnan(T2)
    np.save(d / "T2_map.npy", T2)
    np.save(d / "valid_mask.npy", ~nan)
    np.save(d / "R2_map.npy", np.where(nan, np.nan, 0.999).astype(np.float32))
    np.save(d / "T2_std_map.npy", np.where(nan, np.nan, 1.0).astype(np.float32))
    (d / "metadata.json").write_text(json.dumps({
        "tipo": "t2_map", "created_at": "2026-09-21T23:00:00",
        "input": {
            "folder": carpeta, "date": FECHA_TIBIA, "algoritmo": "cs", "image_type": "magnitude",
            "te_us_list": TE_PHANTOM_US, "fuente": {"formato": "png"},
        },
        "params": {"modelo": "mono", "threshold_snr": 5.0},
        "refs": {},
        "stats": {"n_pixels_fitted": 36, "n_pixels_failed": 0},
    }), encoding="utf-8")

    stats = client.get(f"/api/v1/t2-map/{job_id}/stats")
    assert stats.status_code == 200, stats.text
    assert stats.json()["n_pixels_fitted"] == 36

    # Su libro: el histograma propio existe; los bins comunes no pueden ser.
    r = client.get(f"/api/v1/t2-map/{job_id}/export-excel")
    assert r.status_code == 200, r.text
    assert f'filename="{job_id}_2468.xlsx"' in r.headers["content-disposition"]
    wb = _libro(r)
    assert sum(f["count"] for f in _filas(wb["Distribucion"])) == 36
    for hoja in ("Distribucion_comun", "Distribucion_log"):
        (fila,) = _filas(wb[hoja])
        assert fila["nota"] == "Rango degenerado"
        assert fila["id_sujeto"] == "2468"
    assert len(_filas(wb["T2_pixels"])) == 36

    # El de todos: la sesión degenerada no se lleva por delante a las demás.
    r = client.get("/api/v1/t2-map/export-excel-general")
    assert r.status_code == 200, r.text
    assert {"2468", ID_SUJETO_999} <= _ids(_libro(r)["Mapas"])

    # Y su informe.
    r = client.get(f"/api/v1/t2-map/{job_id}/report-pdf")
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF")
    paginas, cajas = _paginas_pdf(r.content)
    assert paginas >= 4
    assert all((w, h) == (612.0, 1008.0) for w, h in cajas)


def test_el_mapa_total_no_tiene_r2s_de_origen_pero_las_columnas_van(client, mapa_total_999):
    id_ = mapa_total_999.t2_map_id
    r = client.get(f"/api/v1/t2-map/{id_}/export-excel")
    wb = _libro(r)
    filas = _filas(wb["T2_pixels"])
    assert all(f["R2s_origen_s_inv"] is None for f in filas)
    assert all(f["T2_origen_us"] is None for f in filas)
    assert all(f["dif_T2_vs_origen_pct"] is None for f in filas)
    # Sin separación no hay hojas de la sesión ni de hmrGC.
    assert "Pixeles_sesion" not in wb.sheetnames
    assert "Pixeles_water" not in wb.sheetnames


def test_el_excel_de_un_analisis_dice_de_donde_viene_la_serie(client, mapa_total_999):
    id_ = mapa_total_999.t2_map_id
    r = client.get(f"/api/v1/t2-map/{id_}/export-excel")
    assert r.status_code == 200, r.text
    assert f'filename="{id_}_{ID_SUJETO_999}.xlsx"' in r.headers["content-disposition"]

    resumen = {
        fila[0].value: fila[1].value
        for fila in _libro(r)["Resumen"].iter_rows(min_row=2, max_col=2)
    }
    assert resumen["id_sujeto"] == ID_SUJETO_999
    assert resumen["t2_map_id"] == id_
    assert resumen["serie"] == "Total"
    assert resumen["carpeta_reconstruccion"] == CARPETA_999
    assert resumen["n_ecos"] == len(TE_PHANTOM_US)
    # El mapa total se ajusta sobre ecos medidos: no declara serie separada.
    assert "modelo_serie.r2_compartido" not in resumen
    assert "hmrgc_entrada" not in resumen
    assert resumen["stats.n_pixels_fitted"] == resumen["n_pixels_fitted"]


def test_el_excel_de_un_analisis_del_estudio_lleva_el_codigo_estudio(client, mapa_total_tibia):
    id_ = mapa_total_tibia.t2_map_id
    r = client.get(f"/api/v1/t2-map/{id_}/export-excel")
    assert r.status_code == 200, r.text
    assert f'filename="{id_}_{SUJETO_TIBIA}.xlsx"' in r.headers["content-disposition"]
    wb = _libro(r)

    resumen = {
        fila[0].value: fila[1].value
        for fila in wb["Resumen"].iter_rows(min_row=2, max_col=2)
    }
    assert resumen["id_sujeto"] == SUJETO_TIBIA
    assert resumen["carpeta_reconstruccion"] == CARPETA_TIBIA
    assert resumen["hora_reconstruccion"] == "22:16:57"
    # Y en todas las hojas de datos: un píxel de este análisis se lleva a su sujeto.
    for hoja in ("T2_pixels", "Histograma", "Mask"):
        assert {str(f["id_sujeto"]) for f in _filas(wb[hoja])} == {SUJETO_TIBIA}, hoja


# ══ 3. Informe PDF en tamaño oficio ══════════════════════════════════════════


def test_el_informe_se_descarga_en_oficio(client, mapa_total_999):
    id_ = mapa_total_999.t2_map_id
    r = client.get(f"/api/v1/t2-map/{id_}/report-pdf")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/pdf")
    assert r.headers["content-disposition"] == f'attachment; filename="{id_}_{ID_SUJETO_999}.pdf"'

    data = r.content
    assert data.startswith(b"%PDF")
    assert data.rstrip().endswith(b"%%EOF")
    # Oficio = legal: 8,5 × 14 in = 612 × 1008 puntos, en TODAS las páginas.
    assert (ANCHO_IN, ALTO_IN) == (8.5, 14.0)
    paginas, cajas = _paginas_pdf(data)
    assert paginas >= 4
    assert len(cajas) == paginas
    assert all((w, h) == (612.0, 1008.0) for w, h in cajas)


def test_el_informe_de_un_analisis_del_estudio_lleva_el_codigo_estudio(client, mapa_total_tibia):
    id_ = mapa_total_tibia.t2_map_id
    r = client.get(f"/api/v1/t2-map/{id_}/report-pdf")
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"] == f'attachment; filename="{id_}_{SUJETO_TIBIA}.pdf"'
    paginas, cajas = _paginas_pdf(r.content)
    assert paginas >= 4
    assert all((w, h) == (612.0, 1008.0) for w, h in cajas)


def test_el_informe_se_abre_en_el_navegador_con_inline(client, mapa_total_999):
    id_ = mapa_total_999.t2_map_id
    r = client.get(f"/api/v1/t2-map/{id_}/report-pdf", params={"inline": 1})
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"] == f'inline; filename="{id_}_{ID_SUJETO_999}.pdf"'

    # Con `inline=0` (el default) descarga.
    r = client.get(f"/api/v1/t2-map/{id_}/report-pdf", params={"inline": 0})
    assert r.headers["content-disposition"].startswith("attachment")


def test_el_informe_de_un_analisis_que_no_existe_es_404(client):
    r = client.get("/api/v1/t2-map/t2_20260518_999999_aaaaaa/report-pdf")
    assert r.status_code == 404


def test_el_informe_con_id_invalido_es_400(client):
    r = client.get("/api/v1/t2-map/no-es-un-id/report-pdf")
    assert r.status_code == 400


@pytest.mark.parametrize("inline", ["5", "-1", "abc", "2"])
def test_inline_fuera_de_cero_y_uno_es_422(client, mapa_total_999, inline):
    r = client.get(
        f"/api/v1/t2-map/{mapa_total_999.t2_map_id}/report-pdf", params={"inline": inline},
    )
    assert r.status_code == 422


def test_nada_invade_el_pie_en_ninguna_pagina(mapa_total_999, mapa_total_tibia):
    for mapa, id_sujeto in ((mapa_total_999, ID_SUJETO_999), (mapa_total_tibia, SUJETO_TIBIA)):
        diagnostico: dict = {}
        data, nombre = reporte_de_analisis(mapa.t2_map_id, diagnostico)
        assert data.startswith(b"%PDF")
        paginas, cajas = _paginas_pdf(data)
        assert paginas >= 4
        assert len(cajas) == paginas
        assert all((w, h) == (612.0, 1008.0) for w, h in cajas)
        # El cursor final de cada página, por encima del pie.
        y_final = diagnostico["y_final"]
        assert set(y_final) == set(range(1, paginas + 1))
        assert all(y <= ALTO_IN - 0.55 + 1e-6 for y in y_final.values())
        assert diagnostico["id_sujeto"] == id_sujeto
        assert nombre == f"{mapa.t2_map_id}_{id_sujeto}.pdf"
        # El zoom de los mapas: un cuadrado dentro de la imagen 16×16.
        y0, y1, x0, x1 = diagnostico["recorte"]
        assert 0 <= y0 < y1 <= 16 and 0 <= x0 < x1 <= 16
        assert y1 - y0 == x1 - x0


def test_el_informe_de_un_analisis_inexistente_levanta_el_error_del_servicio(mapa_total_999):
    with pytest.raises(StatsNotFoundError):
        reporte_de_analisis("t2_20260518_999999_aaaaaa")


# ══ 4. Historial: el id del sujeto en cada ítem ══════════════════════════════


def test_el_historial_lleva_el_id_del_sujeto(client, mapa_total_999, mapa_total_tibia, build_job_path_fn):
    # Dos adquisiciones del mismo sujeto real: carpetas distintas, mismo id.
    a = _job_en_disco(build_job_path_fn, "t2_20260921_215201_ef4395", FECHA_TIBIA, CARPETA_TIBIA)
    b = _job_en_disco(
        build_job_path_fn, "t2_20261001_093015_c0ffee", "2026-10-01", f"093015_{SUJETO_TIBIA}",
    )

    r = client.get("/api/v1/history", params={"limit": 500})
    assert r.status_code == 200, r.text
    por_job = {it["job_id"]: it for it in r.json()["items"]}
    for job_id, carpeta in ((a.name, CARPETA_TIBIA), (b.name, f"093015_{SUJETO_TIBIA}")):
        assert por_job[job_id]["id_sujeto"] == SUJETO_TIBIA
        assert por_job[job_id]["carpeta_reconstruccion"] == carpeta
        # `paciente_id` no se toca: las consultas anteriores siguen igual.
        assert por_job[job_id]["paciente_id"] == carpeta
    assert por_job[mapa_total_999.t2_map_id]["id_sujeto"] == ID_SUJETO_999
    assert por_job[mapa_total_999.t2_map_id]["paciente_id"] == ID_SUJETO_999
    assert por_job[mapa_total_tibia.t2_map_id]["id_sujeto"] == SUJETO_TIBIA

    # El filtro anterior sigue filtrando por `paciente_id`.
    r = client.get("/api/v1/history", params={"paciente_id": ID_SUJETO_999, "limit": 500})
    assert r.status_code == 200, r.text
    assert r.json()["items"]
    assert {it["paciente_id"] for it in r.json()["items"]} == {ID_SUJETO_999}
    assert {it["id_sujeto"] for it in r.json()["items"]} == {ID_SUJETO_999}


def test_con_parse_el_id_sale_de_la_carpeta_del_documento(
    client, monkeypatch, build_job_path_fn, mapa_total_999,
):
    """Con Parse configurado (producción) el historial sale de Mongo: el id del
    sujeto se deriva de `carpeta_reconstruccion`, y los documentos cuya carpeta
    ya no existe en disco no se listan (darían 404 al descargar)."""
    wf_id = "wf_20260921_220444_f19eb8"
    _job_en_disco(build_job_path_fn, wf_id, FECHA_TIBIA, CARPETA_TIBIA)
    docs = {
        PARSE_CLASS_T2MAP: [
            {"objectId": "o1", "t2_map_id": mapa_total_999.t2_map_id, "paciente_id": "999",
             "fecha_reconstruccion": FECHA_999, "carpeta_reconstruccion": CARPETA_999,
             "createdAt": "2026-12-09T22:00:00.000Z", "n_pixels_fit": 160},
            # Huérfano: su carpeta ya no existe en disco.
            {"objectId": "o2", "t2_map_id": "t2_20260921_999999_ffffff", "paciente_id": "x",
             "fecha_reconstruccion": FECHA_TIBIA, "carpeta_reconstruccion": CARPETA_TIBIA,
             "createdAt": "2026-12-09T22:05:00.000Z"},
        ],
        PARSE_CLASS_WF: [
            {"objectId": "o3", "wf_id": wf_id, "paciente_id": CARPETA_TIBIA,
             "fecha_reconstruccion": FECHA_TIBIA, "carpeta_reconstruccion": CARPETA_TIBIA,
             "createdAt": "2026-12-09T22:10:00.000Z", "fase_preservada": False},
        ],
        PARSE_CLASS_SEGMENTATION: [],
    }
    consultas = []

    def fake_query(class_name, where=None, limit=100, order=None):
        consultas.append((class_name, where, limit))
        return [
            dict(d) for d in docs[class_name]
            if not where or d.get("paciente_id") == where.get("paciente_id")
        ]

    monkeypatch.setattr(parse_service, "_is_configured", lambda: True)
    monkeypatch.setattr(parse_service, "_query", fake_query)

    r = client.get("/api/v1/history", params={"limit": 500})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert {it["job_id"] for it in items} == {mapa_total_999.t2_map_id, wf_id}
    assert items[0]["job_id"] == wf_id                      # más reciente primero
    wf = next(it for it in items if it["job_id"] == wf_id)
    assert wf["kind"] == "wf"
    assert wf["id_sujeto"] == SUJETO_TIBIA
    assert wf["base_url"] == f"/mapas-t2-files/{FECHA_TIBIA}/{CARPETA_TIBIA}/{wf_id}"
    mapa = next(it for it in items if it["job_id"] == mapa_total_999.t2_map_id)
    assert mapa["id_sujeto"] == ID_SUJETO_999
    assert mapa["base_url"].endswith(f"/{CARPETA_999}/{mapa_total_999.t2_map_id}")
    # Las tres colecciones, con el límite pedido.
    assert {c[0] for c in consultas} == {PARSE_CLASS_T2MAP, PARSE_CLASS_WF, PARSE_CLASS_SEGMENTATION}
    assert all(c[2] == 500 and c[1] is None for c in consultas)

    # El filtro por paciente viaja a las tres consultas.
    consultas.clear()
    r = client.get("/api/v1/history", params={"paciente_id": CARPETA_TIBIA, "limit": 500})
    assert [it["job_id"] for it in r.json()["items"]] == [wf_id]
    assert len(consultas) == 3
    assert all(c[1] == {"paciente_id": CARPETA_TIBIA} for c in consultas)


# ══ 5. update_metadata: trazabilidad que no puede romper el job ══════════════


def test_update_metadata_anade_una_clave_sin_tocar_las_demas(build_job_path_fn):
    d = build_job_path_fn("t2_20260518_120000_aaaaaa", FECHA_999, CARPETA_999)
    d.mkdir(parents=True)
    original = {
        "t2_map_id": "t2_20260518_120000_aaaaaa", "status": "COMPLETED",
        "stats": {"n_pixels_fitted": 160}, "nota": "ñ ü — acentos",
    }
    (d / "metadata.json").write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")

    assert update_metadata(d, "pi", {"te_corto_efectivo_us": 50, "te_largo_efectivo_us": 2500}) is True
    guardado = _leer_json(d / "metadata.json")
    assert guardado == {
        **original, "pi": {"te_corto_efectivo_us": 50, "te_largo_efectivo_us": 2500},
    }
    assert guardado["nota"] == "ñ ü — acentos"

    # Reemplaza una clave que ya existía.
    assert update_metadata(d, "status", "UPDATED") is True
    assert _leer_json(d / "metadata.json")["status"] == "UPDATED"
    assert not (d / "metadata.json.tmp").exists()


def test_update_metadata_crea_el_archivo_si_falta(build_job_path_fn):
    d = build_job_path_fn("t2_20260518_120001_bbbbbb", FECHA_999, CARPETA_999)
    d.mkdir(parents=True)
    assert update_metadata(d, "pi", {"te": 50}) is True
    assert _leer_json(d / "metadata.json") == {"pi": {"te": 50}}


def test_update_metadata_no_deja_un_json_a_medias(build_job_path_fn):
    """Si no puede guardar, el archivo queda EXACTAMENTE como estaba: un JSON
    truncado haría desaparecer el job del historial."""
    # JSON truncado.
    d = build_job_path_fn("t2_20260518_120003_dddddd", FECHA_999, CARPETA_999)
    d.mkdir(parents=True)
    roto = '{"t2_map_id": "t2_20260518_120003_dddddd", "stats": {'
    (d / "metadata.json").write_text(roto, encoding="utf-8")
    assert update_metadata(d, "pi", 1) is False
    assert (d / "metadata.json").read_text(encoding="utf-8") == roto
    assert not (d / "metadata.json.tmp").exists()

    # Un JSON que no es un objeto.
    (d / "metadata.json").write_text("[1, 2, 3]", encoding="utf-8")
    assert update_metadata(d, "pi", 1) is False
    assert (d / "metadata.json").read_text(encoding="utf-8") == "[1, 2, 3]"

    # Un valor que no se puede serializar: nada a medias.
    (d / "metadata.json").write_text('{"status": "COMPLETED"}', encoding="utf-8")
    assert update_metadata(d, "pi", {"te": {50, 100}}) is False
    assert (d / "metadata.json").read_text(encoding="utf-8") == '{"status": "COMPLETED"}'
    assert not (d / "metadata.json.tmp").exists()


# ══ 6. Lo que se guarda en Mongo ═════════════════════════════════════════════


def test_el_doc_del_mapa_lleva_el_id_del_sujeto(parse_capturado):
    metadata = {
        "input": {
            "folder": CARPETA_TIBIA, "date": FECHA_TIBIA, "algoritmo": "cs",
            "image_type": "magnitude", "te_us_list": [30, 50, 100],
            "fuente": {
                "formato": "npy", "origen": "serie_sintetica_desde_mapas_hmrgc",
                "r2_compartido": True, "decaimiento_intacto": True,
            },
        },
        "params": {"modelo": "mono", "threshold_snr": 5.0},
        "refs": {"segmentation_ref": "seg_20260921_202042_5df363", "wf_ref": "wf_20260921_220444_f19eb8"},
        "stats": {"n_pixels_fitted": 281, "n_pixels_failed": 1},
        "elapsed_s": 1.5,
    }
    oid = parse_service.save_t2_map("t2w_20261209_215201_b90b67", metadata, serie="water")
    assert oid == "objeto-de-prueba"
    ((clase, doc),) = parse_capturado.docs
    assert clase == PARSE_CLASS_T2MAP
    assert doc["t2_map_id"] == "t2w_20261209_215201_b90b67"
    assert doc["id_sujeto"] == SUJETO_TIBIA
    assert doc["carpeta_reconstruccion"] == CARPETA_TIBIA
    # `paciente_id` se mantiene tal cual: las consultas anteriores filtran por él.
    assert doc["paciente_id"] == CARPETA_TIBIA
    assert doc["modo"] == "water" and doc["serie"] == "water"
    # La serie nace de un R2* compartido, y eso viaja con el documento.
    assert doc["r2_compartido"] is True
    assert doc["origen_serie"] == "serie_sintetica_desde_mapas_hmrgc"
    assert doc["fuente_formato"] == "npy"
    assert doc["wf_separation_ref"] == "wf_20260921_220444_f19eb8"
    assert doc["files"]["t2_map"] == "/mapas-t2-files/t2w_20261209_215201_b90b67/T2_map.npy"


def test_el_doc_del_mapa_total_no_declara_serie_separada(parse_capturado):
    metadata = {
        "input": {"folder": CARPETA_999, "date": FECHA_999, "algoritmo": "cs",
                  "image_type": "magnitude", "te_us_list": TE_PHANTOM_US},
        "params": {"modelo": "mono", "threshold_snr": 3.0},
        "refs": {"segmentation_ref": "seg_20260518_160000_abc123"},
        "stats": {"n_pixels_fitted": 160, "n_pixels_failed": 0},
    }
    parse_service.save_t2_map("t2_20260518_160500_abc123", metadata)
    ((clase, doc),) = parse_capturado.docs
    assert clase == PARSE_CLASS_T2MAP
    assert doc["id_sujeto"] == ID_SUJETO_999
    assert doc["paciente_id"] == ID_SUJETO_999
    assert doc["modo"] == "no_separation" and doc["serie"] is None
    assert doc["r2_compartido"] is None
    assert doc["origen_serie"] is None


def test_el_doc_de_la_separacion_dice_que_entro_a_hmrgc_y_si_hubo_fase(parse_capturado):
    metadata = {
        "input": {
            "folder": CARPETA_999, "date": FECHA_999, "algoritmo": "cs",
            "image_type": "magnitude", "te_us_list": TE_PHANTOM_US,
            "entrada_hmrgc": {
                "tipo": "magnitud", "formato": "png", "fase_preservada": False,
                "serie_compleja_disponible": True,
            },
        },
        "params": {"field_strength_T": 0.55},
        "refs": {"segmentation_ref": "seg_20260518_160000_abc123"},
        "stats": {"n_echoes": len(TE_PHANTOM_US)},
        "elapsed_s": 2.0,
        "modelo_serie": {
            "r2_compartido": True,
            "rejilla_r2s_hmrgc": {"r2s_paso_s_inv": 2.0, "t2_max_representable_ms": 500.0},
        },
    }
    parse_service.save_wf_separation("wf_20260518_161000_def456", metadata)
    ((clase, doc),) = parse_capturado.docs
    assert clase == PARSE_CLASS_WF
    assert doc["wf_id"] == "wf_20260518_161000_def456"
    assert doc["id_sujeto"] == ID_SUJETO_999
    assert doc["entrada_hmrgc"] == "magnitud"
    assert doc["fase_preservada"] is False
    assert doc["serie_compleja_disponible"] is True
    assert doc["r2_compartido"] is True
    assert doc["r2s_paso_rejilla_s_inv"] == 2.0
    assert doc["n_echoes"] == len(TE_PHANTOM_US)


def test_el_doc_de_una_separacion_vieja_no_inventa_fase(parse_capturado):
    """Una separación anterior a `entrada_hmrgc`: los campos nuevos van vacíos,
    no en falso."""
    metadata = {
        "input": {"folder": CARPETA_999, "date": FECHA_999, "te_us_list": TE_PHANTOM_US},
        "params": {}, "refs": {}, "stats": {"n_echoes": 6},
    }
    parse_service.save_wf_separation("wf_20260518_161101_aaa000", metadata)
    ((_, doc),) = parse_capturado.docs
    assert doc["id_sujeto"] == ID_SUJETO_999
    assert doc["entrada_hmrgc"] is None
    assert doc["fase_preservada"] is None
    assert doc["r2_compartido"] is None
    assert doc["r2s_paso_rejilla_s_inv"] is None


def test_sin_parse_configurado_no_se_guarda_nada(monkeypatch):
    envios = []
    monkeypatch.setattr(parse_service, "_is_configured", lambda: False)
    monkeypatch.setattr(parse_service, "_post", lambda *args: envios.append(args))
    assert parse_service.save_t2_map("t2_20260518_120000_aaaaaa", {}) is None
    assert parse_service.save_wf_separation("wf_20260518_120000_aaaaaa", {}) is None
    assert parse_service.save_segmentation({}) is None
    assert envios == []


def test_las_fichas_de_los_sujetos_se_leen_sin_claves_internas(monkeypatch):
    crudos = [
        {"objectId": "x1", "createdAt": {"__type": "Date", "iso": "2026-09-21T22:40:58.000Z"},
         "updatedAt": "2026-09-21T22:40:58.000Z", "ACL": {"*": {"read": True}}, "_id": "abc",
         "codigo_estudio": SUJETO_TIBIA, "sexo": "F", "edad": 41, "sitio_anatomico": "tibia"},
        {"objectId": "x2", "_created_at": "2026-10-01T09:30:15.000Z", "codigo_estudio": "TIBIA-20001001093015",
         "sexo": "M", "edad": 35,
         "medidas": {"fecha": {"__type": "Date", "iso": "2026-10-01T09:30:15.000Z"}, "indice": 3.2}},
    ]
    consultas = []

    def fake_query(class_name, where=None, limit=100, order=None):
        consultas.append((class_name, limit, order))
        return [dict(d) for d in crudos]

    monkeypatch.setattr(parse_service, "_query", fake_query)
    fichas = parse_service.listar_pacientes()
    assert consultas == [(PARSE_CLASS_PACIENTE, 1000, "codigo_estudio")]
    assert [f["codigo_estudio"] for f in fichas] == [SUJETO_TIBIA, "TIBIA-20001001093015"]
    # Ni las claves internas de Parse ni sus fechas envueltas.
    assert set(fichas[0]) == {"codigo_estudio", "sexo", "edad", "sitio_anatomico"}
    assert fichas[1]["medidas"] == {"fecha": "2026-10-01T09:30:15.000Z", "indice": 3.2}
    assert "_id" not in fichas[0] and "_created_at" not in fichas[1]


# ── Una sesión no mezcla mapas de dos separaciones ───────────────────────────
#
# Reprocesar un sujeto con la misma máscara deja, en la misma sesión (misma
# reconstrucción + segmentación), mapas Water/Fat nacidos de DOS jobs hmrGC.
# Son dos medidas distintas: poner el water de uno al lado del fat del otro en
# una misma tabla los hace pasar por una sola sesión.


def _mapa_sintetico(
    build_job_path_fn, job_id, carpeta, fecha, created_at, seg_ref, wf_ref=None,
):
    """Un mapa T2* mínimo en disco (36 píxeles con el mismo T2*), con su
    segmentación y —si es water/fat— la separación de la que nace."""
    d = build_job_path_fn(job_id, fecha, carpeta)
    d.mkdir(parents=True, exist_ok=True)
    T2 = np.full((16, 16), np.nan, np.float32)
    T2[4:10, 4:10] = 10000.0
    nan = np.isnan(T2)
    np.save(d / "T2_map.npy", T2)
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
            "te_us_list": TE_PHANTOM_US, "fuente": {"formato": "npy"},
        },
        "params": {"modelo": "mono", "threshold_snr": 5.0},
        "refs": refs,
        "stats": {"n_pixels_fitted": 36, "n_pixels_failed": 0},
    }), encoding="utf-8")
    return job_id


def test_una_sesion_no_mezcla_mapas_de_dos_separaciones(client, build_job_path_fn):
    fecha, carpeta, sujeto = "2026-09-22", "101000_Paciente-4321", "4321"
    seg = "seg_20260922_095900_abc123"
    sep1, sep2 = "wf_20260922_100100_111111", "wf_20260922_110000_222222"
    total = "t2_20260922_100000_aaaaaa"
    agua_1, grasa_1 = "t2w_20260922_100200_bbbbbb", "t2f_20260922_100201_cccccc"
    agua_2, grasa_2 = "t2w_20260922_110100_dddddd", "t2f_20260922_120100_eeeeee"
    agua_sin_sep = "t2w_20260922_090000_f0f0f0"      # anterior, sin separación conocida

    def nuevo(job_id, created_at, wf_ref=None):
        return _mapa_sintetico(build_job_path_fn, job_id, carpeta, fecha, created_at, seg, wf_ref)

    def sesion(job_id):
        return [m.t2_map_id for m in mapas_de_la_sesion(job_id)]

    def bloques():
        return [[m.t2_map_id for m in s] for s in sesiones_de(listar_mapas(id_sujeto=sujeto))]

    def separacion(wf_id, created_at):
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

    try:
        separacion(sep1, "2026-09-22T10:01:00")
        nuevo(total, "2026-09-22T10:00:00")
        nuevo(agua_sin_sep, "2026-09-22T09:00:00")
        nuevo(agua_1, "2026-09-22T10:02:00", sep1)
        nuevo(grasa_1, "2026-09-22T10:03:00", sep1)
        # La 2ª separación, todavía sin su mapa de grasa.
        nuevo(agua_2, "2026-09-22T11:01:00", sep2)

        # A la separación nueva no se le presta la grasa de la vieja…
        assert sesion(agua_2) == [total, agua_2]
        # …y el análisis antiguo sigue completo con la SUYA, que ya no es la más reciente.
        assert sesion(agua_1) == [total, agua_1, grasa_1]
        # El Total (serie medida) va con la separación más reciente.
        assert sesion(total) == [total, agua_2]

        separacion(sep2, "2026-09-22T11:00:00")

        # El libro de todos: un bloque por separación, el más reciente primero.
        assert bloques() == [
            [total, agua_2],
            [total, agua_1, grasa_1],
            [total, agua_sin_sep],
        ]

        # Cuando aparece la grasa de la separación nueva, cada una queda con la suya.
        nuevo(grasa_2, "2026-09-22T12:01:00", sep2)
        assert sesion(agua_2) == [total, agua_2, grasa_2]
        assert sesion(agua_1) == [total, agua_1, grasa_1]
        assert sesion(grasa_1) == [total, agua_1, grasa_1]      # visto desde la grasa también
        assert sesion(total) == [total, agua_2, grasa_2]
        assert bloques() == [
            [total, agua_2, grasa_2],
            [total, agua_1, grasa_1],
            [total, agua_sin_sep],
        ]

        # Los mapas de hmrGC que acompañan a un análisis son los de SU separación,
        # no los del job más reciente de la sesión.
        assert separacion_de_la_sesion(mapas_de_la_sesion(agua_1))["wf_id"] == sep1
        assert separacion_de_la_sesion(mapas_de_la_sesion(grasa_1))["wf_id"] == sep1
        assert separacion_de_la_sesion(mapas_de_la_sesion(agua_2))["wf_id"] == sep2
        assert separacion_de_la_sesion(mapas_de_la_sesion(total))["wf_id"] == sep2

        # El libro de un análisis compara con SU separación y lo dice.
        for agua, grasa, sep in ((agua_1, grasa_1, sep1), (agua_2, grasa_2, sep2)):
            r = client.get(f"/api/v1/t2-map/{agua}/export-excel")
            assert r.status_code == 200, r.text
            wb = _libro(r)
            comparacion = {f["metrica"]: f for f in _filas(wb["Comparacion"])}
            assert [comparacion["t2_map_id"][s] for s in ("Total", "Water", "Fat")] == [total, agua, grasa]
            for hoja in ("Percentiles", "Distribucion_comun", "Distribucion_log"):
                assert {f["wf_separation_ref"] for f in _filas(wb[hoja])} == {sep}, hoja
            assert {f["wf_id"] for f in _filas(wb["Pixeles_sesion"])} == {sep}
            assert "Pixeles_fat" in wb.sheetnames

            r = client.get(f"/api/v1/t2-map/{agua}/report-pdf")
            assert r.status_code == 200, r.text
            paginas, cajas = _paginas_pdf(r.content)
            assert paginas >= 4
            assert all((w, h) == (612.0, 1008.0) for w, h in cajas)

        # El libro del sujeto: una sesión, dos separaciones, cada bloque rotulado.
        r = client.get("/api/v1/t2-map/export-excel-general", params={"id_sujeto": sujeto})
        assert r.status_code == 200, r.text
        wb = _libro(r)
        (fila,) = [f for f in _filas(wb["Sujetos"]) if f["id_sujeto"] == sujeto]
        assert fila["n_sesiones"] == 1
        # Una sesión (una máscara), tres bloques: dos separaciones y el agua sin separación.
        assert fila["n_bloques_sesion"] == 3
        assert json.loads(fila["wf_separation_ids"]) == sorted([sep1, sep2])
        parejas = {}
        for f in _filas(wb["Distribucion_comun"]):
            parejas.setdefault(f["wf_separation_ref"], set()).add(
                (f["t2_map_id_water"], f.get("t2_map_id_fat"))
            )
        assert parejas == {
            sep2: {(agua_2, grasa_2)}, sep1: {(agua_1, grasa_1)}, None: {(agua_sin_sep, None)},
        }
        # Y los mapas de hmrGC por píxel, también: cada bloque con los de su job.
        por_job = {}
        for f in _filas(wb["Pixeles_sesion"]):
            por_job.setdefault(f["wf_id"], set()).add((f["t2_map_id_water"], f["t2_map_id_fat"]))
        assert por_job[sep1] == {(agua_1, grasa_1)}
        assert (agua_2, grasa_2) in por_job[sep2]
    finally:
        # El sujeto sintético no se queda en el directorio compartido de la sesión.
        shutil.rmtree(build_job_path_fn(total, fecha, carpeta).parents[1], ignore_errors=True)


def test_sin_dos_separaciones_la_sesion_es_la_misma_de_siempre(client, build_job_path_fn):
    """Un solo job hmrGC por sesión: una sesión Total / Water / Fat, sin más."""
    fecha, carpeta, sujeto = "2026-09-23", "101000_Paciente-5312", "5312"
    seg = "seg_20260923_095900_abc123"
    sep = "wf_20260923_100100_333333"
    total = "t2_20260923_100000_ab12cd"
    agua, grasa = "t2w_20260923_100200_beef01", "t2f_20260923_100201_c0ffee"

    def nuevo(job_id, created_at, wf_ref=None):
        return _mapa_sintetico(build_job_path_fn, job_id, carpeta, fecha, created_at, seg, wf_ref)

    try:
        nuevo(total, "2026-09-23T10:00:00")
        nuevo(agua, "2026-09-23T10:02:00", sep)
        nuevo(grasa, "2026-09-23T10:03:00", sep)

        esperada = [total, agua, grasa]
        for id_ in esperada:
            assert [m.t2_map_id for m in mapas_de_la_sesion(id_)] == esperada
        assert [[m.t2_map_id for m in s] for s in sesiones_de(listar_mapas(id_sujeto=sujeto))] == [esperada]

        r = client.get("/api/v1/t2-map/export-excel-general", params={"id_sujeto": sujeto})
        assert r.status_code == 200, r.text
        wb = _libro(r)
        (fila,) = [f for f in _filas(wb["Sujetos"]) if f["id_sujeto"] == sujeto]
        assert (fila["n_sesiones"], fila["n_bloques_sesion"]) == (1, 1)
        assert json.loads(fila["wf_separation_ids"]) == [sep]
        assert {f["wf_separation_ref"] for f in _filas(wb["Distribucion_comun"])} == {sep}
        # Cada fila de Percentiles dice de qué separación nació su mapa (vacío en Total).
        por_mapa = {f["t2_map_id"]: f["wf_separation_ref"] for f in _filas(wb["Percentiles"])}
        assert por_mapa == {agua: sep, grasa: sep, total: None}
    finally:
        shutil.rmtree(build_job_path_fn(total, fecha, carpeta).parents[1], ignore_errors=True)
