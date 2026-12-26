"""
Banco de imagen VIRTUAL para el cálculo de mapas T2.

Simula una imagen donde CADA PÍXEL tiene un T2 conocido por construcción, y de
ahí deriva las dos representaciones que existen en disco:

    NPY   la serie cruda, tal cual                    (lo que lee analisis-t2)
    PNG   con echo_scale_factor + uint16              (lo que lee mapas-t2 HOY)

No usa ningún dato real: la verdad es conocida, que es lo único que permite decir
si el cálculo funciona o sólo lo parece.

POR QUÉ HACE FALTA, HABIENDO YA UNA FIXTURE CON DECAIMIENTO
------------------------------------------------------------
`conftest.py` genera el paciente 999 con T2 = 800 µs y sirve para comprobar que
el ajuste converge. Pero es ciega a los dos problemas que motivan esto:

  · usa un ÚNICO T2 uniforme, así que no puede decir nada sobre el ORDEN entre
    píxeles — y ese orden es justo lo que decide la selección por decaimiento
    rápido;
  · no simula el echo_scale_factor, que es el sesgo que se quiere medir.

LA PREGUNTA QUE MANDA (Etapa 0 del runbook)
--------------------------------------------
El modo "Mapa T2 · decaimiento rápido" SELECCIONA los píxeles con el
pixel-analysis de mapas-t2, que lee PNG, y después el tricomponente AJUSTA sobre
NPY. Si el orden por T2 no se conserva entre ambos espacios, la selección está
eligiendo píxeles distintos de los que dice elegir — sin que nada falle.

`test_orden_por_t2_se_conserva` responde eso con un número.

Uso:
    pytest test_imagen_virtual.py -v -s
"""

from __future__ import annotations

import numpy as np
import pytest

from app.services.t2_pixel_service import fit_pixels


# ── Protocolo del estudio ────────────────────────────────────────────────────
TE_US = np.array([20, 50, 100, 200, 500, 1000, 2500, 4000,
                  8000, 12200, 20000, 25000], dtype=float)

S0 = 50_000.0          # amplitud de partida, con headroom para uint16
RUIDO_PCT = 0.005      # 0.5 %, para que el ajuste no vea una curva perfecta

# T2 por región (µs)
T2_CORTEZA_MIN = 200.0
T2_CORTEZA_MAX = 500.0
T2_PORO = 6_000.0
T2_MEDULA = 60_000.0

# Techo del factor por eco, igual que compute_echo_scale_factor en la
# reconstrucción.
FACTOR_MAX = 8.0


# ── Construcción del fantasma ────────────────────────────────────────────────

def mapa_t2_verdad(h: int = 24, w: int = 24) -> np.ndarray:
    """
    Mapa 2D de T2 conocido (µs). NaN donde no hay tejido.

    Un anillo cortical con GRADIENTE (200→500 µs) rodeando una médula, y una
    corona de poro entre medias. El gradiente es lo importante: sin él todos los
    píxeles corticales tendrían el mismo T2 y no existiría un orden que
    comprobar.
    """
    mapa = np.full((h, w), np.nan, dtype=float)
    yy, xx = np.ogrid[:h, :w]
    cy, cx = h / 2 - 0.5, w / 2 - 0.5
    r = np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)

    r_medula, r_poro, r_ext = w * 0.18, w * 0.28, w * 0.42

    mapa[r <= r_medula] = T2_MEDULA
    mapa[(r > r_medula) & (r <= r_poro)] = T2_PORO

    # Corteza: T2 crece con el radio, de forma determinista y monótona.
    anillo = (r > r_poro) & (r <= r_ext)
    frac = np.clip((r - r_poro) / max(r_ext - r_poro, 1e-9), 0.0, 1.0)
    mapa[anillo] = T2_CORTEZA_MIN + frac[anillo] * (T2_CORTEZA_MAX - T2_CORTEZA_MIN)
    return mapa


