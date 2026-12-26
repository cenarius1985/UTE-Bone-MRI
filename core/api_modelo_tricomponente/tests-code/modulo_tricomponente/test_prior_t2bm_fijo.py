"""
El ancla fija de T2_bm: que sea de verdad un ancla, y que no se cobre un grado
de libertad que no gasta.

QUÉ SE DEFIENDE AQUÍ
--------------------
El modo `fijo` promete tres cosas, y las tres se pueden romper en silencio:

  1. **T2_bm no se mueve.** Si el optimizador lo tocara, el "valor fijo" sería
     una condición inicial y no un ancla — y nadie lo notaría, porque saldría un
     número plausible.
  2. **El ajuste tiene 5 parámetros libres, no 6.** El AICc decide entre el
     tricomponente y el bicomponente penalizando la libertad. Contar 6 cuando
     hay 5 sesga esa elección hacia el modelo simple, y el sesgo no se ve.
  3. **Un ancla declarada NO es un tope.** `params_en_tope` existe para avisar
     de que el ajuste chocó contra una pared. Si el ancla apareciera ahí, el
     aviso pasaría a sonar en todos los análisis y dejaría de significar nada —
     que es la forma habitual de matar una alarma útil.

Y una cuarta que no es del código sino de la física del problema: **cuánto
contamina un ancla equivocada al resto**. Eso se mide, no se supone.

Uso:
    pytest tests-code/modulo_tricomponente/test_prior_t2bm_fijo.py -v -s
"""
import os
import sys

import numpy as np
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.abspath(os.path.join(_AQUI, "..", "..", "src"))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from relajacionTransversalTri import RelajacionTransversal          # noqa: E402
from utils_relajacion import estimar_ruido_desde_fondo             # noqa: E402
import priors                                                       # noqa: E402


# Mismo protocolo y misma verdad que el banco virtual, a propósito: los dos
# bancos tienen que hablar del mismo sujeto sintético.
TE = np.array([20, 50, 100, 200, 500, 1000, 2500, 4000,
               8000, 12200, 20000, 25000], dtype=float)
DELTA_F = 82.0
SIGMA = 2.0
VERDAD = dict(S_bw=100.0, T2_bw=280.0,
              S_pw=60.0,  T2_pw=6000.0,
              S_bm=40.0,  T2_bm=60000.0)


# La fisica sale de src/simulador_t2.py — ver la nota en test_pipeline_virtual:
# el banco de pruebas y esta suite generan EXACTAMENTE los mismos datos.
from simulador_t2 import (                                            # noqa: E402
    senal_ideal as _sim_senal, medir as _sim_medir, fondo as _sim_fondo)


def _senal_ideal(v=VERDAD, te=TE):
    return _sim_senal(v, te, DELTA_F)


def _medir(nu, semilla=0):
    return _sim_medir(nu, SIGMA, 1, semilla)


def _sigma_y_n(semilla=1):
    return estimar_ruido_desde_fondo(*(lambda f: (f.mean(), f.std()))(
        _sim_fondo(SIGMA, 1, 200_000, semilla)))


def _ajustar(t2_bm_fijo_us=None, t2_bm_ref=None, M=None):
    sigma, n_ef = _sigma_y_n()
    M = _medir(_senal_ideal()) if M is None else M
    an = RelajacionTransversal(tipo_tejido="cortical")
    return an.ajustar_modelo_triexponencial_cs(
        TE, M, sigma=sigma, delta_f=DELTA_F,
        modo_bandas_t2="contiguas", t2_bm_ref=t2_bm_ref, n_coils=n_ef, t2_bm_fijo_us=t2_bm_fijo_us)


# ── 1. El ancla es un ancla ───────────────────────────────────────────────────

