"""
Priors editables: que lleguen al ajuste, y que queden registrados.

LO QUE SE DEFIENDE
------------------
Exponer un prior en la interfaz tiene dos formas de salir mal, y las dos son
silenciosas:

**1. Que el campo no haga nada.** Un control que se mueve y no cambia el
resultado es peor que no tenerlo: da la impresión de que se está explorando el
modelo cuando no se está tocando. Aquí se comprueba que cada prior editable
llega de verdad hasta los límites del optimizador.

**2. Que haga algo y no se registre.** Un prior que se puede cambiar y no se
guarda hace los resultados **irreproducibles** — peor que tenerlo escondido,
porque escondido era al menos siempre el mismo. Por eso `priors_usados` viaja
con el análisis y se persiste.

El prior más influyente del modelo NO es el de médula sino la frontera
agua ligada / agua de poro: en la verificación sobre sujetos reales, 2 de 3
tenían `T2_bw` pegado exactamente a ella.

Uso:
    pytest tests-code/modulo_tricomponente/test_priors_editables.py -v
"""
import os
import sys

import numpy as np
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.abspath(os.path.join(_AQUI, "..", "..", "src"))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

import priors                                                        # noqa: E402
from relajacionTransversalTri import RelajacionTransversal           # noqa: E402
from utils_relajacion import estimar_ruido_desde_fondo               # noqa: E402


TE = np.array([20, 50, 100, 200, 500, 1000, 2500, 4000,
               8000, 12200, 20000, 25000], dtype=float)
SIGMA = 2.0
VERDAD = dict(S_bw=100.0, T2_bw=280.0, S_pw=60.0, T2_pw=6000.0,
              S_bm=40.0, T2_bm=60000.0)


# La fisica sale de src/simulador_t2.py, compartida con el banco de pruebas.
from simulador_t2 import (                                            # noqa: E402
    senal_ideal as _sim_senal, medir as _sim_medir, fondo as _sim_fondo)


def _medida(delta_f=82.0, semilla=0):
    return _sim_medir(_sim_senal(VERDAD, TE, delta_f), SIGMA, 1, semilla)


def _sigma_n(semilla=1):
    f = _sim_fondo(SIGMA, 1, 200_000, semilla)
    return estimar_ruido_desde_fondo(f.mean(), f.std())


def _ajustar(**kw):
    s, n = _sigma_n()
    an = RelajacionTransversal(tipo_tejido="cortical")
    return an.ajustar_modelo_triexponencial_cs(
        TE, _medida(), sigma=s, n_coils=n,
        modo_bandas_t2="contiguas", t2_bm_fijo_us=VERDAD["T2_bm"], **kw)


# ── 1. Los campos hacen algo ─────────────────────────────────────────────────

@pytest.mark.parametrize("split_us", [800.0, 1_500.0, 3_000.0])
def test_la_frontera_BW_PW_manda_de_verdad(split_us):
    """
    `t2_bw_pw_split` es literalmente el techo de T2_bw y el suelo de T2_pw.

    Si el campo no llegara al optimizador, este test pasaría igual con
    cualquier valor — por eso se comprueba contra los BOUNDS, no contra el
    resultado: es la única forma de distinguir "el prior llegó" de "el ajuste
    salió parecido por casualidad".
    """
    r = _ajustar(t2_bw_pw_split=split_us)
    assert r is not None
    assert r["T2_bw"] <= split_us * 1.000001, (
        f"T2_bw = {r['T2_bw']:.0f} µs supera la frontera {split_us:.0f}: "
        "el prior no está llegando a los bounds.")
    assert r["T2_pw"] >= split_us * 0.999999, (
        f"T2_pw = {r['T2_pw']:.0f} µs cae por debajo de la frontera "
        f"{split_us:.0f}: el prior no está llegando a los bounds.")