def serie_desde_mapa(
    mapa: np.ndarray, te_us: np.ndarray = TE_US, semilla: int = 0
) -> np.ndarray:
    """Serie ideal (Ny, Nx, Ne) a partir del mapa de T2, con algo de ruido."""
    rng = np.random.default_rng(semilla)
    t2 = np.where(np.isnan(mapa), np.inf, mapa)          # fondo: no decae
    señal = S0 * np.exp(-te_us[None, None, :] / t2[:, :, None])
    señal[np.isnan(mapa)] = 0.0
    señal += rng.normal(0.0, S0 * RUIDO_PCT, señal.shape)
    return np.clip(señal, 0.0, None)


def como_npy(serie: np.ndarray) -> np.ndarray:
    """Lo que hay en `numpy/complex`: la serie tal cual, en float."""
    return serie.astype(np.float64)


def como_png(serie: np.ndarray) -> np.ndarray:
    """
    Lo que hay en `png/{tipo}`: cada eco amplificado y cuantizado a uint16.

    Reproduce `compute_echo_scale_factor` de la reconstrucción: cada eco se
    multiplica por `primer_eco_max / eco_max`, recortado a 8×, para que todos
    los ecos se vean con contraste parecido. Eso APLANA el decaimiento, que es
    justo lo que mide la relaxometría.
    """
    salida = np.empty(serie.shape, dtype=np.float64)
    max_primero = float(serie[:, :, 0].max())
    for e in range(serie.shape[2]):
        max_eco = float(serie[:, :, e].max())
        factor = 1.0 if max_eco <= 0 else np.clip(max_primero / max_eco, 1.0, FACTOR_MAX)
        salida[:, :, e] = serie[:, :, e] * factor
    return np.clip(salida, 0, 65535).astype(np.uint16).astype(np.float64)


def _ajustar(serie: np.ndarray, mascara: np.ndarray) -> np.ndarray:
    """Mapa T2 ajustado con el MISMO fitter que usa producción."""
    res = fit_pixels(
        signal=serie,
        te_us=TE_US,
        valid_mask=mascara,
        noise_std=max(S0 * RUIDO_PCT, 1.0),
        modelo="mono",
    )
    return np.asarray(res["T2_map"], dtype=float)


@pytest.fixture(scope="module")
def fantasma():
    mapa = mapa_t2_verdad()
    serie = serie_desde_mapa(mapa)
    return {
        "mapa": mapa,
        "mascara": ~np.isnan(mapa),
        "npy": como_npy(serie),
        "png": como_png(serie),
    }


# ══════════════════════════════════════════════════════════════════════════════
# ETAPA 0 — la medición que decide la prioridad de todo lo demás
# ══════════════════════════════════════════════════════════════════════════════

def test_orden_por_t2_se_conserva(fantasma):
    """
    ¿Los píxeles "que decaen más rápido" son los mismos en NPY y en PNG?

    Es LA pregunta del runbook. El modo "decaimiento rápido" selecciona sobre
    PNG y después ajusta sobre NPY; si el orden no se conserva, está eligiendo
    píxeles distintos de los que cree, y nada falla ni avisa.

    No se afirma un resultado concreto: se MIDE y se imprime. Lo que se exige es
    lo mínimo indispensable —que la selección no sea prácticamente aleatoria—,
    porque el número exacto es precisamente lo que había que averiguar.
    """
    mascara = fantasma["mascara"]
    t2_npy = _ajustar(fantasma["npy"], mascara)
    t2_png = _ajustar(fantasma["png"], mascara)

    validos = mascara & np.isfinite(t2_npy) & np.isfinite(t2_png)
    idx = np.flatnonzero(validos.ravel())
    assert idx.size >= 20, "muy pocos píxeles convergieron para comparar"

    v_npy, v_png = t2_npy.ravel()[idx], t2_png.ravel()[idx]

    print(f"\n  píxeles comparables: {idx.size}")
    for pct in (10, 20, 30):
        n = max(1, int(idx.size * pct / 100))
        top_npy = set(idx[np.argsort(v_npy)[:n]])
        top_png = set(idx[np.argsort(v_png)[:n]])
        coincidencia = len(top_npy & top_png) / n
        print(f"  P={pct:2d}%  ({n:3d} px)  coincidencia NPY vs PNG: {coincidencia:.1%}")

    # Correlación de rangos sobre el conjunto completo.
    rho = np.corrcoef(
        np.argsort(np.argsort(v_npy)), np.argsort(np.argsort(v_png))
    )[0, 1]
    print(f"  correlación de rangos (Spearman): {rho:.4f}")

    n20 = max(1, int(idx.size * 0.20))
    coincidencia20 = len(
        set(idx[np.argsort(v_npy)[:n20]]) & set(idx[np.argsort(v_png)[:n20]])
    ) / n20
    assert coincidencia20 > 0.30, (
        f"la selección del 20% más rápido coincide sólo un {coincidencia20:.1%} "
        f"entre NPY y PNG: se estarían eligiendo píxeles esencialmente distintos"
    )


