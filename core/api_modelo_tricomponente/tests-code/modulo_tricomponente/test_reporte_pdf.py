"""
El informe PDF del análisis T2*: el endpoint y lo que debe cumplir el archivo.

LO QUE SE DEFIENDE
------------------
**1. Tamaño oficio, página exacta.** El PDF anterior salía del navegador en
carta. Éste se arma en el servidor como el del módulo de mapas-t2: 8,5 × 14 in.
matplotlib recorta el papel si se guarda con `bbox_inches="tight"`, así que el
tamaño se comprueba en las cajas de página del propio PDF, no en lo que dice el
código que quiso.

**2. Nada invade el pie.** El cursor de cada página tiene un límite; si una
tabla o una nota se pasa, el pie la tapa. Los documentos de prueba llevan una
ficha larga (el 64 % de los sujetos la tiene) y una serie de 22 ecos para
empujar ese límite.

**3. Nada se pierde.** La ficha entra completa y una nota larga sale entera,
nunca recortada: lo que no cabe en la hoja 1 sigue en otra hoja.

**4. La ruta no cortical existe.** Hoy la base no tiene ningún análisis
mono-exponencial (los 4 501 son de hueso cortical): sólo un documento
sintético puede ejercitarla, y sin él esa ruta del informe no se prueba nunca.

**5. Ninguna hoja casi en blanco, y ninguna destruida por un dato en cero.**
Una muestra de 91 análisis reales destapó lo que los documentos de prueba no
tenían: análisis sin ROI de médula (un 0 en todos sus ecos) que rompían el
informe, hojas 1 que tapaban el pie cuando hay imágenes, y hojas de
continuación con un par de viñetas sueltas. Esas formas están al final.

**6. Las imágenes como las pidió el usuario.** La anatomía del primer eco va
limpia; las ROIs se ven en la vista previa del extractor, a su lado; el collage
de la serie va solo en su hoja, a todo el ancho y con sus píxeles completos.

Sin Parse ni disco: el documento del análisis se inyecta y las imágenes no
existen (el informe dice que no se pueden dibujar —es también lo que pasa con
una reconstrucción borrada—); las pruebas que necesitan la hoja 1 completa
les inyecta una anatomía, un collage y una vista previa sintéticos.

Uso:
    pytest tests-code/modulo_tricomponente/test_reporte_pdf.py -v
"""

import json
import math
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image, ImageDraw

_CORE = Path(__file__).resolve().parents[2]
if str(_CORE) not in sys.path:
    sys.path.insert(0, str(_CORE))

from app.main import create_app                                       # noqa: E402
from app.services import reporte_service as rs                        # noqa: E402
from app.services.parse_service import parse_service                  # noqa: E402

API = "/api/v1/analysis"
SUJETO = "TEST-20000101000000"
ID_CORTICAL = "t2_test_cortical_oficio"
ID_MEDULA = "t2_test_medula_mono"
#: 612 × 1008 puntos = 8,5 × 14 in
OFICIO_PT = (8.5 * 72, 14.0 * 72)

# La serie del protocolo con los TE repetidos, como llega en algunos estudios
# (30, 30, 60, 60…): son datos reales, y el informe debe tabularlos igual.
TES_22 = [30, 30, 60, 60, 100, 100, 200, 200, 500, 500, 1000, 1000, 2500, 2500,
          4000, 4000, 8000, 8000, 12200, 12200, 20000, 20000]
SIGMA = 1.15e-05
NOTA_LARGA = ("Sujeto de prueba con la serie repetida; revisar el ajuste del pool largo "
              "antes de comparar con la adquisición anterior.")
#: Una viñeta que en el ancho de página ocupa dos líneas.
_NOTA_DOS_LINEAS = (
    "Nota de prueba de dos líneas: sirve para alargar las notas finales una viñeta por vez, "
    "de modo que la primera que no quepa en la hoja sea una sola y la hoja de continuación "
    "quede casi vacía, que es lo que el informe no debe aceptar."
)

FICHA = {
    "sexo": "F", "edad": 49, "sitio_anatomico": "Tibia", "imc": 24.61,
    "condicion_riesgo": ["Ninguna"],
    # Dieciséis variables de estudio: la ficha larga, la más común en la base.
    "campos_extra": {f"variable_{i}": round(0.5 + 0.25 * i, 2) for i in range(16)},
    "talla_cm": 165, "peso_kg": 67, "nivel_deporte": "Moderado", "dias_ejercicio_semana": 3,
    "toma_farmaco": False, "ct_th_mri": 4.5, "ct_th_us": 4.8, "frax_score": None,
    "fecha_adquisicion": "2026-03-12", "created_at": "2026-05-30T10:00:00Z",
    "enlace": "2998-123", "notas": NOTA_LARGA,
}


def _senal(te_us: float) -> float:
    """Agua ligada (T2* 0,55 ms) + un pool largo (22 ms), en unidades arbitrarias."""
    return 8.0e-05 * math.exp(-te_us / 550.0) + 2.0e-05 * math.exp(-te_us / 22000.0)


def _metrica(nombre: str, t2_us: float, frac: float, r2: float, rmse: float, std=None):
    return {"name": nombre, "t2_us": t2_us, "t2_std_us": std, "fraccion_pct": frac,
            "r2": r2, "rmse": rmse, "extra": {}}


def _plot_cortical(tes):
    senal = [_senal(t) for t in tes]
    sigma_eco = [SIGMA * (1.0 + 0.4 * math.exp(-t / 500.0)) for t in tes]
    te_fit = [t * 1.0 for t in tes]
    curva = [_senal(t) for t in te_fit]
    return {
        "te_us": tes, "te_fit_us": te_fit, "signal_tejido": senal,
        "signal_std": [0.1 * s for s in senal],
        "snr_db": [20.0 * math.log10(s / g) for s, g in zip(senal, sigma_eco)],
        "marrow_signal": [1.9e-04 * math.exp(-t / 22000.0) for t in tes],
        "sigma_ruido": SIGMA, "noise_floor": 1.44e-05, "n_coils_efectivo": 1.0,
        "tipo_tejido": "cortical", "modelo_recomendado": "2-Comp-CS", "pool_podado": ["BW"],
        "fits": [
            {"name": "3-Comp+CS LSQ", "color": "#e67e22", "dash": "solid", "axis": "main", "y": curva},
            {"name": "2-Comp+CS LSQ", "color": "#2980b9", "dash": "solid", "axis": "main", "y": curva},
            {"name": "3-Comp+CS MLE", "color": "#d35400", "dash": "dashdot", "axis": "main", "y": curva},
        ],
        "metrics": [
            _metrica("3-Comp+CS LSQ — Short", 549.7, 36.1, 0.9338, 5.097e-06, std=34839.0),
            _metrica("3-Comp+CS LSQ — Long", 22019.4, 0.0, 0.9338, 5.097e-06, std=0.276),
            _metrica("3-Comp+CS LSQ — BM", 21912.3, 63.9, 0.9338, 5.097e-06),
            _metrica("2-Comp+CS LSQ — Water", 553.0, 36.2, 0.9338, 5.097e-06),
            _metrica("2-Comp+CS LSQ — BM", 22069.3, 63.8, 0.9338, 5.097e-06),
            _metrica("3-Comp+CS MLE — Short", 549.7, 0.0, 0.7864, 9.156e-06),
            _metrica("3-Comp+CS MLE — Long", 22019.4, 12.3, 0.7864, 9.156e-06, std=49.2),
            _metrica("3-Comp+CS MLE — BM", 21912.3, 87.7, 0.7864, 9.156e-06),
        ],
    }


def _doc_cortical(analysis_id: str = ID_CORTICAL, con_plot: bool = True) -> dict:
    """Un recálculo cortical como los de la base: BW podado (f_bw pegado a 0),
    médula congelada en el ancla y 22 ecos."""
    doc = {
        "analysis_id": analysis_id,
        "paciente_id": f"221657_{SUJETO}",
        "fecha_reconstruccion": "2026-01-01",
        "carpeta_reconstruccion": f"221657_{SUJETO}",
        "algoritmo": "cs", "tipo_tejido": "cortical",
        "usar_alineadas": True, "usar_mle_rician": True,
        "roi_tejido": {"tipo": "circulo", "cx": 105, "cy": 123, "r": 2},
        "roi_ruido": {"tipo": "circulo", "cx": 176, "cy": 94, "r": 5},
        "roi_medula": {"tipo": "circulo", "cx": 105, "cy": 113, "r": 3},
        "modo_tejido": "circulo", "roi_indice": 2, "etiqueta_roi": "ROI 3",
        "sitio_anatomico": "tibia", "sitio_anatomico_origen": "analisis",
        "recalculo_de": "t2_20251231235959_abc123",
        "datos_te_us": list(TES_22),
        "datos_promedio_tejido": [_senal(t) for t in TES_22],
        "datos_std_ruido": [SIGMA * (1.0 + 0.4 * math.exp(-t / 500.0)) for t in TES_22],
        "datos_promedio_ruido": [1.9e-05 * math.exp(-t / 40000.0) for t in TES_22],
        "datos_promedio_medula": [1.9e-04 * math.exp(-t / 22000.0) for t in TES_22],
        "origen_t2_bm": "fijo", "t2_bm_ancla_us": 21912.3,
        "priors_usados": {"origen_t2_bm": "fijo", "congelar_ancla_medida": False,
                          "t2_bm_fijo_us": 21912.3, "modo_bandas_t2": "libre"},
        "t2_bw_us": 549.7, "t2_pw_us": 22019.4, "t2_bm_us": 21912.3,
        "r2_ajuste": 0.7864, "rmse": 9.156e-06,
        "converged": True, "fiable": False,
        "params_en_tope": ["f_bw@min(0)"], "pool_podado": ["BW"],
        "modelo_principal": "3-Comp-CS", "modelo_recomendado": "2-Comp-CS", "delta_aicc": 4.36,
        "t2_w_us": 553.0, "t2_bm_2comp_us": 22069.3,
        "serie_monotona": True, "t2_bm_congelado": True,
        "createdAt": "2026-01-04T15:17:13.432Z",
    }
    if con_plot:
        # Sin `veredicto_modelos`: como los análisis anteriores al 30-08, que
        # no guardaban el texto del criterio (el informe lo deduce).
        doc["plot_data_json"] = _plot_cortical(TES_22)
    return doc


def _doc_medula() -> dict:
    """Un ajuste mono-exponencial en médula: tejido no cortical."""
    tes = [30, 50, 100, 200, 500, 1000, 2500, 4000, 8000, 12200, 20000, 25000]
    senal = [2.0e-04 * math.exp(-t / 4820.0) for t in tes]
    return {
        "analysis_id": ID_MEDULA,
        "paciente_id": f"000000_{SUJETO}",
        "fecha_reconstruccion": "2026-01-02",
        "carpeta_reconstruccion": f"000000_{SUJETO}",
        "algoritmo": "cs", "tipo_tejido": "medula",
        "usar_alineadas": True, "usar_mle_rician": True,
        "roi_tejido": {"tipo": "circulo", "cx": 105, "cy": 113, "r": 3},
        "roi_ruido": {"tipo": "circulo", "cx": 176, "cy": 94, "r": 5},
        "modo_tejido": "circulo", "roi_indice": 0, "etiqueta_roi": "ROI 1",
        "sitio_anatomico": "tibia", "sitio_anatomico_origen": "analisis",
        "datos_te_us": tes, "datos_promedio_tejido": senal,
        "datos_std_ruido": [SIGMA] * len(tes),
        "datos_promedio_ruido": [1.9e-05] * len(tes),
        "t2_medula_us": 4820.0, "r2_medula": 0.9912,
        "converged": True, "fiable": True, "params_en_tope": [],
        "plot_data_json": {
            "te_us": tes, "te_fit_us": tes, "signal_tejido": senal,
            "signal_std": [0.1 * s for s in senal], "snr_db": [20.0 * math.log10(s / SIGMA) for s in senal],
            "sigma_ruido": SIGMA, "noise_floor": 1.44e-05, "n_coils_efectivo": 1.0,
            "tipo_tejido": "medula", "modelo_recomendado": None, "pool_podado": [],
            "fits": [{"name": "Mono-exp MLE", "color": "#1abc9c", "dash": "dashdot", "axis": "main", "y": senal}],
            "metrics": [_metrica("Mono-exp LS", 4790.0, None, 0.9904, 3.1e-06, std=120.0),
                        _metrica("Mono-exp MLE", 4820.0, None, 0.9912, 2.9e-06)],
        },
        "createdAt": "2026-01-02T03:04:05.000Z",
    }


# ── Fixtures: la app con los documentos inyectados y sin red ─────────────────


@pytest.fixture
def cli(monkeypatch):
    docs = {ID_CORTICAL: _doc_cortical(), ID_MEDULA: _doc_medula()}
    monkeypatch.setattr(parse_service, "get_analysis_by_analysis_id", lambda aid: docs.get(aid))
    # Ni la ficha ni el catálogo de variables salen de Parse en el test.
    monkeypatch.setattr(rs, "_ficha_del_registro", lambda doc, id_sujeto: dict(FICHA))
    monkeypatch.setattr(rs, "_etiquetas_campos", lambda: {f"variable_{i}": (f"Variable de estudio {i}", "") for i in range(16)})
    return SimpleNamespace(client=TestClient(create_app()), docs=docs)


