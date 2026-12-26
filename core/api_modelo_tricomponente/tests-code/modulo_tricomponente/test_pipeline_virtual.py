"""
Banco de pruebas VIRTUAL de la cadena de cuantificacion T2*.

Simula un sujeto de 12 ecos como los del estudio (CS, 0.55 T, TE 20 us - 25 ms)
y reproduce, uno a uno, los defectos reales encontrados. Para cada uno se
comprueba que la maquinaria implementada LO DETECTA, no que el ajuste salga
bonito.

No usa ningun dato real: la verdad es conocida por construccion, que es lo unico
que permite decir si un detector funciona o solo lo parece.

Escenarios:
  A. Sano                  -> 3 pools separables, SNR alto
  B. Sin agua ligada       -> S_bw = 0 (reproduce el caso real observado)
  C. Con echo_scale_factor -> decaimiento aplanado antes de ajustar
  D. Ruido RSS 20 canales  -> chi no central en vez de Rician
  E. Eco de 20 us caido    -> primer eco pierde senal (la curva sube)

Uso:
    pytest test_pipeline_virtual.py -v -s
    python test_pipeline_virtual.py          (modo informe)
"""
import os
import sys

import numpy as np

_AQUI = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.abspath(os.path.join(_AQUI, "..", "..", "src"))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from relajacionTransversalTri import RelajacionTransversal          # noqa: E402
from utils_relajacion import (                                       # noqa: E402
    estimar_ruido_desde_fondo,
    media_magnitud,
)

# ── Protocolo del estudio ────────────────────────────────────────────────────
# La fisica del fantasma vive en `src/simulador_t2.py`, no aqui: la usan tambien
# el banco de pruebas y la API de test. Que sea el MISMO codigo es lo que hace
# que el banco ensene exactamente lo que esta suite verifica.
from simulador_t2 import (                                            # noqa: E402
    TE_PROTOCOLO as TE,
    SIGMA_DEFECTO as SIGMA,
    VERDAD_CORTICAL as VERDAD,
    senal_ideal as _senal_ideal_mod,
    medir as _medir_mod,
    fondo as _fondo_mod,
)

DELTA_F = 82.0        # Hz, agua-grasa a 0.55 T


def señal_ideal(v=None, te=TE):
    """Modelo tricomponente con chemical shift explicito."""
    return _senal_ideal_mod(v or VERDAD, te, DELTA_F)


def medir(nu, n_canales=1, semilla=0):
    """Magnitud tras combinar n_canales por suma de cuadrados."""
    return _medir_mod(nu, SIGMA, n_canales, semilla)


def fondo(n_canales=1, n=200_000, semilla=1):
    return _fondo_mod(SIGMA, n_canales, n, semilla)


def ajustar(M, n_canales=1, semilla=1, escala=1.0):
    """
    Cadena completa: sigma y N del fondo, luego 3-comp y 2-comp.

    `escala` cambia las UNIDADES de la medida: multiplica el fondo igual que el
    llamante multiplico la senal. Tiene que aplicarse a los dos o no se estaria
    cambiando de unidades sino el SNR, que es otra cosa y si debe alterar el
    ajuste. El fondo es la ROI de ruido de las mismas imagenes: si la senal
    viene en unidades fisicas, el ruido tambien.
    """
    f = fondo(n_canales, semilla=semilla) * escala
    sigma, n_ef = estimar_ruido_desde_fondo(f.mean(), f.std())
    an = RelajacionTransversal(tipo_tejido="cortical")
    r3 = an.ajustar_modelo_triexponencial_cs(
        TE, M, sigma=sigma, delta_f=DELTA_F, t2_bm_ref=VERDAD["T2_bm"], n_coils=n_ef, modo_bandas_t2="contiguas")
    r2 = an.ajustar_modelo_biexponencial_cs(
        TE, M, sigma=sigma, delta_f=DELTA_F, t2_bm_ref=VERDAD["T2_bm"], n_coils=n_ef, modo_bandas_t2="contiguas")
    return dict(sigma=sigma, n_ef=n_ef, r3=r3, r2=r2)


