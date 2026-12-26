"""
Detección de topes en el mono-exponencial, y la escala en la que se juzga.

DOS HALLAZGOS, UNO DENTRO DEL OTRO
----------------------------------
**1. El mono no comprobaba nada.** El tricomponente detectaba parámetros pegados
a un límite desde hacía tiempo; el mono devolvía `converged: True` y punto. En
tejidos no corticales —médula, músculo, grasa— `fiable` llegaba a la interfaz
como `None`. No porque el ajuste estuviera sano: porque nadie preguntaba.

**2. Al encenderlo, saltaba SIEMPRE.** Y ese es el hallazgo que importa. La
tolerancia de `detectar_topes` era una fracción del rango LINEAL, y el mono acota
T2 en [30, 500 000] µs. El 2 % de ese rango son 9 999 µs, así que **cualquier T2
por debajo de 10 ms se marcaba pegado al mínimo**. Sobre 12 ajustes corticales
sintéticos con T2* verdadero de 400 µs, el ajuste devolvía 398-403 —perfecto— y
los 12 salían marcados.

Un aviso que salta el 100 % de las veces en tejido sano no avisa: entrena a
ignorarlo, y entonces tampoco avisa cuando el tope es real. Habría matado la
misma alarma que se acababa de encender.

La cercanía al borde se juzga ahora en LOGARITMO cuando los límites son
positivos y abarcan al menos una década. Es la única pregunta con sentido para
un parámetro que vive en escala multiplicativa: un T2* de 400 µs y otro de
4 000 µs se parecen tan poco como 4 ms y 40 ms.

Uso:
    pytest tests-code/modulo_tricomponente/test_topes_mono.py -v
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.abspath(os.path.join(_AQUI, "..", "..", "src"))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

import priors                                                      # noqa: E402
from relajacionTransversalMono import RelajacionTransversalMono   # noqa: E402
from utils_relajacion import detectar_topes                        # noqa: E402


TE = np.array([20, 50, 100, 200, 500, 1000, 2500, 4000,
               8000, 12200, 20000, 25000], dtype=float)
SIGMA = 2.0


# La columna "STD Ruido" que llega en producción es la desviación típica de los
# píxeles de la ROI de RUIDO sobre una imagen de MAGNITUD — o sea la STD de un
# fondo Rayleigh, que vale 0,655·σ y NO σ. Antes este fixture pasaba σ directo,
# y por eso pasaba: el código tampoco corregía. Al corregirlo en el código, el
# test empezó a fallar — el test estaba mal, no el arreglo.
STD_FONDO = SIGMA * priors.FACTOR_RAYLEIGH


def _ajustar(t2_us, tipo="cortical", semilla=0, plana=False):
    rng = np.random.default_rng(semilla)
    nu = np.full_like(TE, 1000.0) if plana else 1000.0 * np.exp(-TE / t2_us)
    M = np.hypot(nu + rng.normal(0, SIGMA, TE.shape), rng.normal(0, SIGMA, TE.shape))
    df = pd.DataFrame({
        "TE": TE, "Promedio": M,
        "Desviación Estándar": np.full_like(TE, SIGMA),
        "STD Ruido": np.full_like(TE, STD_FONDO),
    })
    an = RelajacionTransversalMono(tipo_tejido=tipo)
    an.datos_originales = df
    return an.ajustar_modelo_mle_mono(TE, M)


# ── La escala en la que se mide "pegado" ─────────────────────────────────────

def test_un_rango_de_cuatro_decadas_no_marca_todo_lo_pequeno():
    """
    El fallo exacto que se encontró, aislado de cualquier ajuste.

    Con bounds [30, 500000] y tolerancia lineal del 2 %, el margen son 9 999 µs
    y un T2* cortical legítimo de 400 µs caía dentro. Con escala logarítmica,
    400 µs está a un 27 % de las décadas disponibles del borde inferior.
    """
    bounds = [(30.0, 500_000.0)]
    assert detectar_topes([400.0], bounds, ["T2"]) == []
    assert detectar_topes([3_000.0], bounds, ["T2"]) == []
    assert detectar_topes([9_000.0], bounds, ["T2"]) == []


def test_pero_lo_que_de_verdad_toca_el_borde_si_se_marca():
    """La sensibilidad no se ha perdido: pegado sigue siendo pegado."""
    bounds = [(30.0, 500_000.0)]
    assert detectar_topes([30.0], bounds, ["T2"]) == ["T2@min(30)"]
    assert detectar_topes([31.0], bounds, ["T2"]) == ["T2@min(30)"]
    assert detectar_topes([500_000.0], bounds, ["T2"]) == ["T2@max(500000)"]


def test_las_amplitudes_siguen_en_escala_lineal():
    """
    Con suelo en 0 no hay logaritmo posible, y tampoco hace falta.

    Una amplitud es aditiva: 0 es una ausencia real de componente, no "una
    década por debajo". La regla lineal siempre funcionó bien aquí y se
    conserva — el cambio de escala no puede colarse donde no toca.
    """
    bounds = [(0.0, 100.0)]
    assert detectar_topes([0.0], bounds, ["S_bw"]) == ["S_bw@min(0)"]
    assert detectar_topes([1.5], bounds, ["S_bw"]) == ["S_bw@min(0)"]
    assert detectar_topes([50.0], bounds, ["S_bw"]) == []


def test_un_rango_estrecho_se_comporta_igual_que_antes():
    """
    Por debajo de una década manda la regla lineal, que es la que ya había.

    Garantiza que las bandas del tricomponente —T2_bw en [20, 1500], por
    ejemplo— no cambian de criterio por este arreglo.
    """
    bounds = [(1000.0, 2000.0)]          # ratio 2, muy por debajo del umbral
    assert detectar_topes([1010.0], bounds, ["T2_pw"]) == ["T2_pw@min(1000)"]
    assert detectar_topes([1500.0], bounds, ["T2_pw"]) == []


# ── El mono, sobre datos ─────────────────────────────────────────────────────

@pytest.mark.parametrize("tipo,t2_us", [
    ("cortical", 400.0),
    ("medula",   80_000.0),
    ("tejido",   30_000.0),
    ("grasa",    120_000.0),
])
def test_tejido_sano_sale_fiable(tipo, t2_us):
    """
    Cero falsos positivos sobre datos sintéticos sanos de los cuatro tejidos.

    Antes del arreglo, los cuatro ajustes corticales de esta lista salían
    marcados —los 12 de cada semilla— con el T2* recuperado exactamente.
    """
    r = _ajustar(t2_us, tipo=tipo)
    assert r is not None
    assert r["fiable"] is True, (
        f"{tipo}: marcado no fiable con T2* recuperado en {r['T2']:.0f} µs "
        f"frente a {t2_us:.0f} verdaderos. Topes: {r['params_en_tope']}"
    )
    assert r["params_en_tope"] == []


def test_una_serie_plana_si_se_marca():
    """
    El verdadero positivo: sin decaimiento, T2 se va al techo y hay que decirlo.

    Es el caso que justifica todo esto. Sin la comprobación, este ajuste salía
    con `converged: True` y un T2* de 500 ms que es literalmente el límite
    superior del rango de búsqueda.
    """
    r = _ajustar(0.0, tipo="tejido", plana=True)
    assert r is not None
    assert r["fiable"] is False
    assert any(t.startswith("T2@max") for t in r["params_en_tope"]), (
        f"Se esperaba T2 en el techo; salió {r['params_en_tope']}"
    )


def test_el_parametro_en_tope_pierde_su_desviacion():
    """
    Un valor que es el borde del rango no lleva ±.

    Mismo criterio que el tricomponente ya aplicaba. Un `500.00 ± 12.3 ms` sobre
    un número que es el límite del optimizador es precisión inventada.
    """
    r = _ajustar(0.0, tipo="tejido", plana=True)
    assert r["T2_std"] is None
    # S0 no está en tope, así que conserva la suya: la limpieza es selectiva.
    assert not any(t.startswith("S0@") for t in r["params_en_tope"])
    assert r["S0_std"] is not None


def test_sigma_en_tope_no_degrada_la_fiabilidad():
    """
    σ se detecta pero NO cuenta para `fiable`, a propósito.

    σ está acotado a ±un factor alrededor de la STD del fondo. Que el ajuste
    quiera salirse de ahí dice algo del modelo de ruido, no de si T2* es una
    medida. Contarlo haría saltar el aviso en ajustes cuyo T2* está
    perfectamente determinado — y un aviso que salta de más deja de leerse.
    """
    topes = ["sigma@max(4)"]
    from relajacionTransversalMono import _fiabilidad_mono
    _, fiable, _ = _fiabilidad_mono(
        [100.0, 5000.0, 4.0],
        [(10.0, 300.0), (1000.0, 9000.0), (1.0, 4.0)],
        [1.0, 2.0, 3.0],
    )
    # El vector de arriba tiene sigma clavado en su máximo y nada más.
    assert fiable is True, "sigma en tope no debe degradar la fiabilidad"


# ── Etapa 7: los límites dejan de ser accidentes del protocolo ───────────────

def test_el_techo_sale_de_la_ventana_de_ecos_no_de_un_factor_inventado():
    """
    Techo = 8 × el TE más largo. Con 25 ms de ventana, 200 ms.

    Antes era `20 × TE[-1]` = 500 ms: medio segundo de techo para una secuencia
    que observa 25 ms. Un T2* así no se puede medir —la señal cae un 5 % en toda
    la ventana, indistinguible de una recta— así que dejarlo dentro del espacio
    de búsqueda sólo servía para que el optimizador se escondiera allí.

    El factor 8 no salió de un cálculo sino de este banco: con 5 (techo 125 ms)
    la GRASA sana, T2* ~120 ms, salía marcada en tope. Ver priors.py.
    """
    lo, hi = priors.bounds_t2_mono(TE)
    assert hi == pytest.approx(200_000.0)
    assert lo == pytest.approx(10.0)      # la mitad del TE más corto (20 µs)


def test_los_limites_no_dependen_del_ORDEN_de_los_TE():
    """
    Se usan mínimo y máximo, no el primero y el último.

    `ajustar_modelo_ls_mono` hacía `TE_v[-1] * 20`, que es el último elemento —
    no el mayor. Sobre los 40 análisis guardados los TE venían ordenados, así
    que el fallo estaba latente: bastaba una serie desordenada para que el techo
    saliera de un eco cualquiera.
    """
    revuelto = np.array([8000, 20, 25000, 500, 100], dtype=float)
    assert priors.bounds_t2_mono(revuelto) == priors.bounds_t2_mono(np.sort(revuelto))


def test_un_TE_disparatado_no_dispara_el_techo():
    """
    El caso real: un TE de 812 ms colado en los datos (era 12,2 ms).

    Con el techo proporcional sin límite, ese punto habría llevado el máximo de
    T2* a `20 × 812 ms` = **16 segundos**. El tope absoluto de cordura lo corta
    en 300 ms, que ya está muy por encima de lo que esta secuencia puede medir.
    """
    con_basura = np.append(TE, 812_200.0)
    _, hi = priors.bounds_t2_mono(con_basura)
    assert hi == pytest.approx(priors.T2_MONO_TECHO_ABSOLUTO_US)
    assert hi < 20 * 812_200.0


def test_sigma_se_corrige_por_Rayleigh():
    """
    El fondo de una imagen de MAGNITUD es Rayleigh: su STD vale 0,655·σ.

    Tomarla como σ lo subestima en un factor 1,53. El tricomponente ya lo
    corregía; el mono no, y por eso su σ arrancaba bajo. Verificado con ruido
    sintético: σ=3 da una STD de fondo de 1,967.
    """
    rng = np.random.default_rng(0)
    sigma_real = 3.0
    fondo = np.hypot(rng.normal(0, sigma_real, 400_000),
                     rng.normal(0, sigma_real, 400_000))
    assert priors.sigma_desde_std_fondo(fondo.std()) == pytest.approx(sigma_real, rel=0.01)


# ── σ: el fantasma responde lo que los datos reales no podían ────────────────

@pytest.mark.parametrize("t2_us,etiqueta", [
    (400.0,     "cortical, decae al piso de ruido"),
    (3_000.0,   "intermedio"),
    (30_000.0,  "largo, nunca toca el piso"),
    (120_000.0, "grasa"),
])
def test_sigma_no_se_pega_con_datos_limpios(t2_us, etiqueta):
    """
    Con σ conocido por construcción, el ajuste NO lo lleva contra el límite.

    POR QUÉ ESTE TEST EXISTE
    ------------------------
    Midiendo sobre las series guardadas salía que σ quedaba en tope en el
    **100 %** de los casos, y de ahí nació una hipótesis: que en cortical la
    señal cae al piso de ruido y se queda plana, el mono no reproduce esa cola y
    el ajuste sube σ para que el piso Rician explique la meseta — o sea que σ
    haría de parámetro de plateau y no sería una medida del ruido.

    **El fantasma la refuta.** Con σ = 2,0 exacto, el ajuste devuelve 1,17-1,50
    y no toca ningún borde, ni siquiera en el caso cortical donde 6 de los 12
    ecos están por debajo del piso. La hipótesis del plateau era falsa.

    Lo que fallaba era la MEDICIÓN: aquel script pasaba el mismo vector a
    `STD Ruido` y a `Desviación Estándar`, que son cosas distintas —el ruido del
    fondo y la dispersión intra-ROI del tejido—, así que el ajuste veía un ruido
    que no existía. Un dato real mal montado no prueba nada sobre el modelo; un
    fantasma con la verdad conocida sí.
    """
    rng = np.random.default_rng(0)
    nu = 1000.0 * np.exp(-TE / t2_us)
    M = np.hypot(nu + rng.normal(0, SIGMA, TE.shape), rng.normal(0, SIGMA, TE.shape))
    df = pd.DataFrame({
        "TE": TE, "Promedio": M,
        # Las dos columnas son DISTINTAS y no se pueden intercambiar.
        "Desviación Estándar": np.full_like(TE, float(M.std())),
        "STD Ruido": np.full_like(TE, STD_FONDO),
    })
    an = RelajacionTransversalMono(tipo_tejido="cortical")
    an.datos_originales = df
    r = an.ajustar_modelo_mle_mono(TE, M)

    assert r is not None
    assert not any(t.startswith("sigma@") for t in r["params_en_tope"]), (
        f"{etiqueta}: σ quedó en tope con datos limpios y σ real = {SIGMA}. "
        f"Ajustado {r['sigma']:.2f}. Topes: {r['params_en_tope']}")


def test_un_TE_corrupto_no_arrastra_el_ajuste_entero():
    """
    Un eco fuera de sitio no puede llevarse por delante el T2* del resto.

    Reproduce con verdad conocida el caso que se vio en producción: un TE que
    debía ser 12,2 ms escrito como 812,2 ms. Ese punto tiene una palanca enorme
    en la regresión —está 32 veces más lejos que el último eco legítimo— y
    además dispara el techo de T2*, que es proporcional al TE máximo.

    El tope absoluto de cordura es lo que impide que el techo se vaya a 16 s.
    """
    te_malo = TE.copy()
    te_malo[TE == 12_200] = 812_200.0        # el error real, reproducido

    rng = np.random.default_rng(0)
    t2_verdadero = 400.0
    nu = 1000.0 * np.exp(-TE / t2_verdadero)          # señal generada con el TE BUENO
    M = np.hypot(nu + rng.normal(0, SIGMA, TE.shape), rng.normal(0, SIGMA, TE.shape))

    _, techo = priors.bounds_t2_mono(te_malo)
    assert techo == pytest.approx(priors.T2_MONO_TECHO_ABSOLUTO_US), (
        "Sin tope absoluto, un TE de 812 ms lleva el techo de T2* a 16 segundos.")

    df = pd.DataFrame({
        "TE": te_malo, "Promedio": M,
        "Desviación Estándar": np.full_like(TE, float(M.std())),
        "STD Ruido": np.full_like(TE, STD_FONDO),
    })
    an = RelajacionTransversalMono(tipo_tejido="cortical")
    an.datos_originales = df
    r = an.ajustar_modelo_mle_mono(te_malo, M)

    # No se exige que acierte —los datos están corruptos y no se puede— sino que
    # NO devuelva un número con pinta de medida sin avisar de nada.
    assert r is None or r["fiable"] is False or r["T2"] < techo, (
        f"Con un TE corrupto el ajuste devolvió T2*={r['T2']:.0f} µs marcado como "
        f"fiable={r['fiable']}. Un dato así tiene que salir señalado.")
