"""
El simulador de fantasmas: que genere lo que dice, y que se pueda repetir.

QUÉ SE DEFIENDE
---------------
Este módulo es la base del banco de pruebas, así que un fallo aquí no se ve como
un fallo: se ve como «el modelo no funciona». Tres cosas tienen que ser ciertas:

**1. Reproducibilidad exacta.** Misma semilla y mismos parámetros → misma tabla,
bit a bit. Sin eso, un caso interesante no se puede volver a mirar y el hallazgo
se pierde en cuanto alguien pulsa el botón otra vez.

**2. La tabla cumple el contrato.** Las mismas columnas que escribe el extractor
desde imágenes reales. Si difiere, el banco estaría probando una ruta que no es
la de producción — y entonces no prueba nada útil.

**3. Los escenarios patológicos son de verdad patológicos.** Si `P2_serie_plana`
generase algo que decae, el test que comprueba que el modelo lo marca pasaría por
el motivo equivocado.

Uso:
    pytest tests-code/modulo_tricomponente/test_simulador_t2.py -v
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

import simulador_t2 as sim                                            # noqa: E402


# ── 1. Reproducibilidad ──────────────────────────────────────────────────────

@pytest.mark.parametrize("escenario", sorted(sim.ESCENARIOS))
def test_misma_semilla_misma_tabla(escenario):
    """
    Bit a bit, no «parecido».

    Se compara con `assert_frame_equal` exacto a propósito: cualquier tolerancia
    dejaría pasar una fuente de aleatoriedad no sembrada, que es justo el fallo
    que hace irreproducible un caso.
    """
    a, va = sim.generar_serie(escenario, semilla=7)
    b, vb = sim.generar_serie(escenario, semilla=7)
    pd.testing.assert_frame_equal(a, b)
    assert va == vb


@pytest.mark.parametrize("escenario", sorted(sim.ESCENARIOS))
def test_semillas_distintas_dan_ruido_distinto(escenario):
    """Si la semilla no hiciera nada, el Monte Carlo no mediría dispersión."""
    a, _ = sim.generar_serie(escenario, semilla=1)
    b, _ = sim.generar_serie(escenario, semilla=2)
    assert not np.array_equal(a["Promedio"].to_numpy(), b["Promedio"].to_numpy())


# ── 2. El contrato de la tabla ───────────────────────────────────────────────

@pytest.mark.parametrize("escenario", sorted(sim.ESCENARIOS))
def test_la_tabla_cumple_el_contrato(escenario):
    """Las columnas obligatorias del pipeline, y una fila por eco."""
    df, _ = sim.generar_serie(escenario, semilla=0)
    for col in sim.COLUMNAS_OBLIGATORIAS:
        assert col in df.columns, f"{escenario}: falta la columna {col}"
    assert len(df) == sim.TE_PROTOCOLO.size
    assert np.all(np.isfinite(df["Promedio"].to_numpy()))


def test_la_medula_solo_aparece_si_se_pide():
    """
    La ROI de médula es opcional desde que el prior puede fijarse.

    Generarla siempre haría que el banco no pudiera reproducir el modo de 2 ROIs,
    que es el que se usa por defecto en producción.
    """
    sin_med, _ = sim.generar_serie("S1_tricomponente_sano", semilla=0)
    con_med, _ = sim.generar_serie("S1_tricomponente_sano", semilla=0, con_medula=True)
    assert "Promedio Medula" not in sin_med.columns
    assert "Promedio Medula" in con_med.columns


def test_STD_Ruido_es_la_del_FONDO_no_sigma():
    """
    La distinción que costó una conclusión falsa.

    `STD Ruido` es la dispersión del fondo, y el fondo de una imagen de magnitud
    es Rayleigh: vale 0,655·σ. Si el simulador escribiera σ ahí, el banco
    generaría datos que el ajuste interpreta mal — y encima de forma que parece
    razonable.
    """
    sigma = 4.0
    df, _ = sim.generar_serie("S1_tricomponente_sano", {"sigma": sigma}, semilla=0)
    std_ruido = float(df["STD Ruido"].iloc[0])
    assert std_ruido == pytest.approx(sigma * sim.FACTOR_RAYLEIGH, rel=0.05), (
        f"STD Ruido = {std_ruido:.3f} con σ = {sigma}. Se esperaba ≈ "
        f"{sigma * sim.FACTOR_RAYLEIGH:.3f} (Rayleigh), no σ.")
    # Y la otra columna es distinta: son cosas distintas.
    assert float(df["Desviación Estándar"].iloc[0]) == pytest.approx(sigma)


# ── 3. Los escenarios son lo que dicen ───────────────────────────────────────

def test_el_sano_decae_de_verdad():
    df, verdad = sim.generar_serie("S1_tricomponente_sano", semilla=0)
    m = df["Promedio"].to_numpy()
    assert m[0] > m[-1] * 3, "El escenario sano debería decaer con claridad"
    assert verdad["familia"] == "sano"
    assert verdad["T2_bw"] == sim.VERDAD_CORTICAL["T2_bw"]


def test_la_serie_plana_no_decae():
    """Si decayera, el test que comprueba que el modelo la marca engañaría."""
    df, verdad = sim.generar_serie("P2_serie_plana", semilla=0)
    m = df["Promedio"].to_numpy()
    assert abs(m[-1] / m[0] - 1.0) < 0.15, "P2 debe ser plana, no decaer"
    assert verdad["T2"] is None, "No hay T2* verdadero en una serie plana"


def test_sin_agua_ligada_tiene_amplitud_cero():
    _, verdad = sim.generar_serie("P1_sin_agua_ligada", semilla=0)
    assert verdad["S_bw"] == 0.0


def test_el_primer_eco_cae_donde_debe():
    """La caída va en el TE MÁS CORTO, no en el primer elemento del array."""
    sano, _ = sim.generar_serie("S1_tricomponente_sano", semilla=0)
    caido, verdad = sim.generar_serie("P3_primer_eco_caido",
                                      {"atenuacion": 0.4}, semilla=0)
    i = int(np.argmin(sim.TE_PROTOCOLO))
    assert caido["Promedio"].iloc[i] < sano["Promedio"].iloc[i] * 0.75
    assert verdad["atenuacion_primer_eco"] == 0.4


def test_el_TE_corrupto_queda_fuera_de_rango():
    df, verdad = sim.generar_serie("P5_te_corrupto", {"factor": 100.0}, semilla=0)
    assert verdad["te_corrupto_us"] == verdad["te_correcto_us"] * 100.0
    assert df["TE"].max() > 100_000.0


def test_el_ruido_puro_no_tiene_senal():
    df, verdad = sim.generar_serie("P6_ruido_puro", {"sigma": 2.0}, semilla=0)
    assert verdad["T2"] is None
    # Todo debe estar en el orden del piso de ruido Rician, σ·√(π/2).
    assert df["Promedio"].max() < 2.0 * np.sqrt(np.pi / 2) * 6


def test_la_fraccion_de_grasa_se_respeta():
    """S3 promete una fracción concreta; si no la cumple, el criterio no vale."""
    for f in (0.05, 0.20, 0.40):
        _, verdad = sim.generar_serie("S3_grasa_variable", {"fraccion_bm": f}, semilla=0)
        real = verdad["S_bm"] / (verdad["S_bw"] + verdad["S_pw"] + verdad["S_bm"])
        assert real == pytest.approx(f, abs=0.01)


def test_todos_los_escenarios_declaran_que_debe_pasar():
    """
    Un escenario sin criterio es una demo, no una prueba.

    Es lo que separa este catálogo de un generador de gráficos bonitos.
    """
    for nombre, cfg in sim.ESCENARIOS.items():
        assert cfg.get("espera"), f"{nombre} no dice qué debe pasar"
        assert cfg.get("familia") in sim.FAMILIAS, f"{nombre} sin familia válida"


# ── 4. El sorteo aleatorio ───────────────────────────────────────────────────

def test_el_aleatorio_devuelve_siempre_la_semilla():
    """
    Sin la semilla, un caso interesante se pierde al pulsar el botón otra vez.
    """
    esc, params, semilla = sim.escenario_aleatorio(semilla=123)
    assert esc in sim.ESCENARIOS
    assert isinstance(semilla, int)
    # Y es reproducible: el mismo sorteo da lo mismo.
    assert sim.escenario_aleatorio(semilla=123) == (esc, params, semilla)


def test_el_aleatorio_respeta_la_familia():
    for _ in range(10):
        esc, _, _ = sim.escenario_aleatorio(semilla=None, familia="patologico")
        assert sim.ESCENARIOS[esc]["familia"] == "patologico"


def test_el_aleatorio_genera_series_validas():
    """Lo sorteado tiene que poder ajustarse, o el botón produce basura."""
    for s in range(8):
        esc, params, semilla = sim.escenario_aleatorio(semilla=s)
        df, _ = sim.generar_serie(esc, params, semilla=semilla)
        assert len(df) == sim.TE_PROTOCOLO.size
        assert np.all(np.isfinite(df["Promedio"].to_numpy()))


# ── 5. La validación ─────────────────────────────────────────────────────────

def test_una_serie_generada_siempre_valida():
    for nombre in sorted(sim.ESCENARIOS):
        df, _ = sim.generar_serie(nombre, semilla=0)
        v = sim.validar_serie(df)
        assert not v["errores"], f"{nombre} genera una serie inválida: {v['errores']}"


@pytest.mark.parametrize("mutar,esperado", [
    (lambda d: d.drop(columns=["Promedio"]), "obligatorias"),
    (lambda d: d.head(2),                    "al menos"),
    (lambda d: d.assign(TE=-1.0),            "cero"),
    (lambda d: d.assign(Promedio=-5.0),      "negativa"),
])
def test_lo_invalido_falla_con_motivo(mutar, esperado):
    """
    Falla diciendo QUÉ está mal, no «fichero inválido».

    Un error sin motivo obliga a adivinar, y sobre un Excel de 12 filas eso es
    exactamente donde la gente se rinde.
    """
    df, _ = sim.generar_serie("S1_tricomponente_sano", semilla=0)
    v = sim.validar_serie(mutar(df))
    assert v["errores"], "Se esperaba un error y no lo hubo"
    assert any(esperado in e.lower() for e in v["errores"]), v["errores"]


def test_el_TE_disparatado_avisa_pero_no_bloquea():
    """
    El caso real de los 812 ms.

    Es un AVISO, no un error: puede que el usuario quiera analizarlo igual para
    ver qué sale. Lo que no puede es no enterarse.
    """
    df, _ = sim.generar_serie("P5_te_corrupto", semilla=0)
    v = sim.validar_serie(df)
    assert not v["errores"]
    assert any("por encima del protocolo" in a for a in v["avisos"]), v["avisos"]


def test_la_serie_plana_avisa_de_que_no_decae():
    df, _ = sim.generar_serie("P2_serie_plana", semilla=0)
    v = sim.validar_serie(df)
    assert any("no parece un decaimiento" in a for a in v["avisos"]), v["avisos"]


def test_un_TE_repetido_no_es_un_error():
    """
    El protocolo puede repetir un TE y eso es un punto más, no un fallo.

    Rechazarlo rompería series legítimas: se comprobó sobre los datos del estudio
    que los TE repetidos son habituales y el análisis ya los usa.
    """
    df, _ = sim.generar_serie("S1_tricomponente_sano", semilla=0)
    doble = pd.concat([df, df.iloc[[3]]], ignore_index=True)
    assert not sim.validar_serie(doble)["errores"]


def test_julia_conserva_fase_y_unidades_sin_ruido():
    te = np.array([20., 100., 500., 1200., 5500., 12195., 25000.])
    hz = 93.5
    expected = abs(100*np.exp(-te/280) + 60*np.exp(-te/6000)
                   + 40*np.exp(-te/60000 + 2j*np.pi*hz*te/1e6))
    df, _ = sim.generar_serie("S1_tricomponente_sano", {"sigma": 0},
                              te_us=te, delta_f_hz=hz, con_medula=True)
    np.testing.assert_allclose(df["Promedio"], expected, rtol=1e-12)
    np.testing.assert_allclose(df["Promedio Medula"], abs(
        240*(.15/.85)*np.exp(-te/20000) + 240*np.exp(-te/60000 + 2j*np.pi*hz*te/1e6)
    ), rtol=1e-12)
