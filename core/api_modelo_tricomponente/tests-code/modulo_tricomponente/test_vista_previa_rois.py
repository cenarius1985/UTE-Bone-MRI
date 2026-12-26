"""
La vista previa de las ROIs: la figura con la que el extractor muestra dónde
quedaron las regiones (`<ANALYSIS_DIR>/<id>/preview_rois.jpg`), en la web y en
la hoja 1 del informe.

LO QUE SE DEFIENDE
------------------
**1. Se lee.** Hasta el 2026-12-10 el título de cada panel llevaba el nombre del
archivo (unos 80 caracteres): no cabía en el panel y los tres se pisaban de
punta a punta. Y la línea de abajo decía «ROI: 0±0 (32-bit)» en todos los
análisis, porque la señal —en unidades físicas, ~1e-4— se formateaba sin
decimales.

**2. El extractor sólo cambió el dibujo.** `extraerRoi.py` es un módulo
científico congelado; el usuario autorizó tocarle sólo la vista previa
(2026-12-10). La máscara es la misma con la que el análisis mide, la cifra del
título es la misma media que entra al ajuste, y `resultados` no cambia.

**3. Las guardadas antes se vuelven a dibujar con las mismas ROIs**, sin repetir
el análisis —y sólo se reemplazan si la figura nueva muestra lo mismo
(`coinciden_rois`).

**4. Y si no se puede, no se reemplaza.** El tejido elegido por píxeles no se
puede redibujar (la lista de píxeles nunca se guardó) y una reconstrucción
borrada no tiene con qué: la imagen que hay se queda como está.

**5. Al servirlas, ninguna sale con los nombres pisados.** Las que siguen en la
forma anterior —los análisis por píxeles— salen sin esa franja y con el TE de
cada panel encima (`/analysis/{id}/preview-roi`); el archivo guardado no se
toca.

**6. La web enseña la tarjeta justo cuando hay algo que servir.** El campo
`preview_roi_url` de `GET /analysis/{id}` decide si el informe web muestra la
vista previa; en un recálculo —que no guarda una propia— miraba sólo el archivo
propio y la tarjeta no aparecía, aunque el endpoint (y el PDF) sí la llevaran.

Sin Parse ni disco real: la serie de ecos es sintética (NPY complejos) y la
vista previa «de antes» se arma con Pillow con las medidas de las que hay
guardadas (tres paneles de 673 × 672 y la franja de los nombres encima).

Uso:
    pytest tests-code/modulo_tricomponente/test_vista_previa_rois.py -v
"""

import io
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import matplotlib

matplotlib.use("Agg")

import cv2  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