# ══════════════════════════════════════════════════════════════════════════════
# A. Caso sano — la cadena debe recuperar la verdad
# ══════════════════════════════════════════════════════════════════════════════
def test_a_caso_sano_recupera_la_verdad():
    out = ajustar(medir(señal_ideal()))
    r3 = out["r3"]
    assert r3 is not None, "el ajuste de 3 componentes no convergio"

    # sigma y N deducidos del fondo
    assert abs(out["sigma"] - SIGMA) / SIGMA < 0.05, f"sigma mal estimada: {out['sigma']}"
    assert out["n_ef"] < 1.5, f"N efectivo deberia ser ~1, salio {out['n_ef']}"

    # T2 dentro de un margen laxo: 12 ecos y 6 parametros no dan mas
    assert 0.5 < r3["T2_bw"] / VERDAD["T2_bw"] < 2.0, f"T2_bw={r3['T2_bw']:.0f} us"


# ══════════════════════════════════════════════════════════════════════════════
# B. Sin agua ligada — reproduce el caso real; DEBE avisar
# ══════════════════════════════════════════════════════════════════════════════
def test_b_sin_agua_ligada_marca_tope_en_amplitud():
    v = dict(VERDAD, S_bw=0.0)
    out = ajustar(medir(señal_ideal(v)))
    r3 = out["r3"]
    assert r3 is not None

    # Lo esencial: NO debe reportarse como fiable
    assert r3["fiable"] is False, (
        "un ajuste sin agua ligada se reporto como fiable: "
        f"topes={r3['params_en_tope']}")
    # Y la amplitud de BW debe ser quien delate el problema. Desde el refactor
    # de fracciones (stick-breaking) el tope se nombra `f_bw@min(0)`, que es
    # lo mismo dicho en fracción: f_bw = 0 ⇔ S_bw = 0.
    assert any("S_bw" in t or "f_bw" in t for t in r3["params_en_tope"]), (
        f"se esperaba S_bw/f_bw en el tope, hay: {r3['params_en_tope']}")


def test_b2_sin_agua_ligada_aicc_prefiere_dos_componentes():
    v = dict(VERDAD, S_bw=0.0)
    out = ajustar(medir(señal_ideal(v)))
    r3, r2 = out["r3"], out["r2"]
    assert r3 and r2

    # El R2 del 3-comp sera >= al del 2-comp por construccion (2 params mas):
    # justo por eso el R2 no puede decidir y hace falta AICc.
    assert r3["R2"] >= r2["R2"] - 1e-9, "el 3-comp deberia ajustar al menos igual"
    assert r2["aicc"] is not None and r3["aicc"] is not None
    assert r2["aicc"] < r3["aicc"], (
        "sin tercer pool, AICc deberia preferir el modelo de 2 componentes: "
        f"AICc(3)={r3['aicc']:.2f} vs AICc(2)={r2['aicc']:.2f}")


# ══════════════════════════════════════════════════════════════════════════════
# C. echo_scale_factor — el decaimiento aplanado sesga T2 largo
# ══════════════════════════════════════════════════════════════════════════════
def test_c_echo_scale_factor_sesga_t2_largo():
    nu = señal_ideal()
    M_ok = medir(nu)

    # Reproducir el factor: cada eco amplificado por primer_max/eco_max,
    # recortado a 8x, tal como hacia compute_echo_scale_factor().
    sf = np.clip(M_ok.max() / M_ok, 1.0, 8.0)
    M_aplanada = M_ok * sf

    r_ok = ajustar(M_ok)["r3"]
    r_mal = ajustar(M_aplanada)["r3"]
    assert r_ok and r_mal

    decai_ok = M_ok[0] / M_ok[-1]
    decai_mal = M_aplanada[0] / M_aplanada[-1]
    assert decai_mal < decai_ok / 2, (
        f"el factor deberia comprimir el decaimiento: {decai_ok:.1f}x -> {decai_mal:.1f}x")

    # Y el sesgo debe ir hacia T2 largo (es lo que se observo: 6.4 -> 16.3 ms)
    assert r_mal["T2_pw"] > r_ok["T2_pw"], (
        f"T2_pw deberia salir MAS largo con el factor: "
        f"{r_ok['T2_pw']/1000:.2f} -> {r_mal['T2_pw']/1000:.2f} ms")


