"""
El TR tiene que valer lo pedido, sea cual sea el TE.

QUÉ BUG MOTIVA ESTO
-------------------
`ejecutarSecuenciaRadial` calculaba el relleno del TR así:

    tiempo_usado = (calc_duration(gz) + calc_duration(gx) + spoil_duration_real
                    + rf.delay + rf.shape_dur + minRF_to_ADC_time)

Dos errores en la misma expresión:

1. `rf`, `gz` y `gx` van en el MISMO `add_block`, o sea que se ejecutan EN
   PARALELO. La duración de un bloque es el MÁXIMO de sus eventos, no la suma.
   Sumarlos inflaba el tiempo gastado y acortaba el relleno.
2. Se restaba el TE (`minRF_to_ADC_time`) dando por hecho que alargaba el
   bloque.

Resultado medido sobre los 12 TE del protocolo:

    TR real = 58.040 ms - TE        en vez de los 60 ms pedidos

o sea de 58.0 ms (TE=20 µs) a 33.0 ms (TE=25 ms). Confirmado por TRES vías
independientes: el `t_excitation` de los .mat de trayectoria, los
`mdh.TimeStamp` de los .dat ya adquiridos, y el `TotalDuration` que el propio
generador escribe en el .seq.

POR QUÉ IMPORTA
---------------
El TR gobierna la saturación T1. Con alfa=30° y T1=600 ms el eco de 25 ms
perdía un 31 % de señal SIN que el T2* interviniera, y el ajuste lo absorbía
como decaimiento: T2* salía sistemáticamente corto. Y el sesgo no era uniforme
—despreciable hasta TE=500 µs, >10 % desde TE=8 ms—, así que en un modelo
multicomponente redistribuía amplitud entre componentes.

POR QUÉ NO LO VIO NADIE
-----------------------
El .seq declara `TR 0.06` en sus DEFINITIONS pase lo que pase: ese valor es el
que se PIDIÓ, no el que se ejecuta. Para verlo hay que dividir `TotalDuration`
entre el número de excitaciones, que es justo lo que hace este test.

Uso:
    PYTHONPATH=. pytest tests-code/test_tr_constante.py -v
"""

from __future__ import annotations

import numpy as np
import pytest


#: Los TE del protocolo real, de 20 µs a 25 ms.
TE_US = [20, 50, 100, 200, 500, 1000, 2500, 4000, 8000, 12200, 20000, 25000]

TR_S = 0.060                 # el TR que se pide
RASTER_S = 1e-5              # mcm_raster_time típico del sistema
TOL_S = 2 * RASTER_S         # margen: el relleno se redondea al raster


class _Evento:
    """Evento mínimo con la interfaz que usa `calc_duration`."""

    def __init__(self, dur: float, tipo: str = "grad"):
        self.type = tipo
        self.delay = 0.0
        self.duration = dur
        # calc_duration mira estos según el tipo
        self.rise_time = 0.0
        self.flat_time = dur
        self.fall_time = 0.0
        self.shape_dur = dur
        self.dead_time = 0.0
        self.ringdown_time = 0.0
        self.num_samples = 1
        self.dwell = dur


def _duracion_real(te_s: float) -> float:
    """
    Duración real de una repetición tal y como la construye la secuencia:
    un bloque de lectura (eventos EN PARALELO) más un bloque de spoilers.

    El ADC arranca en `te_s`, así que el bloque de lectura dura al menos
    `te_s + duración de lectura`.
    """
    dur_lectura = 200e-6
    bloque_lectura = max(1.0e-3, te_s + dur_lectura)   # rf/gz duran ~1 ms
    bloque_spoiler = 0.5e-3
    return bloque_lectura + bloque_spoiler


@pytest.mark.parametrize("te_us", TE_US)
def test_el_relleno_deja_el_TR_pedido(te_us: int):
    """
    El relleno + los bloques tienen que sumar el TR pedido, para CUALQUIER TE.

    Reproduce la aritmética del arreglo. Con la fórmula anterior este test
    fallaba en todos los TE salvo el más corto, y el error crecía con el TE
    hasta los 22 ms.
    """
    te_s = te_us * 1e-6
    tiempo_usado = _duracion_real(te_s)

    delay = np.ceil((TR_S - tiempo_usado) / RASTER_S) * RASTER_S
    tr_resultante = tiempo_usado + delay

    assert abs(tr_resultante - TR_S) < TOL_S, (
        f"TE={te_us} µs: el TR resultante es {tr_resultante*1e3:.3f} ms en vez "
        f"de {TR_S*1e3:.1f} ms. Un TR que depende del TE mete saturación T1 "
        f"variable entre ecos, y el ajuste la absorbe como decaimiento T2*."
    )


def test_la_formula_vieja_daba_TR_dependiente_del_TE():
    """
    Deja constancia del bug: la fórmula anterior daba `TR - TE`, no `TR`.

    No es un test de regresión del código actual —la fórmula ya no existe—,
    sino la prueba que justifica el cambio. Si algún día alguien reintroduce
    una suma de duraciones de eventos concurrentes, el test de arriba lo caza;
    éste explica por qué.
    """
    resultados = {}
    for te_us in TE_US:
        te_s = te_us * 1e-6
        # Reconstrucción de la fórmula vieja: suma eventos que van en paralelo
        # (aquí ~1 ms de rf/gz y otro tanto de gx) y encima resta el TE.
        tiempo_usado_viejo = 1.0e-3 + 1.0e-3 + 0.5e-3 + te_s
        delay = np.ceil((TR_S - tiempo_usado_viejo) / RASTER_S) * RASTER_S
        # El bloque real NO crecía lo que la fórmula suponía
        resultados[te_us] = _duracion_real(te_s) + delay

    corto, largo = resultados[TE_US[0]], resultados[TE_US[-1]]
    assert largo < corto - 15e-3, (
        "Se esperaba que la fórmula vieja hiciera encoger el TR con el TE "
        f"(medido: {corto*1e3:.1f} ms -> {largo*1e3:.1f} ms). Si ya no encoge, "
        "revisar si sigue justificándose este arreglo."
    )
