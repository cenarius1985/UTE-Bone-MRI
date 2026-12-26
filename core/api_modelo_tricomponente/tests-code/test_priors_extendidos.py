"""
Tests de los priors extendidos — Etapa P1 del runbook
actualizacion-core-analisis-t2.md (2026-08-15): NADA hardcodeado en los bounds.

Corren sin servidor:
    python tests-code/test_priors_extendidos.py      (runner propio)
    pytest tests-code/test_priors_extendidos.py

Requieren que src/ y app/ estén en el path (en el contenedor, /app ya lo tiene;
en host, el runner añade src/).
"""

import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from priors import (  # noqa: E402
    T2_BM_RANGO_FISIOLOGICO_US,
    bounds_t2_bm,
    bounds_t2_mono,
    priors_efectivos,
    techo_pw_efectivo,
    validar_t2_bm_rango_fisiologico_us,
    validar_t2_bw_pw_split_rango_edicion_us,
    validar_t2_bw_pw_split_us,
    validar_t2_bw_suelo_us,
    validar_t2_libre_techo_us,
    validar_t2_mono_factor_techo,
    validar_t2_pw_techo_factor,
    validar_t2_pw_techo_us,
    validar_ventana_prior_relativa,
    ventana_prior_medido,
)


def test_priors_efectivos_tiene_los_diez_campos():
    p = priors_efectivos({})
    esperados = {
        "origen_t2_bm", "t2_bm_fijo_us", "t2_bw_pw_split_us", "delta_f_hz",
        "t2_bw_suelo_us", "t2_pw_techo_factor", "ventana_prior_relativa",
        "t2_bm_rango_fisiologico_us", "t2_mono_factor_techo",
        "t2_mono_factor_suelo", "t2_mono_techo_absoluto_us",
        # ── P6 (sin el meta-rango del factor: retirado por generar estados
        #    inválidos; el factor sigue editable con rango fijo [1, 10]) ──
        "t2_pw_techo_us", "t2_bw_pw_split_rango_edicion_us",
    }
    assert esperados <= set(p.keys()), f"faltan: {esperados - set(p.keys())}"
    # Defaults = valores históricos: esta etapa NO cambia ningún ajuste
    assert p["t2_bw_suelo_us"] == 20.0
    assert p["t2_pw_techo_factor"] == 2.0
    assert p["ventana_prior_relativa"] == 0.5
    assert tuple(p["t2_bm_rango_fisiologico_us"]) == (30_000.0, 120_000.0)
    assert p["t2_mono_factor_techo"] == 8.0
    assert p["t2_mono_factor_suelo"] == 0.5
    assert p["t2_mono_techo_absoluto_us"] == 300_000.0
    # P6: tope explícito apagado, rango de edición de frontera = tope histórico
    assert p["t2_pw_techo_us"] == 0.0
    assert tuple(p["t2_bw_pw_split_rango_edicion_us"]) == (300.0, 5_000.0)


def _rechaza(fn, valor):
    try:
        fn(valor)
    except ValueError:
        return True
    return False


def test_validadores_rechazan():
    casos = [
        (validar_t2_bw_suelo_us, 1.0),          # < 5
        (validar_t2_bw_suelo_us, 600.0),        # > 500
        (validar_t2_pw_techo_factor, 0.5),      # < 1
        (validar_t2_pw_techo_factor, 12.0),     # > 10 (rango fijo visible)
        (validar_ventana_prior_relativa, 0.05), # < 0.1
        (validar_ventana_prior_relativa, 0.95), # > 0.9
        (validar_t2_bm_rango_fisiologico_us, [5_000.0, 300_000.0]),  # fuera cinturón
        (validar_t2_bm_rango_fisiologico_us, [80_000.0, 40_000.0]),  # lo > hi
        (validar_t2_mono_factor_techo, 3.0),    # < 4
        (validar_t2_mono_factor_techo, 25.0),   # > 20
    ]
    for fn, v in casos:
        assert _rechaza(fn, v), f"{fn.__name__}({v}) debía rechazar"
    # Y aceptan los válidos
    assert validar_t2_bw_suelo_us(5.0) == 5.0
    assert validar_t2_pw_techo_factor(4.0) == 4.0
    assert validar_t2_pw_techo_factor(10.0) == 10.0
    assert validar_ventana_prior_relativa(0.9) == 0.9
    assert validar_t2_bm_rango_fisiologico_us([10_000.0, 200_000.0]) == (10_000.0, 200_000.0)
    assert validar_t2_mono_factor_techo(20.0) == 20.0