# ══════════════════════════════════════════════════════════════════════════════
# D. Ruido RSS de 20 canales — chi no central, no Rician
# ══════════════════════════════════════════════════════════════════════════════
def test_d_rss_20_canales_deduce_el_modelo_de_ruido():
    N = 20
    f = fondo(N)
    sigma, n_ef = estimar_ruido_desde_fondo(f.mean(), f.std())
    assert abs(n_ef - N) / N < 0.10, f"N efectivo mal deducido: {n_ef:.2f} (real {N})"
    assert abs(sigma - SIGMA) / SIGMA < 0.05, f"sigma mal deducida: {sigma:.3f}"


def test_d2_piso_de_ruido_rss_es_mucho_mas_alto_que_rician():
    """Con 20 canales el piso es ~5x el que asume el modelo Rician."""
    nu = np.array([0.0])
    piso_rician = float(media_magnitud(nu, SIGMA, 1)[0])
    piso_chi = float(media_magnitud(nu, SIGMA, 20)[0])
    assert piso_chi / piso_rician > 4.5, (
        f"el piso de 20 canales deberia ser ~5x: {piso_chi/piso_rician:.2f}x")


# ══════════════════════════════════════════════════════════════════════════════
# E. Eco de 20 us caido — la curva SUBE al principio
# ══════════════════════════════════════════════════════════════════════════════
def test_e_primer_eco_caido_rompe_la_monotonia():
    """
    Reproduce lo observado en los datos reales: la senal sube entre TE=20 y
    TE=100 us. Un decaimiento T2* debe ser monotono decreciente SIEMPRE, asi
    que esto es imposible fisicamente y hay que poder detectarlo.
    """
    nu = señal_ideal().copy()
    nu[0] *= 0.70                      # el primer eco pierde un 30%
    M = medir(nu)

    assert M[2] > M[0], "el escenario no reproduce la subida esperada"

    # Detector de monotonia: cuantos ecos suben respecto al anterior
    subidas = int(np.sum(np.diff(M[:5]) > 0))
    assert subidas >= 1, "deberia detectarse al menos una subida en los primeros ecos"

    out = ajustar(M)
    r3 = out["r3"]
    assert r3 is not None
    # No se exige un valor concreto: se exige que NO se venda como fiable
    assert r3["fiable"] is False or r3["T2_bw"] > VERDAD["T2_bw"], (
        "un primer eco caido deberia sesgar T2_bw al alza o marcar tope, "
        f"salio T2_bw={r3['T2_bw']:.0f} us, fiable={r3['fiable']}")


# ══════════════════════════════════════════════════════════════════════════════
# F. Escala fisica — el ajuste no puede depender de las unidades de la senal
# ══════════════════════════════════════════════════════════════════════════════
#
# Los PNG 16-bit traen la senal en cuentas (0-65535); numpy/complex la trae en
# unidades fisicas (~1e-6). Es la MISMA medida en otras unidades, asi que T2,
# fracciones y R2 tienen que salir identicos: son invariantes de escala.
#
# No lo eran. Los bounds de amplitud tenian un suelo ABSOLUTO de 1.0, pensado
# para cuentas 16-bit. Con la senal en ~1e-6 quedaba (1.0, 5.4e-06), es decir
# limite inferior POR ENCIMA del superior, y differential_evolution abortaba con
# "An upper bound is less than the corresponding lower bound". El except lo
# tragaba y el tricomponente salia vacio, que es justo lo que se veia en la UI
# tras migrar a NPY: mono si, tri no.

