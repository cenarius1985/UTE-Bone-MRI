"""
La corrección de saturación por TR variable, y —sobre todo— que se pueda quitar.

QUÉ COMPENSA
------------
El protocolo en uso se adquirió con un generador que encogía el TR al subir el
TE (`TR = 58.040 ms − TE` en vez de los 60 ms pedidos). Eso mete saturación T1
CRECIENTE con el eco, que el ajuste absorbe como decaimiento y devuelve un T2*
corto. La secuencia ya está arreglada (192470b); esto compensa lo YA adquirido.

POR QUÉ ESTE TEST IMPORTA MÁS QUE LA MEDIA
------------------------------------------
Es una corrección con fecha de caducidad. En cuanto se adquiera con la secuencia
arreglada pasa a ser un ERROR: estaría dividiendo por un factor que ya no existe
e inflaría el T2* justo lo que hoy lo desinfla.

Así que lo que más se defiende aquí no es que corrija bien, sino que
`PROTOCOLO_TR_VARIABLE = False` la deje **exactamente** en la identidad. Si eso
se rompe, apagarla no bastará y nadie se enterará hasta ver T2* raros.

Uso:
    PYTHONPATH=. pytest tests-code/modulo_mapa_t2/test_saturacion_tr.py -v
"""

from __future__ import annotations

import numpy as np
import pytest

from src import saturacion_tr as sat


TE_US = np.array([20, 50, 100, 200, 500, 1000, 2500,
                  4000, 8000, 12200, 20000, 25000], dtype=float)


@pytest.fixture
def activa(monkeypatch):
    monkeypatch.setattr(sat, "PROTOCOLO_TR_VARIABLE", True)


@pytest.fixture
def apagada(monkeypatch):
    monkeypatch.setattr(sat, "PROTOCOLO_TR_VARIABLE", False)


# ── Lo que más importa: poder apagarla ────────────────────────────────────────

def test_apagada_es_exactamente_la_identidad(apagada):
    """
    Con la bandera en False, corregir no puede alterar ni un bit.

    Es el requisito de salida: cuando se adquiera con TR fijo hay que poder
    desactivar esto sin tocar nada más, y sin que quede un residuo de factor.
    """
    rng = np.random.default_rng(0)
    senal = rng.random((4, 5, TE_US.size)) * 1000.0

    assert np.array_equal(sat.factor_saturacion(TE_US), np.ones_like(TE_US))
    salida = sat.corregir_senal(TE_US, senal)
    assert np.array_equal(salida, senal), (
        "Con PROTOCOLO_TR_VARIABLE=False la corrección debe ser la identidad "
        "EXACTA. Si no lo es, apagarla no devuelve el comportamiento original."
    )


def test_apagada_no_toca_el_T2_ajustado(apagada):
    """Una serie con T2* conocido se recupera igual con la corrección apagada."""
    t2_us = 8_000.0
    senal = 1000.0 * np.exp(-TE_US / t2_us)
    corr = sat.corregir_senal(TE_US, senal)
    pend = np.polyfit(TE_US, np.log(corr), 1)[0]
    assert abs(-1.0 / pend - t2_us) < 1.0


# ── Que corrija lo que dice corregir ──────────────────────────────────────────

def test_el_primer_eco_es_la_referencia(activa):
    """El eco más corto vale 1: sólo interesa la variación RELATIVA."""
    f = sat.factor_saturacion(TE_US)
    assert f[np.argmin(TE_US)] == pytest.approx(1.0)


def test_el_factor_decrece_con_el_TE(activa):
    """
    A más TE, menos TR, más saturación y menos señal. Monótono decreciente.

    Si esto dejara de cumplirse, la corrección estaría empujando en el sentido
    contrario y agravaría el sesgo en vez de quitarlo.
    """
    f = sat.factor_saturacion(TE_US[np.argsort(TE_US)])
    assert np.all(np.diff(f) < 0), f"El factor no decrece monótonamente: {f}"


def test_magnitud_medida_en_el_ultimo_eco(activa):
    """
    Con α=30° y T1=700 ms, el último eco pierde ~32 % — el número que motivó todo.

    Con margen amplio: lo que se defiende es el orden de magnitud, no la cifra
    exacta, que depende del T1 asumido.
    """
    f = sat.factor_saturacion(TE_US)
    perdida = 1.0 - f[np.argmax(TE_US)]
    assert 0.25 < perdida < 0.40, (
        f"El último eco pierde {perdida*100:.1f} %; se esperaba ~32 %. "
        "Revisar TR_BASE_US, ANGULO_GRADOS o T1_ASUMIDO_US."
    )