def test_priors_efectivos_acepta_custom():
    p = priors_efectivos({
        "t2_bw_suelo_us": 8.0, "t2_pw_techo_factor": 3.0,
        "ventana_prior_relativa": 0.25,
        "t2_bm_rango_fisiologico_us": [20_000.0, 90_000.0],
        "t2_mono_factor_techo": 6.0,
    })
    assert p["t2_bw_suelo_us"] == 8.0
    assert p["t2_pw_techo_factor"] == 3.0
    assert p["ventana_prior_relativa"] == 0.25
    assert tuple(p["t2_bm_rango_fisiologico_us"]) == (20_000.0, 90_000.0)
    assert p["t2_mono_factor_techo"] == 6.0


def test_bounds_mono_acepta_factores():
    te = [30.0, 100.0, 1000.0, 25_000.0]
    # Defaults históricos: suelo 0.5×30=15, techo min(8×25000, 300000)=200000
    assert bounds_t2_mono(te) == (15.0, 200_000.0)
    # Custom: techo 4×25000=100000; suelo 0.2×30=6; tope abs 150000 pisa el 4×
    assert bounds_t2_mono(te, factor_techo=4.0) == (15.0, 100_000.0)
    assert bounds_t2_mono(te, factor_suelo=0.2) == (6.0, 200_000.0)
    assert bounds_t2_mono(te, factor_techo=20.0, techo_absoluto_us=150_000.0) == (15.0, 150_000.0)


def test_bounds_bm_ventana_y_rango_custom():
    # Sin ref: rango custom en vez del fisiológico por defecto
    assert bounds_t2_bm(None, rango_fisiologico_us=(20_000.0, 90_000.0)) == (20_000.0, 90_000.0)
    assert bounds_t2_bm(None) == T2_BM_RANGO_FISIOLOGICO_US
    # Con ref: ventana custom en vez de ±50 %
    assert ventana_prior_medido(14_000.0) == (7_000.0, 21_000.0)
    assert ventana_prior_medido(14_000.0, ventana_relativa=0.25) == (10_500.0, 17_500.0)


def test_suelo_custom_permite_componente_rapido():
    """El criterio estrella del runbook: un componente ultrarrápido de ~8 µs.

    Con el suelo histórico (20 µs) el ajuste no puede devolver T2_bw < 20: el
    parámetro queda PEGADO al borde y `params_en_tope` lo marca. Con el suelo
    bajado a 5 µs, el mismo ajuste recupera el valor real (~8 µs).
    """
    import numpy as np
    from relajacionTransversalTri import RelajacionTransversal

    te = np.array([30.0, 50.0, 80.0, 120.0, 200.0, 400.0, 800.0,
                   1500.0, 3000.0, 6000.0, 12_000.0, 25_000.0])
    # Dos componentes: rápida (8 µs, 40 %) + lenta (5 ms, 60 %), sin ruido
    m = 0.4 * np.exp(-te / 8.0) + 0.6 * np.exp(-te / 5000.0)

    obj = object.__new__(RelajacionTransversal)
    obj.tipo_tejido = "cortical"

    kw = dict(sigma=1e-4, t2_bm_fijo_us=50000.0, t2_bw_pw_split=1500.0)

    res_default = obj.ajustar_modelo_triexponencial_cs(te, m, t2_bw_suelo_us=20.0, **kw)
    assert res_default is not None
    assert res_default["T2_bw"] >= 20.0, "con suelo 20 no puede bajar de 20"
    assert any("T2_bw@min" in t for t in res_default.get("params_en_tope", [])), (
        f"esperaba T2_bw pegado al mínimo, topes={res_default.get('params_en_tope')}"
    )

    res_custom = obj.ajustar_modelo_triexponencial_cs(te, m, t2_bw_suelo_us=5.0, **kw)
    assert res_custom is not None
    assert 5.0 <= res_custom["T2_bw"] < 14.0, (
        f"con suelo 5 debía recuperar ~8 µs, salió {res_custom['T2_bw']:.1f}"
    )


def test_rango_edicion_amplia_la_frontera():
    """P6: los 5000 µs históricos dejan de ser un muro — el usuario amplía el
    RANGO de edición y la frontera puede pasar de 5 ms."""
    # Sin ampliar: 8000 µs se rechaza (comportamiento pre-P6, intacto)
    assert _rechaza(validar_t2_bw_pw_split_us, 8_000.0)
    # Ampliado a [300, 20000]: 8000 µs es válido
    rango = validar_t2_bw_pw_split_rango_edicion_us([300.0, 20_000.0])
    assert validar_t2_bw_pw_split_us(8_000.0, rango_edicion=rango) == 8_000.0
    # priors_efectivos lo acepta completo y registra el rango usado
    p = priors_efectivos({
        "t2_bw_pw_split_rango_edicion_us": [300.0, 20_000.0],
        "t2_bw_pw_split_us": 8_000.0,
    })
    assert p["t2_bw_pw_split_us"] == 8_000.0
    assert tuple(p["t2_bw_pw_split_rango_edicion_us"]) == (300.0, 20_000.0)


