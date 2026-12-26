"""ROI means and pixel measurements must retain distinct noise models."""
import numpy as np
import pytest

from app.services.test_modelo_service import ajustar_tabla
import simulador_t2 as sim


def estimate(df, **options):
    analysis = ajustar_tabla(df.copy(), silencioso=True, priors=dict(
        origen_t2_bm="roi_medula", congelar_ancla_medida=False,
        sigma_prior_bm_relativa=.1, **options))
    return analysis.resultados_modelos["MLE-3-Comp-CS"]


def test_roi_scale_and_opt_in():
    te = np.array([30,60,100,200,500,600,800,1000,2500,4000,8000,10000,12200,16000,20000,25000])
    series = [sim.generar_serie("S1_tricomponente_sano", semilla=1000+i,
                                 te_us=te, con_medula=True)[0] for i in range(16)]
    df = series[0].copy()
    for col in ("Promedio", "Promedio Medula"):
        df[col] = np.mean([x[col] for x in series], axis=0)
    base = estimate(df)
    assert "noise_model" not in base
    roi = estimate(df, media_roi=True)
    assert roi["noise_model"] == "roi_mean"
    assert 0 < roi["T2_pw_std"] < base["T2_pw_std"]
    assert roi["T2_pw"] == pytest.approx(6000, rel=.12)
    scaled = df.copy()
    for col in ("Promedio", "Desviación Estándar", "Promedio Medula", "STD Medula",
                "Promedio Ruido", "STD Ruido"):
        if col in scaled:
            scaled[col] *= 10
    other = estimate(scaled, media_roi=True)
    for key in ("T2_pw", "T2_pw_std"):
        assert other[key] == pytest.approx(roi[key], rel=.005)
    assert other["roi_sd"] == pytest.approx(10 * roi["roi_sd"], rel=.005)


def test_pruned_model_unchanged():
    df, _ = sim.generar_serie("P2_serie_plana", semilla=1000, con_medula=True)
    fit = estimate(df, media_roi=True)
    assert fit["pool_podado"]
    assert "noise_model" not in fit
    assert not fit["fiable"]
