# -*- coding: utf-8 -*-
"""
Stats de mapas T2 ante píxeles DIVERGIDOS (limpieza 2026-11-11).

QUÉ SE DEFIENDE AQUÍ
--------------------
Un ajuste pixel-wise puede divergir a valores tipo 1e18 µs. Esos valores
SON finitos — el saneo `inf → None` del PRD 12 no los podía ver — y hasta
ahora entraban a mean/percentiles/histograma: la página de detalle del job
`t2w_20260912_165333_bcff07` mostraba «T2 media = 1.06e18 µs» con
percentiles de 5.9e18. Basura con formato de dato.

`classify_pixels` separa el mapa en medible vs divergido con un techo
FÍSICO (1e9 µs ≈ 17 min: ningún T2* de tejido vive ahí), y las stats
describen sólo lo medible reportando `n_pixels_diverged` aparte — la
divergencia se cuenta, no se esconde (ni contamina la media).

Uso:
    pytest tests-code/modulo_mapa_t2/test_stats_diverged.py -v
"""
import os
import sys

import numpy as np
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.abspath(os.path.join(_AQUI, "..", ".."))
for _p in (_RAIZ, os.path.join(_RAIZ, "app")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.services.stats_service import (                 # noqa: E402
    DIVERGED_T2_US,
    classify_pixels,
)


def _mapa_ejemplo():
    """Mapa 4×4: válidos = todo; valores buenos (ms), un divergido (1e18)
    y un NaN — el cóctel del job real de 2026-09-12."""
    T2 = np.array([
        [30_000.0, 45_000.0, 60_000.0, 12_000.0],
        [25_000.0, np.nan, 40_000.0, 55_000.0],
        [1e18, 35_000.0, 28_000.0, 50_000.0],
        [18_000.0, 22_000.0, 33_000.0, 41_000.0],
    ])
    valid = np.ones_like(T2, dtype=bool)
    return T2, valid


def test_divergido_y_nan_quedan_fuera_de_lo_medible():
    T2, valid = _mapa_ejemplo()
    cls = classify_pixels(T2, valid)
    # 16 válidos: 14 buenos, 1 divergido (1e18), 1 NaN.
    assert cls["n_diverged"] == 1
    assert cls["n_not_finite"] == 1
    assert cls["pixels"].size == 14
    assert (cls["pixels"] < 1e6).all()


def test_techo_fisico_no_corta_valores_legitimos():
    # El techo más alto del proyecto es 120 ms (bandas del tricomp); el
    # umbral debe dejar pasar TODO lo fisiológico con margen brutal.
    assert DIVERGED_T2_US > 120_000 * 100  # >12 s vs 120 ms: margen ×100
    T2, valid = _mapa_ejemplo()
    cls = classify_pixels(T2, valid)
    assert 1e18 in T2[valid]           # el divergido EXISTE en el mapa…
    assert 1e18 not in cls["pixels"]   # …pero no entra a las stats.


def test_sin_divergidos_todo_cuenta():
    T2, valid = _mapa_ejemplo()
    T2[2, 0] = 90_000.0                # reemplazo el 1e18 por un valor sano
    cls = classify_pixels(T2, valid)
    assert cls["n_diverged"] == 0
    assert cls["pixels"].size == 15    # sólo el NaN queda fuera


def test_mask_fuera_de_valida_no_cuenta_ni_como_divergido():
    T2, valid = _mapa_ejemplo()
    valid = np.zeros_like(valid)
    valid[0, 0] = True                 # sólo un píxel válido (bueno)
    cls = classify_pixels(T2, valid)
    assert cls["n_diverged"] == 0      # el 1e18 está FUERA de la máscara
    assert cls["pixels"].size == 1


def test_stats_completas_del_job_divergido_salen_limpias():
    """Integración mínima: compute_t2_stats sobre un job SINTÉTICO con un
    píxel 1e18 — la media/percentiles deben quedar en escala de ms y el
    divergido reportado aparte."""
    import json
    import tempfile
    from pathlib import Path

    from app.core.storage import resolve_job_path
    from app.services import stats_service as svc

    T2, valid = _mapa_ejemplo()
    with tempfile.TemporaryDirectory() as tmp:
        job = Path(tmp) / "t2w_20260101_120000_abcdef"
        job.mkdir()
        np.save(job / "T2_map.npy", T2)
        np.save(job / "valid_mask.npy", valid)
        (job / "metadata.json").write_text(json.dumps({}), encoding="utf-8")

        original = svc.resolve_job_path
        svc.resolve_job_path = lambda jid: job if jid == job.name else original(jid)
        try:
            stats = svc.compute_t2_stats(job.name)
        finally:
            svc.resolve_job_path = original

    assert stats["n_pixels_fitted"] == 14
    assert stats["n_pixels_diverged"] == 1
    # Media/percentiles en ms (los buenos van de 12 a 60 ms): sin 1e18.
    assert 10_000 < stats["t2_mean_us"] < 100_000
    assert stats["t2_p95_us"] < 100_000
    assert max(stats["histogram"]["bins_us"]) < 100_000