def test_validadores_p6_rechazan():
    # Pares inválidos: lo ≥ hi, fuera del cinturón externo
    assert _rechaza(validar_t2_bw_pw_split_rango_edicion_us, [5_000.0, 300.0])
    assert _rechaza(validar_t2_bw_pw_split_rango_edicion_us, [10.0, 5_000.0])   # < 50
    assert _rechaza(validar_t2_bw_pw_split_rango_edicion_us, [300.0, 60_000.0]) # > 50000
    # Tope explícito: 0 (apagado) y ≥ frontera pasan; < frontera no
    assert validar_t2_pw_techo_us(0.0, 5_000.0) == 0.0
    assert validar_t2_pw_techo_us(25_000.0, 5_000.0) == 25_000.0
    try:
        validar_t2_pw_techo_us(3_000.0, 5_000.0)
        raise AssertionError("tope 3000 < frontera 5000 debía rechazar")
    except ValueError:
        pass
    # Y priors_efectivos también lo enruta como ValueError (422 en la API)
    try:
        priors_efectivos({"t2_bw_pw_split_us": 5_000.0, "t2_pw_techo_us": 3_000.0})
        raise AssertionError("priors_efectivos debía rechazar tope < frontera")
    except ValueError:
        pass


def test_techo_pw_efectivo_maximo_de_tres():
    # El derivado histórico: sólo suelo BM y frontera×factor (P6 apagada)
    assert techo_pw_efectivo(15_000.0, 5_000.0, 2.0) == 15_000.0
    assert techo_pw_efectivo(10_000.0, 5_000.0, 2.0) == 10_000.0
    # El tope explícito entra como ingrediente del max(): sólo LEVANTA
    assert techo_pw_efectivo(15_000.0, 5_000.0, 2.0, 25_000.0) == 25_000.0
    assert techo_pw_efectivo(30_000.0, 5_000.0, 2.0, 25_000.0) == 30_000.0


def test_tope_explicito_recupera_long_bloqueado():
    """El criterio estrella de P6 — reproduce el caso real que la motivó.

    Con origen roi_medula, ref de médula = 30 ms y ventana ±50 %, el suelo de
    BM es 15 ms y manda sobre frontera (5 ms) × 2: T2_pw queda acotado a
    EXACTAMENTE 15 ms. Un Long real de 20 ms sale pegado en 15.000 — igual
    que el análisis que motivó la etapa. Con el tope explícito en 25 ms, el
    mismo ajuste recupera ~20 ms.
    """
    import numpy as np
    from relajacionTransversalTri import RelajacionTransversal

    te = np.array([30.0, 50.0, 80.0, 120.0, 200.0, 400.0, 800.0,
                   1500.0, 3000.0, 6000.0, 12_000.0, 25_000.0])
    # Short 0.5 ms + Long 20 ms, sin médula apreciable ni ruido
    m = 0.5 * np.exp(-te / 500.0) + 0.5 * np.exp(-te / 20_000.0)

    obj = object.__new__(RelajacionTransversal)
    obj.tipo_tejido = "cortical"

    kw = dict(sigma=1e-4, t2_bm_ref=30_000.0, t2_bm_fijo_us=None,
              t2_bw_pw_split=5_000.0)

    res_bloqueado = obj.ajustar_modelo_triexponencial_cs(te, m, **kw)
    assert res_bloqueado is not None
    # Sin tope explícito, T2_pw NO PUEDE exceder el techo derivado de 15 ms
    # (suelo BM = ref 30 × (1 − 0.5) manda sobre frontera 5 ms × 2). El Long
    # real de 20 ms queda fuera de alcance: o se pega al techo, o el ajuste
    # degenera (f_pw→0 y BM absorbe el 20 ms) — en ambos casos el pool largo
    # no puede reportarse donde está, y algún parámetro queda marcado en tope.
    assert res_bloqueado["T2_pw"] <= 15_000.0 + 10.0, (
        f"T2_pw={res_bloqueado['T2_pw']} excedió el techo derivado de 15 ms"
    )
    assert any(t.startswith(("T2_pw@max", "f_pw@min", "T2_pw@min"))
               for t in res_bloqueado.get("params_en_tope", [])), (
        f"esperaba T2_pw pegado al techo o degeneración del pool largo, "
        f"topes={res_bloqueado.get('params_en_tope')}"
    )

    res_libre = obj.ajustar_modelo_triexponencial_cs(
        te, m, t2_pw_techo_us=25_000.0, **kw)
    assert res_libre is not None
    assert 17_000.0 <= res_libre["T2_pw"] <= 23_000.0, (
        f"con tope explícito 25 ms debía recuperar ~20 ms, "
        f"salió {res_libre['T2_pw']/1000:.1f}"
    )


