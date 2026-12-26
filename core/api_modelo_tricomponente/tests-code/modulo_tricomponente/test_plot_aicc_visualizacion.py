# -*- coding: utf-8 -*-
"""
Visualización del veredicto AICc (PRD 13): curva 2-Comp, modelo recomendado
y pool_podado en el plot data / results.

QUÉ SE DEFIENDE AQUÍ
--------------------
El AICc elige entre 3-Comp y 2-Comp, pero hasta ahora el modelo recomendado
no existía en el gráfico: el veredicto era sólo texto. Tres regresiones
silenciosas son las que este archivo caza:

1. **Que la curva 2-Comp se dibuje y con la física del modelo.** No basta con
   "hay una curva azul": tiene que ser |agua + bm·e^jφ|² con la MISMA media
   de magnitud que las demás (si no, cruza el noise floor y miente), y sus
   fracciones Water+BM tienen que sumar 100 (comparten denominador, a
   diferencia del tricomp).
2. **Que el veredicto y la poda viajen al plot/results.** `modelo_recomendado`
   y `pool_podado` son lo que permite al frontend marcar (★) la curva y
   distinguir "podado por parsimonia" del pool vacío genérico. Si el plumbing
   se rompe, la UI vuelve a ser sólo texto sin que nada falle.
3. **Que el comportamiento viejo no cambie.** Mono sigue sin curva en
   cortical; sin 2-Comp no hay curva 2-Comp; los fits del tricomp siguen ahí.

Uso:
    pytest tests-code/modulo_tricomponente/test_plot_aicc_visualizacion.py -v
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.abspath(os.path.join(_AQUI, "..", ".."))
for _p in (_RAIZ, os.path.join(_RAIZ, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from relajacionTransversalTri import RelajacionTransversal          # noqa: E402
import simulador_t2 as sim                                          # noqa: E402
from app.services.extraction_service import (                       # noqa: E402
    _build_plot_data,
    _extract_results,
)

# Mismo protocolo sintético que test_prior_medula_bicomp: los tres archivos
# hablan del mismo sujeto, y así un fallo es comparable entre suites.
TE = np.array([20, 50, 100, 200, 500, 1000, 2500, 4000,
               8000, 12200, 20000, 25000], dtype=float)
DELTA_F = 82.0
SIGMA = 2.0
VERDAD_CORT = dict(S_bw=100.0, T2_bw=280.0,
                   S_pw=60.0,  T2_pw=6000.0,
                   S_bm=40.0,  T2_bm=60000.0)


def _df(semilla_cort=42, semilla_fondo=99):
    fondo = sim.fondo(SIGMA, 1, 200_000, semilla_fondo)
    return pd.DataFrame({
        "TE": TE,
        "Promedio": sim.medir(sim.senal_ideal(VERDAD_CORT, TE, DELTA_F),
                              SIGMA, 1, semilla_cort),
        "Desviación Estándar": np.full_like(TE, 3.0),
        "STD Ruido": np.full_like(TE, fondo.std()),
        "Promedio Ruido": np.full_like(TE, fondo.mean()),
        "SNR": np.full_like(TE, 50.0),
    })


@pytest.fixture(scope="module")
def analizador():
    """Un análisis cortical REAL: los modelos, el AICc y la comparación
    salen del pipeline de verdad, no de un stub — lo que se prueba es la
    extracción, no el ajuste."""
    an = RelajacionTransversal(tipo_tejido="cortical")
    an.datos_originales = _df()
    an.configuracion = {"origen_t2_bm": "fijo"}
    an.analizar_modelos()
    return an


def test_curva_2comp_presenta_y_sus_fracciones_suman_100(analizador):
    plot = _build_plot_data(analizador, algoritmo="sense")

    fits_2c = [f for f in plot.fits if f.name.startswith("2-Comp")]
    assert fits_2c, "el fit 2-Comp debe dibujarse cuando convergió"
    f = fits_2c[0]
    assert f.axis == "main"
    assert "+SENSE" in f.name, "la etiqueta lleva la reconstrucción real"
    assert len(f.y) == len(plot.te_fit_us)

    # La curva es una magnitud de verdad: no baja del noise floor (la media
    # de magnitud Rician/chi aterriza SOBRE el piso, nunca debajo).
    if plot.noise_floor is not None:
        assert min(f.y) >= plot.noise_floor * 0.9

    m_water = next(m for m in plot.metrics if m.name.endswith("— Water"))
    m_bm = next(m for m in plot.metrics if m.name.endswith("— BM")
                and m.name.startswith("2-Comp"))
    assert m_water.fraccion_pct is not None and m_bm.fraccion_pct is not None
    assert abs(m_water.fraccion_pct + m_bm.fraccion_pct - 100.0) < 1e-6
    # Amplitudes del propio modelo: S_w y S_bm tal como ajustaron.
    assert m_water.amplitud is not None and m_water.amplitud > 0


def test_sin_2comp_no_hay_curva(analizador):
    an = RelajacionTransversal(tipo_tejido="cortical")
    an.datos_originales = _df()
    an.configuracion = {"origen_t2_bm": "fijo"}
    an.analizar_modelos()
    an.resultados_modelos.pop("2-Comp-CS", None)
    an.resultados_modelos.pop("comparacion_ic", None)
    plot = _build_plot_data(an, algoritmo="cs")
    assert not [f for f in plot.fits if f.name.startswith("2-Comp")]
    assert not [m for m in plot.metrics if m.name.startswith("2-Comp")]


def test_modelo_recomendado_y_pool_podado_viajan_al_plot(analizador):
    # Sin poda en este sujeto (la verdad tiene tres pools): se inyecta para
    # probar el PLUMBING de la extracción — la poda en sí es del core y no
    # se toca aquí.
    an = RelajacionTransversal(tipo_tejido="cortical")
    an.datos_originales = _df()
    an.configuracion = {"origen_t2_bm": "fijo"}
    an.analizar_modelos()
    for clave in ("3-Comp-CS", "MLE-3-Comp-CS"):
        if an.resultados_modelos.get(clave):
            an.resultados_modelos[clave]["pool_podado"] = ["PW"]

    plot = _build_plot_data(an, algoritmo="sense")
    cmp_ic = an.resultados_modelos.get("comparacion_ic") or {}
    assert plot.modelo_recomendado == cmp_ic.get("recomendado")
    assert plot.pool_podado == ["PW"]

    results = _extract_results(an, n_imagenes=len(TE))
    assert results.pool_podado == ["PW"]


def test_cortical_sigue_sin_curva_mono(analizador):
    plot = _build_plot_data(analizador, algoritmo="sense")
    nombres = [f.name for f in plot.fits]
    assert not any(n.startswith("Mono") for n in nombres), \
        "mono no se dibuja en cortical (comportamiento preexistente)"
    assert any(n.startswith("3-Comp") for n in nombres), \
        "las curvas del tricomp siguen dibujándose"


def test_metricas_2comp_no_contaminan_al_tricomp(analizador):
    """El frontend matchea las métricas del tricomp por prefijo '3-Comp' —
    las de 2-Comp tienen que quedarse fuera de esematching por construcción
    (empiezan por '2-Comp'), y el gráfico sigue trayendo las seis del tri."""
    plot = _build_plot_data(analizador, algoritmo="sense")
    tri = [m for m in plot.metrics if m.name.startswith("3-Comp")]
    subs = sorted(m.name.split("— ")[-1] for m in tri)
    assert subs.count("Short") >= 2 and subs.count("Long") >= 2 \
        and subs.count("BM") >= 2, "LSQ y MLE del tricomp intactos"
    for m in plot.metrics:
        if m.name.startswith("2-Comp"):
            assert not m.t2_congelado