# ══════════════════════════════════════════════════════════════════════════════
# ETAPA 1 — el banco completo, sobre el pipeline tal como está hoy
# ══════════════════════════════════════════════════════════════════════════════

def test_npy_recupera_el_mapa(fantasma):
    """
    Desde la serie CRUDA, el ajuste debe recuperar el T2 real de cada píxel.

    Es la condición de que la migración sirva de algo: si ni siquiera sobre
    datos limpios se recupera la verdad, el problema no es el formato.
    """
    mascara = fantasma["mascara"]
    t2 = _ajustar(fantasma["npy"], mascara)
    verdad = fantasma["mapa"]

    ok = mascara & np.isfinite(t2)
    assert ok.sum() >= 20, "casi ningún píxel convergió sobre NPY"

    ratio = t2[ok] / verdad[ok]
    print(f"\n  píxeles ajustados: {ok.sum()}")
    print(f"  T2_ajustado / T2_real  ->  mediana {np.median(ratio):.3f}  "
          f"p10 {np.percentile(ratio, 10):.3f}  p90 {np.percentile(ratio, 90):.3f}")

    assert 0.7 < np.median(ratio) < 1.4, (
        f"la mediana de T2_ajustado/T2_real es {np.median(ratio):.3f}: el ajuste "
        f"no recupera la verdad ni sobre datos crudos"
    )