@pytest.mark.parametrize("ancla_ms", [30.0, 50.0, 80.0])
def test_el_ancla_no_se_mueve_ni_un_micro(ancla_ms):
    """
    T2_bm sale EXACTAMENTE como entró, para cualquier ancla del rango.

    Igualdad exacta, no `approx`: si el optimizador lo tocara aunque fuese poco,
    dejaría de ser un ancla declarada y pasaría a ser una condición inicial. La
    diferencia no se ve en el número, sólo en lo que se puede afirmar de él.
    """
    r = _ajustar(t2_bm_fijo_us=ancla_ms * 1000.0)
    assert r is not None, "El ajuste con ancla fija no convergió"
    assert r["T2_bm"] == ancla_ms * 1000.0
    assert r["origen_t2_bm"] == "fijo"
    assert r["t2_bm_ancla_us"] == ancla_ms * 1000.0


def test_S_bm_sigue_libre():
    """
    Se congela el T2* de la médula, NO su cantidad.

    La proporción de grasa varía entre sujetos; su T2* mucho menos. Congelar la
    amplitud sería un supuesto distinto y bastante peor: forzaría al resto del
    modelo a absorber la grasa que sobra o falta.
    """
    r = _ajustar(t2_bm_fijo_us=VERDAD["T2_bm"])
    assert r["S_bm"] == pytest.approx(VERDAD["S_bm"], rel=0.35), (
        f"S_bm salió {r['S_bm']:.1f} frente a {VERDAD['S_bm']:.1f} verdaderos. "
        "Con el T2* de médula clavado en su valor real, la amplitud debería "
        "recuperarse bien; si no, S_bm no está libre de verdad."
    )


# ── 2. Los grados de libertad se cuentan bien ────────────────────────────────

def test_con_ancla_hay_cinco_parametros_libres():
    """
    5, no 6. El AICc lo usa para decidir entre 3-comp y 2-comp.

    Este es el fallo silencioso más caro de los tres: no cambia ningún T2*, sólo
    cambia qué modelo se recomienda — y eso se lee como una conclusión sobre el
    tejido, no como un error de conteo.
    """
    fijo = _ajustar(t2_bm_fijo_us=VERDAD["T2_bm"])
    libre = _ajustar(t2_bm_ref=VERDAD["T2_bm"])
    assert fijo["n_params"] == 5
    assert libre["n_params"] == 6, "Sin ancla el modelo debe seguir con 6 libres"


def test_el_AICc_premia_haber_gastado_un_parametro_menos():
    """
    Con el mismo RSS, 5 parámetros tienen que dar mejor AICc que 6.

    Comprueba que el conteo llega hasta calcular_aic_bic y no se queda en el
    diccionario de salida. Se compara el AICc del mismo ajuste contra el que
    saldría contándole 6, para aislar el efecto del conteo del efecto del ajuste.
    """
    from utils_relajacion import calcular_aic_bic
    r = _ajustar(t2_bm_fijo_us=VERDAD["T2_bm"])
    con_seis = calcular_aic_bic(r["RSS"], len(TE), 6)
    assert r["aicc"] < con_seis["aicc"], (
        f"AICc con 5 params = {r['aicc']}, con 6 = {con_seis['aicc']}. "
        "Congelar un parámetro tiene que abaratar el criterio."
    )


# ── 3. Un ancla no es un tope ────────────────────────────────────────────────

@pytest.mark.parametrize("ancla_ms", [30.0, 50.0, 120.0])
def test_el_ancla_nunca_aparece_como_tope(ancla_ms):
    """
    `params_en_tope` no puede mencionar T2_bm en modo fijo.

    Es lo contrario de un tope: un tope dice "el ajuste chocó con un límite que
    puso el programador"; el ancla dice "este valor lo fijaste tú". Mezclarlos
    haría saltar el aviso en todos los análisis, y un aviso que salta siempre es
    un aviso que se ignora.
    """
    r = _ajustar(t2_bm_fijo_us=ancla_ms * 1000.0)
    topes = r["params_en_tope"]
    assert not any("T2_bm" in t for t in topes), (
        f"T2_bm marcado en tope con el ancla en {ancla_ms} ms: {topes}"
    )