# ── P7 (2026-08-24): modo de bandas libres ───────────────────────────────────


def test_priors_efectivos_p7_defaults_y_validacion():
    # Defaults: contiguas (comportamiento histórico), suelo = primer eco,
    # techo = 120 ms del cinturón fisiológico.
    p = priors_efectivos({})
    assert p["modo_bandas_t2"] == "contiguas"
    assert p["t2_libre_suelo_us"] == 30.0
    assert p["t2_libre_techo_us"] == 300_000.0
    # Custom viaja completo
    p2 = priors_efectivos({"modo_bandas_t2": "libre",
                           "t2_libre_suelo_us": 100.0,
                           "t2_libre_techo_us": 90_000.0})
    assert p2["modo_bandas_t2"] == "libre"
    assert p2["t2_libre_suelo_us"] == 100.0
    assert p2["t2_libre_techo_us"] == 90_000.0
    # Modo desconocido y rangos fuera del cinturón rechazan (422 en la API)
    assert _rechaza(lambda v: priors_efectivos({"modo_bandas_t2": v}), "anarquico")
    assert _rechaza(lambda v: priors_efectivos({"t2_libre_suelo_us": v}), 0.5)
    assert _rechaza(lambda v: priors_efectivos({"t2_libre_suelo_us": v}), 6_000.0)
    assert _rechaza(lambda v: priors_efectivos({"t2_libre_techo_us": v}), 5_000.0)
    assert _rechaza(lambda v: priors_efectivos({"t2_libre_techo_us": v}), 350_000.0)
    # Par válido suelo < techo (los cinturones ya lo garantizan; la guarda
    # cruzada se ejerce directo porque por rangos no puede dispararse hoy)
    assert priors_efectivos({"t2_libre_suelo_us": 2_000.0,
                             "t2_libre_techo_us": 15_000.0})["t2_libre_techo_us"] == 15_000.0
    assert _rechaza(lambda v: validar_t2_libre_techo_us(v, 10_000.0), 9_000.0)


def test_intercambiar_pools_agua():
    """El swap del stick-breaking (P7): renombra pools sin tocar el modelo.

    pool1 = S_0·a, pool2 = S_0·(1-a)·b: tras el intercambio tienen que
    conservarse las amplitudes físicas y los T2, sólo cambiados de etiqueta.
    """
    import numpy as np
    from relajacionTransversalTri import intercambiar_pools_agua

    a, t2_1, b, t2_2, s0, t2_bm = 0.3, 800.0, 0.7, 4_000.0, 5.0, 45_000.0
    p = np.array([a, t2_1, b, t2_2, s0, t2_bm])
    q = intercambiar_pools_agua(p)

    s1, s2, sbm = s0 * a, s0 * (1 - a) * b, s0 * (1 - a) * (1 - b)
    assert np.isclose(q[0] * q[4], s2)      # pool1' = viejo PW
    assert np.isclose(q[4] * (1 - q[0]) * q[2], s1)   # pool2' = viejo BW
    assert np.isclose(q[4] * (1 - q[0]) * (1 - q[2]), sbm)  # BM intacto
    assert q[1] == t2_2 and q[3] == t2_1    # T2 viajan con su pool
    assert q[5] == t2_bm

    # Caso límite a=0, b=1 (pool2 se lo lleva todo): b'=0 por definición
    q2 = intercambiar_pools_agua(np.array([0.0, 100.0, 1.0, 5_000.0, 2.0, 45_000.0]))
    assert np.isclose(q2[0], 1.0) and q2[2] == 0.0