def test_el_sesgo_del_png_depende_del_t2(fantasma):
    """
    El echo_scale_factor NO sesga por igual: castiga a los T2 largos.

    La primera versión de este test daba por hecho un sesgo uniforme y exigía
    que el PNG inflara todo el mapa. Falló midiendo 1.01x, y al mirar por qué
    aparece la explicación:

    El factor es f(TE) = max_primer_eco / max_eco. Si el máximo de cada eco lo
    domina el tejido de T2 más largo (aquí la médula), entonces
    f(TE) ~ exp(+TE / T2_medula), y la señal aplanada sigue siendo
    mono-exponencial pero con

        1 / T2_aparente = 1 / T2_real - 1 / T2_medula

    Con T2_medula = 60 ms: una corteza de 300 us se va a 301 us (+0.5 %), y un
    poro de 6 ms se va a 6.7 ms (+11 %). El sesgo crece con T2, y en el limite
    T2_real -> T2_medula se dispara.

    Eso encaja con lo que se midio en el tricomponente, donde el componente
    afectado fue el LARGO: T2_pw pasaba de 6.4 a 16.3 ms mientras el agua ligada
    apenas se movia.

    CONSECUENCIA PARA LA MIGRACION: importa mucho para agua de poro y medula, y
    poco para agua ligada. No es "todo el mapa esta mal", es "los T2 largos del
    mapa estan inflados".
    """
    mapa, mascara = fantasma["mapa"], fantasma["mascara"]
    t2_npy = _ajustar(fantasma["npy"], mascara)
    t2_png = _ajustar(fantasma["png"], mascara)
    ok = mascara & np.isfinite(t2_npy) & np.isfinite(t2_png)
    assert ok.sum() >= 20

    regiones = {
        "corteza (0.2-0.5 ms)": ok & (mapa <= T2_CORTEZA_MAX),
        "poro (6 ms)": ok & (mapa > T2_CORTEZA_MAX) & (mapa < T2_MEDULA),
        "medula (60 ms)": ok & (mapa >= T2_MEDULA),
    }

    print("\n  sesgo T2(PNG)/T2(NPY) por region:")
    sesgos = {}
    for nombre, sel in regiones.items():
        if sel.sum() == 0:
            print(f"    {nombre:22s} sin pixeles")
            continue
        s = float(np.median(t2_png[sel] / t2_npy[sel]))
        sesgos[nombre] = s
        print(f"    {nombre:22s} {s:5.2f}x   ({sel.sum():3d} px)")

    # Prediccion teorica, para contrastar el modelo con la medida.
    for t2r, etiqueta in ((T2_CORTEZA_MIN, "corteza 200 us"), (T2_PORO, "poro 6 ms")):
        pred = 1.0 / (1.0 / t2r - 1.0 / T2_MEDULA) / t2r
        print(f"  prediccion teorica {etiqueta}: {pred:.2f}x")

    corteza = sesgos.get("corteza (0.2-0.5 ms)")
    poro = sesgos.get("poro (6 ms)")
    if corteza is not None and poro is not None:
        assert poro > corteza, (
            f"el sesgo deberia crecer con T2 y sale corteza={corteza:.2f}x, "
            f"poro={poro:.2f}x. Si eso deja de cumplirse, el modelo de por que "
            f"el PNG sesga esta equivocado y hay que revisarlo"
        )


def test_cuantizacion_no_pierde_ecos_frente_al_crudo(fantasma):
    """
    ¿Cuántos ecos con señal útil conserva cada representación?

    La primera versión de este test preguntaba si quedaba señal en el ÚLTIMO
    eco, y estaba mal planteada: con T2 = 300 µs y TE = 25 ms la señal es cero
    por FÍSICA, no por cuantización. Exigir lo contrario habría sido exigir que
    el fantasma no decayera.

    La pregunta correcta es comparativa: para un píxel de T2 corto, ¿el uint16
    conserva tantos ecos utilizables como el float? Si el PNG pierde ecos, es un
    motivo de migración ADICIONAL al aplanamiento, y merece saberse por
    separado.
    """
    mapa, npy, png = fantasma["mapa"], fantasma["npy"], fantasma["png"]
    corteza = np.isfinite(mapa) & (mapa <= T2_CORTEZA_MAX)
    assert corteza.sum() > 0

    # "Eco utilizable" = por encima del suelo de cuantización (1 cuenta).
    ecos_png = (png[corteza] > 1.0).sum(axis=1)
    ecos_npy = (npy[corteza] > 1.0).sum(axis=1)

    print(f"\n  corteza ({corteza.sum()} px), ecos utilizables de {len(TE_US)}:")
    print(f"    NPY  mediana {np.median(ecos_npy):.1f}  min {ecos_npy.min()}")
    print(f"    PNG  mediana {np.median(ecos_png):.1f}  min {ecos_png.min()}")
    print(f"  ecos perdidos por el uint16: mediana "
          f"{np.median(ecos_npy) - np.median(ecos_png):.1f}")

    assert np.median(ecos_png) >= np.median(ecos_npy) - 1, (
        f"el uint16 pierde ecos frente al crudo (mediana {np.median(ecos_png):.1f} "
        f"vs {np.median(ecos_npy):.1f}): además de aplanar, está recortando la cola"
    )