FACTOR_NPY = 1e-8   # lleva la senal del banco (~100) al orden de numpy/complex


def test_f_invariancia_de_escala_3comp():
    """La misma senal en otras unidades debe dar el mismo T2 y el mismo R2."""
    M = medir(señal_ideal())

    grande = ajustar(M)["r3"]
    chica = ajustar(M * FACTOR_NPY, escala=FACTOR_NPY)["r3"]

    assert grande is not None, "el ajuste en cuentas 16-bit no convergio"
    assert chica is not None, (
        "el ajuste en unidades fisicas devolvio None: la escala de la senal no "
        "deberia decidir si el modelo corre")

    for k in ("T2_bw", "T2_pw", "T2_bm"):
        assert abs(chica[k] - grande[k]) / grande[k] < 0.01, (
            f"{k} depende de las unidades: {grande[k]:.1f} us en cuentas vs "
            f"{chica[k]:.1f} us en unidades fisicas")
    assert abs(chica["R2"] - grande["R2"]) < 1e-3, (
        f"R2 depende de las unidades: {grande['R2']:.4f} vs {chica['R2']:.4f}")


def test_f2_invariancia_de_escala_2comp_y_amplitudes():
    """El 2-comp tambien, y las amplitudes deben volver en la escala de entrada."""
    M = medir(señal_ideal())

    g = ajustar(M)
    c = ajustar(M * FACTOR_NPY, escala=FACTOR_NPY)
    assert g["r2"] is not None and c["r2"] is not None, "el 2-comp no convergio"

    assert abs(c["r2"]["T2_w"] - g["r2"]["T2_w"]) / g["r2"]["T2_w"] < 0.01, (
        f"T2_w depende de las unidades: {g['r2']['T2_w']:.1f} vs {c['r2']['T2_w']:.1f}")

    # Las amplitudes NO son invariantes: deben salir reescaladas por el factor,
    # o los resultados quedarian en unidades normalizadas sin sentido fisico.
    esperada = g["r3"]["S_bw"] * FACTOR_NPY
    assert abs(c["r3"]["S_bw"] - esperada) / esperada < 0.05, (
        f"S_bw no volvio a la escala de entrada: se esperaba ~{esperada:.3e}, "
        f"salio {c['r3']['S_bw']:.3e}")

    # Las fracciones son cocientes: invariantes por construccion.
    assert abs(c["r3"]["frac_bw"] - g["r3"]["frac_bw"]) < 0.01, (
        "la fraccion de agua ligada depende de las unidades")


# ══════════════════════════════════════════════════════════════════════════════
# G. Desviaciones estandar — o son una medida, o no se reportan
# ══════════════════════════════════════════════════════════════════════════════
#
# Cov(θ) = H⁻¹ solo vale si H es definida positiva. Cuando un parametro queda en
# un tope, o no esta determinado por los datos, H deja de serlo y la
# incertidumbre NO EXISTE — no es que sea grande, es que no esta definida.
#
# El codigo lo tapaba: regularizaba con `scale·1e-6·I` y, si eso fallaba,
# pseudoinversa + abs() sobre varianzas negativas. Ambas fabrican. Como el ridge
# es el mismo para todos los parametros, la cov quedaba dominada por el y salian
# desviaciones CASI IDENTICAS para T2 de escalas completamente distintas. Medido
# sobre sujeto real: T2* de 0.471, 7.397 y 45.000 ms los tres con ±0.032 ms, con
# autovalores [-4.3e-13, 3.7e-12, 4.5e-09, 1.2, 1.8, 30.0] (rango 3 de 6).
#
# Un ± de aspecto fino sobre un valor que es una pared es peor que no dar nada:
# le da autoridad a un numero que no la tiene.