@pytest.fixture
def tablas(monkeypatch):
    """Cada tabla que el informe dibuja, con sus columnas y sus filas (las cajas
    de la ficha pasan por la misma función). Lo que se prueba en una hoja
    borrador —el informe la tira— no cuenta: no sale en el PDF."""
    vistas = []
    original = rs._tabla

    def espia(pag, x, y, w, columnas, filas, anchos, **kwargs):
        if not getattr(pag, "borrador", False):
            vistas.append((list(columnas), [list(f) for f in filas]))
        return original(pag, x, y, w, columnas, filas, anchos, **kwargs)

    monkeypatch.setattr(rs, "_tabla", espia)
    return vistas


class _FilasDibujadas:
    """Vista viva de las filas de todas las tablas dibujadas hasta el momento."""

    def __init__(self, tablas):
        self._tablas = tablas

    def __iter__(self):
        return (f for _, filas in self._tablas for f in filas)


@pytest.fixture
def filas_dibujadas(tablas):
    return _FilasDibujadas(tablas)


@pytest.fixture
def secciones(monkeypatch):
    """Los títulos de sección que el informe dibuja, en orden (sin los de las
    hojas borrador, que no salen en el PDF)."""
    titulos = []
    original = rs._Pagina.seccion

    def espia(self, titulo, color=rs.AZUL):
        if not getattr(self, "borrador", False):
            titulos.append(titulo)
        return original(self, titulo, color)

    monkeypatch.setattr(rs._Pagina, "seccion", espia)
    return titulos


#: Para `_caso(doc, clave=_SIN)`: la clave se quita del documento.
_SIN = object()


def _caso(doc: dict, **cambios) -> rs._Caso:
    """Un caso sobre una copia del documento, con los cambios que se le pidan
    (una clave con valor `_SIN` se quita). Requiere el fixture `cli`: el caso
    no debe ir a buscar la ficha a Parse."""
    d = json.loads(json.dumps(doc))
    for clave, valor in cambios.items():
        if valor is _SIN:
            d.pop(clave, None)
        else:
            d[clave] = valor
    return rs._Caso("x", d)


def _nombres(filas) -> list:
    """La etiqueta de modelo de cada fila, con su marca de recomendado."""
    return [f[0]["t"] if isinstance(f[0], dict) else f[0] for f in filas]


def _generar(analysis_id: str) -> tuple:
    diag = {}
    data, nombre = rs.reporte_de_analisis(analysis_id, diag)
    return data, nombre, diag