def test_bm_usurpa_y_intercambio():
    """P7-bis: la médula con la oscilación muerta se detecta y se devuelve.

    Caso real del 25-08: agua1 casi vacía, agua2 con el 86 %, y el componente
    RÁPIDO (13 %, 1,65 ms) en el slot de médula. Con Δf = 82 Hz su fase antes
    de decaer es 2π·82·0,00165 ≈ 0,85 rad < 1: el término no oscila, es un
    agua con la etiqueta equivocada.
    """
    import numpy as np
    from relajacionTransversalTri import bm_usurpa_un_agua, intercambiar_bm_agua

    # a=0.02 (agua1 casi vacía), b=0.88 → s1=0.020, s2=0.882·0.98≈0.862,
    # s3≈0.118 @ 1648 µs
    p = np.array([0.02, 14608.0, 0.88, 15334.0, 1.0, 1648.0])
    assert bm_usurpa_un_agua(p, 82.0)

    # Médula de verdad (45 ms): fase ≈ 23 rad — viva, no se toca
    assert not bm_usurpa_un_agua(np.array([0.02, 14608.0, 0.88, 15334.0, 1.0, 45000.0]), 82.0)
    # Rápida pero insignificante (no pesa más que el agua más liviana)
    assert not bm_usurpa_un_agua(np.array([0.5, 300.0, 0.5, 15000.0, 1.0, 1500.0]), 82.0)

    # El intercambio con el agua más liviana conserva amplitudes y T2 por
    # componente — sólo cambia de slot quién los lleva.
    q = intercambiar_bm_agua(p)
    a_n, b_n = float(q[0]), float(q[2])
    s0 = 1.0
    s1, s2 = s0 * 0.02, s0 * 0.98 * 0.88
    s3 = s0 * 0.98 * 0.12
    assert np.isclose(a_n * s0, s3)                      # agua1' = viejo BM
    assert np.isclose(s0 * (1 - a_n) * b_n, s2)          # agua2' = vieja agua2
    assert np.isclose(s0 * (1 - a_n) * (1 - b_n), s1)    # BM' = vieja agua1
    assert q[1] == 1648.0 and q[5] == 14608.0            # T2 viajan con su masa

    # Intercambio por el agua 2 (la liviana): b ↔ 1-b, T2₂ ↔ T2_bm
    p2 = np.array([0.30, 300.0, 0.20, 15000.0, 1.0, 1600.0])
    q2 = intercambiar_bm_agua(p2)
    assert np.isclose(q2[2], 0.80) and q2[3] == 1600.0 and q2[5] == 15000.0


def test_modo_libre_recupera_long_sin_pared_derivada():
    """El criterio estrella de P7 — el MISMO caso que motivó P6, sin tope.

    roi_medula con ref = 30 ms y ventana ±50 %: en contiguo el suelo de BM
    (15 ms) manda sobre frontera 5 ms × 2 y el Long real de 20 ms no cabe.
    En bandas libres no hay techo derivado NI prior de médula: el ajuste
    tiene que recuperar el 20 ms sin tocar ninguna pared ajena, con las dos
    aguas ordenadas (BW = rápida) venga como venga el óptimo.
    """
    import numpy as np
    from relajacionTransversalTri import RelajacionTransversal

    te = np.array([30.0, 50.0, 80.0, 120.0, 200.0, 400.0, 800.0,
                   1500.0, 3000.0, 6000.0, 12_000.0, 25_000.0])
    m = 0.5 * np.exp(-te / 500.0) + 0.5 * np.exp(-te / 20_000.0)

    obj = object.__new__(RelajacionTransversal)
    obj.tipo_tejido = "cortical"

    res = obj.ajustar_modelo_triexponencial_cs(
        te, m, sigma=1e-4, t2_bm_ref=30_000.0, t2_bm_fijo_us=None,
        t2_bw_pw_split=5_000.0, modo_bandas_t2="libre")
    assert res is not None
    # El pool largo ya no puede quedar en 15.000: no existe tal pared
    assert 17_000.0 <= res["T2_pw"] <= 23_000.0, (
        f"en libre debía recuperar ~20 ms, salió {res['T2_pw']/1000:.1f}"
    )
    assert 200.0 <= res["T2_bw"] <= 1_500.0, (
        f"el pool rápido debía quedar en ~0.5 ms, salió {res['T2_bw']/1000:.3f}"
    )
    # Etiquetas ordenadas: BW es el rápido SIEMPRE, aunque el óptimo llegara
    # cruzado (para eso existe el intercambio de pools).
    assert res["T2_bw"] < res["T2_pw"]
    # El rastro del modo queda en el resultado
    assert res["origen_t2_bm"] == "libre"


if __name__ == "__main__":
    pruebas = [(k, v) for k, v in sorted(globals().items())
               if k.startswith("test_") and callable(v)]
    fallos = 0
    for nombre, fn in pruebas:
        try:
            fn()
            print(f"PASS  {nombre}")
        except Exception:
            fallos += 1
            print(f"FAIL  {nombre}")
            traceback.print_exc()
    print(f"\n{len(pruebas) - fallos}/{len(pruebas)} pasan")
    sys.exit(1 if fallos else 0)
