# -*- coding: utf-8 -*-
"""
El ancla de T2_bm medida por el bi-componente de la ROI de médula.

QUÉ SE DEFIENDE AQUÍ
--------------------
Desde 2026-08-29 el ancla del modo `roi_medula` la mide el bi-componente
|agua + grasa·e^(j2πΔfTE)| en bandas libres, no el mono. Tres cosas se
pueden romper en silencio:

1. **Que el bi-comp mida bien.** El mono absorbe la oscilación de la grasa
   (entra y sale de fase cada 12.2 ms a 82 Hz) como decaimiento aparente y
   ancla sesgado. Si el bi-comp no recuperara la verdad mejor que el mono,
   el cambio no tendría razón de ser.
2. **Que el modo `fijo` siga sin mirar la ROI de médula.** Su contrato es
   "el ancla la eligió quien lanzó el análisis"; medir de todos modos sería
   un análisis paralelo que nadie pidió.
3. **Que sin prior válido EXPLOTE.** Elegir `roi_medula` y quedarse sin
   ancla no puede caer en silencio a la ventana por defecto: es la clase de
   fallo invisible que motivó las compuertas.

Uso:
    pytest tests-code/modulo_tricomponente/test_prior_medula_bicomp.py -v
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

from relajacionTransversalTri import RelajacionTransversal          # noqa: E402

import simulador_t2 as sim                                          # noqa: E402

# Mismo protocolo que el banco y que test_prior_t2bm_fijo: las tres suites
# hablan del mismo sujeto sintético.
TE = np.array([20, 50, 100, 200, 500, 1000, 2500, 4000,
               8000, 12200, 20000, 25000], dtype=float)
DELTA_F = 82.0
SIGMA = 2.0

# Serie cortical de verdad conocida (la misma VERDAD del banco).
VERDAD_CORT = dict(S_bw=100.0, T2_bw=280.0,
                   S_pw=60.0,  T2_pw=6000.0,
                   S_bm=40.0,  T2_bm=60000.0)

# Serie de médula: agua 25 ms + grasa 55 ms con CS, 70 % de grasa.
VERDAD_MED = dict(S_w=30.0, T2_w=25000.0, S_bm=70.0, T2_bm=55000.0)


def _serie_medula(semilla=7):
    v = VERDAD_MED
    fase = 2.0 * np.pi * DELTA_F * (TE / 1e6)
    re = v["S_w"] * np.exp(-TE / v["T2_w"]) \
        + v["S_bm"] * np.exp(-TE / v["T2_bm"]) * np.cos(fase)
    im = v["S_bm"] * np.exp(-TE / v["T2_bm"]) * np.sin(fase)
    return sim.medir(np.sqrt(re**2 + im**2), SIGMA, 1, semilla)


def _df(medida_medula=None, semilla_medula=7, semilla_cort=42, semilla_fondo=99):
    fondo = sim.fondo(SIGMA, 1, 200_000, semilla_fondo)
    return pd.DataFrame({
        "TE": TE,
        "Promedio": sim.medir(sim.senal_ideal(VERDAD_CORT, TE, DELTA_F),
                              SIGMA, 1, semilla_cort),
        "Desviación Estándar": np.full_like(TE, 3.0),
        "Promedio Medula": (_serie_medula(semilla_medula)
                            if medida_medula is None else medida_medula),
        "STD Medula": np.full_like(TE, 4.0),
        "STD Ruido": np.full_like(TE, fondo.std()),
        "Promedio Ruido": np.full_like(TE, fondo.mean()),
        "SNR": np.full_like(TE, 50.0),
    })


def _analizar(df, origen="roi_medula"):
    an = RelajacionTransversal(tipo_tejido="cortical")
    an.datos_originales = df
    an.configuracion = {"origen_t2_bm": origen, "modo_bandas_t2": "contiguas"}
    an.analizar_modelos()
    return an


def test_el_bicomp_recupera_la_verdad_que_el_mono_no_ve():
    an = _analizar(_df())
    cfg = an.configuracion

    # 1. El ancla es el bi-comp y recupera la grasa de la médula.
    assert cfg.get("modelo_prior_medula") == "bi-comp"
    t2_medido = cfg.get("t2_medula_medido")
    assert t2_medido is not None
    assert abs(t2_medido - VERDAD_MED["T2_bm"]) / VERDAD_MED["T2_bm"] < 0.15

    # 2. El pool de agua y la fracción de grasa también son la verdad.
    assert abs(cfg["t2_w_medula_us"] - VERDAD_MED["T2_w"]) / VERDAD_MED["T2_w"] < 0.20
    assert abs(cfg["fraccion_grasa_medula"] - 70.0) < 5.0

    # 3. El bi-comp quedó registrado con su verificación, y sin topes.
    res_bc = cfg.get("resultado_bicomp_medula") or {}
    assert res_bc.get("fiable") is True
    assert res_bc.get("R2", 0.0) > 0.95

    # 4. El sesgo del mono queda a la vista: su T2 difiere del bi-comp.
    res_mono = cfg.get("resultado_mle_medula") or {}
    if res_mono.get("converged"):
        assert abs(res_mono["T2"] - t2_medido) / t2_medido > 0.10

    # 5. La ventana del tricomponente salió de ESTA medida (±50 %).
    assert abs(cfg["t2_long_referencia"] - t2_medido) < 1.0

    # 6. Y el tricomponente corrió con ella.
    tc = an.resultados_modelos.get("3-Comp-CS")
    assert tc is not None and tc.get("converged")


def test_en_modo_fijo_la_roi_de_medula_no_mide_nada():
    an = _analizar(_df(), origen="fijo")
    cfg = an.configuracion
    assert cfg.get("modelo_prior_medula") is None
    assert "resultado_bicomp_medula" not in cfg
    # El ancla del documento es la declarada, no una medida.
    assert cfg.get("t2_bm_ancla_us") == 50000.0
    assert an.resultados_modelos["3-Comp-CS"]["T2_bm"] == pytest.approx(50000.0)


def test_sin_prior_valido_explota_en_vez_de_caer_al_default():
    # Ruido plano en la columna de médula: ni el bi-comp ni el mono pueden
    # describirlo (R² bajo), y la promesa del modo roi_medula es fallar
    # ruidosamente — nunca anclar a una ventana que nadie midió.
    rng = np.random.default_rng(1234)
    ruido = rng.uniform(50.0, 60.0, size=len(TE))
    with pytest.raises(ValueError, match="roi_medula"):
        _analizar(_df(medida_medula=ruido))


# ── Congelar el ancla medido (decisión del usuario, 30-08) ───────────────────

def test_congelar_deja_el_tri_en_5_libres_con_ancla_del_sujeto():
    from relajacionTransversalTri import RelajacionTransversal as _RT
    an2 = _RT(tipo_tejido="cortical")
    an2.datos_originales = _df()
    an2.configuracion = {"origen_t2_bm": "roi_medula",
                         "congelar_ancla_medida": True}
    an2.analizar_modelos()
    cfg = an2.configuracion
    tc = an2.resultados_modelos["3-Comp-CS"]

    # 1. El ancla sigue siendo el bi-comp medido (sin clip: 54 ms ∈ [30,120]).
    assert cfg.get("modelo_prior_medula") == "bi-comp"
    medido = cfg["t2_medula_medido"]

    # 2. T2_bm quedó CONGELADO en la MEDIDA del sujeto — el ajuste no lo movió.
    assert tc["T2_bm"] == pytest.approx(medido, rel=1e-9)

    # 3. El ancla del doc cuenta la historia: la MEDIDA, no un valor declarado.
    assert cfg.get("t2_bm_ancla_us") == pytest.approx(medido, rel=1e-9)

    # 4. Congelado no es tope: el parámetro no choca contra ninguna pared.
    assert "T2_bm@min" not in (tc.get("params_en_tope") or [])
    assert "T2_bm@max" not in (tc.get("params_en_tope") or [])


def test_congelar_con_ancla_legado_cae_a_ventana_avisando(monkeypatch):
    # Médula de GRASA PURA (sin agua): el bi-comp no tiene segundo pool que
    # encontrar → parámetro en tope → descartado; el mono ancla (legado).
    # Congelar un valor SESGADO es la peor combinación → NO se congela: el
    # ajuste cae a la VENTANA ±50 % y el aviso viaja. (Revntaba todo el lote
    # en el primer masivo congelado: 54/58 fallidos — la médula real suele
    # degenerar el bi-comp.)
    s_bm, t2_bm = 70.0, 50000.0
    nu = s_bm * np.exp(-TE / t2_bm)
    an = RelajacionTransversal(tipo_tejido="cortical")
    an.datos_originales = _df(medida_medula=sim.medir(nu, SIGMA, 1, 11))
    an.configuracion = {"origen_t2_bm": "roi_medula",
                        "congelar_ancla_medida": True}
    an.analizar_modelos()
    cfg = an.configuracion
    tc = an.resultados_modelos["3-Comp-CS"]
    # 1. NADA congelado al valor medido: T2_bm quedó LIBRE en la ventana
    #    (t2_bm_ancla_us sigue siendo el 50 ms DECLARADO, sin uso en roi_medula).
    assert cfg["t2_bm_ancla_us"] is None
    assert tc["T2_bm"] != pytest.approx(cfg["t2_medula_medido"], rel=1e-6)
    # 2. El fallback quedó registrado para el aviso del informe/Excel.
    assert cfg.get("congelar_ancla_fallback") is True
    # 3. El ajuste corrió igual (ventana): 6 libres, T2_bm dentro de ±50 %.
    assert tc.get("converged")


def test_en_modo_fijo_el_congelar_es_un_no_op():
    an = RelajacionTransversal(tipo_tejido="cortical")
    an.datos_originales = _df()
    an.configuracion = {"origen_t2_bm": "fijo",
                        "congelar_ancla_medida": True}
    an.analizar_modelos()
    cfg = an.configuracion
    # El congelado respeta al modo fijo: ancla DECLARADA, y la ROI de médula
    # no se midió para nada (contrato del modo fijo intacto).
    assert cfg.get("t2_bm_ancla_us") == 50000.0
    assert cfg.get("modelo_prior_medula") is None
    assert an.resultados_modelos["3-Comp-CS"]["T2_bm"] == pytest.approx(50000.0)


# ── La "opción 3 sin límites": libre + ancla congelado ───────────────────────

def test_libre_con_congelar_congela_bm_y_deja_las_aguas_libres():
    # T2_bm CONGELADO al bi-comp medido; los DOS pools de agua buscan
    # libremente en [30 µs, 120 ms] — sin frontera ni techos por pool.
    from relajacionTransversalTri import RelajacionTransversal as _RT
    an = _RT(tipo_tejido="cortical")
    an.datos_originales = _df()
    an.configuracion = {"origen_t2_bm": "roi_medula",
                        "congelar_ancla_medida": True,
                        "modo_bandas_t2": "libre",
                        "t2_libre_suelo_us": 30.0,
                        "t2_libre_techo_us": 300000.0,
                        "t2_bm_rango_fisiologico_us": [10000.0, 120000.0]}
    an.analizar_modelos()
    cfg = an.configuracion
    tc = an.resultados_modelos["3-Comp-CS"]

    # 1. El ancla es el bi-comp y T2_bm quedó congelado EXACTO a la medida.
    assert cfg.get("modelo_prior_medula") == "bi-comp"
    assert tc["T2_bm"] == pytest.approx(cfg["t2_medula_medido"], rel=1e-9)

    # 2. Las aguas LIBRES recuperan la verdad del sintético (BW 280 / PW
    #    6000 µs) SIN frontera: la degeneración del libre puro venía del
    #    T2_bm vagando; congelado, la resolución vuelve.
    assert 100 < tc["T2_bw"] < 800
    assert 3000 < tc["T2_pw"] < 12000

    # 3. Sin fallback: el congelado se aplicó de verdad.
    assert cfg.get("congelar_ancla_fallback") is not True
    # 4. Congelado no es tope.
    topes = tc.get("params_en_tope") or []
    assert not any(t.startswith("T2_bm@") for t in topes)


def test_phase_selects_shorter_fat_and_preserves_free_anchor():
    from app.schemas.engine import Engine
    an=RelajacionTransversal(tipo_tejido="cortical")
    # The magnitude is exactly invariant to the two assignments.
    y=(70*np.exp(-TE/55000)+30*np.exp(-TE/25000-2j*np.pi*82*TE/1e6))*np.exp(1j*.6)
    an.datos_originales=_df(medida_medula=abs(y))
    an.configuracion=dict(origen_t2_bm="roi_medula",modo_bandas_t2="libre",
        congelar_ancla_medida=True,t2_libre_suelo_us=0.,t2_libre_techo_us=200000.,
        fase_ancla=dict(te=TE.tolist(),re=y.real.tolist(),im=y.imag.tolist(),
            engine=Engine(spectrum="single").model_dump(),phase_sign=-1,b0_span_hz=120))
    an.analizar_modelos()
    cfg=an.configuracion
    assert cfg["modelo_prior_medula"]=="bi-comp"
    assert cfg["t2_medula_medido"]<cfg["t2_w_medula_us"]
    assert cfg["t2_bm_ancla_us"]==pytest.approx(25000,rel=.1)
    assert cfg["resultado_bicomp_medula"]["T2_bm"]==cfg["t2_bm_ancla_us"]
    assert an.resultados_modelos["3-Comp-CS"]["T2_bm"]==pytest.approx(cfg["t2_bm_ancla_us"])