def _cajas_de_pagina(pdf: bytes):
    """Las cajas `/MediaBox` del PDF, en puntos: una por página."""
    return [tuple(float(v) for v in m.groups()) for m in re.finditer(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", pdf)]


# ── El endpoint ───────────────────────────────────────────────────────────────


def test_devuelve_un_pdf_oficio_con_el_nombre_del_analisis(cli):
    r = cli.client.get(f"{API}/{ID_CORTICAL}/report-pdf")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/pdf")
    assert r.headers["content-disposition"] == f'attachment; filename="{ID_CORTICAL}_{SUJETO}.pdf"'
    assert r.content[:5] == b"%PDF-"
    cajas = _cajas_de_pagina(r.content)
    assert len(cajas) == 4, "identificación · ajuste · señal por eco · modelos y notas"
    for caja in cajas:
        assert caja[2:] == OFICIO_PT, "el papel debe ser oficio exacto: se guarda sin bbox tight"


def test_inline_abre_en_el_visor_en_vez_de_descargar(cli):
    r = cli.client.get(f"{API}/{ID_CORTICAL}/report-pdf", params={"inline": 1})
    assert r.status_code == 200
    assert r.headers["content-disposition"] == f'inline; filename="{ID_CORTICAL}_{SUJETO}.pdf"'


def test_404_si_el_analisis_no_existe(cli):
    r = cli.client.get(f"{API}/t2_no_existe_000000/report-pdf")
    assert r.status_code == 404
    assert "t2_no_existe_000000" in r.json()["detail"]


def test_id_con_rutas_o_inline_fuera_de_rango_no_llegan_a_la_base(cli, monkeypatch):
    consultado = []
    monkeypatch.setattr(parse_service, "get_analysis_by_analysis_id", lambda aid: consultado.append(aid))
    # Barras codificadas (`..%2Fx`, `a%2Fb`): la ruta no casa y responde 404.
    for id_malo in ("..%2Fx", "a%2Fb"):
        r = cli.client.get(f"{API}/{id_malo}/report-pdf")
        assert r.status_code == 404, id_malo
    # «..» sin barras llega al endpoint y lo rechaza antes de consultar.
    r = cli.client.get(f"{API}/t2_.._x/report-pdf")
    assert r.status_code == 400
    r = cli.client.get(f"{API}/{ID_CORTICAL}/report-pdf?inline=7")
    assert r.status_code == 422
    assert consultado == [], "un id inválido no debe llegar hasta la base"


# ── Lo que debe cumplir el archivo ────────────────────────────────────────────


@pytest.mark.parametrize("analysis_id", [ID_CORTICAL, ID_MEDULA])
def test_ninguna_pagina_invade_el_pie(analysis_id, cli):
    _, _, diag = _generar(analysis_id)
    assert diag["y_final"], "el diagnóstico debe traer el cursor de cada página"
    for pagina, y in diag["y_final"].items():
        assert y <= rs.ALTO_IN - 0.5, f"página {pagina}: el contenido baja hasta {y:.2f} in y tapa el pie"


def test_ficha_larga_y_22_ecos_entran_en_cuatro_paginas(cli):
    data, nombre, diag = _generar(ID_CORTICAL)
    assert nombre == f"{ID_CORTICAL}_{SUJETO}.pdf"
    assert len(diag["y_final"]) == 4, "ni media página en blanco ni una página de continuación suelta"


def test_la_ficha_entra_completa_y_la_nota_larga_entera(cli, filas_dibujadas):
    _generar(ID_CORTICAL)
    celdas = {str(c) for f in filas_dibujadas for c in f}
    for campo in ("Sexo", "Edad", "IMC", "Talla", "Peso", "FRAX", "Registro creado", "Enlace", "Notas"):
        assert campo in celdas, f"«{campo}» de la ficha no aparece en ninguna tabla"
    for i in range(16):
        assert f"Variable de estudio {i}" in celdas
    assert NOTA_LARGA in celdas, "la nota sale entera, nunca recortada con «…»"


def test_sin_imagenes_el_hueco_de_la_anatomia_dice_por_que(cli, monkeypatch, parrafos):
    """La reconstrucción no está en disco: el hueco de la anatomía lleva un
    marco con la explicación —uno solo, no uno por cada imagen que no hay—,
    para que no quede en blanco. La explicación va ahí dentro, una sola vez:
    no se repite en un pie debajo."""
    marcos = []
    dibujar = rs._marco_sin_imagen

    def espia(pag, x, y, w, h, texto):
        marcos.append((x, y, w, h, texto))
        return dibujar(pag, x, y, w, h, texto)

    monkeypatch.setattr(rs, "_marco_sin_imagen", espia)
    _generar(ID_CORTICAL)
    assert len(marcos) == 1, "sin imágenes hay un solo marco, el de la anatomía"
    assert "ya no están en disco" in marcos[0][-1] and "no se puede dibujar la anatomía" in marcos[0][-1]
    assert marcos[0][0] == pytest.approx(rs.MARGEN_IN), "a la izquierda, donde va la anatomía"
    assert marcos[0][2] == pytest.approx(rs._ANCHO_COL), "a todo el ancho de su columna"
    assert rs._ALTO_MARCO_MIN <= marcos[0][3] <= rs._ALTO_MARCO, f"alto del marco: {marcos[0][3]:.2f} in"
    assert not any("no se puede dibujar la anatomía" in p for p in parrafos), "la explicación no se repite en un pie"


def test_el_marco_sin_imagen_se_dibuja_en_la_hoja(cli):
    pag = rs._Pagina("t", "l", SUJETO, ID_CORTICAL, "ahora", "pie")
    n_ejes = len(pag.fig.axes)
    rs._marco_sin_imagen(pag, rs.MARGEN_IN, 5.0, 3.0, 1.5, "Marco de prueba.")
    assert len(pag.fig.axes) == n_ejes + 1
    assert any(t.get_text().startswith("Marco") for t in pag.fig.axes[-1].texts)
    pos = pag.fig.axes[-1].get_position()
    assert (pos.x0 * rs.ANCHO_IN, (1 - pos.y1) * rs.ALTO_IN) == pytest.approx((rs.MARGEN_IN, 5.0))
    assert (pos.width * rs.ANCHO_IN, pos.height * rs.ALTO_IN) == pytest.approx((3.0, 1.5))


# ── La ruta no cortical ──────────────────────────────────────────────────────


def test_mono_exponencial_en_medula_sale_y_dice_que_es_mon(cli, secciones):
    r = cli.client.get(f"{API}/{ID_MEDULA}/report-pdf")
    assert r.status_code == 200
    assert r.headers["content-disposition"] == f'attachment; filename="{ID_MEDULA}_{SUJETO}.pdf"'
    caso = rs._Caso(ID_MEDULA, cli.docs[ID_MEDULA])
    assert not caso.hay_tricomp
    assert "MONO-EXPONENCIAL" in caso.linea
    izq, der = rs._pares_identidad(caso)
    pares = dict(izq + der)
    assert pares["Modelo"] == "Mono-exponencial  ·  MLE"
    assert "Ajuste fiable" not in pares and "Recomendado (AICc)" not in pares
    # El mono-exponencial deja dos ajustes: uno por fila, en negrita el que publica.
    filas, _ = rs._filas_metricas(caso)
    assert [(f[0]["t"], f[0].get("b", False), f[2], f[3]) for f in filas] == [
        ("Mono-exponencial · LS", False, "4.790", "0.120"),
        ("Mono-exponencial · MLE", True, "4.820", "—"),
    ]
    # Un solo modelo: no hay comparación por AICc que hacer, y las secciones
    # siguen numeradas sin hueco.
    assert rs._filas_comparacion(caso) == ([], "")
    assert "★" not in rs._leyenda_metricas(caso)
    secciones.clear()          # la primera petición del test ya dibujó un informe
    _generar(ID_MEDULA)
    assert not [t for t in secciones if "Comparación de modelos" in t]
    numeros = [int(t.split(" · ")[0]) for t in secciones if t[:1].isdigit()]
    assert numeros == sorted(set(numeros)), "ningún número de sección salteado ni repetido"


def test_mono_con_mle_no_convergido_publica_los_minimos_cuadrados(cli):
    """El MLE se pidió pero no dejó curva: publican los mínimos cuadrados."""
    doc = _doc_medula()
    plot = doc["plot_data_json"]
    plot["metrics"] = [m for m in plot["metrics"] if "MLE" not in m["name"]]
    plot["fits"] = []
    doc["t2_medula_us"], doc["r2_medula"] = 4790.0, 0.9904
    caso = rs._Caso(ID_MEDULA, doc)
    assert rs._opt_corto(caso) == "LSQ"
    assert [(f[0]["t"], f[0].get("b", False)) for f in rs._filas_metricas(caso)[0]] == [("Mono-exponencial · LS", True)]
    assert "no dejó resultados" in rs._texto_optimizador(caso)


def test_mono_con_priors_de_tricomponente_los_lista_como_no_aplicables(cli):
    """El ajuste mono guarda también las bandas del tricomponente: no
    actuaron, y decirlo es distinto de imprimirlas como si hubieran actuado."""
    doc = _doc_medula()
    doc["priors_usados"] = {"modo_bandas_t2": "libre", "t2_bm_fijo_us": 21912.3,
                            "t2_mono_factor_techo": 3.0}
    caso = rs._Caso(ID_MEDULA, doc)
    filas, fuera = rs._filas_priors(caso)
    assert [f[0] for f in filas] == ["Mono: factor del techo"]
    assert fuera == [("No aplica: ajuste mono-exponencial",
                      ["modo de bandas (libre)", f"T2* de médula (ancla) ({rs._num(21.9123, 3)} ms)"])]


def test_mono_sin_grafico_guardado_usa_lo_que_quedo_en_el_documento(cli, monkeypatch):
    """Los análisis antiguos no trajeron gráfico: el T2* sale del documento."""
    doc = _doc_medula()
    doc.pop("plot_data_json")
    monkeypatch.setattr(parse_service, "get_analysis_by_analysis_id", lambda aid: doc if aid == ID_MEDULA else None)
    filas, _ = rs._filas_metricas(rs._Caso(ID_MEDULA, doc))
    assert [f[2] for f in filas] == ["4.820"]
    data, _, diag = _generar(ID_MEDULA)
    assert all(y <= rs.ALTO_IN - 0.5 for y in diag["y_final"].values())


def test_cortical_sin_grafico_ni_veredicto_guardados_sigue_saliendo(cli):
    """Antes del 30-08 no se guardaba ni el gráfico ni el texto del criterio:
    las métricas del ajuste que publica son las que quedaron en el documento."""
    doc = _doc_cortical(con_plot=False)
    caso = rs._Caso(ID_CORTICAL, doc)
    assert caso.hay_tricomp, "el modelo que registró el análisis alcanza para saber que hay tricomponente"
    filas, _ = rs._filas_metricas(caso)
    # La etiqueta del modelo va una sola vez, en negrita; los pools siguen debajo.
    assert [(f[0]["t"] if isinstance(f[0], dict) else "", bool(f[0].get("b")) if isinstance(f[0], dict) else False, f[2])
            for f in filas[:3]] == [("3-Comp · MLE", True, "0.550"), ("", False, "22.019"), ("", False, "21.912")]
    assert [f[3] for f in filas[:3]] == ["—", "—", "—"], "el documento no guardó ± 1σ"
    assert rs._opt_corto(caso) == "MLE"
    # Sin texto guardado, el veredicto sale de ΔAICc y del modelo recomendado;
    # nunca queda un «.» suelto ni un aviso sin texto.
    veredicto = rs._veredicto_aicc(caso)
    assert veredicto.startswith("El criterio de información recomienda el bi-componente")
    assert veredicto.endswith(".")


# ── La comparación de modelos ─────────────────────────────────────────────────


def _sin_metricas_del(plot: dict, prefijo: str) -> dict:
    """El gráfico sin las curvas ni las métricas de un modelo."""
    p = json.loads(json.dumps(plot))
    p["metrics"] = [m for m in p["metrics"] if not m["name"].startswith(prefijo)]
    p["fits"] = [f for f in p["fits"] if not f["name"].startswith(prefijo)]
    return p


def test_una_sola_estrella_y_es_del_modelo_recomendado(cli):
    """Con ΔAICc negativo el tricomponente ajusta algo mejor, pero menos de 2
    unidades: no se distinguen y el criterio recomienda el más simple. Pasaba
    en 96 análisis de la base, y la tabla marcaba a los dos con ★."""
    doc = _doc_cortical()
    plot = json.loads(json.dumps(doc["plot_data_json"]))
    plot["modelo_recomendado"] = "2-Comp-CS"
    caso = _caso(doc, plot_data_json=plot, delta_aicc=-0.56, modelo_recomendado="2-Comp-CS", pool_podado=[])
    filas, texto = rs._filas_comparacion(caso)
    assert _nombres(filas) == ["3-Comp · LSQ", "3-Comp · MLE", "2-Comp  ★ recomendado"]
    # «0» para el de AICc menor (el tricomponente por mínimos cuadrados).
    assert [f[-1] for f in filas] == ["0", "—", "0.56"]
    assert sum("★" in n for n in _nombres(filas)) == 1
    assert texto.startswith("Con ΔAICc = -0.56 a favor del tricomponente los modelos no se distinguen")
    # …y lo mismo en la tabla de métricas y en el gráfico: una sola recomendación.
    nombres_met = [f[0]["t"] for f in rs._filas_metricas(caso)[0] if isinstance(f[0], dict)]
    assert [n for n in nombres_met if "★" in n] == ["2-Comp ★ recomendado"]


def test_si_el_criterio_recomienda_el_tricomponente_la_estrella_lo_sigue(cli):
    doc = _doc_cortical()
    plot = json.loads(json.dumps(doc["plot_data_json"]))
    plot["modelo_recomendado"] = "3-Comp-CS"
    caso = _caso(doc, plot_data_json=plot, delta_aicc=-7.2, modelo_recomendado="3-Comp-CS")
    filas, texto = rs._filas_comparacion(caso)
    assert _nombres(filas) == ["3-Comp · LSQ  ★ recomendado", "3-Comp · MLE", "2-Comp — referencia"]
    assert [f[-1] for f in filas] == ["0", "—", "7.20"]
    assert texto.startswith("El criterio de información recomienda el tricomponente")
    nombres_met = [f[0]["t"] for f in rs._filas_metricas(caso)[0] if isinstance(f[0], dict)]
    assert [n for n in nombres_met if "★" in n] == ["3-Comp · LSQ ★ recomendado"]


def test_analisis_viejo_sin_numeros_del_bicomponente_lo_dice(cli):
    """El 92 % de la base es anterior a la versión que guarda la referencia
    bi-componente: de ella sólo quedó ΔAICc. La tabla debe mostrar el modelo
    recomendado y decir que sus cifras no se guardaron, no callarlo."""
    doc = _doc_cortical()
    caso = _caso(doc, plot_data_json=_sin_metricas_del(doc["plot_data_json"], "2-Comp"),
                 t2_w_us=_SIN, t2_bm_2comp_us=_SIN)
    filas, texto = rs._filas_comparacion(caso)
    assert _nombres(filas) == ["3-Comp · LSQ", "3-Comp · MLE", "2-Comp  ★ recomendado"]
    assert filas[2][2] == {"t": "no guardado", "c": rs.GRIS}
    assert (filas[2][3], filas[2][4], filas[2][5]) == ("—", "—", "0")
    assert texto.startswith("El criterio de información recomienda el bi-componente")
    assert "«No guardado»" in rs._leyenda_comparacion(caso)


def test_bicomponente_sin_curva_en_el_grafico_sale_del_documento(cli):
    """Si el gráfico no trajo su curva pero el documento sí trajo sus T2* y su
    R², se usan; el RMSE es el único que no quedó."""
    doc = _doc_cortical()
    caso = _caso(doc, plot_data_json=_sin_metricas_del(doc["plot_data_json"], "2-Comp"), r2_bicomp=0.9338)
    filas, _ = rs._filas_comparacion(caso)
    assert (filas[2][2], filas[2][3], filas[2][4]) == ("0.553 · 22.069", "0.9338", "—")
    assert "«No guardado»" not in rs._leyenda_comparacion(caso)


def test_sin_resultados_del_mle_publican_los_minimos_cuadrados(cli, secciones):
    """Se pidió el ajuste por máxima verosimilitud y no dejó curva (10 análisis
    de la base): los valores publicados son los de mínimos cuadrados, y el
    informe no debe inventar una fila «MLE» con ellos ni decir que aplicó la
    corrección por ruido."""
    doc = _doc_cortical()
    caso = _caso(doc, plot_data_json=_sin_metricas_del(doc["plot_data_json"], "3-Comp+CS MLE"))
    assert not caso.hay_mle
    assert rs._opt_corto(caso) == "LSQ"
    filas, _ = rs._filas_comparacion(caso)
    assert _nombres(filas) == ["3-Comp · LSQ", "2-Comp  ★ recomendado"]
    assert filas[0][0]["b"] is True, "el ajuste principal es el que publicó los valores"
    met, _ = rs._filas_metricas(caso)
    assert {f[0]["t"] for f in met if isinstance(f[0], dict)} == {"3-Comp · LSQ", "2-Comp ★ recomendado"}
    assert met[0][0]["b"] is True
    assert "no dejó resultados" in rs._texto_optimizador(caso)
    ruido = {f[0]: f[1] for f in rs._filas_ruido(caso)}
    assert "pedida" in ruido["Corrección por ruido en el ajuste (verosimilitud Rician)"]["t"]
    assert dict(rs._pares_identidad(caso)[0])["Modelo principal"].endswith("LSQ")


def test_sin_comparacion_guardada_el_titulo_no_invoca_el_criterio(cli, secciones):
    """El bi-componente de referencia no llegó a terminarse: no hay ΔAICc. La
    tabla compara los ajustes que sí quedaron, sin hablar de AICc."""
    doc = _doc_cortical()
    caso = _caso(doc, plot_data_json=_sin_metricas_del(doc["plot_data_json"], "2-Comp"),
                 delta_aicc=None, modelo_recomendado=None, t2_w_us=_SIN, t2_bm_2comp_us=_SIN)
    filas, texto = rs._filas_comparacion(caso)
    assert len(filas) == 2 and all(f[-1] == "—" for f in filas)
    assert "no guardó la diferencia de AICc" in texto


# ── Unidades y nombres de las cifras ──────────────────────────────────────────


def test_los_priors_de_t2_van_en_milisegundos(cli):
    """Los priors viajan en µs. La tabla rotulaba «ms» y imprimía el número en
    µs: el ancla de médula salía como «21 912 ms»."""
    doc = _doc_cortical()
    doc["priors_usados"] = {"modo_bandas_t2": "libre", "t2_libre_techo_us": 120000, "t2_bm_fijo_us": 21912.3,
                            "t2_bw_pw_split_us": 1500, "t2_pw_techo_us": 40000, "delta_f_hz": 82}
    valores = {f[0]: f[1] for f in rs._filas_priors(rs._Caso(ID_CORTICAL, doc))[0]}
    assert valores["T2* de médula (ancla)"] == "21.912 ms"
    assert valores["Techo del rango libre"] == "120.0 ms"
    assert valores["Desplazamiento agua-grasa"] == "82 Hz"


def test_los_priors_no_consultados_dicen_su_valor_en_milisegundos(cli):
    doc = _doc_cortical()
    doc["priors_usados"] = {"modo_bandas_t2": "libre", "t2_bw_pw_split_us": 1500, "t2_pw_techo_us": 40000,
                            "t2_bm_rango_fisiologico_us": [10000, 120000]}
    caso = rs._Caso(ID_CORTICAL, doc)
    filas, fuera = rs._filas_priors(caso)
    assert [f[0] for f in filas] == ["Modo de bandas"]
    # En bandas libres ni la frontera ni su techo se consultan; y el ancla fija
    # deja sin uso el rango fisiológico. Cada uno con su valor, legible.
    assert fuera == [
        ("No consultado en este ajuste", ["rango de médula (fisiológico) (10.0 – 120.0 ms)"]),
        ("Anulados por el modo de bandas libres",
         ["frontera agua ligada / poro (1.50 ms)", "tope explícito del pool largo (40.0 ms)"]),
    ]


def test_la_tabla_por_eco_no_confunde_la_std_del_fondo_con_la_sigma_del_ajuste(cli, tablas):
    """El ajuste usa una sola σ (con la corrección Rician); la serie trae la STD
    cruda de la ROI de ruido, eco a eco. Llamar a las dos «σ del ruido» hacía
    parecer que son la misma cifra."""
    _generar(ID_CORTICAL)
    columnas, filas = next((c, f) for c, f in tablas if c[0] == "TE (µs)")
    assert not any(c.startswith("σ del ruido") for c in columnas)
    i_std = next(i for i, c in enumerate(columnas) if c.startswith("STD ROI ruido"))
    assert columnas[i_std].endswith("(×10⁻⁵)"), "la misma potencia que la σ de la tabla «Ruido del ajuste»"
    std_esperada = SIGMA * (1.0 + 0.4 * math.exp(-TES_22[0] / 500.0))
    assert filas[0][i_std] == f"{std_esperada / 1e-5:.2f}"
    i_snr = columnas.index("SNR (dB)")
    assert filas[0][i_snr] == f"{20.0 * math.log10(_senal(TES_22[0]) / std_esperada):.1f}"
    ruido = next(f for c, f in tablas if f and f[0][0] == "σ del ruido — la que usa el ajuste")
    assert ruido[0][1].startswith("1.15 ×10⁻⁵")


def test_las_fechas_y_el_sitio_se_leen_en_el_formato_del_informe(cli):
    izq, der = rs._pares_identidad(rs._Caso(ID_CORTICAL, cli.docs[ID_CORTICAL]))
    pares = dict(izq + der)
    assert pares["Fecha de reconstrucción"] == "01-01-2026"
    assert pares["Sitio anatómico"] == "Tibia (declarado en el análisis)"
    assert pares["Hora de adquisición"] == "22:16:57", "sale del prefijo HHMMSS de la carpeta"


# ── Trozos con reglas propias ─────────────────────────────────────────────────


def test_pct_sin_dato_no_imprime_un_porcentaje_vacio():
    assert rs._pct(None) == "—"
    assert rs._pct(float("nan")) == "—"
    assert rs._pct(12.34) == "12.3 %"


def test_delta_aicc_no_redondea_a_cero_diferencias_de_centecimas():
    assert rs._delta_aicc(-0.0094) == "-0.01"
    assert rs._delta_aicc(25.31) == "25.31"
    assert rs._delta_aicc(None) == "—"


@pytest.mark.parametrize("delta,recomendado,espera", [
    (6.5, "2-Comp-CS", "El criterio de información recomienda el bi-componente (ΔAICc = 6.50 a su favor): "
                       "evidencia moderada."),
    (12.0, "2-Comp-CS", "El criterio de información recomienda el bi-componente (ΔAICc = 12.00 a su favor): "
                        "evidencia fuerte."),
    # Con ΔAICc negativo el tricomponente ajusta algo mejor, pero menos de 2:
    # no se distinguen y gana el más simple. Dice de parte de quién es el signo.
    (-0.56, "2-Comp-CS", "Con ΔAICc = -0.56 a favor del tricomponente los modelos no se distinguen "
                         "(diferencia menor que 2): gana el más simple, el bi-componente."),
    (1.3, "2-Comp-CS", "Modelos indistinguibles (ΔAICc menor que 2): por parsimonia se recomienda el "
                       "bi-componente."),
    (-7.2, "3-Comp-CS", "El criterio de información recomienda el tricomponente (ΔAICc = 7.20 a su favor): "
                        "evidencia fuerte."),
    (0.4, "3-Comp-CS", "El criterio de información recomienda el tricomponente; con ΔAICc = 0.40 a favor del "
                       "bi-componente los modelos no se distinguen (diferencia menor que 2)."),
    # Un documento inconsistente (tricomponente recomendado por menos de 2) no
    # deja un hueco ni un «null» donde iría la evidencia.
    (-0.4, "3-Comp-CS", "El criterio de información recomienda el tricomponente (ΔAICc = 0.40 a su favor)."),
    (None, "2-Comp-CS", ""),
])
def test_veredicto_deduzido_de_delta_y_recomendado(delta, recomendado, espera):
    """El 92 % de la base no guardó el texto del criterio: se deduce con la
    misma escala con la que el núcleo lo escribe (y la misma frase que la web)."""
    caso = rs._Caso("x", {"delta_aicc": delta, "modelo_recomendado": recomendado})
    assert rs._veredicto_aicc(caso) == espera


@pytest.mark.parametrize("delta,nivel", [
    (0, "indistinguibles"), (1.999, "indistinguibles"), (2, "moderada"), (-2, "moderada"),
    (6.999, "moderada"), (7, "fuerte"), (-7, "fuerte"), (None, None), (float("nan"), None),
])
def test_la_escala_de_evidencia_es_la_del_nucleo(delta, nivel):
    """`comparar_modelos_ic`: por debajo de 2 no se distinguen, desde 7 es fuerte."""
    assert rs._nivel_evidencia(delta) == nivel


def test_la_regla_impresa_dice_la_escala_que_usa_el_codigo(cli):
    """El pie de la tabla decía «desde 10, evidencia fuerte» y el núcleo la
    cuenta desde 7: con ΔAICc de 7 a 10 el informe llamaba «moderada» una
    evidencia que el propio análisis había leído como fuerte."""
    doc = _doc_cortical()
    _, texto = rs._filas_comparacion(rs._Caso(ID_CORTICAL, doc))
    assert texto.endswith("Regla: ΔAICc menor que 2, los modelos no se distinguen y gana el más simple; "
                          "entre 2 y 7, evidencia moderada; desde 7, evidencia fuerte.")
    assert "desde 10" not in texto


def test_veredicto_guardado_se_respeta_tal_cual():
    texto = "'2-Comp-CS' mejor con evidencia moderada (dAICc=4.4)"
    caso = rs._Caso("x", {"veredicto_modelos": texto + ".", "modelo_recomendado": "2-Comp-CS"})
    assert rs._veredicto_aicc(caso) == texto + "."


def test_en_dos_columnas_reparte_y_rellena_el_hueco():
    filas = [["a", "1"], ["b", "2"], ["c", "3"]]
    assert rs._en_dos_columnas(filas) == [["a", "1", "c", "3"], ["b", "2", "", ""]]


def test_en_dos_columnas_con_filas_impares_deja_el_hueco_al_final():
    assert rs._en_dos_columnas([["a", "1"], ["b", "2"], ["c", "3"], ["d", "4"], ["e", "5"]]) == [
        ["a", "1", "d", "4"], ["b", "2", "e", "5"], ["c", "3", "", ""]]


# ── Lo que destapó leer la base completa (4 501 análisis) ──────────────────────
#
# La web del reporte aprendió a leer las marcas de límite, el ancla de médula y
# los priors por lo que hicieron de verdad. Estas pruebas fijan que el PDF dice
# lo MISMO del mismo documento: un informe y su pantalla no pueden contradecirse.
# Los documentos son reducciones de cuatro análisis reales.


def _tope(param: str, lado: str, limite: str) -> dict:
    return {"param": param, "lado": lado, "limite": limite}


@pytest.mark.parametrize("marca,pools,sin_senal", [
    (("f_bw", "min", "0"), ["BW"], ["BW"]),
    (("f_pw", "min", "0"), ["PW"], ["PW"]),
    # `f_pw` reparte el agua que NO es ligada: en el máximo se la queda toda el
    # poro y la médula queda sin señal. Leída por el nombre, la marca se le
    # achacaba al poro: 1 881 marcas de la base, la más común de todas.
    (("f_pw", "max", "1"), ["PW", "BM"], ["BM"]),
    (("f_bw", "max", "1"), ["BW", "PW", "BM"], ["PW", "BM"]),
    (("T2_bw", "max", "1500"), ["BW"], []),
    (("S_pw", "min", "0"), ["PW"], []),
    (("T2_bm", "min", "30000"), ["BM"], []),
    (("S_0", "max", "1"), [], []),
    (("S_0", "min", "0"), [], []),
    # Un borde de fracción que no es 0 ni 1 sólo toca a su propio pool.
    (("f_bw", "min", "1"), ["BW"], []),
    (("f_bw", "max", "0"), ["BW"], []),
    (("f_bw", "min", "0.0"), ["BW"], ["BW"]),
])
def test_a_que_pools_afecta_cada_marca_de_limite(marca, pools, sin_senal):
    assert rs._pools_del_tope(_tope(*marca)) == pools
    assert rs._pools_sin_senal(_tope(*marca)) == sin_senal


def _lecturas_de_la_tabla(caso) -> dict:
    """La columna «Lectura» de cada pool del ajuste que publica el análisis (el
    principal, en negrita)."""
    out, principal = {}, False
    for f in rs._filas_metricas(caso)[0]:
        if isinstance(f[0], dict):
            principal = f[0].get("b", False)
        if principal and isinstance(f[-1], dict):
            out[f[1]] = f[-1]["t"]
    return out


def _congelar_la_medula_en_el_grafico(doc: dict, congelado=True) -> dict:
    """El gráfico del documento con la marca `t2_congelado` de la médula de cada
    ajuste (los análisis nuevos la traen; los anteriores, no)."""
    plot = json.loads(json.dumps(doc["plot_data_json"]))
    for m in plot["metrics"]:
        if m["name"].startswith("3-Comp") and m["name"].endswith("— BM"):
            m["t2_congelado"] = congelado
    return plot


def test_la_marca_de_una_fraccion_se_le_atribuye_al_pool_que_deja_sin_senal(cli):
    """`t2r_20261204_151708_dd0477`: médula podada, `f_pw@max(1)`. El informe
    decía «f_pw (agua de poro) quedó pegado al máximo» y el pool sin señal —y
    podado— era la médula."""
    doc = _doc_cortical()
    doc.update(params_en_tope=["f_pw@max(1)"], pool_podado=["BM"],
               plot_data_json=_congelar_la_medula_en_el_grafico(doc))
    caso = rs._Caso(ID_CORTICAL, doc)
    assert rs._texto_topes(caso) == [
        "• f_pw en el máximo (1): en alguno de los ajustes toda la señal que no es agua ligada fue al agua de poro "
        "(PW) y el pool de médula (BM) quedó sin señal — es la marca que deja la poda por parsimonia: esa fracción "
        "quedó fijada en 0 a propósito."
    ]
    lecturas = _lecturas_de_la_tabla(caso)
    assert lecturas["Agua de poro (PW)"] == "en el límite: f_pw en el máximo (1)"
    assert lecturas["Médula (BM)"] == "podado · congelado · en el límite: f_pw en el máximo (1)"
    assert "en el límite" not in lecturas["Agua ligada (BW)"], "la marca no es del agua ligada"
    # Sin la poda, el mismo borde se lee como lo que es: el ajuste dejó el pool vacío.
    doc.update(pool_podado=[])
    assert "— el ajuste dejó ese pool vacío" in rs._texto_topes(rs._Caso(ID_CORTICAL, doc))[0]


def test_el_agua_ligada_podada_sigue_leyendose_como_agua_ligada(cli):
    """El caso más común de la base (`f_bw@min(0)` con BW podado) no cambia."""
    doc = _doc_cortical()
    assert rs._texto_topes(rs._Caso(ID_CORTICAL, doc)) == [
        "• f_bw en el mínimo (0): en alguno de los ajustes el pool de agua ligada (BW) no aporta señal — es la marca "
        "que deja la poda por parsimonia: esa fracción quedó fijada en 0 a propósito. El T2* que se le asigna no "
        "describe nada."
    ]
    doc.update(pool_podado=[])
    assert "no aporta señal — el ajuste dejó ese pool vacío." in rs._texto_topes(rs._Caso(ID_CORTICAL, doc))[0]


def test_un_t2_en_el_limite_dice_el_valor_del_limite_y_su_pool(cli):
    """`t2_20260724_160625_f3c267`: `T2_bw@max(1500)`. La fila llevaba «1500 µs»
    al lado de un T2* en ms, sin decir que ese 1,5 ms ES el límite."""
    doc = _doc_cortical()
    doc.update(params_en_tope=["T2_bw@max(1500)", "S_0@max(1)"])
    caso = rs._Caso(ID_CORTICAL, doc)
    assert rs._texto_topes(caso) == [
        "• T2_bw en el máximo (1500 µs) — agua ligada (BW): es el límite fijado en el análisis, no una medida.",
        "• S_0 en el máximo (1): es el límite fijado en el análisis, no una medida.",
    ]
    # El documento de prueba trae el agua ligada podada: va primero, como en la web.
    assert _lecturas_de_la_tabla(caso)["Agua ligada (BW)"] == "podado · en el límite: T2_bw en el máximo (1500 µs)"


def test_una_fraccion_en_los_dos_bordes_se_lee_una_vez_y_no_como_dos_topes(cli):
    """25 análisis de la base traen `f_bw` en 0 Y en 1: las marcas se guardan
    unidas de los dos ajustes del análisis y no coinciden. Como dos avisos
    decían cosas opuestas, y leer sólo el último («se llevó toda la señal»)
    decía lo contrario del valor publicado (agua ligada entre 0 y 1,5 %)."""
    doc = _doc_cortical()
    doc.update(params_en_tope=["f_bw@min(0)", "f_bw@max(1)"], pool_podado=[],
               plot_data_json=_congelar_la_medula_en_el_grafico(doc))
    caso = rs._Caso(ID_CORTICAL, doc)
    assert rs._fracciones_sin_determinar(caso.topes) == ["f_bw"]
    assert rs._texto_topes(caso) == [
        "• f_bw en los dos bordes (0 y 1): los dos ajustes del análisis no coinciden — en uno el pool de agua ligada "
        "(BW) no aporta señal y en el otro se llevó toda la señal (sin agua de poro (PW) ni médula (BM)); la fracción "
        "de agua ligada no queda determinada por los datos."
    ]
    lecturas = _lecturas_de_la_tabla(caso)
    assert lecturas["Agua ligada (BW)"] == "vacio · sin determinar: f_bw en los dos bordes (0 y 1)"
    assert lecturas["Agua de poro (PW)"] == "en el límite: f_bw en el máximo (1)"
    assert lecturas["Médula (BM)"] == "congelado · en el límite: f_bw en el máximo (1)"


def test_una_marca_con_formato_desconocido_se_imprime_en_vez_de_perderse(cli):
    """Si el núcleo cambia el formato de `params_en_tope`, el aviso sigue
    saliendo (sin interpretar) en vez de desaparecer del informe."""
    doc = _doc_cortical()
    doc["params_en_tope"] = ["f_bw@min(0)", "formato_nuevo", "  "]
    caso = rs._Caso(ID_CORTICAL, doc)
    assert len(caso.topes) == 2
    assert rs._texto_topes(caso)[1] == ("• formato_nuevo: en el límite del rango de búsqueda — es el límite fijado "
                                         "en el análisis, no una medida.")


def _doc_hibrido() -> dict:
    """Un híbrido como `t2_20261006_224030_578cdb`: bandas libres con ancla
    medida en la ROI de médula y congelada. El documento es anterior a la marca
    `t2_bm_congelado` y anota `origen_t2_bm = "libre"`: lo único que dice que la
    médula está fija es la métrica del gráfico. 248 análisis de la base."""
    doc = _doc_cortical()
    del doc["t2_bm_congelado"]
    doc.update(origen_t2_bm="libre", modelo_prior_medula="bi-comp", t2_medula_medido_us=21912.3,
               priors_usados={"origen_t2_bm": "roi_medula", "congelar_ancla_medida": True, "t2_bm_fijo_us": None,
                              "ventana_prior_relativa": 0.5, "t2_bm_rango_fisiologico_us": [10000, 120000],
                              "modo_bandas_t2": "libre"},
               plot_data_json=_congelar_la_medula_en_el_grafico(doc))
    return doc


def test_la_medula_congelada_se_ve_por_la_metrica_del_grafico_y_no_por_el_documento(cli):
    """El informe decía «T2* de médula ajustado libre»: leía `origen_t2_bm` del
    documento, que en el híbrido anota «libre» aunque el T2* esté fijo."""
    doc = _doc_hibrido()
    assert _caso(doc).congelado
    # Sin la marca en el gráfico no hay con qué saberlo: no se inventa.
    sin_marca = dict(doc, plot_data_json=_congelar_la_medula_en_el_grafico(doc, None))
    assert not _caso(sin_marca).congelado
    assert _caso(doc).doc["origen_t2_bm"] == "libre"


def test_la_marca_de_congelado_es_la_del_ajuste_que_publico_el_valor(cli):
    """Cada ajuste del gráfico describe SU resultado: la marca del MLE no se le
    pega a un T2* que publicó el LSQ."""
    doc = _doc_cortical()
    del doc["t2_bm_congelado"]
    doc["origen_t2_bm"] = "libre"
    plot = json.loads(json.dumps(doc["plot_data_json"]))
    for m in plot["metrics"]:
        if m["name"].startswith("3-Comp") and m["name"].endswith("— BM"):
            m["t2_congelado"] = m["name"].endswith("MLE — BM")
            if "MLE" in m["name"]:
                m["t2_us"] = 25000.0
    # Publica el T2* del LSQ (21912.3): ése no quedó congelado…
    assert not _caso(doc, plot_data_json=plot, t2_bm_us=21912.3).congelado
    # …y publica el del MLE (25000): congelado.
    assert _caso(doc, plot_data_json=plot, t2_bm_us=25000.0).congelado


def test_el_origen_de_la_medula_se_le_de_lo_que_se_pidio_no_de_lo_que_anota_el_documento(cli):
    """El origen del T2* de médula, en palabras. En el híbrido el documento
    anota «libre»; los priors dicen que el ancla se midió en la ROI y se pidió
    congelar."""
    filas = rs._filas_ancla(_caso(_doc_hibrido()))
    assert filas[0] == ["Origen del T2* de médula",
                        "congelado en el ancla medida en la ROI de médula del propio sujeto — no se ajustó"]
    assert filas[1] == ["Ancla de T2* de médula", "21.91 ms  —  congelada: no se ajustó (5 parámetros libres)"]
    supuestos = rs._texto_supuestos(_caso(_doc_hibrido()))
    assert "T2* de médula CONGELADO en 21.9 ms (ancla medida en la ROI de médula): no se ajustó" in supuestos
    assert "ancla fija" not in supuestos


def test_el_ancla_declarada_sigue_diciendo_que_es_declarada(cli):
    """`t2r_20261204_151708_dd0477`: el documento anota «libre» y los priors traen
    un ancla fija declarada a mano. Congelada, pero no medida en la ROI."""
    filas = rs._filas_ancla(_caso(_doc_cortical(), origen_t2_bm="libre"))
    assert filas[0] == ["Origen del T2* de médula", "congelado en el ancla fija declarada antes de ajustar — no se ajustó"]
    assert "(ancla fija declarada)" in rs._texto_supuestos(_caso(_doc_cortical(), origen_t2_bm="libre"))


def test_el_ancla_medida_y_recortada_por_el_rango_no_es_un_ancla_declarada(cli):
    """`t2r_20260830_163949_adfd63`: el ancla se midió en 16,96 ms, salió por
    debajo del rango fisiológico y se recortó a 30 ms. El documento anota «fijo»
    —recortar congela— y el informe decía «ancla fija declarada antes de ajustar»."""
    doc = _doc_cortical()
    del doc["t2_bm_congelado"]
    doc.update(t2_bm_ancla_us=30000.0, modelo_prior_medula="bi-comp", t2_medula_medido_us=16957.4,
               aviso_prior_medula="medido fuera del rango fisiológico — recortado",
               priors_usados={"origen_t2_bm": "roi_medula", "congelar_ancla_medida": True, "t2_bm_fijo_us": None,
                              "ventana_prior_relativa": 0.5, "t2_bm_rango_fisiologico_us": [30000, 120000],
                              "modo_bandas_t2": "contiguas", "t2_bw_pw_split_us": 1500})
    caso = _caso(doc)
    assert caso.congelado
    assert rs._filas_ancla(caso)[0] == ["Origen del T2* de médula",
                                        "congelado en el ancla medida en la ROI de médula del propio sujeto — no se ajustó"]
    assert rs._filas_ancla(caso)[1] == ["Ancla de T2* de médula", "30.00 ms  —  congelada: no se ajustó (5 parámetros libres)"]
    supuestos = rs._texto_supuestos(caso)
    assert "T2* de médula CONGELADO en 30.0 ms (ancla medida en la ROI de médula): no se ajustó" in supuestos
    assert "Bandas contiguas: agua ligada hasta la frontera de 1.5 ms" in supuestos


def test_sin_origen_guardado_el_informe_no_inventa_uno(cli):
    doc = _doc_cortical()
    del doc["t2_bm_congelado"]
    caso = _caso(doc, origen_t2_bm=_SIN, priors_usados={}, t2_bm_ancla_us=_SIN)
    assert not caso.congelado
    assert rs._filas_ancla(caso) == [["Origen del T2* de médula", "sin origen registrado"]]
    # Sin priors guardados no se sabe en qué modo se ajustó: no se afirma que fue libre.
    assert "T2* de médula ajustado dentro de su rango fisiológico." in rs._texto_supuestos(caso)


def test_congelado_sin_origen_registrado_no_se_le_atribuye_a_nadie(cli):
    """Un documento con el T2* de médula congelado y sin origen registrado: el
    ancla no se atribuye ni a una medida ni a una declaración. Hoy no existe en
    la base (los 4 585 análisis traen el origen en los priors); es la red."""
    doc = _doc_cortical()
    doc.update(origen_t2_bm=None, priors_usados={}, modelo_prior_medula=None, t2_medula_medido_us=None)
    caso = _caso(doc)
    assert caso.congelado
    assert rs._filas_ancla(caso)[0] == ["Origen del T2* de médula", "congelado en el ancla — no se ajustó"]
    congelado = [ln for ln in rs._texto_supuestos(caso).split("\n") if "CONGELADO" in ln]
    assert len(congelado) == 1
    assert congelado[0].startswith(
        "T2* de médula CONGELADO en 21.9 ms (ancla): no se ajustó en este análisis — quedan 5 parámetros libres.")
    assert "ancla fija" not in congelado[0] and "ancla medida" not in congelado[0]


def test_el_origen_que_se_pidio_manda_sobre_el_que_anota_el_documento(cli):
    """Los dos casos cruzados de la base: `dd0477` se pidió con ancla DECLARADA y
    el documento anota «libre»; `adfd63` se pidió con ancla MEDIDA y el documento
    anota «fijo» (recortar congela). Vale lo que se pidió."""
    assert rs._lectura_medula(_caso(_doc_cortical(), origen_t2_bm="libre"))["declarada"] is True
    recortada = _doc_cortical()
    recortada["priors_usados"] = {"origen_t2_bm": "roi_medula", "congelar_ancla_medida": True}
    leido = rs._lectura_medula(_caso(recortada))
    assert (leido["origen"], leido["medida"], leido["declarada"]) == ("roi_medula", True, False)


def test_la_marca_de_limite_se_escribe_como_en_la_web(cli):
    """La columna «Lectura» decía «tope: …» y la web «en el límite: …»: el mismo
    análisis se leía distinto en las dos vistas. Con más de dos límites en un
    pool la marca va sola y la explican las notas."""
    doc = _doc_cortical()
    doc.update(params_en_tope=["f_bw@max(1)", "f_pw@max(1)", "T2_bm@max(120000)"],
               pool_podado=[], plot_data_json=_congelar_la_medula_en_el_grafico(doc))
    caso = rs._Caso(ID_CORTICAL, doc)
    lecturas = _lecturas_de_la_tabla(caso)
    assert lecturas["Médula (BM)"] == "congelado · en el límite"
    assert lecturas["Agua de poro (PW)"] == "en el límite: f_bw en el máximo (1), f_pw en el máximo (1)"
    _, marcas = rs._filas_metricas(caso)
    notas = rs._notas_del_ajuste(caso, marcas)
    assert any("en el límite: en el borde de su rango de búsqueda" in n for n in notas)
    assert not any("tope" in n for n in notas), "la marca ya no se llama «tope» en ninguna vista"
    assert all("tope" not in v for v in lecturas.values())


def test_en_el_hibrido_los_priors_dicen_lo_que_hicieron(cli):
    """Con el ancla medida y congelada: el rango fisiológico la recortó antes
    (actúa) y la ventana no se consultó. El informe decía que el ancla no se
    había medido y que el rango no se había consultado."""
    filas, fuera = rs._filas_priors(_caso(_doc_hibrido()))
    assert [(f[0], f[1]) for f in filas] == [
        ("Modo de bandas", "libre"),
        ("Rango de médula (fisiológico)", "10.0 – 120.0 ms"),
        ("Congelar el ancla medida", "sí"),
    ]
    assert fuera == [("No consultado en este ajuste: el ancla quedó congelada",
                      ["ventana del prior de médula (± 50 %)"])]


def test_con_un_ancla_declarada_el_rango_fisiologico_no_se_consulta(cli):
    """`dd0477`: el ancla es un valor tecleado; se valida contra su rango de
    edición, no contra el fisiológico. Y sin ancla medida no hay ventana."""
    doc = _doc_cortical()
    doc.update(origen_t2_bm="libre", priors_usados={
        "origen_t2_bm": "fijo", "congelar_ancla_medida": False, "t2_bm_fijo_us": 21912.3,
        "ventana_prior_relativa": 0.5, "t2_bm_rango_fisiologico_us": [10000, 120000], "modo_bandas_t2": "libre"})
    filas, fuera = rs._filas_priors(_caso(doc))
    assert [f[0] for f in filas] == ["Modo de bandas", "T2* de médula (ancla)"]
    assert fuera == [
        ("No consultado en este ajuste", ["rango de médula (fisiológico) (10.0 – 120.0 ms)"]),
        ("No aplica: sólo con ancla medida en la ROI",
         ["ventana del prior de médula (± 50 %)", "congelar el ancla medida (no)"]),
    ]


def test_en_bandas_libres_sin_ancla_medida_el_rango_fisiologico_no_se_consulta(cli):
    doc = _doc_cortical()
    doc.update(priors_usados={"origen_t2_bm": "libre", "congelar_ancla_medida": False, "t2_bm_fijo_us": None,
                              "ventana_prior_relativa": 0.5, "t2_bm_rango_fisiologico_us": [10000, 120000],
                              "modo_bandas_t2": "libre"})
    filas, fuera = rs._filas_priors(_caso(doc))
    assert [f[0] for f in filas] == ["Modo de bandas"]
    assert fuera == [
        ("No consultado en este ajuste", ["rango de médula (fisiológico) (10.0 – 120.0 ms)"]),
        ("No aplica: sólo con ancla medida en la ROI",
         ["ventana del prior de médula (± 50 %)", "congelar el ancla medida (no)"]),
    ]


def test_congelar_el_ancla_medida_pedido_que_no_aplico_se_dice(cli):
    """Se pidió congelar el ancla medida y el T2* de médula se ajustó con
    ventana: el núcleo sólo congela un ancla que salió del bi-componente.
    Contarlo entre los que actuaron decía que la médula estaba fija y no lo estaba."""
    doc = _doc_cortical()
    del doc["t2_bm_congelado"]
    doc.update(origen_t2_bm="roi_medula", t2_bm_ancla_us=16957.4, modelo_prior_medula="mono",
               priors_usados={"origen_t2_bm": "roi_medula", "congelar_ancla_medida": True, "t2_bm_fijo_us": None,
                              "ventana_prior_relativa": 0.5, "t2_bm_rango_fisiologico_us": [30000, 120000],
                              "modo_bandas_t2": "contiguas", "t2_bw_pw_split_us": 1500})
    caso = _caso(doc)
    assert not caso.congelado
    filas, fuera = rs._filas_priors(caso)
    assert [(f[0], f[1]) for f in filas] == [
        ("Modo de bandas", "contiguas"), ("Rango de médula (fisiológico)", "30.0 – 120.0 ms"),
        ("Frontera agua ligada / poro", "1.50 ms"), ("Ventana del prior de médula", "± 50 %"),
    ]
    assert fuera == [("Pedido, pero no aplicó en este ajuste: el ancla no salió del bi-componente",
                      ["congelar el ancla medida (sí)"])]
    assert rs._filas_ancla(caso)[0] == ["Origen del T2* de médula",
                                        "ajustado alrededor del valor medido en la ROI de médula del propio sujeto "
                                        "(ventana ± 50 %)"]


def test_el_informe_de_un_hibrido_con_una_fraccion_en_dos_bordes_sale_entero(cli, tablas, parrafos, monkeypatch):
    """Las lecturas nuevas juntas en un mismo informe: nada se sale del pie, la
    tabla lleva las marcas y las notas las explican."""
    avisos = []
    aviso = rs._aviso
    monkeypatch.setattr(rs, "_aviso",
                        lambda pag, titulo, texto, color: avisos.append((titulo, texto)) or aviso(pag, titulo, texto, color))
    doc = _doc_hibrido()
    doc.update(params_en_tope=["f_bw@min(0)", "f_bw@max(1)"], pool_podado=[])
    cli.docs[ID_CORTICAL] = doc
    data, _, diag = _generar(ID_CORTICAL)
    assert data[:5] == b"%PDF-"
    assert all(y <= rs.ALTO_IN - 0.5 for y in diag["y_final"].values())
    ancla = next(filas for columnas, filas in tablas if columnas[0] == "Supuesto")
    assert ancla[0] == ["Origen del T2* de médula",
                        "congelado en el ancla medida en la ROI de médula del propio sujeto — no se ajustó"]
    # El aviso del ajuste no fiable lee la fracción UNA vez, como lo que es.
    assert ("Ajuste NO fiable — parámetros en el límite del rango de búsqueda",
            "• f_bw en los dos bordes (0 y 1): los dos ajustes del análisis no coinciden — en uno el pool de agua "
            "ligada (BW) no aporta señal y en el otro se llevó toda la señal (sin agua de poro (PW) ni médula (BM)); "
            "la fracción de agua ligada no queda determinada por los datos.") in avisos
    con_que = next(t for titulo, t in avisos if titulo == "Con qué se ajustó")
    assert "T2* de médula CONGELADO en 21.9 ms (ancla medida en la ROI de médula): no se ajustó" in con_que
    notas = "\n".join(parrafos)
    assert "sin determinar: la fracción tocó los dos bordes (0 y 1)" in notas


# ── Lo que destapó una muestra de 91 análisis reales ───────────────────────────
#
# Antes de estos arreglos, en esa muestra: seis análisis rompían el informe, dos
# hojas 1 tapaban el pie, veintitrés hojas 2 quedaban cortadas a dos pulgadas y
# diez informes terminaban en una hoja con una o dos viñetas sueltas.


@pytest.fixture
def parrafos(monkeypatch):
    """Los párrafos que el informe escribe (notas, pies, avisos), en orden y
    enteros —sin los de las hojas borrador, que no salen en el PDF."""
    textos = []
    parrafo = rs._Pagina.parrafo

    def espia(self, x, y, w, texto, *args, **kwargs):
        if not getattr(self, "borrador", False):
            textos.append(texto)
        return parrafo(self, x, y, w, texto, *args, **kwargs)

    monkeypatch.setattr(rs._Pagina, "parrafo", espia)
    return textos


@pytest.fixture
def eventos(monkeypatch):
    """En el orden en que ocurren: cada título que escribe el informe y cada
    tabla que dibuja con cuántas filas. Para mirar qué queda debajo de qué."""
    lista = []
    texto, tabla = rs._Pagina.texto, rs._tabla

    def espia_texto(self, x, y, s, *args, **kwargs):
        # Un texto vacío (el pie de una celda que no lleva) no es un evento.
        if s and not getattr(self, "borrador", False):
            lista.append(("texto", s))
        return texto(self, x, y, s, *args, **kwargs)

    def espia_tabla(pag, x, y, w, columnas, filas, anchos, **kwargs):
        if not getattr(pag, "borrador", False):
            lista.append(("tabla", len(filas)))
        return tabla(pag, x, y, w, columnas, filas, anchos, **kwargs)

    monkeypatch.setattr(rs._Pagina, "texto", espia_texto)
    monkeypatch.setattr(rs, "_tabla", espia_tabla)
    return lista


def _con_imagenes(monkeypatch, con_vista: bool = False):
    """Anatomía, collage y (si se pide) vista previa sintéticos. Sin ellos (en el
    test las reconstrucciones no están en disco) la hoja 1 se arma de otra
    manera. El collage es una rejilla cuadrada de 4 × 4, como los reales. La
    vista previa es el primer panel de la del extractor: casi cuadrada."""
    lado = 240
    yy, xx = np.mgrid[0:lado, 0:lado]
    anillo = ((xx - 105) ** 2 + (yy - 118) ** 2) < 18 ** 2
    base8 = (60 + 120 * anillo).astype(np.uint8)
    collage = np.zeros((1600, 1600, 3), np.uint8)
    for i in range(4):
        for j in range(4):
            collage[400 * i:400 * (i + 1), 400 * j:400 * (j + 1)] = 230 - 15 * (4 * i + j)
    monkeypatch.setattr(rs, "_primer_eco",
                        lambda doc: {"base8": base8, "leido": "sintético", "te_us": min(doc["datos_te_us"])})
    monkeypatch.setattr(rs, "_collage", lambda doc: collage)
    if con_vista:
        vista = np.full((672, 673, 3), 90, np.uint8)
        vista[300:372, 301:373] = (220, 30, 30)
        monkeypatch.setattr(rs, "_vista_previa", lambda doc, aid: (vista, aid))


def _espiar_imagenes(monkeypatch):
    """Cada imagen de la hoja 1 que dibuja `_imagen`: (x, y, lado, rois, forma).
    La hoja 1 nunca se arma en borrador: todo lo que se ve sale en el PDF."""
    imagenes = []
    original = rs._imagen

    def espia(pag, x, y, lado, img, rois=(), **kwargs):
        imagenes.append((x, y, lado, len(rois), img.shape[:2]))
        return original(pag, x, y, lado, img, rois, **kwargs)

    monkeypatch.setattr(rs, "_imagen", espia)
    return imagenes


def _espiar_bordes(monkeypatch):
    """Cada imagen enmarcada del informe (anatomía, vista previa y collage):
    (ancho, alto) en pulgadas."""
    marcos = []
    original = rs._borde

    def espia(ax):
        p = ax.get_position()
        marcos.append((p.width * rs.ANCHO_IN, p.height * rs.ALTO_IN))
        return original(ax)

    monkeypatch.setattr(rs, "_borde", espia)
    return marcos


def _espiar_contornos(monkeypatch):
    """Las ROIs cuyo contorno se dibuja, en orden."""
    contornos = []
    original = rs._patch_roi

    def espia(roi, lw=1.6):
        contornos.append(roi["clave"])
        return original(roi, lw)

    monkeypatch.setattr(rs, "_patch_roi", espia)
    return contornos


def _resoluciones_de_imagenes(pdf: bytes) -> list:
    """(ancho, alto) en píxeles de cada imagen incrustada en el PDF: dice si
    entró completa o remuestreada."""
    out = []
    for m in re.finditer(rb"/Subtype\s*/Image", pdf):
        dic = pdf[m.start():m.start() + 400]
        w, h = re.search(rb"/Width\s+(\d+)", dic), re.search(rb"/Height\s+(\d+)", dic)
        if w and h:
            out.append((int(w.group(1)), int(h.group(1))))
    return out


def _es_derecha(x: float) -> bool:
    return abs(x - (rs.MARGEN_IN + rs._ANCHO_COL + rs._HUECO_COL)) < 0.01


def test_medula_en_ceros_como_en_los_analisis_de_julio_no_rompe_el_informe(cli, tablas, parrafos):
    """Los análisis anteriores a la ROI de médula guardaron un 0 en todos los
    ecos de médula: al normalizar esa señal se dividía por cero y el informe no
    salía (seis de julio, en la muestra)."""
    doc = cli.docs[ID_CORTICAL]
    doc["roi_medula"] = None
    doc["datos_promedio_medula"] = [0.0] * len(TES_22)
    doc["plot_data_json"]["marrow_signal"] = [0.0] * len(TES_22)
    data, _, diag = _generar(ID_CORTICAL)
    assert data[:5] == b"%PDF-"
    assert all(y <= rs.ALTO_IN - 0.5 for y in diag["y_final"].values())
    # Una columna entera de ceros no es información: no se imprime, y se dice por qué.
    (columnas, filas), = [(c, f) for c, f in tablas if c[0] == "TE (µs)"]
    assert len(filas) == 22 and "Médula" not in columnas
    assert any("no tiene ROI de médula" in p and "columna «Médula» omitida" in p for p in parrafos)


def test_con_imagenes_la_hoja_1_no_invade_el_pie_y_la_ficha_sale_entera(cli, monkeypatch, tablas):
    """En la muestra real había dieciocho hojas 1 con el cursor hasta 13,70 in
    —el pie arranca en 13,55— y la hoja 2 cortada a dos pulgadas. Para que se
    note hacen falta el collage en rejilla (como los reales), la ficha más
    larga de la base (16 variables) con una nota de dos líneas y el lote de
    lanzamiento, que pone una fila más en la identificación. La serie va en su
    propia hoja: son cinco."""
    _con_imagenes(monkeypatch)
    cli.docs[ID_CORTICAL].update(batch_id="t2batch_20260912_123739_024b4b0123456789", batch_total=6)
    _, _, diag = _generar(ID_CORTICAL)
    assert len(diag["y_final"]) == 5, "identificación · serie · ajuste · señal por eco · modelos: ni una hoja casi vacía"
    assert diag["y_final"][1] <= rs.ALTO_IN - 0.5, f"la hoja 1 baja hasta {diag['y_final'][1]:.2f} in"
    celdas = {str(c) for _, filas in tablas for f in filas for c in f}
    for i in range(16):
        assert f"Variable de estudio {i}" in celdas
    assert NOTA_LARGA in celdas
    # El lote va en un renglón: «lanzados juntos» le quitaba una línea de alto a las imágenes.
    assert "6 análisis · t2batch_20260912_123739_024b4b0123456789" in celdas


# ── Las imágenes de la hoja 1, como las pidió el usuario ──────────────────────
#
# «Anatomía del primer eco sin nada dentro, pero pon las previews como
# corresponde»: las ROIs se ven en la vista previa del extractor. Y «el collage
# en una hoja aparte, solo»: a campo pequeño no se leía.


def test_la_anatomia_sale_limpia_y_las_rois_en_la_vista_previa_del_extractor(cli, monkeypatch, parrafos):
    """La anatomía del primer eco sin nada dibujado encima, y a su lado la vista
    previa con la que el extractor muestra las ROIs: su primer panel, a todo el
    ancho de la columna menos lo justo para que la ficha quepa debajo (con una
    ficha corta, entero). Dibujarlas sobre la anatomía no servía: son unos
    pocos píxeles dentro de un campo de 256."""
    _con_imagenes(monkeypatch, con_vista=True)
    imagenes, contornos = _espiar_imagenes(monkeypatch), _espiar_contornos(monkeypatch)
    data, _, diag = _generar(ID_CORTICAL)
    assert diag["vista_previa"] is True
    izq = [i for i in imagenes if i[0] == rs.MARGEN_IN]
    der = [i for i in imagenes if _es_derecha(i[0])]
    assert len(izq) == len(der) == 1, f"anatomía a la izquierda y vista previa a la derecha: {imagenes}"
    assert izq[0][3] == 0 and der[0][3] == 0 and contornos == [], "no se dibuja ninguna ROI"
    assert rs._LADO_MIN <= izq[0][2] <= rs._ANCHO_COL, f"la anatomía mide {izq[0][2]:.2f} in"
    assert rs._LADO_VISTA_MIN <= der[0][2] <= rs._LADO_VISTA, f"la vista previa mide {der[0][2]:.2f} in"
    assert der[0][4] == (672, 673), "con sus píxeles completos: no se reescala al dibujarla"
    assert izq[0][1] == pytest.approx(der[0][1]), "las dos imágenes arrancan a la misma altura"
    pies = " ".join(parrafos)
    assert "sin nada dibujado encima" in pies
    assert ("La imagen con la que el extractor muestra dónde quedaron las regiones, sobre el primer eco (TE 30 µs): "
            "tejido en rojo, ruido en azul y médula en amarillo.") in pies
    assert "Trae tres paneles (los tres primeros ecos): va el primero." in pies, "dice que la vista previa tiene más paneles"
    assert (673, 672) in _resoluciones_de_imagenes(data), "la vista previa entra con sus píxeles completos"
    assert not any("ficha — continuación" in s for s in diag["hojas"][1]), "y con la ficha de 16 variables, entera debajo"


def test_las_imagenes_de_la_hoja_1_miden_lo_que_sobra_tras_reservarle_su_sitio_a_la_ficha(cli, monkeypatch):
    """Antes las dos imágenes iban a tamaño fijo y la ficha —o sólo sus notas—
    se iba sola a otra hoja. Ahora miden lo que sobra en la hoja 1 después de
    reservarle el sitio a la ficha: con la ficha más corta la vista previa va
    casi a todo el ancho, con una más larga se achica, y en las dos la ficha
    sale entera en la hoja 1. Nunca por debajo de un mínimo: pasado ése, la
    ficha sigue en otra hoja como siempre."""
    medidos = {}
    for n in (16, 24):
        mp = pytest.MonkeyPatch()
        try:
            _ficha_larga(mp, n)
            _con_imagenes(mp, con_vista=True)
            imagenes = _espiar_imagenes(mp)
            _, _, diag = _generar(ID_CORTICAL)
        finally:
            mp.undo()
        vista = [i for i in imagenes if _es_derecha(i[0])][0][2]
        anatomia = [i for i in imagenes if i[0] == rs.MARGEN_IN][0][2]
        medidos[n] = (vista, anatomia)
        assert len(diag["y_final"]) == 5, f"con {n} variables: identificación · serie · ajuste · señal · modelos"
        assert diag["y_final"][1] <= rs.ALTO_IN - 0.5, f"con {n} variables la hoja 1 baja hasta {diag['y_final'][1]:.2f} in"
        assert not any("continuación" in s for s in diag["hojas"][1]), f"con {n} variables la ficha entera en la hoja 1"
        assert diag["y_final"][1] >= rs._LIMITE - 0.15, "sin dejar hueco sin usar en la hoja 1"
    assert medidos[16][0] > medidos[24][0] > rs._LADO_VISTA_MIN, f"la vista previa se achica con la ficha: {medidos}"
    assert medidos[16][0] <= rs._LADO_VISTA and medidos[16][1] >= rs._LADO_MIN


def test_un_recalculo_toma_la_vista_previa_de_su_analisis_de_origen_y_lo_dice(cli, monkeypatch, tmp_path, parrafos):
    """Los recálculos (`t2r_`) no guardan vista previa propia: el informe va a
    buscarla a la del análisis de origen, por `recalculo_de` —la misma regla
    del endpoint `preview-roi`—, y lo dice en el pie."""
    id_origen = "t2_20260101000000_abc123"
    # Como la guarda el extractor: tres paneles de 673 × 672 px y, arriba, la
    # franja de los títulos que aquí sobra.
    lienzo = Image.new("RGB", (2069, 800), "white")
    dibujo = ImageDraw.Draw(lienzo)
    for k in range(3):
        x0 = 10 + 688 * k
        dibujo.rectangle([x0, 75, x0 + 672, 746], fill=(70, 70, 70))
    dibujo.ellipse([270, 320, 440, 490], fill=(220, 30, 30))
    (tmp_path / id_origen).mkdir()
    lienzo.save(tmp_path / id_origen / "preview_rois.jpg", quality=92)
    monkeypatch.setattr(rs, "ANALYSIS_DIR", str(tmp_path))
    cli.docs[ID_CORTICAL]["recalculo_de"] = id_origen
    cli.docs[id_origen] = dict(cli.docs[ID_CORTICAL], analysis_id=id_origen, recalculo_de=None)
    _con_imagenes(monkeypatch)
    imagenes = _espiar_imagenes(monkeypatch)
    _, _, diag = _generar(ID_CORTICAL)
    assert diag["vista_previa"] is True
    der = [i for i in imagenes if _es_derecha(i[0])]
    assert der[0][4] == (672, 673), "sólo el primer panel: sin la franja de títulos ni los otros dos"
    assert f"La guarda el análisis de origen ({id_origen}): un recálculo no guarda vista previa propia." \
        in " ".join(parrafos)


def test_sin_vista_previa_las_rois_se_dibujan_sobre_el_primer_eco_y_lo_dice(cli, monkeypatch, parrafos):
    """El extractor no guardó vista previa de un análisis que sí tiene sus
    imágenes en disco: entonces —y sólo entonces— las ROIs se dibujan sobre el
    primer eco, con los colores del extractor, y el pie dice por qué. La
    anatomía de la izquierda sigue limpia."""
    _con_imagenes(monkeypatch)
    imagenes, contornos = _espiar_imagenes(monkeypatch), _espiar_contornos(monkeypatch)
    _, _, diag = _generar(ID_CORTICAL)
    assert diag["vista_previa"] is False
    izq = [i for i in imagenes if i[0] == rs.MARGEN_IN]
    der = [i for i in imagenes if _es_derecha(i[0])]
    assert izq[0][3] == 0 and der[0][3] == 3
    assert contornos == ["tejido", "ruido", "medula"]
    pies = " ".join(parrafos)
    assert "ROIs dibujadas sobre el primer eco (TE 30 µs)" in pies
    assert "El extractor no guardó vista previa de este análisis." in pies
    assert "trazo discontinuo" not in pies


def test_el_fallback_de_una_seleccion_por_pixeles_dice_que_el_circulo_no_es_la_seleccion(cli, monkeypatch, parrafos):
    """Una selección por píxeles no guarda los píxeles, sólo el círculo que los
    contiene: si se dibuja, va discontinuo y dicho."""
    _con_imagenes(monkeypatch)
    cli.docs[ID_CORTICAL].update(
        modo_tejido="pixeles", seleccion_n_pixeles=60412, seleccion_percentil=100,
        roi_tejido={"tipo": "pixeles", "cx": 153, "cy": 134, "r": 138, "n_pixeles": 60412})
    _generar(ID_CORTICAL)
    pies = " ".join(parrafos)
    assert "El trazo discontinuo es el círculo que contiene los píxeles seleccionados: la selección no se guardó." \
        in pies


def test_sin_vista_previa_ni_imagenes_hay_un_solo_aviso_y_las_rois_en_tabla(cli, monkeypatch, tablas):
    """Ni anatomía ni vista previa: un marco lo dice, y las ROIs siguen en su
    tabla (sin dibujarlas no se pierde ninguna)."""
    del cli.docs[ID_CORTICAL]["recalculo_de"]
    _generar(ID_CORTICAL)
    rois = [filas for columnas, filas in tablas if columnas == ["ROI", "Forma · centro", "Px"]]
    assert len(rois) == 1 and [f[0] for f in rois[0]] == ["Tejido", "Ruido", "Médula"]


def _ficha_larga(monkeypatch, n: int) -> None:
    """Un registro con `n` variables de estudio (el más largo de la base tiene 16)."""
    ficha = dict(FICHA, campos_extra={f"variable_{i}": i for i in range(n)})
    monkeypatch.setattr(rs, "_ficha_del_registro", lambda doc, id_sujeto: dict(ficha))
    monkeypatch.setattr(rs, "_etiquetas_campos",
                        lambda: {f"variable_{i}": (f"Variable de estudio {i}", "") for i in range(n)})


def test_la_ficha_que_no_cabe_en_la_hoja_1_sigue_en_otra_sin_titulos_huerfanos(cli, monkeypatch, tablas, eventos):
    """Con casi el triple de variables de estudio que el registro más largo de
    la base, la ficha no cabe entera en la hoja 1. Lo que no cupo sigue en otra
    hoja —nada se pierde—, y ningún título se queda sin su tabla debajo."""
    n = 45
    _ficha_larga(monkeypatch, n)
    _con_imagenes(monkeypatch)
    _, _, diag = _generar(ID_CORTICAL)
    assert all(y <= rs.ALTO_IN - 0.5 for y in diag["y_final"].values())
    celdas = {str(c) for _, filas in tablas for f in filas for c in f}
    assert [i for i in range(n) if f"Variable de estudio {i}" not in celdas] == []
    for i, (tipo, valor) in enumerate(eventos[:-1]):
        if tipo == "texto" and valor in ("Sujeto — ficha", "Ficha — otros datos"):
            assert eventos[i + 1][0] == "tabla" and eventos[i + 1][1] > 0, f"«{valor}» quedó sin tabla debajo"


# ── La serie de ecos, en su propia hoja ───────────────────────────────────────


def test_el_collage_va_solo_en_su_hoja_a_todo_el_ancho_y_con_sus_pixeles(cli, monkeypatch, eventos):
    """En una celda de la hoja 1 el collage quedaba pequeño. Va solo en la hoja
    2, a todo el ancho del papel y con sus píxeles completos: con la
    interpolación que se usaba, matplotlib lo remuestreaba a la resolución de
    la figura (100 ppp) —medido: un collage de 2 051 px entraba con 760—."""
    _con_imagenes(monkeypatch)
    marcos = _espiar_bordes(monkeypatch)
    data, _, diag = _generar(ID_CORTICAL)
    assert diag["hoja_serie"] is True
    assert diag["hojas"][1] == ["1 · Identificación", "2 · Imágenes"], "la ficha no siguió en otra hoja"
    assert diag["hojas"][2] == ["2 · Imágenes — serie de ecos"], f"sola en la hoja 2: {diag['hojas']}"
    assert diag["hojas"][3][0].startswith("3 · Ajuste T2*")
    assert marcos[-1] == pytest.approx((rs.W_IN, rs.W_IN), abs=0.01), f"collage de {marcos[-1]} in"
    assert (1600, 1600) in _resoluciones_de_imagenes(data)
    # Sola en su hoja: a la banda de la sección le sigue su título, no una tabla.
    i = eventos.index(("texto", "2 · Imágenes — serie de ecos"))
    assert eventos[i + 1] == ("texto", "Serie de ecos — collage")
    assert 9.5 <= diag["y_final"][2] <= 10.0, f"la hoja de la serie termina en {diag['y_final'][2]:.2f} in"


def test_sin_collage_no_hay_hoja_de_la_serie(cli, monkeypatch, secciones):
    """No toda reconstrucción dejó collage guardado: sin él no se abre una hoja
    para una imagen que no existe, y el informe sale."""
    _con_imagenes(monkeypatch)
    monkeypatch.setattr(rs, "_collage", lambda doc: None)
    _, _, diag = _generar(ID_CORTICAL)
    assert diag["hoja_serie"] is False
    assert len(diag["y_final"]) == 4
    assert not any("serie de ecos" in s for s in secciones)


def test_el_collage_no_se_achica_por_mas_larga_que_sea_la_ficha(cli, monkeypatch):
    """Antes el collage compartía la hoja con la ficha, y con 45 variables de
    estudio llegaba a salir de una pulgada, achicado por las filas de al lado.
    Ya no comparte hoja: sale a todo el ancho sea cual sea la ficha."""
    _ficha_larga(monkeypatch, 45)
    _con_imagenes(monkeypatch)
    marcos = _espiar_bordes(monkeypatch)
    _, _, diag = _generar(ID_CORTICAL)
    assert marcos[-1] == pytest.approx((rs.W_IN, rs.W_IN), abs=0.01), f"collage de {marcos[-1]} in"
    assert all(y <= rs.ALTO_IN - 0.5 for y in diag["y_final"].values())


def test_con_la_ficha_larga_lo_que_sigue_va_detras_de_la_hoja_de_la_serie(cli, monkeypatch, tablas):
    """Con 38 variables de estudio la ficha no cabe entera en la hoja 1 ni con
    las imágenes en su tamaño mínimo: lo que no cupo sigue en otra hoja, en el
    orden del PDF detrás de la del collage —la serie va sola en la suya—. La
    hoja 1 se aprovecha hasta abajo y ninguna fila se pierde."""
    n = 38
    _ficha_larga(monkeypatch, n)
    _con_imagenes(monkeypatch)
    imagenes = _espiar_imagenes(monkeypatch)
    _, _, diag = _generar(ID_CORTICAL)
    assert diag["hojas"][1] == ["1 · Identificación", "2 · Imágenes"], "en la hoja 1 no sobra sitio para la ficha"
    assert diag["hojas"][2] == ["2 · Imágenes — serie de ecos"], "la serie sola en su hoja, la 2"
    assert diag["hojas"][3][0] == "2 · Imágenes — ficha — continuación", \
        "lo que siguió de la ficha queda detrás de la hoja de la serie"
    vista = [i for i in imagenes if _es_derecha(i[0])][0][2]
    anatomia = [i for i in imagenes if i[0] == rs.MARGEN_IN][0][2]
    assert anatomia == pytest.approx(rs._LADO_MIN), f"con la hoja llena la anatomía va en su mínimo: {anatomia:.2f} in"
    assert vista >= rs._LADO_VISTA_MIN, "la vista previa nunca baja de su mínimo"
    # Aquí manda la columna izquierda (con su tabla de ROIs ya no baja de su
    # mínimo): la fila mide eso de todos modos, y la vista previa puede ocupar
    # la misma altura sin quitarle sitio a la ficha. Achicarla no ganaba nada.
    assert vista > rs._LADO_VISTA_MIN, f"la vista previa debería llenar la altura de la fila: mide {vista:.2f} in"
    assert diag["y_final"][1] >= rs._LIMITE - 0.4, f"la hoja 1 termina en {diag['y_final'][1]:.2f} in"
    assert all(y <= rs.ALTO_IN - 0.5 for y in diag["y_final"].values())
    celdas = {str(c) for _, filas in tablas for f in filas for c in f}
    assert [i for i in range(n) if f"Variable de estudio {i}" not in celdas] == []
    assert NOTA_LARGA in celdas


def test_sin_imagenes_una_ficha_que_no_cabe_por_poco_va_con_filas_mas_bajas_en_la_misma_hoja(cli, monkeypatch):
    """Sin imágenes, la ficha sigue a todo el ancho bajo las ROIs. Con 30
    variables sobraban una fila y «Notas» para la hoja siguiente —que arrancaba
    con eso y seguía con el ajuste—: con las filas de 6,8 pt cabe entera en la
    primera."""
    _ficha_larga(monkeypatch, 30)
    vistas, original = [], rs._tabla

    def espia(pag, x, y, w, columnas, filas, anchos, **kwargs):
        # Las tablas de la ficha: a todo el ancho, bajo la de ROIs.
        if columnas[:1] == ["Campo"] and abs(x - rs.MARGEN_IN) < 0.01 and abs(w - rs.W_IN) < 0.01:
            vistas.append((len(columnas), filas[-1][0], kwargs["size"]))
        return original(pag, x, y, w, columnas, filas, anchos, **kwargs)

    monkeypatch.setattr(rs, "_tabla", espia)
    _, _, diag = _generar(ID_CORTICAL)
    assert len(diag["y_final"]) == 4
    assert all(y <= rs.ALTO_IN - 0.5 for y in diag["y_final"].values())
    assert [c for c, _, _ in vistas] == [4, 2] and vistas[-1][1] == "Notas", "las dos tablas de la ficha en la hoja 1"
    assert [s for _, _, s in vistas] == [6.8, 6.8], "con filas de 6,8 pt"
    assert diag["y_final"][1] >= 13.0, "la hoja 1 se aprovecha hasta abajo"


def test_la_tabla_angosta_de_rois_no_recorta_el_numero_de_pixeles_ni_parte_las_coordenadas(cli):
    """En la columna de píxeles un número de cinco cifras («60 412», la ROI de
    ruido) salía cortado —«60…»—, y «círculo · centro (195, 54)» partía las
    coordenadas entre dos renglones."""
    ancho = [a / sum(rs._ANCHOS_ROIS) * rs._ANCHO_COL - 0.12 for a in rs._ANCHOS_ROIS]
    for n in (47, 60412, 65536, 262144):
        assert rs._envolver(rs._num(n), ancho[2], 6.8) == [rs._num(n)]
    for texto in ("Médula", "círculo · centro\u00a0(105,\u00a0123)", "polígono · 134\u00a0vértices",
                  "círculo · centro\u00a0(1023,\u00a01023)", "Ruido"):
        assert rs._envolver(texto, ancho[1] if " " in texto or "\u00a0" in texto else ancho[0], 6.8) == [texto]


def test_la_tabla_de_rois_del_informe_lleva_cada_dato_en_su_renglon(cli, monkeypatch, tablas):
    """Selección del tejido por píxeles: la forma, el centro y el percentil van
    cada uno en su renglón —el número de píxeles ya está en su columna— y el
    número sale entero."""
    _con_imagenes(monkeypatch)
    cli.docs[ID_CORTICAL].update(
        modo_tejido="pixeles", seleccion_n_pixeles=60412, seleccion_percentil=100,
        roi_tejido={"tipo": "pixeles", "cx": 153, "cy": 134, "r": 138, "n_pixeles": 60412})
    _generar(ID_CORTICAL)
    rois = next(filas for columnas, filas in tablas if columnas == ["ROI", "Forma · centro", "Px"])
    assert rois[0] == ["Tejido", "píxeles dispersos (decaimiento rápido)\ncentro\u00a0(153,\u00a0134)\npercentil\u00a0100",
                       "60\u202f412"]


def test_las_notas_solas_no_abren_una_hoja_casi_vacia(cli, secciones):
    """En un ajuste mono-exponencial la última sección son sólo las notas (poco
    más de una pulgada): cabían bajo la señal por eco, y abrían una cuarta hoja
    casi en blanco."""
    _, _, diag = _generar(ID_MEDULA)
    assert len(diag["y_final"]) == 3
    assert diag["y_final"][3] > 12, "las notas cierran la hoja 3"
    assert secciones.count("5 · Notas") == 1, "la hoja borrador no sale en el PDF"


# ── Dónde arranca cada sección (`_Informe.armar_seccion`) ──────────────────────


def _informe_abierto(cli, y: float) -> tuple:
    """Un informe con una sola hoja, abierta, cuyo cursor quedó en `y`."""
    informe = rs._Informe(rs._Caso(ID_CORTICAL, cli.docs[ID_CORTICAL]))
    pag = informe.nueva("Sección anterior")
    pag.y = y
    informe.actual = pag
    return informe, pag


def _ocupa(alto: float):
    """Una sección de prueba: sólo ocupa `alto` pulgadas (algo menos con el apriete)."""
    def metodo(pag, apriete=0.0):
        pag.y += alto - 2.0 * apriete
        return pag
    return metodo


def test_una_seccion_sigue_en_la_hoja_anterior_si_cabe_entera(cli):
    informe, pag = _informe_abierto(cli, 10.0)
    informe.armar_seccion("Notas", _ocupa(2.0))
    assert informe.paginas == [] and informe.actual is pag
    assert pag.y == 12.0


def test_si_no_cabe_sale_en_hoja_nueva_sin_dejar_la_hoja_borrador_en_medio(cli):
    informe, pag = _informe_abierto(cli, 10.0)
    informe.armar_seccion("Ajuste", _ocupa(5.0), apriete=rs._APRIETE)
    assert [pag] == informe.paginas, "la hoja anterior se cierra"
    assert informe.actual is not pag and informe.actual.y == rs._ARRANQUE_Y + 5.0


def test_si_solo_cabe_con_las_filas_apretadas_sigue_en_la_hoja_anterior_apretada(cli):
    # 10,0 + 3,46 = 13,46: se pasa del límite por una centésima; apretada cabe.
    informe, pag = _informe_abierto(cli, 10.0)
    informe.armar_seccion("Notas", _ocupa(3.46), apriete=rs._APRIETE)
    assert informe.paginas == [] and informe.actual is pag
    assert pag.y == pytest.approx(10.0 + 3.46 - 2 * rs._APRIETE)


def test_por_debajo_de_minimo_no_se_prueba_si_cabe(cli):
    """Una sección con gráficos nunca cabe en un par de pulgadas: no se arma
    dos veces en un borrador para comprobarlo."""
    informe, pag = _informe_abierto(cli, 10.0)
    informe.armar_seccion("Ajuste", _ocupa(2.0), minimo=4.0)
    assert [pag] == informe.paginas and informe.actual is not pag


def test_la_seccion_siguiente_arranca_en_una_hoja_de_continuacion_casi_vacia(cli):
    """Una hoja de continuación con menos de una pulgada y media se lee como si
    faltara algo: la sección siguiente arranca en ella aunque vaya a derramarse."""
    informe, pag = _informe_abierto(cli, rs._ARRANQUE_Y + 1.0)
    informe.armar_seccion("Ajuste", _ocupa(12.0))
    assert informe.paginas == [] and informe.actual is pag


def _que_se_derrama(informe, cola: float, el_apriete_la_saca: bool):
    """Una sección de prueba que se derrama a una hoja de continuación con `cola`
    pulgadas de contenido —siempre, salvo que `el_apriete_la_saca` y venga con
    apriete. Devuelve (método, aprietes con los que se la llamó, hojas que devolvió)."""
    aprietes, devueltas = [], []

    def metodo(pag, apriete=0.0):
        aprietes.append(apriete)
        pag.y += 10.0
        if not (apriete and el_apriete_la_saca):
            informe.cerrar(pag)
            pag = informe.nueva("C")
            pag.y += cola
        devueltas.append(pag)
        return pag
    return metodo, aprietes, devueltas


def _informe_sin_hoja_abierta(cli) -> rs._Informe:
    informe = rs._Informe(rs._Caso(ID_CORTICAL, cli.docs[ID_CORTICAL]))
    assert informe.actual is None
    return informe


def test_si_se_derrama_a_una_hoja_casi_vacia_se_vuelve_a_armar_apretada(cli):
    informe = _informe_sin_hoja_abierta(cli)
    metodo, aprietes, _ = _que_se_derrama(informe, cola=1.0, el_apriete_la_saca=True)
    informe.armar_seccion("Notas", metodo, apriete=rs._APRIETE)
    assert aprietes == [0.0, rs._APRIETE], "la segunda vez tiene que venir apretada"
    assert informe.paginas == [] and informe.actual.y == rs._ARRANQUE_Y + 10.0, "cabe entera en una hoja"


def test_si_el_apriete_no_la_saca_se_queda_como_salio_la_primera_vez(cli):
    informe = _informe_sin_hoja_abierta(cli)
    metodo, aprietes, devueltas = _que_se_derrama(informe, cola=1.0, el_apriete_la_saca=False)
    informe.armar_seccion("Notas", metodo, apriete=rs._APRIETE)
    assert aprietes == [0.0, rs._APRIETE]
    assert len(informe.paginas) == 1 and informe.actual is devueltas[0], "se queda el primer intento"


def test_si_se_derrama_a_una_hoja_con_contenido_y_apretada_cabe_entera_tambien_se_rearma(cli):
    """Antes sólo se volvía a armar si lo que quedaba en la hoja siguiente era
    casi nada. Con 0,7 in sueltas —una fila y las notas— no llegaba a ser «casi
    nada», y salían dos hojas donde alcanza una. Se rearma siempre: se queda la
    que use menos hojas."""
    informe = _informe_sin_hoja_abierta(cli)
    metodo, aprietes, _ = _que_se_derrama(informe, cola=3.0, el_apriete_la_saca=True)
    informe.armar_seccion("Notas", metodo, apriete=rs._APRIETE)
    assert aprietes == [0.0, rs._APRIETE], "se vuelve a armar apretada"
    assert informe.paginas == [] and informe.actual.y == rs._ARRANQUE_Y + 10.0, "cabe entera en una hoja"


def _que_solo_cabe_compacta(informe):
    """Una sección de prueba con gráficos: se derrama salvo que venga compacta
    (los gráficos más bajos). Devuelve (método, llamadas)."""
    llamadas = []

    def metodo(pag, apriete=0.0, compacto=False):
        llamadas.append((apriete, compacto))
        pag.y += 12.0 if compacto else 13.0
        if pag.y > rs._LIMITE:
            informe.cerrar(pag)
            pag = informe.nueva("C")
            pag.y = rs._ARRANQUE_Y + 0.7
        return pag
    return metodo, llamadas


def test_una_seccion_con_graficos_se_rearma_tambien_con_los_graficos_mas_bajos(cli):
    informe = _informe_sin_hoja_abierta(cli)
    metodo, llamadas = _que_solo_cabe_compacta(informe)
    informe.armar_seccion("Ajuste", metodo, apriete=rs._APRIETE)
    assert llamadas == [(0.0, False), (rs._APRIETE, False), (rs._APRIETE, True)], "de menos a más compacta"
    assert informe.paginas == [] and informe.actual.y == rs._ARRANQUE_Y + 12.0, "se queda la compacta: una hoja"


def test_si_ningun_rearmado_la_saca_se_queda_el_primero_y_las_hojas_descartadas_no_salen(cli):
    informe = _informe_sin_hoja_abierta(cli)
    llamadas = []

    def metodo(pag, apriete=0.0, compacto=False):
        llamadas.append((apriete, compacto))
        pag.y += 10.0
        informe.cerrar(pag)
        pag = informe.nueva("C")
        pag.y = rs._ARRANQUE_Y + 2.5
        return pag

    informe.armar_seccion("Ajuste", metodo, apriete=rs._APRIETE)
    assert llamadas == [(0.0, False), (rs._APRIETE, False), (rs._APRIETE, True)]
    # Con empate gana la primera (la menos apretada), y las hojas de los intentos
    # que perdieron no quedan en el informe: saldrían en blanco.
    assert len(informe.paginas) == 1 and informe.actual.y == rs._ARRANQUE_Y + 2.5, "se queda el primer intento"


def test_la_seccion_del_ajuste_que_se_derrama_a_una_hoja_casi_llena_se_rearma(cli, monkeypatch):
    """Con el informe de verdad: se alargan las notas del ajuste viñeta a viñeta
    hasta que lo que se derrama ya no es una «cola» (más de una pulgada y media
    en la hoja siguiente). Antes esa hoja se aceptaba, con una fila suelta arriba
    y la sección siguiente en otra."""
    original = rs._Informe.ajustar
    derrames = []

    def espia(self, pag, apriete=0.0, compacto=False):
        final = original(self, pag, apriete, compacto)
        if not (apriete or compacto or getattr(pag, "borrador", False)):
            derrames.append(None if final is pag else final.y - rs._ARRANQUE_Y)
        return final

    monkeypatch.setattr(rs._Informe, "ajustar", espia)
    notas = rs._notas_del_ajuste(rs._Caso(ID_CORTICAL, cli.docs[ID_CORTICAL]))
    for k in range(1, 31):
        monkeypatch.setattr(rs, "_notas_del_ajuste", lambda caso, marcas=(), k=k: notas + [_NOTA_DOS_LINEAS] * k)
        derrames.clear()
        _, _, diag = _generar(ID_CORTICAL)
        if derrames[0] is not None and derrames[0] >= rs._COLA_MINIMA:
            break
    assert derrames[0] is not None and derrames[0] >= rs._COLA_MINIMA, "ninguna de las variantes derramó el ajuste"
    assert len(diag["y_final"]) == 4, f"rearmada, la sección cabe en su hoja (se derramaba {derrames[0]:.2f} in)"
    assert all(y <= rs.ALTO_IN - 0.5 for y in diag["y_final"].values())


def test_la_ultima_seccion_del_informe_real_se_vuelve_a_armar_apretada_si_hace_falta(cli, monkeypatch):
    """Con el informe de verdad: se alargan las notas finales viñeta a viñeta
    (de dos líneas, para que la primera que se derrame sea una sola) hasta la
    primera que no cabe; esa hoja suelta no se acepta."""
    original = rs._Informe.modelos_y_supuestos
    llamadas = []

    def espia(self, pag, apriete=0.0):
        llamadas.append((apriete, getattr(pag, "borrador", False)))
        return original(self, pag, apriete)

    monkeypatch.setattr(rs._Informe, "modelos_y_supuestos", espia)
    assert rs._alto_de_notas([_NOTA_DOS_LINEAS], 7.3) == pytest.approx(2 * 7.3 * 1.32 / 72 + 0.05)
    notas = rs._notas_finales(rs._Caso(ID_CORTICAL, cli.docs[ID_CORTICAL]))
    for k in range(1, 16):
        monkeypatch.setattr(rs, "_notas_finales", lambda caso, k=k: notas + [_NOTA_DOS_LINEAS] * k)
        llamadas.clear()
        _, _, diag = _generar(ID_CORTICAL)
        if (rs._APRIETE, False) in llamadas:
            break
    assert (rs._APRIETE, False) in llamadas, "ninguna de las variantes derramó las notas a una hoja casi vacía"
    assert len(diag["y_final"]) == 4, "apretada, la sección cabe en su hoja"
    assert all(y <= rs.ALTO_IN - 0.5 for y in diag["y_final"].values())