def test_mover_la_frontera_mueve_el_resultado():
    """
    Dos fronteras distintas no pueden dar exactamente lo mismo.

    Es la comprobación de que el campo no es decorativo. Se compara contra
    igualdad exacta a propósito: cualquier tolerancia dejaría pasar el caso en
    que el parámetro se ignora.
    """
    bajo = _ajustar(t2_bw_pw_split=800.0)
    alto = _ajustar(t2_bw_pw_split=3_000.0)
    assert bajo["T2_bw"] != alto["T2_bw"] or bajo["T2_pw"] != alto["T2_pw"], (
        "Cambiar la frontera BW/PW no cambió nada: el campo no llega al ajuste.")


def test_delta_f_llega_al_modelo():
    """
    Δf define la fase agua-grasa. Con un Δf equivocado el ajuste empeora.

    Se ajusta una señal generada con 82 Hz usando 82 y usando 110, y se exige
    que el R² del correcto sea mejor. Si Δf no llegara, los dos R² serían
    idénticos.
    """
    bueno = _ajustar(delta_f=82.0)
    malo = _ajustar(delta_f=110.0)
    assert bueno["R2"] != malo["R2"], "Δf no está llegando al modelo."
    assert bueno["R2"] > malo["R2"], (
        f"Con el Δf correcto (82 Hz) el R² es {bueno['R2']:.6f} y con uno "
        f"equivocado (110 Hz) {malo['R2']:.6f}. Se esperaba lo contrario.")


# ── 2. Quedan registrados ────────────────────────────────────────────────────

def test_priors_efectivos_rellena_los_defectos():
    """Sin configuración, salen los valores por defecto documentados."""
    p = priors.priors_efectivos({})
    assert p["origen_t2_bm"] == "roi_medula"
    assert p["t2_bm_fijo_us"] is None
    assert p["modo_bandas_t2"] == "libre"
    assert (p["t2_libre_suelo_us"], p["t2_libre_techo_us"]) == (0., 200000.)
    assert priors.priors_efectivos({"origen_t2_bm": "fijo"})["t2_bm_fijo_us"] == 50000.
    assert p["t2_bw_pw_split_us"] == 1_500.0
    assert p["delta_f_hz"] == 82.0


def test_en_modo_medido_no_se_registra_un_ancla_que_no_se_usa():
    """
    En `roi_medula` el ancla sale de la ROI, así que guardar un número fijo
    induciría a error: parecería que se usó cuando no.
    """
    p = priors.priors_efectivos({"origen_t2_bm": "roi_medula",
                                 "t2_bm_fijo_us": 80_000.0})
    assert p["t2_bm_fijo_us"] is None


def test_lo_que_se_manda_es_lo_que_se_registra():
    """El diccionario refleja los valores pedidos, no los defectos."""
    p = priors.priors_efectivos({
        "origen_t2_bm": "fijo", "t2_bm_fijo_us": 80_000.0,
        "t2_bw_pw_split_us": 900.0, "delta_f_hz": 75.0})
    assert (p["t2_bm_fijo_us"], p["t2_bw_pw_split_us"], p["delta_f_hz"]) \
        == (80_000.0, 900.0, 75.0)


# ── 3. Los rangos se hacen respetar, sin recortar ────────────────────────────

@pytest.mark.parametrize("campo,valor", [
    ("t2_bw_pw_split_us", 10.0),        # µs en vez de ms
    ("t2_bw_pw_split_us", 50_000.0),    # por encima del techo
    ("delta_f_hz", 0.0),
    ("delta_f_hz", 500.0),
    ("t2_bm_fijo_us", 50.0),            # ms escritos como µs
])
def test_un_prior_fuera_de_rango_falla(campo, valor):
    """
    Lanza, no recorta.

    Recortar en silencio es lo que ocultó el problema del prior de médula
    durante meses: el número que se mostraba no era el que se usaba.
    """
    with pytest.raises(ValueError, match="fuera del rango"):
        priors.priors_efectivos({"origen_t2_bm": "fijo", campo: valor})