def _stds_t2(r):
    """Las tres desviaciones de T2, en us, tal como salen del ajuste."""
    return [r['T2_bw_std'], r['T2_pw_std'], r['T2_bm_std']]


def test_g_hessiana_no_definida_positiva_no_inventa_std():
    """
    Escenario B (S_bw = 0): el parametro no esta determinado y su T2 tampoco.
    Sea cual sea el metodo, no puede salir un ± para lo que esta en un tope.
    """
    out = ajustar(medir(señal_ideal(dict(VERDAD, S_bw=0.0))))
    r3 = out['r3']
    assert r3 is not None

    en_tope = {t.split('@')[0] for t in r3['params_en_tope']}
    assert en_tope, 'el escenario deberia dejar algun parametro en el tope'

    for nombre in en_tope:
        assert r3.get(f'{nombre}_std') is None, (
            f'{nombre} esta pegado a un limite —su valor es la pared, no una '
            f'medida— y aun asi se reporto ±{r3[f"{nombre}_std"]}')


def test_g2_las_std_no_pueden_salir_todas_iguales():
    """
    Detecta el artefacto directamente, y sobre el escenario DEGENERADO — que es
    donde aparecia. Sobre el caso sano esta comprobacion no prueba nada: alli la
    Hessiana esta bien condicionada y las std salen distintas de todos modos
    (verificado: con el codigo defectuoso este test pasaba igual).

    T2_bw (~0.3 ms), T2_pw (~6 ms) y T2_bm (~60 ms) viven en escalas que
    difieren en dos ordenes de magnitud. Que las tres compartan la MISMA
    desviacion absoluta no es precision: es la firma de una covarianza dominada
    por el termino de regularizacion, igual para todos los parametros.

    Se acepta cualquiera de las dos salidas honestas: que no se reporte ± donde
    no se puede medir, o que se reporten y sean distintas entre si.
    """
    out = ajustar(medir(señal_ideal(dict(VERDAD, S_bw=0.0))))
    r3 = out['r3']
    assert r3 is not None

    stds = [s for s in _stds_t2(r3) if s is not None]
    if len(stds) < 2:
        return  # se reconocio como no medible: es la otra salida valida

    peor, mejor = max(stds), min(stds)
    assert peor / max(mejor, 1e-30) > 1.05, (
        f'las std de T2 salieron practicamente iguales ({stds}) pese a vivir en '
        f'escalas muy distintas: eso es una covarianza dominada por la '
        f'regularizacion, no una incertidumbre medida')


def test_g3_caso_sano_si_reporta_std_y_son_razonables():
    """
    La guarda no puede pasarse de celosa: en el caso bien condicionado tiene que
    seguir habiendo ±, y con un tamaño creible (no cero, no mayor que el propio
    valor).
    """
    r3 = ajustar(medir(señal_ideal()))['r3']
    assert r3 is not None
    assert not r3['params_en_tope'], (
        f'el caso sano no deberia tener topes: {r3["params_en_tope"]}')

    for nombre in ('T2_bw', 'T2_pw'):
        std = r3.get(f'{nombre}_std')
        assert std is not None, f'{nombre} sin ± en el caso sano'
        assert std > 0, f'{nombre} con ± = {std}'
        assert std < r3[nombre], (
            f'{nombre} = {r3[nombre]:.0f} us con ± = {std:.0f} us: una '
            f'incertidumbre mayor que el valor no acota nada')


# Dispersion REAL de cada T2, medida ajustando el escenario sano sobre 40
# realizaciones de ruido independientes. Eso ES la incertidumbre del metodo, asi
# que un +- que no se le parezca ni de lejos no describe nada.
#
# Se deja fijo en vez de recalcularlo: son 40 ajustes completos, demasiado lento
# para un test. Reproducible cambiando la semilla de medir() de 0 a 39.
DISPERSION_REAL_US = {'T2_bw': 46.9, 'T2_pw': 4363.9, 'T2_bm': 15392.5}