def test_corregir_deshace_la_saturacion(activa):
    """
    El caso completo: una señal saturada como en el protocolo real, al corregirla,
    devuelve el T2* verdadero.

    Sin corregir, el ajuste devuelve un T2* MÁS CORTO — que es exactamente el
    sesgo que se está compensando, y se comprueba también aquí para que quede
    constancia de su tamaño.

    Medido para un T2* verdadero de 10 ms: sin corregir salen **8 692 µs**, un
    13 % corto. El sesgo depende del T2*: cuanto más largo, peor, porque la
    saturación se reparte sobre un decaimiento más lento.
    """
    t2_verdadero = 10_000.0
    limpia = 1000.0 * np.exp(-TE_US / t2_verdadero)
    saturada = limpia * sat.factor_saturacion(TE_US)   # lo que salió del escáner

    t2_sin_corregir = -1.0 / np.polyfit(TE_US, np.log(saturada), 1)[0]
    t2_corregido = -1.0 / np.polyfit(TE_US, np.log(
        sat.corregir_senal(TE_US, saturada)), 1)[0]

    assert t2_corregido == pytest.approx(t2_verdadero, rel=1e-6)
    assert t2_sin_corregir == pytest.approx(8_692.0, abs=50.0), (
        f"Sin corregir salió {t2_sin_corregir:.0f} µs; se esperaban ~8 692 µs "
        f"frente a {t2_verdadero:.0f} verdaderos (13 % corto). Si este número "
        "cambia, es que se tocó TR_BASE_US, ANGULO_GRADOS o T1_ASUMIDO_US."
    )


def test_funciona_con_el_eje_de_ecos_al_final(activa):
    """
    El ajuste pixel-wise pasa (Ny, Nx, Ne); la ruta por ROI pasa (Ne,).

    Las dos tienen que dar el mismo resultado por píxel, o la corrección
    dependería de por dónde entren los datos.
    """
    vector = np.linspace(100, 10, TE_US.size)
    cubo = np.broadcast_to(vector, (3, 4, TE_US.size)).copy()

    c_vec = sat.corregir_senal(TE_US, vector)
    c_cubo = sat.corregir_senal(TE_US, cubo)
    assert np.allclose(c_cubo[2, 3], c_vec)


def test_en_la_MEDULA_corregir_con_un_T1_unico_empeora(activa):
    """
    Por esto la corrección está APAGADA. No la enciendas sin leer esto.

    La médula ósea junta los dos peores casos a la vez: T2* larguísimo (~80 ms,
    donde el sesgo del TR es máximo) y T1 corto de grasa (~250 ms, muy lejos del
    T1 promedio que hay que asumir al corregir la señal cruda).

    Resultado: dividir por un factor calculado con T1=700 la SOBRECORRIGE, y el
    error pasa de −43 % a +76 %. Es peor que no hacer nada.

    La causa es de fondo, no de calibración: cada componente se satura según su
    propio T1, así que ningún valor único acierta con los tres. La solución es
    meter la saturación DENTRO del modelo, con un T1 por componente — ver
    "CÓMO SE HACE BIEN" en el docstring del módulo.
    """
    T2_MEDULA, T1_MEDULA = 80_000.0, 250_000.0

    def _ajustar(s):
        return -1.0 / np.polyfit(TE_US, np.log(s), 1)[0]

    def _k(t1):
        f = sat.factor_saturacion(TE_US, t1_us=t1)
        return f

    limpia = np.exp(-TE_US / T2_MEDULA)
    medida = limpia * _k(T1_MEDULA)                 # lo que sale del escáner

    t2_sin = _ajustar(medida)
    t2_con = _ajustar(medida / _k(sat.T1_ASUMIDO_US))
    t2_ok = _ajustar(medida / _k(T1_MEDULA))

    err_sin = abs(t2_sin / T2_MEDULA - 1)
    err_con = abs(t2_con / T2_MEDULA - 1)

    assert err_con > err_sin, (
        f"Se esperaba que corregir con un T1 único EMPEORARA la médula "
        f"(sin corregir {err_sin*100:.1f} %, corregido {err_con*100:.1f} %). "
        "Si ya no la empeora, revisar si sigue justificándose tenerla apagada."
    )
    # Y con el T1 correcto de la médula sí sale exacto: la vía buena existe,
    # sólo que hay que aplicarla por componente, dentro del modelo.
    assert t2_ok == pytest.approx(T2_MEDULA, rel=1e-6)


def test_el_TR_reconstruido_coincide_con_lo_medido(activa):
    """
    `tr_de` tiene que reproducir los TR que se midieron en los datos adquiridos.

    Medidos con los `mdh.TimeStamp` de TIBIA-20000709153548: 58.020, 45.840 y
    38.039 ms para TE de 20, 12200 y 20000 µs.
    """
    esperado = {20: 58_020.0, 12200: 45_840.0, 20000: 38_040.0}
    for te, tr_ms in esperado.items():
        assert sat.tr_de(np.array([float(te)]))[0] == pytest.approx(tr_ms, abs=1.0)