def test_el_fantasma_es_coherente(fantasma):
    """
    Guarda del propio banco: la verdad tiene que tener el orden que se supone.

    Si el fantasma estuviera mal construido —corteza con T2 más largo que la
    médula, por ejemplo— los demás tests medirían algo sin sentido y darían
    igual verde o rojo.
    """
    mapa = fantasma["mapa"]
    corteza = np.isfinite(mapa) & (mapa <= T2_CORTEZA_MAX)
    medula = np.isfinite(mapa) & (mapa >= T2_MEDULA)

    assert corteza.sum() > 0 and medula.sum() > 0
    assert mapa[corteza].max() < mapa[medula].min(), "corteza y médula se solapan"
    # El gradiente debe existir: si no, no hay orden que comprobar en la Etapa 0.
    assert mapa[corteza].max() - mapa[corteza].min() > 100.0, (
        "la corteza no tiene gradiente de T2; el test de orden no probaría nada"
    )


# ══════════════════════════════════════════════════════════════════════════════
# ETAPAS 2 y 3 — el resolvedor de fuente y la carga de NPY
# ══════════════════════════════════════════════════════════════════════════════

def test_resolvedor_prefiere_npy_sobre_png(tmp_path, monkeypatch):
    """
    Con NPY y PNG en disco, `resolver_serie` debe elegir el NPY.

    Es lo único que separa un mapa correcto de uno con el T2 inflado, y es
    invisible desde fuera: los dos caminos producen un mapa de aspecto idéntico.
    """
    from app.services import t2_pixel_service as svc

    raiz = tmp_path / "2026-01-01" / "999_TEST" / "cs"
    (raiz / "numpy" / "complex").mkdir(parents=True)
    (raiz / "png" / "magnitude_alineadas").mkdir(parents=True)
    np.save(raiz / "numpy" / "complex" / "x_TE20us.npy", np.zeros((4, 4)))
    (raiz / "png" / "magnitude_alineadas" / "x_TE20us.png").write_bytes(b"x")

    monkeypatch.setattr(svc, "RESULTS_DIR", str(tmp_path))
    elegido = svc.resolver_serie("2026-01-01", "999_TEST", "cs", "magnitude")

    print(f"\n  elegido: {elegido.parent.name}/{elegido.name}")
    assert elegido.name == "complex", (
        f"con numpy/ disponible se eligió {elegido}: se estaría calculando el "
        f"T2 sobre el decaimiento aplanado"
    )


def test_escalar_a_cuentas_no_toca_las_razones(fantasma):
    """
    El escalado de unidades físicas a cuentas NO puede alterar el decaimiento.

    Es UN factor para toda la serie, así que las razones entre ecos —de donde
    sale T2— deben quedar idénticas. Si alguien lo convirtiera en un factor por
    eco "para mejorar el contraste", habría reinventado el echo_scale_factor y
    este test lo cazaría.
    """
    from app.services.t2_pixel_service import _escalar_a_cuentas

    fisica = fantasma["npy"] * 1e-9          # unidades físicas, como el NPY real
    escalada, factor = _escalar_a_cuentas(fisica)

    print(f"\n  factor aplicado: {factor:.3e}  ->  max {escalada.max():.0f} cuentas")

    # Se compara el PERFIL normalizado S(TE)/S(TE_0), no la razón primero/último.
    # La primera versión usaba esa razón y falló: en la corteza el último eco es
    # cero POR FÍSICA (T2=300 µs, TE=25 ms), el clamp a 1e-30 entraba en juego y
    # las razones explotaban a ~1e25. El perfil normalizado no tiene ese problema
    # y además es exactamente lo que define la forma del decaimiento.
    mascara = fantasma["mascara"]
    perfil_orig = fisica[mascara] / fisica[mascara][:, :1]
    perfil_esc = escalada[mascara] / escalada[mascara][:, :1]
    assert np.allclose(perfil_orig, perfil_esc, rtol=1e-9), (
        "el escalado cambió la forma del decaimiento: eso es exactamente lo que "
        "hace el echo_scale_factor y lo que se está intentando evitar"
    )

    # Y en cuentas no debe tocar nada.
    ya_cuentas, f2 = _escalar_a_cuentas(fantasma["png"])
    assert f2 == 1.0 and np.array_equal(ya_cuentas, fantasma["png"])