def test_el_ancla_no_lleva_desviacion_estandar():
    """
    Un valor congelado no tiene ±: no se ha estimado nada sobre él.

    Reportar `50.00 ± 2.31 ms` sobre un número que se declaró a mano es
    precisión inventada — el mismo pecado que ya se corrigió para los topes.
    """
    r = _ajustar(t2_bm_fijo_us=VERDAD["T2_bm"])
    assert r["T2_bm_std"] is None
    # Y los que SÍ se ajustan deben conservar la suya: la corrección no puede
    # haberse llevado por delante el resto de incertidumbres.
    assert r["T2_bw_std"] is not None


# ── 4. El ancla mal puesta: cuánto contamina ─────────────────────────────────

def test_cuanto_se_mueve_T2_bw_al_cambiar_el_ancla():
    """
    El barrido de sensibilidad, como test.

    Es la pregunta que decide si fijar el ancla es aceptable: si T2_bw —lo que
    de verdad se quiere medir— se moviera mucho al cambiar un supuesto sobre la
    médula, el problema no sería el prior sino que el modelo no separa los
    componentes, y eso es bastante más grave.

    Medido sobre el sujeto sintético (T2_bm verdadero = 60 ms), barriendo el
    ancla entre 30 y 80 ms:

        30 ms → 273.5 µs    50 ms → 264.9 µs    80 ms → 263.2 µs

    o sea **3,8 % de dispersión** frente a los 280 µs verdaderos. Errar el ancla
    en un factor 2,7 cuesta menos de un 4 % en T2_bw: fijarlo es aceptable.

    El umbral del test es 15 %, con margen para el ruido de la semilla. Si algún
    día se supera, no hay que subir el umbral: hay que mirar por qué.
    """
    t2_bw = {}
    for ancla_ms in (30.0, 50.0, 80.0):
        r = _ajustar(t2_bm_fijo_us=ancla_ms * 1000.0)
        assert r is not None
        t2_bw[ancla_ms] = r["T2_bw"]

    valores = np.array(list(t2_bw.values()))
    dispersion = (valores.max() - valores.min()) / valores.mean()
    detalle = ", ".join(f"{k:.0f} ms → {v:.1f} µs" for k, v in t2_bw.items())
    assert dispersion < 0.15, (
        f"T2_bw se mueve un {dispersion*100:.1f} % al barrer el ancla ({detalle}). "
        "Si el ancla de médula arrastra el componente que se quiere medir, el "
        "modelo no está identificando los pools y eso es un problema mayor que "
        "el prior."
    )
    print(f"\n   Sensibilidad de T2_bw al ancla: {dispersion*100:.1f} %  ({detalle})")


# ── 5. Rechazar el dedo gordo ────────────────────────────────────────────────

@pytest.mark.parametrize("valor", [50.0, 5_000_000.0, 0.0])
def test_un_ancla_fuera_de_rango_falla_en_vez_de_recortarse(valor):
    """
    Se levanta ValueError, NO se recorta al borde.

    Recortar en silencio es exactamente lo que ocultó el problema del prior
    medido durante meses: el número que se mostraba no era el que se usaba. Un
    50 escrito en ms en vez de µs tiene que doler, no corregirse solo.
    """
    with pytest.raises(ValueError, match="fuera del rango"):
        priors.validar_t2_bm_fijo_us(valor)


# ── 6. El modo medido sigue funcionando ──────────────────────────────────────

def test_el_modo_roi_medula_no_ha_cambiado():
    """
    Regresión: sin ancla, T2_bm sigue acotado a ±50 % del prior medido.

    La vía medida no se elimina, se hace explícita. Si este test se rompiera, el
    cambio habría sido una eliminación disfrazada de selector.
    """
    ref = VERDAD["T2_bm"]
    r = _ajustar(t2_bm_ref=ref)
    assert r["origen_t2_bm"] == "roi_medula"
    assert r["t2_bm_ancla_us"] is None
    assert ref * 0.5 <= r["T2_bm"] <= ref * 1.5