def test_g4_la_magnitud_de_la_std_tiene_que_ser_creible():
    """
    Guarda contra el +- fisicamente absurdo, no solo contra el inconsistente.

    Esto existe porque el test anterior NO cazo una regresion real: al normalizar
    la señal a magnitud unidad, las amplitudes pasaron a valer ~1 mientras los T2
    seguian en us (~1e4). Con esa mezcla la Hessiana queda tan mal escalada que
    su inversa numerica no vale nada, y devolvia +-1.6e-08 us para un T2 de 65 ms
    cuya dispersion real es +-15000 us: doce ordenes de magnitud de diferencia,
    presentados como precision. Ningun test lo veia porque solo se comprobaba que
    la std fuera menor que el valor, cosa que un numero absurdamente pequeño
    cumple de sobra.

    La banda es deliberadamente ancha (factor 20 a cada lado): la aproximacion
    asintotica de la Hessiana no tiene por que clavar la dispersion empirica en
    un problema de 6 parametros con 12 puntos. Lo que tiene que hacer es no
    equivocarse por ordenes de magnitud.
    """
    r3 = ajustar(medir(señal_ideal()))['r3']
    assert r3 is not None

    for nombre, real in DISPERSION_REAL_US.items():
        std = r3.get(f'{nombre}_std')
        if std is None:
            continue  # reportado como no medible: honesto, no hay nada que juzgar
        assert real / 20.0 <= std <= real * 20.0, (
            f'{nombre}: se reporto ±{std:.3g} us cuando la dispersion real del '
            f'metodo es ±{real:.3g} us (factor {std/real:.2g}). Un ± que no se '
            f'parece a la incertidumbre real no informa, desinforma')


# ══════════════════════════════════════════════════════════════════════════════
def _informe():
    """Modo manual: imprime una tabla comparando los cinco escenarios."""
    sys.stdout.reconfigure(encoding="utf-8")
    import contextlib
    import io as _io

    escenarios = [
        ("A. sano", señal_ideal(), 1, False),
        ("B. sin agua ligada", señal_ideal(dict(VERDAD, S_bw=0.0)), 1, False),
        ("C. escalado por eco", señal_ideal(), 1, True),
        ("D. RSS 20 canales", señal_ideal(), 20, False),
        ("E. eco 20us caido", None, 1, False),
    ]
    print(f"\nVerdad: T2_bw={VERDAD['T2_bw']/1000:.3f} ms  "
          f"T2_pw={VERDAD['T2_pw']/1000:.2f} ms\n")
    print(f"{'escenario':<22}{'N ef':>6}{'T2_bw':>9}{'T2_pw':>9}{'R2':>8}"
          f"{'fiable':>8}  {'recomendado':<12} topes")
    for nombre, nu, ncan, aplanar in escenarios:
        if nu is None:
            nu = señal_ideal().copy()
            nu[0] *= 0.70
        M = medir(nu, ncan)
        if aplanar:
            M = M * np.clip(M.max() / M, 1.0, 8.0)
        with contextlib.redirect_stdout(_io.StringIO()):
            out = ajustar(M, ncan)
        r3, r2 = out["r3"], out["r2"]
        if not r3:
            print(f"{nombre:<22}  NO CONVERGIO")
            continue
        rec = "2-Comp" if (r2 and r2["aicc"] < r3["aicc"]) else "3-Comp"
        topes = ",".join(t.split("@")[0] for t in r3["params_en_tope"]) or "—"
        print(f"{nombre:<22}{out['n_ef']:>6.2f}{r3['T2_bw']/1000:>9.3f}"
              f"{r3['T2_pw']/1000:>9.2f}{r3['R2']:>8.4f}"
              f"{str(r3['fiable']):>8}  {rec:<12} {topes}")


if __name__ == "__main__":
    _informe()
