"""
El banco corre el perfil híbrido de producción (roi_medula + congelar +
bandas libres), de punta a punta.

LO QUE SE DEFIENDE — regresión del hueco del 26-09
--------------------------------------------------
Con el perfil híbrido activo, `congelar_ancla_medida` no viajaba en el banco
(faltaba en el schema y en `_CAMPOS_PRIORS`) y la ROI de médula del fantasma
era un mono puro que degeneraba el bi-comp del ancla. Resultado: el banco
corría LIBRE PURO (6 libres) en lugar del modo pedido y los cinco escenarios
sanos «degradaban avisando» — S1 con SNR de 35 dB pasaba de 1 % de error a
599 % sin que la pantalla dijera qué modo había corrido.

Estos tests fijan las tres piezas: el campo viaja, el fantoma puede ejercitar
el ancla bi-comp, y S1 en híbrido recupera la verdad.

Uso:
    pytest tests-code/modulo_tricomponente/test_banco_hibrido.py -v
"""
import os
import sys
from types import SimpleNamespace

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.abspath(os.path.join(_AQUI, "..", ".."))
for _p in (_RAIZ, os.path.join(_RAIZ, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import simulador_t2 as sim                                          # noqa: E402
from app.api.routes.test_modelo import _CAMPOS_PRIORS, _priors_de  # noqa: E402
from app.schemas.test_modelo import EjecutarRequest, SerieT2       # noqa: E402
from app.services import test_modelo_service as svc                # noqa: E402

#: Los priors que manda la página del banco con el perfil híbrido guardado
#: (26-09): roi_medula + congelar + bandas libres [0,03–120 ms].
HIBRIDO = {
    "origen_t2_bm": "roi_medula",
    "congelar_ancla_medida": True,
    "t2_bm_fijo_us": None,
    "t2_bw_pw_split_us": 1500.0,
    "delta_f_hz": 82.0,
    "t2_bw_suelo_us": 30.0,
    "t2_pw_techo_factor": 2.0,
    "t2_pw_techo_us": 40000.0,
    "modo_bandas_t2": "libre",
    "t2_libre_suelo_us": 30.0,
    "t2_libre_techo_us": 120000.0,
    "ventana_prior_relativa": 0.5,
    "t2_bm_rango_fisiologico_us": [10000.0, 120000.0],
    "t2_mono_factor_techo": 8.0,
    "t2_mono_factor_suelo": 0.5,
    "t2_mono_techo_absoluto_us": 300000.0,
    "t2_bw_pw_split_rango_edicion_us": [300.0, 30000.0],
}


def _s1(semilla: int, sigma: float = 2.0):
    return sim.generar_serie("S1_tricomponente_sano", {"n_canales": 1, "sigma": sigma},
                              semilla=semilla, con_medula=True)


def test_congelar_viaja_en_el_banco():
    """El campo está en el schema Y en la lista que la ruta reenvía al ajuste.

    Es la guardia del hueco original: el checkbox existía en el panel, pero el
    valor moría en el payload y el ajuste corría otro modelo.
    """
    assert "congelar_ancla_medida" in _CAMPOS_PRIORS
    df, _ = _s1(0)
    req = EjecutarRequest(
        serie=svc.df_a_serie(df), origen_t2_bm="roi_medula",
        congelar_ancla_medida=True)
    priors = _priors_de(req)
    assert priors["congelar_ancla_medida"] is True


def test_la_medula_del_fantoma_califica_el_bicomp():
    """La ROI de médula sintética alimenta el ancla: bi-comp con dos pools.

    El mono puro histórico hacía degenerar el bi-comp (S_bm@min(0)) y la
    compuerta lo rechazaba: nunca había ancla bi-comp que congelar.
    """
    df, verdad = _s1(0)
    out = svc.ejecutar(df, "cortical", verdad, HIBRIDO, silencioso=True,
                       escenario="S1_tricomponente_sano")
    res = out["results"]
    assert res.t2_bm_congelado is True, (
        "el ancla no se congeló: el bi-comp no calificó sobre la médula del fantasma")
    ancla = res.t2_bm_ancla_us
    assert ancla is not None
    # La verdad de T2_bm es 60 ms; el ancla medida debe caer en su ventana.
    assert 45000.0 <= ancla <= 90000.0


def test_s1_hibrido_recupera_la_verdad():
    """LA regresión del 26-09: la semilla que 'fallaba' con SNR de 35 dB.

    Con el hueco, este caso salía `degrada_avisando` con T2_pw al 599 % porque
    corría libre puro. Con el congelado viajando y el ancla ejercitable, S1
    debe PASAR.
    """
    df, verdad = _s1(1156934107)
    out = svc.ejecutar(df, "cortical", verdad, HIBRIDO, silencioso=True,
                       escenario="S1_tricomponente_sano")
    ev, ind = out["evaluacion"], out["indicadores"]
    assert ev.resultado == "pasa", (
        f"S1 en híbrido debería recuperar la verdad; salió {ev.resultado} "
        f"({ev.motivo}) · modo: {ind.modo_ajuste}")
    assert ind.modo_ajuste and ind.modo_ajuste.startswith("roi+cong+libre")


def test_modo_ajuste_legible_distingue_las_variantes():
    """La etiqueta dice QUÉ corrió, cruzando lo pedido con lo reportado."""
    f = svc.modo_ajuste_legible
    base = dict(origen_t2_bm="fijo", t2_bm_congelado=True, t2_bm_ancla_us=50000.0)

    assert "fijo (5 par)" in f(SimpleNamespace(**base), {"origen_t2_bm": "fijo"})
    # roi+cong+libre: pedido roi, corrió libre, congelado aplicado.
    r = SimpleNamespace(origen_t2_bm="libre", t2_bm_congelado=True,
                        t2_bm_ancla_us=61900.0)
    assert "roi+cong+libre (5 par)" in f(r, {"origen_t2_bm": "roi_medula",
                                             "congelar_ancla_medida": True})
    # El hueco original: se pidió congelar en libre y NO aplicó — debe decirlo.
    r2 = SimpleNamespace(origen_t2_bm="libre", t2_bm_congelado=False,
                         t2_bm_ancla_us=None)
    etiqueta = f(r2, {"origen_t2_bm": "roi_medula", "congelar_ancla_medida": True})
    assert "libre (6 par)" in etiqueta and "NO aplicó" in etiqueta
    # roi contiguo sin congelar: ventana ±50 %.
    r3 = SimpleNamespace(origen_t2_bm="roi_medula", t2_bm_congelado=False,
                         t2_bm_ancla_us=None)
    assert "roi ±50" in f(r3, {"origen_t2_bm": "roi_medula"})