_CORE = Path(__file__).resolve().parents[2]
for _p in (str(_CORE), str(_CORE / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import extraerRoi  # noqa: E402
from app.api.routes import analysis as rutas  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services import extraction_service  # noqa: E402
from app.services import vista_previa_rois as vp  # noqa: E402
from app.services.parse_service import parse_service  # noqa: E402

API = "/api/v1/analysis"
ID = "t2_20260101000000_abc123"
RECALCULO = "t2r_" + ID

#: La serie sintética: TE en µs, como van en el nombre de los archivos. Los tres
#: paneles de la vista previa son los tres primeros ecos.
TES = (30, 100, 200, 400, 800)
LADO = 96
A0, T2S = 8.0e-05, 600.0      # señal del hueso (unidades físicas) y su T2*
#: (cx, cy, radio) en píxeles de la imagen
TEJIDO, RUIDO, MEDULA = (40, 44, 14), (82, 20, 7), (40, 44, 5)
POLIGONO = [[20, 30], [55, 28], [60, 60], [25, 62]]
PIXELES = {"tipo": "pixeles", "cx": 40, "cy": 44, "r": 14}
#: «ROI: <media>±<desviación>» con las cifras de `_texto_valor_preview`
_NUM = r"\d+(?:\.\d+)?(?:e[-+]\d+)?"
_ROI = rf"ROI: {_NUM}±{_NUM}"


# ── Una serie de ecos sintética ───────────────────────────────────────────────


def _eco(te, indice):
    """Un eco en las unidades del NPY crudo: un disco de hueso que decae con el
    TE, sobre un fondo con ruido."""
    yy, xx = np.mgrid[0:LADO, 0:LADO]
    hueso = (xx - TEJIDO[0]) ** 2 + (yy - TEJIDO[1]) ** 2 <= 22 ** 2
    senal = A0 * np.exp(-te / T2S)
    real = np.where(hueso, senal * (1 + 0.2 * np.cos(xx / 5.0)), 0.06 * senal)
    imag = np.where(hueso, senal * 0.3 * np.sin(yy / 4.0), 0.0)
    ruido = np.random.default_rng(indice).normal(0.0, 0.01 * senal, (LADO, LADO))
    return (real + ruido) + 1j * imag


@pytest.fixture
def serie(tmp_path, monkeypatch):
    """Una reconstrucción sintética donde el extractor espera encontrarla, y
    `RESULTS_DIR` apuntando a esa raíz. Devuelve la carpeta de los NPY."""
    carpeta = tmp_path / "resultados" / "2026-01-01" / "221657_SUJETO" / "cs" / "numpy" / "complex"
    carpeta.mkdir(parents=True)
    for i, te in enumerate(TES):
        nombre = f"meas_MID00027_FID01916_{te:05d}_US_raw_data_cs.npy"
        np.save(carpeta / nombre, _eco(te, i))
    monkeypatch.setattr(extraction_service, "RESULTS_DIR", str(tmp_path / "resultados"))
    return carpeta


def _circulo(roi):
    cx, cy, r = roi
    return {"tipo": "circulo", "cx": cx, "cy": cy, "r": r}


def _doc(**cambios):
    """El documento de un análisis como lo guarda el servicio, con círculos."""
    doc = {
        "analysis_id": ID,
        "fecha_reconstruccion": "2026-01-01",
        "carpeta_reconstruccion": "221657_SUJETO",
        "algoritmo": "cs",
        "usar_alineadas": False,
        "tipo_tejido": "cortical",
        "roi_tejido": _circulo(TEJIDO),
        "roi_ruido": _circulo(RUIDO),
        "roi_medula": _circulo(MEDULA),
        "datos_te_us": list(TES),
    }
    doc.update(cambios)
    return doc


def _extractor(carpeta, doc):
    extractor = extraerRoi.ExtractorROI(str(carpeta), vp.configuracion_roi_del_documento(doc))
    extractor.cargar_imagenes()
    return extractor


@pytest.fixture(autouse=True)
def sin_ventanas(monkeypatch):
    """Ninguna prueba abre una ventana (`plt.show` sólo cuenta las veces) ni
    deja figuras abiertas."""
    llamadas = []
    monkeypatch.setattr(plt, "show", lambda *a, **k: llamadas.append(1))
    yield llamadas
    plt.close("all")


@pytest.fixture
def figuras(monkeypatch):
    """Las figuras que crea el extractor, en orden."""
    creadas = []
    subplots = plt.subplots

    def espia(*args, **kwargs):
        fig, axes = subplots(*args, **kwargs)
        creadas.append(fig)
        return fig, axes

    monkeypatch.setattr(plt, "subplots", espia)
    return creadas


# ── 1 y 2. El dibujo del extractor ────────────────────────────────────────────


def test_el_titulo_va_en_dos_lineas_cortas_sin_el_nombre_del_archivo(serie, figuras, tmp_path):
    assert vp.redibujar_vista_previa(_doc(), tmp_path / "vista.jpg") is None
    (fig,) = figuras
    assert len(fig.axes) == 3, "los tres ecos de menor TE"
    for ax, te in zip(fig.axes, TES):
        titulo = ax.get_title()
        assert titulo.count("\n") == 1, repr(titulo)
        linea_te, linea_roi = titulo.split("\n")
        assert linea_te == f"TE: {float(te):.1f} µs"
        assert re.fullmatch(_ROI, linea_roi) and "e-0" in linea_roi, linea_roi
        assert ".npy" not in titulo and "meas_" not in titulo and "bit" not in titulo


def test_la_cifra_del_titulo_es_la_que_entra_al_analisis(serie, figuras, tmp_path):
    """La media y la desviación del título son las de `procesar_imagen` sobre la
    imagen original —no sobre la de 8 bits con la que se dibuja— y con la misma
    máscara del tejido: dibujar la vista previa no introduce otra medida."""
    assert vp.redibujar_vista_previa(_doc(), tmp_path / "vista.jpg") is None
    (fig,) = figuras
    extractor = _extractor(serie, _doc())
    for ax, info in zip(fig.axes, extractor.imagenes_info):
        resultado = extractor.procesar_imagen(info)
        esperado = (f"ROI: {extraerRoi._texto_valor_preview(resultado['Promedio'])}"
                    f"±{extraerRoi._texto_valor_preview(resultado['Desviacion_Std'])}")
        assert ax.get_title().split("\n")[1] == esperado


@pytest.mark.parametrize("valor, texto", [
    (250.0, "250"),          # entero si es grande
    (8.0e-05, "8.00e-05"),   # la señal del NPY crudo: antes salía «0»
    (12.34, "12.3"),         # un decimal de 1 a 100
    (1.0, "1.0"),
    (0.0, "0.00e+00"),
])
def test_texto_valor_preview(valor, texto):
    assert extraerRoi._texto_valor_preview(valor) == texto


def test_una_sola_leyenda_debajo_de_los_paneles_con_las_rois_que_hay(serie, figuras, tmp_path):
    """Antes la leyenda iba dentro del primer panel, encima de la imagen. Y
    lista los tres colores aunque el análisis no tuviera médula."""
    assert vp.redibujar_vista_previa(_doc(roi_medula=None), tmp_path / "sin.jpg") is None
    assert vp.redibujar_vista_previa(_doc(), tmp_path / "con.jpg") is None
    sin, con = figuras
    for fig in (sin, con):
        assert [ax.get_legend() for ax in fig.axes] == [None] * 3, "ninguna leyenda encima de las imágenes"
        assert len(fig.legends) == 1
    assert [t.get_text() for t in sin.legends[0].get_texts()] == ["Tejido", "Ruido"]
    assert [t.get_text() for t in con.legends[0].get_texts()] == ["Tejido", "Ruido", "Médula"]
    con.canvas.draw()
    render = con.canvas.get_renderer()
    leyenda = con.legends[0].get_window_extent(render)
    assert leyenda.y1 <= min(ax.get_window_extent(render).y0 for ax in con.axes), \
        "la leyenda queda debajo de los paneles"


def test_un_poligono_guardado_como_libre_se_dibuja_como_tal(serie, figuras, tmp_path):
    doc = _doc(roi_tejido={"tipo": "libre", "points": POLIGONO, "cx": 40, "cy": 45, "r": 20})
    configuracion = vp.configuracion_roi_del_documento(doc)
    assert configuracion.poligono_tejido == [tuple(p) for p in POLIGONO]
    assert configuracion.posicion_tejido == (40, 45)
    assert vp.redibujar_vista_previa(doc, tmp_path / "vista.jpg") is None
    (fig,) = figuras
    assert [t.get_text() for t in fig.legends[0].get_texts()] == ["Tejido", "Ruido", "Médula"]
    parches = list(fig.axes[0].patches)
    assert [type(p).__name__ for p in parches] == ["Polygon", "Circle", "Circle"]
    assert [tuple(p) for p in parches[0].get_xy()[:4]] == [tuple(p) for p in POLIGONO], "el tejido, con sus vértices"


def test_la_figura_guardada_es_grande_y_se_reconoce_como_actual(serie, tmp_path):
    destino = tmp_path / "analisis" / ID / "preview_rois.jpg"
    assert vp.redibujar_vista_previa(_doc(), destino) is None
    assert destino.is_file()
    with Image.open(destino) as im:
        assert im.format == "JPEG"
    rgb = vp._leer(destino)
    assert vp.es_formato_anterior(rgb) is False
    paneles = vp.paneles(rgb)
    assert len(paneles) == 3
    for panel in paneles:
        assert panel.shape[0] >= 500, f"cada panel sale con {panel.shape[0]} px: se lee en la web"
        assert abs(panel.shape[0] - panel.shape[1]) <= 0.02 * panel.shape[0]


def test_guardar_en_una_ruta_no_muestra_nada_ni_deja_nada_abierto(serie, sin_ventanas, tmp_path):
    assert vp.redibujar_vista_previa(_doc(), tmp_path / "vista.jpg") is None
    assert sin_ventanas == []
    assert plt.get_fignums() == []
    assert list(tmp_path.glob("*.tmp")) == [], "ningún temporario queda atrás"


def test_sin_ruta_guarda_en_la_carpeta_de_imagenes_como_siempre(serie, sin_ventanas):
    """Es lo que hace el paso 2 del pipeline: la figura va a la carpeta de las
    imágenes y se muestra. Eso no cambió."""
    _extractor(serie, _doc()).mostrar_preview_rois(num_imagenes=3, guardar_preview=True)
    (guardada,) = list(serie.glob("preview_rois_cortical_*.jpg"))
    assert len(sin_ventanas) == 1
    assert vp.es_formato_anterior(vp._leer(guardada)) is False


def test_con_un_solo_eco_hay_un_panel(serie, figuras, tmp_path):
    for sobrante in sorted(serie.glob("*.npy"))[1:]:
        sobrante.unlink()
    assert vp.redibujar_vista_previa(_doc(), tmp_path / "vista.jpg") is None
    (fig,) = figuras
    assert len(fig.axes) == 1
    assert fig.axes[0].get_title().startswith("TE: 30.0 µs\n")


def test_dibujar_no_toca_los_datos_ni_los_resultados(serie, tmp_path):
    extractor = _extractor(serie, _doc())
    antes = [(i["imagen_original"].copy(), i["imagen"].copy()) for i in extractor.imagenes_info]
    extractor.mostrar_preview_rois(ruta_preview=str(tmp_path / "vista.jpg"))
    assert extractor.resultados == []
    assert len(extractor.imagenes_info) == len(antes)
    for (original, display), info in zip(antes, extractor.imagenes_info):
        assert np.array_equal(original, info["imagen_original"])
        assert np.array_equal(display, info["imagen"])


@pytest.mark.parametrize("escala, sufijo", [(3000, " (12-bit)"), (200, "")])
def test_con_png_el_titulo_dice_la_profundidad_real(tmp_path, figuras, escala, sufijo):
    """«(32-bit)» no era una profundidad real: marca de dato en punto flotante y
    ya no se pone. Con un PNG sí lo es, y sigue diciéndolo."""
    carpeta = tmp_path / "png"
    carpeta.mkdir()
    for i, te in enumerate(TES):
        imagen = (np.abs(_eco(te, i)) / A0 * escala).astype(np.uint16 if escala > 255 else np.uint8)
        assert cv2.imwrite(str(carpeta / f"eco_{te:05d}_US.png"), imagen)
    _extractor(carpeta, _doc()).mostrar_preview_rois(ruta_preview=str(tmp_path / "vista.jpg"))
    (fig,) = figuras
    for ax in fig.axes:
        assert re.fullmatch(_ROI + re.escape(sufijo), ax.get_title().split("\n")[1]), ax.get_title()
        assert "32-bit" not in ax.get_title()


# ── 3. Las dos formas de la vista previa ──────────────────────────────────────

#: Las medidas de las guardadas hasta el 2026-12-10: paneles de 673 × 672, con
#: 15 px entre uno y otro, y encima la franja de los nombres.
_VIEJO_X0, _VIEJO_Y0, _VIEJO_ANCHO, _VIEJO_ALTO = 10, 75, 673, 672
_ESCALA = 7      # px de panel por píxel de la imagen de 96
_COLORES = ((220, 30, 30), (30, 30, 220), (230, 230, 40))


def _forma_anterior(rois=(TEJIDO, RUIDO, MEDULA), tes=TES[:3]):
    """Una vista previa como las que guardaba el extractor hasta el 2026-12-10,
    con la imagen de fondo de antes (un gris plano) y los nombres de archivo
    pegados al borde izquierdo, más anchos que cada panel."""
    lienzo = Image.new("RGB", (_VIEJO_X0 + (_VIEJO_ANCHO + 15) * 3, 800), "white")
    dibujo = ImageDraw.Draw(lienzo)
    for k in range(3):
        x0 = _VIEJO_X0 + (_VIEJO_ANCHO + 15) * k
        dibujo.rectangle([x0, _VIEJO_Y0, x0 + _VIEJO_ANCHO - 1, _VIEJO_Y0 + _VIEJO_ALTO - 1], fill=(70, 70, 70))
        for (cx, cy, r), color in zip(rois, _COLORES):
            if r:
                dibujo.ellipse([x0 + (cx - r) * _ESCALA, _VIEJO_Y0 + (cy - r) * _ESCALA,
                                x0 + (cx + r) * _ESCALA, _VIEJO_Y0 + (cy + r) * _ESCALA],
                               outline=color, width=4)
        dibujo.text((x0 - 8, 20), f"meas_MID00027_FID01916_{tes[k]:05d}_US_raw_data_cs.npy", fill="black")
    return lienzo


def _a_la_forma_anterior(paneles):
    """Los paneles de una vista previa actual, vestidos como los de antes:
    franja de nombres arriba, paneles de 673 × 672 y sin la leyenda de abajo.
    Para comparar dos vistas del mismo análisis sin depender del código que ya
    no está."""
    paneles = vp.paneles(paneles) if isinstance(paneles, np.ndarray) else paneles
    lienzo = Image.new("RGB", (_VIEJO_X0 + (_VIEJO_ANCHO + 15) * len(paneles), 800), "white")
    dibujo = ImageDraw.Draw(lienzo)
    for k, panel in enumerate(paneles):
        x0 = _VIEJO_X0 + (_VIEJO_ANCHO + 15) * k
        lienzo.paste(Image.fromarray(panel).resize((_VIEJO_ANCHO, _VIEJO_ALTO)), (x0, _VIEJO_Y0))
        dibujo.text((x0 - 8, 20), f"meas_MID00027_FID01916_{TES[k]:05d}_US_raw_data_cs.npy", fill="black")
    return np.asarray(lienzo)


def _guardar_jpg(imagen, ruta):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    imagen.save(ruta, "JPEG", quality=95)
    return ruta


def test_se_reconoce_cual_de_las_dos_formas_es(tmp_path):
    vieja = np.asarray(_forma_anterior())
    assert vp.es_formato_anterior(vieja) is True
    assert [p.shape[:2] for p in vp.paneles(vieja)] == [(_VIEJO_ALTO, _VIEJO_ANCHO)] * 3
    # Sin la franja de los nombres ya no es la de antes: es lo que queda arreglada.
    sin_franja = vieja[_VIEJO_Y0:_VIEJO_Y0 + _VIEJO_ALTO]
    assert vp.es_formato_anterior(sin_franja) is False
    en_blanco = np.full((50, 50, 3), 255, np.uint8)
    assert vp.es_formato_anterior(en_blanco) is None
    assert vp.paneles(en_blanco) == []


def test_primer_panel_devuelve_solo_la_imagen(tmp_path):
    ruta = _guardar_jpg(_forma_anterior(), tmp_path / "vieja.jpg")
    assert vp.primer_panel(ruta).shape == (_VIEJO_ALTO, _VIEJO_ANCHO, 3)
    assert vp.primer_panel(tmp_path / "no_existe.jpg") is None
    (tmp_path / "roto.jpg").write_bytes(b"no es una imagen")
    assert vp.primer_panel(tmp_path / "roto.jpg") is None


def test_la_vieja_sale_sin_los_nombres_y_con_su_te_encima_de_cada_panel(tmp_path):
    ruta = _guardar_jpg(_forma_anterior(), tmp_path / "vieja.jpg")
    rgb = vp._leer(ruta)
    (r0, r1), columnas = vp._zonas(rgb)
    margen, alto_titulo = vp._MARGEN, vp._ALTO_TITULO
    with Image.open(io.BytesIO(vp.vista_previa_legible(ruta, list(TES)))) as im:
        arreglada = np.asarray(im.convert("RGB"))
    assert arreglada.shape[:2] == (r1 - r0 + alto_titulo + margen,
                                   columnas[-1][1] - columnas[0][0] + 2 * margen)
    # Arriba sólo queda, centrado sobre cada panel, un rótulo del ancho justito de su TE.
    tinta = arreglada[:alto_titulo].min(axis=2) < 200
    for (c0, c1), te in zip(columnas, TES):
        columnas_tinta = np.where(tinta[:, margen + c0 - columnas[0][0]:margen + c1 - columnas[0][0]].any(axis=0))[0]
        assert len(columnas_tinta) > 0, f"sin rótulo sobre el panel de TE {te}"
        ancho_texto = ImageDraw.Draw(Image.new("RGB", (10, 10))).textbbox((0, 0), f"TE {te:g} µs", font=vp._fuente())
        assert abs((columnas_tinta[-1] - columnas_tinta[0] + 1) - (ancho_texto[2] - ancho_texto[0])) <= 4
    assert not tinta[:, :margen + columnas[0][0] - columnas[0][0]].any(), "la franja de los nombres no va"
    # Y debajo va la misma imagen, sin tocar.
    cuerpo = arreglada[alto_titulo:alto_titulo + (r1 - r0), margen:margen + (columnas[-1][1] - columnas[0][0])]
    assert np.abs(cuerpo.astype(int) - rgb[r0:r1, columnas[0][0]:columnas[-1][1]].astype(int)).mean() < 1.5


def test_la_vieja_sin_documento_sale_sin_la_franja_y_sin_rotulos(tmp_path):
    ruta = _guardar_jpg(_forma_anterior(), tmp_path / "vieja.jpg")
    (r0, r1), columnas = vp._zonas(vp._leer(ruta))
    with Image.open(io.BytesIO(vp.vista_previa_legible(ruta, []))) as im:
        assert im.size == (columnas[-1][1] - columnas[0][0] + 2 * vp._MARGEN, r1 - r0 + vp._MARGEN)
        assert (np.asarray(im.convert("RGB"))[:vp._MARGEN, :vp._MARGEN] == 255).all(), "sin rótulos: sólo el margen"


def test_la_actual_y_lo_que_no_es_imagen_salen_tal_cual(serie, tmp_path):
    actual = tmp_path / "vista.jpg"
    assert vp.redibujar_vista_previa(_doc(), actual) is None
    assert vp.vista_previa_legible(actual, list(TES)) == actual.read_bytes()
    roto = tmp_path / "roto.jpg"
    roto.write_bytes(b"no es una imagen")
    assert vp.vista_previa_legible(roto, list(TES)) == b"no es una imagen"


def test_tes_del_documento():
    """Los de menor TE, en el orden del extractor; sin lo que no es un número."""
    doc = {"datos_te_us": [200, 30, "100", None, True, float("nan"), 60]}
    assert vp.tes_del_documento(doc) == [30.0, 60.0, 100.0]
    assert vp.tes_del_documento({"datos_te_us": "30"}) == []
    assert vp.tes_del_documento(None) == vp.tes_del_documento({}) == []


def test_las_rois_del_documento_vuelven_al_formato_del_extractor():
    configuracion = vp.configuracion_roi_del_documento(_doc())
    assert (configuracion.posicion_tejido, configuracion.radio_tejido) == (TEJIDO[:2], TEJIDO[2])
    assert (configuracion.posicion_ruido, configuracion.radio_ruido) == (RUIDO[:2], RUIDO[2])
    assert (configuracion.posicion_medula, configuracion.radio_medula) == (MEDULA[:2], MEDULA[2])
    assert configuracion.poligono_tejido is None and configuracion.pixeles_tejido is None
    assert configuracion.tipo_tejido == "cortical"


@pytest.mark.parametrize("cambios", [
    {"roi_tejido": PIXELES},
    {"roi_tejido": None},
    {"roi_tejido": {"tipo": "circulo", "cx": 40, "cy": 44}},           # sin radio
    {"roi_tejido": {"tipo": "libre", "points": [[1, 2], [3, 4]]}},     # dos vértices
    {"roi_tejido": {"tipo": "elipse", "cx": 40, "cy": 44, "r": 14}},
    {"roi_medula": {"tipo": "circulo", "cx": "x", "cy": 44, "r": 5}},  # médula mal formada
])
def test_lo_que_no_se_puede_reconstruir_no_se_dibuja(serie, tmp_path, cambios):
    destino = tmp_path / "vista.jpg"
    motivo = vp.redibujar_vista_previa(_doc(**cambios), destino)
    assert motivo and not destino.exists(), motivo


def test_el_motivo_distingue_los_pixeles_de_una_geometria_rota(serie, tmp_path):
    """Van al informe de la corrida: quien lo lea tiene que saber cuál fue. Los
    análisis por píxeles son el 14 % de la base; lo otro no debería salir nunca."""
    pixeles = vp.redibujar_vista_previa(_doc(roi_tejido=PIXELES), tmp_path / "a.jpg")
    rota = vp.redibujar_vista_previa(_doc(roi_tejido=None), tmp_path / "b.jpg")
    assert "píxeles" in pixeles and "lista no se guardó" in pixeles
    assert "mal formadas" in rota and "píxeles" not in rota


def test_sin_la_reconstruccion_en_disco_no_se_toca_lo_que_hay(serie, tmp_path):
    destino = tmp_path / "vista.jpg"
    destino.write_bytes(b"la imagen guardada")
    motivo = vp.redibujar_vista_previa(_doc(fecha_reconstruccion="1999-01-01"), destino)
    assert motivo == "la reconstrucción ya no está en disco"
    assert destino.read_bytes() == b"la imagen guardada"


def test_con_archivos_ilegibles_no_se_guarda_nada(tmp_path, monkeypatch):
    carpeta = tmp_path / "resultados" / "2026-01-01" / "221657_SUJETO" / "cs" / "numpy" / "complex"
    carpeta.mkdir(parents=True)
    (carpeta / "meas_MID00027_FID01916_00030_US_raw_data_cs.npy").write_bytes(b"no es un npy")
    monkeypatch.setattr(extraction_service, "RESULTS_DIR", str(tmp_path / "resultados"))
    destino = tmp_path / "vista.jpg"
    assert vp.redibujar_vista_previa(_doc(), destino) == "la reconstrucción no tiene imágenes legibles"
    assert not destino.exists()


def test_si_el_extractor_falla_no_queda_nada_a_medias(serie, tmp_path, monkeypatch):
    def revienta(self):
        raise RuntimeError("fallo de prueba")

    monkeypatch.setattr(extraerRoi.ExtractorROI, "cargar_imagenes", revienta)
    destino = tmp_path / "vista.jpg"
    assert vp.redibujar_vista_previa(_doc(), destino) == "error al dibujar (RuntimeError: fallo de prueba)"
    assert list(tmp_path.glob("*.jpg*")) == []


def test_si_el_extractor_no_guarda_la_figura_se_dice(serie, tmp_path, monkeypatch):
    monkeypatch.setattr(extraerRoi.ExtractorROI, "mostrar_preview_rois", lambda self, **kw: None)
    assert vp.redibujar_vista_previa(_doc(), tmp_path / "vista.jpg") == "el extractor no guardó la figura"


# ── La comprobación: la figura nueva muestra lo mismo que la que está ─────────


def test_dos_vistas_de_las_mismas_rois_coinciden_aunque_cambie_el_tamano(serie, monkeypatch, tmp_path):
    a, b = tmp_path / "a.jpg", tmp_path / "b.jpg"
    assert vp.redibujar_vista_previa(_doc(), a) is None
    subplots = plt.subplots
    monkeypatch.setattr(plt, "subplots", lambda filas, columnas, **k: subplots(filas, columnas, figsize=(5 * columnas, 5.3)))
    assert vp.redibujar_vista_previa(_doc(), b) is None
    ok, parecido, semejanza = vp.coinciden_rois(vp._leer(a), vp._leer(a))
    # La correlación de la imagen consigo misma puede quedar a ~1e-13 de 1.0
    # (redondeo flotante: el CI de main la vio como 0.9999999999998).
    assert ok and parecido == 1.0 and semejanza > 0.999999999
    ok, parecido, semejanza = vp.coinciden_rois(vp._leer(a), vp._leer(b))
    assert ok, f"parecido {parecido:.3f}, semejanza {semejanza:.3f}"
    assert parecido > 0.99 and semejanza > 0.99


def test_la_guardada_de_antes_compara_con_la_que_se_dibujaria_ahora(serie, tmp_path):
    """Es la comprobación del regenerado: la imagen que está (forma anterior)
    contra la figura actual del mismo análisis."""
    actual = tmp_path / "nueva.jpg"
    assert vp.redibujar_vista_previa(_doc(), actual) is None
    nueva = vp._leer(actual)
    vieja = _a_la_forma_anterior(nueva)
    assert vp.es_formato_anterior(vieja) is True
    ok, parecido, semejanza = vp.coinciden_rois(vieja, nueva)
    assert ok, f"parecido {parecido:.3f}, semejanza {semejanza:.3f}"
    assert parecido > 0.95 and semejanza > 0.99


def test_una_roi_en_otro_sitio_no_da_por_buena_la_figura_nueva(serie, tmp_path):
    guardada = tmp_path / "guardada.jpg"
    assert vp.redibujar_vista_previa(_doc(), guardada) is None
    vieja = _a_la_forma_anterior(vp._leer(guardada))
    movida = tmp_path / "movida.jpg"
    assert vp.redibujar_vista_previa(_doc(roi_tejido=_circulo((20, 44, 14))), movida) is None
    ok, parecido, _ = vp.coinciden_rois(vieja, vp._leer(movida))
    assert ok is False and parecido < vp._PARECIDO_MINIMO


def test_una_roi_que_sobra_o_falta_no_da_por_buena_la_figura_nueva(serie, tmp_path):
    guardada = tmp_path / "guardada.jpg"
    assert vp.redibujar_vista_previa(_doc(), guardada) is None
    vieja = _a_la_forma_anterior(vp._leer(guardada))
    sin_medula = tmp_path / "sin.jpg"
    assert vp.redibujar_vista_previa(_doc(roi_medula=None), sin_medula) is None
    assert vp.coinciden_rois(vieja, vp._leer(sin_medula)) == (False, 0.0, 0.0)
    assert vp.coinciden_rois(vp._leer(sin_medula), vieja) == (False, 0.0, 0.0)


def test_las_mismas_rois_sobre_otra_imagen_tampoco(serie, tmp_path):
    """Pasa los colores pero no el fondo: no es la misma vista."""
    actual = tmp_path / "nueva.jpg"
    assert vp.redibujar_vista_previa(_doc(), actual) is None
    nueva = vp._leer(actual)
    azar = np.random.default_rng(7)
    otros = []
    for panel in vp.paneles(nueva):
        panel = panel.copy()
        rois = np.zeros(panel.shape[:2], bool)
        for mascara in vp._mascaras_de_color(panel).values():
            rois |= mascara
        # Textura oscura y al azar (un fondo claro no se reconoce como panel).
        panel[~rois] = azar.integers(20, 120, size=(int((~rois).sum()), 3))
        otros.append(panel)
    ok, parecido, semejanza = vp.coinciden_rois(_a_la_forma_anterior(otros), nueva)
    assert ok is False and parecido >= vp._PARECIDO_MINIMO, f"parecido {parecido:.3f}"
    assert semejanza < vp._SEMEJANZA_MINIMA


def test_con_un_solo_panel_no_hay_comparacion(serie, tmp_path):
    actual = tmp_path / "nueva.jpg"
    assert vp.redibujar_vista_previa(_doc(), actual) is None
    nueva = vp._leer(actual)
    panel = vp.paneles(nueva)[0]
    assert vp.coinciden_rois(nueva, panel) == (False, 0.0, 0.0)


# ── 5. El endpoint ────────────────────────────────────────────────────────────


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    """La API con la carpeta de análisis en un directorio de prueba y la base
    reemplazada por un diccionario (`docs`)."""
    docs = {}
    carpeta = tmp_path / "analysis"
    monkeypatch.setattr(rutas, "ANALYSIS_DIR", str(carpeta))
    monkeypatch.setattr(parse_service, "get_analysis_by_analysis_id", lambda aid: docs.get(aid))
    return SimpleNamespace(client=TestClient(create_app()), docs=docs, carpeta=carpeta)


def _vista_de(cliente, aid):
    return cliente.carpeta / aid / "preview_rois.jpg"


def test_sirve_la_vista_previa_actual_tal_cual(cliente, serie, tmp_path):
    """Es la que guardan los análisis desde el 2026-12-10: no se le toca un byte."""
    actual = tmp_path / "actual.jpg"
    assert vp.redibujar_vista_previa(_doc(), actual) is None
    ruta = cliente.carpeta / ID / "preview_rois.jpg"
    ruta.parent.mkdir(parents=True)
    ruta.write_bytes(actual.read_bytes())
    cliente.docs[ID] = _doc()
    r = cliente.client.get(f"{API}/{ID}/preview-roi")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/jpeg"
    assert r.content == ruta.read_bytes()
    assert r.headers["content-disposition"] == f'inline; filename="preview_rois_{ID}.jpg"'
    assert r.headers["cache-control"] == "public, max-age=3600"


def test_la_de_la_forma_anterior_sale_arreglada_y_el_archivo_no_se_toca(cliente):
    ruta = _guardar_jpg(_forma_anterior(), _vista_de(cliente, ID))
    antes = ruta.read_bytes()
    cliente.docs[ID] = _doc()
    r = cliente.client.get(f"{API}/{ID}/preview-roi")
    assert r.status_code == 200
    assert vp.es_formato_anterior(vp._leer(ruta)) is True, "el archivo guardado sigue como estaba"
    assert r.content != antes
    assert r.content == vp.vista_previa_legible(ruta, list(TES))
    with Image.open(io.BytesIO(r.content)) as im:
        assert vp.es_formato_anterior(np.asarray(im.convert("RGB"))) is False


def test_sin_documento_la_imagen_sale_igual_sin_rotulos(cliente, monkeypatch):
    """Base caída: el endpoint no depende de ella para servir la imagen."""
    ruta = _guardar_jpg(_forma_anterior(), _vista_de(cliente, ID))
    cliente.docs[ID] = _doc()

    def caida(aid):
        raise ConnectionError("Parse no responde")

    monkeypatch.setattr(parse_service, "get_analysis_by_analysis_id", caida)
    r = cliente.client.get(f"{API}/{ID}/preview-roi")
    assert r.status_code == 200
    assert r.content == vp.vista_previa_legible(ruta, [])


def test_un_recalculo_sirve_la_de_su_origen(cliente):
    """Los recálculos (t2r_) no vuelven a extraer imágenes: sirven la del
    análisis original, siguiendo `recalculo_de` —más de un salto si hace falta—
    con los TE del origen y el nombre del archivo pedido."""
    ruta = _guardar_jpg(_forma_anterior(), _vista_de(cliente, ID))
    cliente.docs[ID] = _doc()
    cliente.docs[RECALCULO] = {"analysis_id": RECALCULO, "recalculo_de": ID, "datos_te_us": [999]}
    segundo = "t2r_" + RECALCULO
    cliente.docs[segundo] = {"analysis_id": segundo, "recalculo_de": RECALCULO, "datos_te_us": [999]}
    for aid in (RECALCULO, segundo):
        r = cliente.client.get(f"{API}/{aid}/preview-roi")
        assert r.status_code == 200
        assert r.content == vp.vista_previa_legible(ruta, list(TES))
        assert r.headers["content-disposition"] == f'inline; filename="preview_rois_{aid}.jpg"'


def test_un_recalculo_con_vista_propia_sirve_la_suya(cliente):
    propia = _guardar_jpg(_forma_anterior(tes=(7, 8, 9)), _vista_de(cliente, RECALCULO))
    _guardar_jpg(_forma_anterior(), _vista_de(cliente, ID))
    cliente.docs[ID] = _doc()
    cliente.docs[RECALCULO] = {"analysis_id": RECALCULO, "recalculo_de": ID, "datos_te_us": [7, 8, 9]}
    r = cliente.client.get(f"{API}/{RECALCULO}/preview-roi")
    assert r.content == vp.vista_previa_legible(propia, [7, 8, 9])


def test_sin_vista_previa_en_toda_la_cadena_es_404(cliente):
    cliente.docs.update({"t2_a": {"recalculo_de": "t2_b"}, "t2_b": {"recalculo_de": "t2_a"}})
    assert cliente.client.get(f"{API}/t2_a/preview-roi").status_code == 404, "un ciclo no cuelga el endpoint"
    r = cliente.client.get(f"{API}/{ID}/preview-roi")
    assert r.status_code == 404
    assert ID in r.json()["detail"]


def test_un_origen_con_rutas_no_se_sigue(cliente):
    """`recalculo_de` sale de la base y va al sistema de archivos."""
    cliente.docs[RECALCULO] = {"recalculo_de": "../" + ID}
    assert cliente.client.get(f"{API}/{RECALCULO}/preview-roi").status_code == 404


@pytest.mark.parametrize("aid", ["a..b", "a%5Cb"])
def test_rechaza_ids_con_rutas(cliente, aid):
    assert cliente.client.get(f"{API}/{aid}/preview-roi").status_code == 400


# ── 6. La tarjeta de la web: `preview_roi_url` ────────────────────────────────


def _url_de(cliente, aid):
    """El campo que decide si la web enseña la tarjeta de la vista previa."""
    r = cliente.client.get(f"{API}/{aid}")
    assert r.status_code == 200, r.text
    return r.json()["preview_roi_url"]


def test_con_vista_previa_propia_la_tarjeta_trae_su_direccion(cliente):
    _guardar_jpg(_forma_anterior(), _vista_de(cliente, ID))
    cliente.docs[ID] = _doc()
    assert _url_de(cliente, ID) == f"{API}/{ID}/preview-roi"


def test_un_recalculo_trae_la_direccion_de_la_vista_de_su_origen(cliente):
    """El informe web de un recálculo se quedaba sin la tarjeta: el campo sólo
    miraba el archivo propio y un recálculo no guarda ninguno."""
    ruta = _guardar_jpg(_forma_anterior(), _vista_de(cliente, ID))
    cliente.docs[ID] = _doc()
    cliente.docs[RECALCULO] = {"analysis_id": RECALCULO, "recalculo_de": ID}
    url = _url_de(cliente, RECALCULO)
    assert url == f"{API}/{RECALCULO}/preview-roi"
    r = cliente.client.get(url)
    assert r.status_code == 200
    assert r.content == vp.vista_previa_legible(ruta, list(TES))


def test_sin_vista_previa_en_toda_la_cadena_no_hay_tarjeta(cliente):
    cliente.docs[ID] = _doc()
    cliente.docs[RECALCULO] = {"analysis_id": RECALCULO, "recalculo_de": ID}
    assert _url_de(cliente, ID) is None
    assert _url_de(cliente, RECALCULO) is None


def test_la_tarjeta_y_el_endpoint_dicen_lo_mismo(cliente):
    """La web no enseña una tarjeta que el endpoint no puede servir, ni se
    queda sin una que sí."""
    _guardar_jpg(_forma_anterior(), _vista_de(cliente, ID))
    cliente.docs.update({
        ID: _doc(),
        RECALCULO: {"recalculo_de": ID},
        "t2r_lejos": {"recalculo_de": RECALCULO},          # dos saltos hasta la imagen
        "t2r_huerfano": {"recalculo_de": "t2_nada"},       # el original ya no está en la base
        "t2_sin_vista": {},
    })
    for aid in (ID, RECALCULO, "t2r_lejos", "t2r_huerfano", "t2_sin_vista"):
        assert (_url_de(cliente, aid) is not None) == (cliente.client.get(f"{API}/{aid}/preview-roi").status_code == 200), aid
    assert _url_de(cliente, "t2r_lejos") is not None


def test_seguir_la_cadena_no_vuelve_a_leer_cada_documento(cliente, monkeypatch):
    """`GET /analysis/{id}` ya leyó el documento del análisis pedido: la cadena
    arranca desde él y lee cada uno una sola vez."""
    leidos = []
    original = parse_service.get_analysis_by_analysis_id

    def leyendo(aid):
        leidos.append(aid)
        return original(aid)

    monkeypatch.setattr(parse_service, "get_analysis_by_analysis_id", leyendo)
    _guardar_jpg(_forma_anterior(), _vista_de(cliente, ID))
    cliente.docs.update({ID: _doc(), RECALCULO: {"recalculo_de": ID}, "t2r_lejos": {"recalculo_de": RECALCULO}})
    _url_de(cliente, "t2r_lejos")
    assert leidos == ["t2r_lejos", RECALCULO, ID]
    leidos.clear()
    _url_de(cliente, ID)
    assert leidos == [ID]
