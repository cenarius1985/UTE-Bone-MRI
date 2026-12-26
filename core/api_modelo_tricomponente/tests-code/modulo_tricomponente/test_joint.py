"""Joint profiles through the production analysis and model test bench."""
import pytest

from app.services.test_modelo_service import ajustar_tabla
from app.services.extraction_service import _extract_results
import simulador_t2 as sim


def run(df):
    an = ajustar_tabla(df, priors=dict(ajuste_conjunto=True, t2_bw_pw_split_us=3000),
                       silencioso=True)
    result = _extract_results(an, len(df))
    result.model_dump_json()
    return result.conjunto


def test_joint_profiles_and_regional_water():
    df, truth = sim.generar_serie("S1_tricomponente_sano", params=dict(t2_bw_us=2200, sigma=.1),
                                  con_medula=True, semilla=33)
    assert truth["T2_bw"] == 2200
    fit = run(df)
    assert fit["converged"]
    assert fit["bw_us"] == pytest.approx(2200, rel=.2)
    assert fit["pw_us"] == pytest.approx(6000, rel=.2)
    assert fit["bm_us"] == pytest.approx(60000, rel=.05)
    for key in ("pw", "bm"):
        curve = fit[key]
        assert min(curve["delta"]) >= -1e-4
        assert len(curve["us"]) == len(curve["delta"])
        assert curve["closed"]
        assert curve["lower"] < fit[key+"_us"] < curve["upper"]


def test_joint_missing_marrow_does_not_invent_anchor():
    df, _ = sim.generar_serie("S1_tricomponente_sano", con_medula=False)
    assert "error" in run(df)
