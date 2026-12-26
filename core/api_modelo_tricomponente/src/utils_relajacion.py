import numpy as np
from t2_julia import T2EngineError, evaluate
from typing import Optional, Dict
from scipy.stats import pearsonr, spearmanr
from scipy.special import i0e, i1e, gammaln
import pandas as pd
import os

from priors import (
    ORIGEN_T2BM_FIJO,
    ORIGEN_T2BM_ROI,
    T2_BM_RANGO_FISIOLOGICO_US,
    MODO_BANDAS_LIBRE,
    priors_efectivos,
)


# =============================================================================
# FUNCIONES MATEMÁTICAS PARA MODELO DE SEÑAL RICIAN EN MRI
# =============================================================================
#
# Contexto físico (hueso cortical UTE-MRI):
#   En imágenes de magnitud MRI, el ruido gaussiano complejo (canales R/I) se
#   transforma en ruido Rician al calcular |S_compleja|. Esto introduce un
#   sesgo positivo, especialmente crítico para tejidos con T2* ultra-corto
#   (hueso cortical: T2* ~ 0.1-1.0 ms) donde la señal decae rápidamente
#   hacia el piso de ruido ≈ σ·√(π/2).
#
#   Modelo de dos pools para hueso cortical:
#     - Agua ligada (bound water, colágeno): T2* ~ 0.05-0.5 ms  → componente corta
#     - Agua de poro (pore water):           T2* ~ 1-10 ms      → componente larga
#
# Unidades:
#   Todas las funciones esperan TE en microsegundos (µs).
#   Los parámetros T2 resultantes están en µs; para convertir a ms dividir /1000.
# =============================================================================


def rician_mean(signal, sigma):
    """
    Valor esperado (media) de la distribución Rician.

    Derivación:
      Para señal determinista ν y ruido gaussiano σ en canales R/I,
      la magnitud M = |ν + n_R + j·n_I| sigue distribución Rice(ν, σ).

      E[M] = σ·√(π/2)·exp(-x)·[(1+2x)·I₀(x) + 2x·I₁(x)]

      donde x = ν²/(4σ²).  Usando Bessel escaladas i0e(x)=I₀(x)·e^(-x)
      e i1e(x)=I₁(x)·e^(-x) para evitar overflow numérico:

      E[M] = σ·√(π/2)·[(1 + ν²/(2σ²))·i0e(x) + (ν²/(2σ²))·i1e(x)]

    Referencia: Gudbjartsson & Patz, MRM 1995; Henkelman, Med Phys 1985.

    Args:
        signal: Señal determinista ν (array), unidades arbitrarias.
        sigma:  Desviación estándar del ruido gaussiano por canal.

    Returns:
        E[M]: Media de la magnitud Rician (mismo shape que signal).
    """
    sigma = np.asarray(sigma)
    signal = np.asarray(signal)
    # Protección contra σ=0 (evitar NaN/Inf en la división)
    sigma_safe = np.where(sigma <= 0, np.finfo(float).eps, sigma)
    # x = ν²/(4σ²)  — argumento de las funciones de Bessel
    x = (signal**2) / (4.0 * sigma_safe**2)
    # half_snr_sq = ν²/(2σ²) = 2x  — aparece como factor multiplicativo
    half_snr_sq = (signal**2) / (2.0 * sigma_safe**2)
    return sigma_safe * np.sqrt(np.pi / 2.0) * ((1.0 + half_snr_sq) * i0e(x) + half_snr_sq * i1e(x))

def noncentral_chi_mean(signal, sigma, n_coils):
    """
    Valor esperado de la magnitud tras combinar N canales por suma de cuadrados.

    Cuando la imagen viene de RSS sobre N bobinas, la magnitud NO es Rician:
    sigue una chi no central con 2N grados de libertad. Rician es el caso
    particular N=1. Usar rician_mean sobre imagenes RSS pone el piso de ruido
    en 1.25*sigma cuando en realidad esta en sigma*sqrt(2)*Gamma(N+1/2)/Gamma(N)
    — con 20 canales, 6.3*sigma: cinco veces mas alto. El sesgo cae entero
    sobre los ecos tardios, que son los que fijan T2* largo.

    Derivacion:
      E[M] = sigma*sqrt(pi/2)*L_{1/2}^{(N-1)}(-nu^2/(2 sigma^2))

      con L el polinomio de Laguerre generalizado. Expresado por la funcion
      hipergeometrica confluente de Kummer, que es lo que scipy sabe evaluar:

      E[M] = sigma*sqrt(pi/2) * [Gamma(N+1/2)/(Gamma(3/2)*Gamma(N))]
             * M(-1/2, N, -theta),      theta = nu^2/(2 sigma^2)

    Comprobaciones que cumple por construccion:
      - N=1 devuelve exactamente rician_mean.
      - nu=0 devuelve sigma*sqrt(2)*Gamma(N+1/2)/Gamma(N) (el piso de ruido).
      - nu >> sigma tiende a nu (sin sesgo a SNR alto).

    Referencia: Constantinides et al., MRM 38:852-857 (1997).

    Args:
        signal:  Senal determinista nu (array).
        sigma:   Desviacion estandar del ruido gaussiano POR CANAL.
        n_coils: Numero de canales combinados (N).

    Returns:
        E[M]: Media de la magnitud (mismo shape que signal).
    """
    from scipy.special import hyp1f1

    N = int(n_coils)
    if N < 1:
        raise ValueError(f"n_coils debe ser >= 1, recibido {n_coils}")
    if N == 1:
        return rician_mean(signal, sigma)

    signal = np.asarray(signal, dtype=float)
    sigma = np.asarray(sigma, dtype=float)
    sigma_safe = np.where(sigma <= 0, np.finfo(float).eps, sigma)

    theta = (signal ** 2) / (2.0 * sigma_safe ** 2)

    # Prefactor sqrt(pi/2)*Gamma(N+1/2)/(Gamma(3/2)*Gamma(N)), en logaritmos
    # para no desbordar con N grande.
    log_pref = (0.5 * np.log(np.pi / 2.0)
                + gammaln(N + 0.5) - gammaln(1.5) - gammaln(N))
    pref = np.exp(log_pref)

    # M(-1/2, N, -theta) desborda para theta muy grande. Ahi la magnitud ya no
    # tiene sesgo apreciable y vale la aproximacion por el segundo momento:
    # E[M^2] = nu^2 + 2 N sigma^2 y Var[M] -> sigma^2, luego
    # E[M] ~ sqrt(nu^2 + (2N-1) sigma^2).
    UMBRAL = 500.0
    fuera = theta > UMBRAL

    out = np.empty_like(theta, dtype=float)
    if np.any(~fuera):
        out[~fuera] = (np.broadcast_to(sigma_safe, theta.shape)[~fuera]
                       * pref * hyp1f1(-0.5, N, -theta[~fuera]))
    if np.any(fuera):
        s2 = np.broadcast_to(sigma_safe, theta.shape)[fuera] ** 2
        out[fuera] = np.sqrt(np.broadcast_to(signal, theta.shape)[fuera] ** 2
                             + (2 * N - 1) * s2)
    return out


def comprobar_decaimiento(TE, M, sigma=None, tol_rel=0.03, delta_f=82.0):
    """
    Comprueba que la serie decaiga DONDE FISICAMENTE TIENE QUE DECAER.

    CUIDADO — el modelo con chemical shift NO es monotono:

        | S_agua(TE) + S_medula(TE) * e^(j 2 pi df TE) |

    La grasa entra y sale de fase con periodo 1/df, que a 82 Hz son 12.2 ms.
    En el rango de TE del estudio (hasta 25 ms) eso da dos ciclos completos, y
    la magnitud PUEDE SUBIR de verdad cuando la grasa vuelve a fase. Una
    comprobacion ingenua de monotonia marca esas subidas como error y da falsos
    positivos sobre datos perfectamente sanos (comprobado: marcaba los
    escenarios sano y RSS del banco virtual).

    Por eso solo se comprueba la zona donde la fase NO puede causar una subida:
    TE por debajo de 1/(8*df), donde cos(phi) > 0.92 y el termino de medula es
    practicamente constante. A 82 Hz son los primeros 1.5 ms.

    Una subida AHI si es imposible fisicamente, y apunta a:
      - El eco mas corto pierde senal (retardos de gradiente, ringdown de RF,
        errores de trayectoria — todos peores en el TE mas corto de una UTE).
      - Cada eco es una adquisicion independiente y hay movimiento o cambio de
        ganancia entre ellas.
      - echo_scale_factor u otra normalizacion por eco (ver runbook).

    Detecta un caso que ni la deteccion de topes ni el R2 ven. Comprobado en
    banco virtual: con el primer eco caido un 30%, T2_bw sale al DOBLE de su
    valor real, con R2 = 0.955 y sin ningun parametro en tope.

    Esto detecta un caso que ni la deteccion de topes ni el R2 ven. Comprobado
    en banco virtual: con el primer eco caido un 30%, T2_bw sale al DOBLE de su
    valor real, con R2 = 0.955 y sin ningun parametro en tope. Es decir, el
    resultado parece perfectamente sano y esta mal por un factor 2.

    Causas tipicas de una subida al principio:
      - El eco mas corto pierde senal (retardos de gradiente, ringdown de RF,
        errores de trayectoria — todos peores en el TE mas corto de una UTE).
      - Cada eco es una adquisicion independiente y hay movimiento o cambio de
        ganancia entre ellas.
      - echo_scale_factor u otra normalizacion por eco (ver runbook).

    Args:
        TE:      Tiempos de eco (us), no necesariamente ordenados.
        M:       Magnitud medida.
        sigma:   Ruido, para no marcar subidas compatibles con el ruido.
        tol_rel: Subida minima, en fraccion del valor, para considerarla real.

    Returns:
        dict con 'monotona' (bool), 'subidas' (lista de dicts) y 'aviso' (str).
    """
    subidas = evaluate("decay", te=TE, y=M, sigma=sigma, threshold=tol_rel, hz=delta_f)["rises"]
    if not subidas:
        return {'monotona': True, 'subidas': [], 'aviso': ''}

    peor = max(subidas, key=lambda d: d['subida_rel'])
    aviso = (f"La senal SUBE entre TE={peor['te_desde']:.0f} y "
             f"TE={peor['te_hasta']:.0f} us (+{100*peor['subida_rel']:.1f}%). "
             f"Un decaimiento T2* debe ser monotono decreciente: estos datos no "
             f"son un decaimiento y los T2* ajustados NO son fiables"
             + (f" ({len(subidas)} subidas en total)." if len(subidas) > 1 else "."))
    return {'monotona': False, 'subidas': subidas, 'aviso': aviso}


def calcular_aic_bic(rss, n_puntos, n_params):
    """
    AIC y BIC para comparar modelos anidados con distinto numero de parametros.

    Un R2 alto NO justifica anadir componentes: R2 siempre sube al meter mas
    parametros libres. AIC y BIC penalizan esa libertad, asi que responden la
    pregunta correcta — si el ajuste mejora LO SUFICIENTE para pagar el
    parametro extra.

    Bajo error gaussiano y con sigma estimada de los propios residuos:

        AIC = 2k + n*ln(RSS/n)
        BIC = k*ln(n) + n*ln(RSS/n)

    Menor es mejor. Con n pequeno (12 ecos) conviene ademas el AIC corregido:

        AICc = AIC + 2k(k+1)/(n-k-1)

    Regla practica habitual sobre la diferencia entre dos modelos:
      dAIC < 2      -> indistinguibles
      2 <= dAIC < 7 -> evidencia moderada a favor del menor
      dAIC >= 10    -> evidencia fuerte

    Args:
        rss:      Suma de residuos al cuadrado del ajuste.
        n_puntos: Numero de observaciones (ecos).
        n_params: Numero de parametros libres del modelo.

    Returns:
        dict con 'aic', 'bic', 'aicc' (aicc es None si n <= k+1).
    """
    n = int(n_puntos)
    k = int(n_params)
    rss = float(rss)
    if n <= 0 or rss <= 0:
        return {'aic': None, 'bic': None, 'aicc': None}

    return evaluate("ic", rss=rss, n=n, k=k)


def comparar_modelos_ic(resultados, etiquetas=None):
    """
    Ordena modelos por AICc (o AIC) y devuelve el veredicto.

    `resultados` es un dict {nombre: dict_con_aic_bic_aicc}. Devuelve el nombre
    del mejor, las diferencias respecto a el, y una lectura en texto.
    """
    validos = {
        k: v for k, v in resultados.items()
        if v and (v.get('aicc') is not None or v.get('aic') is not None)
    }
    if not validos:
        return {'mejor': None, 'delta': {}, 'veredicto': 'sin datos suficientes'}

    def _crit(v):
        return v.get('aicc') if v.get('aicc') is not None else v.get('aic')

    nombres = list(validos)
    def _k(nombre):
        return validos[nombre].get('n_params', 99)
    stats = evaluate("compare", scores=[_crit(validos[n]) for n in nombres],
                     counts=[_k(n) for n in nombres])
    mejor = nombres[stats["best"] - 1]
    delta = dict(zip(nombres, stats["delta"]))
    empatados = [nombres[i-1] for i in stats["tied"]]
    recomendado = nombres[stats["recommended"] - 1]
    otros = [d for k, d in delta.items() if k != mejor]
    peor_delta = min(otros) if otros else float('inf')

    if len(empatados) > 1:
        veredicto = (f"Modelos INDISTINGUIBLES (dAICc < 2). Por parsimonia se "
                     f"recomienda '{recomendado}' ({_k(recomendado)} parametros).")
    elif peor_delta < 7:
        veredicto = f"'{mejor}' mejor con evidencia moderada (dAICc={peor_delta:.1f})."
    else:
        veredicto = f"'{mejor}' mejor con evidencia fuerte (dAICc={peor_delta:.1f})."

    return {'mejor': mejor, 'recomendado': recomendado, 'empatados': empatados,
            'delta': delta, 'veredicto': veredicto}


def detectar_topes(params, bounds, nombres, tol_rel=0.02):
    """
    Detecta parametros pegados a un limite del espacio de busqueda.

    Un ajuste que choca contra la pared no ha convergido a un optimo: ha
    convergido al borde de lo que se le dejo explorar. El valor devuelto NO es
    una medida, es el limite que puso el programador. Sin este chequeo se
    reporta como convergido, con R2 alto y desviacion estandar, y el fallo pasa
    inadvertido — que es exactamente lo que ocurrio con T2_bw en 1 ms, T2_pw en
    3 y en 20 ms, y T2_bm en 30 ms.

    La tolerancia es relativa al RANGO del parametro, no a su valor, para que
    sea independiente de la escala (T2_bw vive en cientos de us y T2_bm en
    decenas de miles).

    ESCALA LOGARITMICA CUANDO EL RANGO ABARCA DECADAS
    -------------------------------------------------
    Medir la cercania al borde como fraccion del rango LINEAL se rompe en cuanto
    los dos limites se separan varios ordenes de magnitud. Caso real, medido:
    el mono-exponencial acota T2 en [30, 500000] us, asi que el 2 % del rango son
    9999 us y **cualquier T2 por debajo de 10 ms se marcaba pegado al minimo**.
    Sobre 12 ajustes corticales sinteticos con T2* verdadero de 400 us, el ajuste
    recuperaba 398-403 us —perfecto— y los 12 salian marcados.

    Un aviso que salta el 100 % de las veces en tejido sano no avisa de nada:
    entrena a ignorarlo, y entonces tampoco avisa cuando el tope es real. Es la
    forma habitual de matar una alarma util, y aqui habria matado justo la que se
    acababa de encender.

    La cercania se juzga por tanto en LOGARITMO cuando los dos limites son
    positivos y el rango abarca al menos una decada. Para un parametro que vive
    en escala multiplicativa —un T2* de 400 us y otro de 4000 us se parecen tan
    poco como 4 ms y 40 ms— es la unica pregunta con sentido: "que fraccion de
    las decadas disponibles queda entre el valor y el borde".

    Se mantiene la escala LINEAL cuando algun limite es <= 0 (las amplitudes
    tienen suelo en 0, donde no hay logaritmo) o cuando el rango es estrecho, que
    es donde la regla lineal siempre funciono bien.

    Args:
        params:  Valores ajustados, en el mismo orden que bounds.
        bounds:  Lista de (min, max).
        nombres: Nombre de cada parametro, para el informe.
        tol_rel: Fraccion del rango que cuenta como "pegado". 0.02 = 2%.

    Returns:
        Lista de descripciones, vacia si ningun parametro toca un limite.
        Ej: ['T2_bw@max(1000)', 'T2_bm@min(30000)']
    """
    #: A partir de cuantas veces hi/lo se pasa a juzgar en logaritmo. Una decada
    #: es el punto donde la regla lineal empieza a decir cosas raras: por debajo,
    #: las dos escalas dan practicamente lo mismo.
    RATIO_LOG = 10.0

    topes = []
    for valor, (lo, hi), nombre in zip(params, bounds, nombres):
        lo, hi, valor = float(lo), float(hi), float(valor)
        if hi - lo <= 0 or not np.isfinite(valor):
            continue

        if lo > 0 and hi / lo >= RATIO_LOG:
            # Escala multiplicativa: se compara en decadas.
            v = max(valor, lo)          # el optimizador puede devolver el borde justo
            d_lo = np.log(v / lo)
            d_hi = np.log(hi / v)
            margen = tol_rel * np.log(hi / lo)
        else:
            d_lo = abs(valor - lo)
            d_hi = abs(valor - hi)
            margen = tol_rel * (hi - lo)

        if d_lo <= margen:
            topes.append(f"{nombre}@min({lo:g})")
        elif d_hi <= margen:
            topes.append(f"{nombre}@max({hi:g})")
    return topes


def logpdf_noncentral_chi(M, s, sigma, n_coils):
    """
    Log-PDF de la magnitud tras combinar N canales por suma de cuadrados.

    PDF de la chi no central con 2N grados de libertad:

      p(M|nu,sigma) = (nu/sigma^2) * (M/nu)^N * exp(-(M^2+nu^2)/(2 sigma^2))
                      * I_{N-1}(M*nu/sigma^2)

    En logaritmos, y con la Bessel escalada ive(v,z)=I_v(z)*e^(-z) para no
    desbordar cuando el argumento es grande:

      log p = N*log(M) - (N-1)*log(nu) - 2*log(sigma)
              - (M^2+nu^2)/(2 sigma^2) + log(ive(N-1, z)) + z,   z = M*nu/sigma^2

    Para N=1 se reduce exactamente a logpdf_rician.

    Args:
        M:       Magnitud medida (array, M >= 0).
        s:       Senal determinista nu.
        sigma:   Ruido gaussiano por canal.
        n_coils: Numero de canales combinados.

    Returns:
        Array con log p(M_i|s_i, sigma).
    """
    from scipy.special import ive

    N = float(n_coils)
    if N < 1.5:
        return logpdf_rician(M, s, sigma)

    M = np.asarray(M, dtype=float)
    s = np.asarray(s, dtype=float)
    sigma = np.asarray(sigma, dtype=float)
    eps = np.finfo(float).eps
    sigma_safe = np.where(sigma <= 0, eps, sigma)
    M_safe = np.where(M <= 0, eps, M)
    s_safe = np.where(s <= 0, eps, s)

    z = (M_safe * s_safe) / (sigma_safe ** 2)
    log_ive = np.log(np.maximum(ive(N - 1.0, z), eps))

    return (N * np.log(M_safe)
            - (N - 1.0) * np.log(s_safe)
            - 2.0 * np.log(sigma_safe)
            - (M_safe ** 2 + s_safe ** 2) / (2.0 * sigma_safe ** 2)
            + log_ive + z)


def logpdf_magnitud(M, s, sigma, n_coils=1):
    """Despacho: logpdf_rician (N=1) o logpdf_noncentral_chi (N>1)."""
    if n_coils is None or float(n_coils) < 1.5:
        return logpdf_rician(M, s, sigma)
    return logpdf_noncentral_chi(M, s, sigma, n_coils)


def estimar_ruido_desde_fondo(media_fondo, std_fondo, n_forzado=None):
    """
    Deduce sigma y los grados de libertad efectivos desde la ROI de fondo.

    La idea: en el fondo no hay senal, asi que la magnitud sigue una chi
    (central) con 2N grados de libertad. Sus dos primeros momentos son

        media = sigma*sqrt(2)*g(N),      g(N) = Gamma(N+1/2)/Gamma(N)
        std   = sigma*sqrt(2N - 2 g(N)^2)

    y el COCIENTE media/std no depende de sigma, solo de N:

        r(N) = g(N)/sqrt(N - g(N)^2)

    r es monotona creciente (r=1.91 para N=1, r=8.86 para N=20), asi que se
    invierte y se despeja N. Con N ya conocido, sigma sale de la media.

    Esto evita tener que propagar el metodo de reconstruccion hasta el ajuste:
    los propios datos dicen que modelo de ruido tienen. Sirve igual para SENSE
    (dara N~1), para RSS (dara N~n_canales) y para CS, donde no hay una formula
    teorica y el N efectivo es justamente lo que se quiere medir.

    Limitaciones que conviene tener presentes:
      - Supone que la ROI de fondo es ruido puro. En radial hay artefactos de
        estria que pueden contaminarla; conviene elegirla lejos del objeto.
      - En CS la TV suaviza el fondo (que es liso) mas que el tejido, asi que
        el N efectivo medido ahi puede no describir el ruido dentro del hueso.
        Es una estimacion, no una garantia.

    Args:
        media_fondo: Media de la magnitud en la ROI de fondo.
        std_fondo:   Desviacion estandar en la misma ROI.
        n_forzado:   Si se da, NO se despeja N del cociente del fondo: se impone
            este N por la FÍSICA de la reconstrucción y la σ sale de la MEDIA
            del fondo. Uso previsto: cs/sense combinan canales LINEALMENTE →
            la magnitud del ruido es Rician (N=1) por construcción, y el TV del
            CS aplana el fondo de un modo que el cociente media/std confunde
            con grados de libertad extra (2026-08-14: un CS dio "chi 18 gdl"
            con r=5.7 que la recon no tiene; el propio recon declara
            noise_model='rician' para la rama lineal). Resolver N desde el
            fondo sólo es legítimo cuando la combinación es no lineal (RSS)
            o genuinamente desconocida.

    Returns:
        (sigma, N_efectivo). N_efectivo es continuo, no entero.
    """

    media_fondo = float(media_fondo)
    std_fondo = float(std_fondo)
    if not (np.isfinite(media_fondo) and np.isfinite(std_fondo)):
        raise ValueError("media_fondo y std_fondo deben ser finitos")
    if media_fondo <= 0 or std_fondo <= 0:
        raise ValueError(f"ROI de fondo invalida: media={media_fondo}, std={std_fondo}")

    data = evaluate("noise", mean=float(media_fondo), std=float(std_fondo), fixed=n_forzado)
    return data["sigma"], data["coils"]


def media_magnitud(signal, sigma, n_coils=1):
    """
    Media de la magnitud segun los grados de libertad efectivos.

    Despacha a rician_mean (N=1, imagen de un canal o combinada linealmente)
    o a noncentral_chi_mean (N>1, combinada por suma de cuadrados). Es el punto
    unico por el que deberian pasar todos los modelos de ajuste, para que
    cambiar de reconstruccion no obligue a tocar cada funcion de coste.
    """
    if n_coils is None or float(n_coils) < 1.5:
        return rician_mean(signal, sigma)
    return noncentral_chi_mean(signal, sigma, n_coils)


def modelo_sqrt_ruido(TE, S0, T2s, sigma):
    """
    Modelo mono-exponencial con corrección Rician.

    Señal determinista: s(TE) = S₀·exp(-TE/T2*)
    Predicción:         E[M(TE)] = rician_mean(s(TE), σ)

    Aplica para tejidos con un solo pool de protones dominante
    (ej. médula ósea, músculo, grasa subcutánea).

    Args:
        TE:    Tiempos de eco (µs).
        S0:    Amplitud inicial (u.a.).
        T2s:   Tiempo de relajación transversal T2* (µs).
        sigma: Ruido gaussiano por canal (u.a.).
    """
    signal = S0 * np.exp(-TE / T2s)
    return rician_mean(signal, sigma)



def logpdf_rician(M, s, sigma):
    """
    Log-PDF de la distribución Rician para magnitud M, señal ν=s y ruido σ.

    Derivación:
      PDF Rice: p(M|ν,σ) = (M/σ²)·exp(-(M²+ν²)/(2σ²))·I₀(Mν/σ²)

      log p = log(M) - 2·log(σ) - (M²+ν²)/(2σ²) + log(I₀(Mν/σ²))

      Para estabilidad numérica con argumentos grandes de I₀:
        log(I₀(z)) = log(i0e(z)) + z     (pues i0e(z) = I₀(z)·e^(-z))

    Usada en la función de costo NLL (Negative Log-Likelihood) para
    estimación MLE de parámetros {S₀, T2*, σ}.

    Args:
        M:     Magnitud medida (array, M ≥ 0).
        s:     Señal determinista ν evaluada en cada TE (array).
        sigma: Desviación estándar del ruido por canal (escalar o array).

    Returns:
        Array con log p(Mᵢ|sᵢ, σ) para cada punto.
    """
    M = np.asarray(M)
    s = np.asarray(s)
    sigma = np.asarray(sigma)
    eps = np.finfo(float).eps
    sigma_safe = np.where(sigma <= 0, eps, sigma)
    M_safe = np.where(M <= 0, eps, M)
    # Argumento de la Bessel: z = M·ν/σ²
    x = (M_safe * s) / (sigma_safe**2)
    # log(I₀(z)) = log(i0e(z)) + z   — estable para z >> 1
    logI0 = np.log(i0e(x)) + x
    return np.log(M_safe) - 2.0 * np.log(sigma_safe) - (M_safe**2 + s**2) / (2.0 * sigma_safe**2) + logI0

def calcular_r2_y_correlaciones(y_real, y_pred):
    """
    Calcula métricas de bondad de ajuste entre datos experimentales y predicción.

    Métricas:
      - R² (coeficiente de determinación): 1 - SS_res/SS_tot.
        Mide varianza explicada. R² > 0.95 indica excelente ajuste.
        Nota: R² puede ser negativo si el modelo es peor que la media.
      - Pearson r: correlación lineal entre y_real e y_pred.
      - Spearman ρ: correlación de rangos (robusta a no-linealidades).
    """
    # Verificar que los datos son válidos
    if len(y_real) != len(y_pred):
        return {'R2': 0.0, 'pearson_r': 0.0, 'pearson_p': 1.0, 
                'spearman_r': 0.0, 'spearman_p': 1.0}
    
    # Verificar que no hay NaN o infinitos
    if np.any(np.isnan(y_real)) or np.any(np.isnan(y_pred)):
        return {'R2': 0.0, 'pearson_r': 0.0, 'pearson_p': 1.0, 
                'spearman_r': 0.0, 'spearman_p': 1.0}
    if np.any(np.isinf(y_real)) or np.any(np.isinf(y_pred)):
        return {'R2': 0.0, 'pearson_r': 0.0, 'pearson_p': 1.0, 
                'spearman_r': 0.0, 'spearman_p': 1.0}
    
    # Calcular R² (coeficiente de determinación)
    ss_res = np.sum((y_real - y_pred) ** 2)
    ss_tot = np.sum((y_real - np.mean(y_real)) ** 2)
    
    if ss_tot == 0:
        r2 = 0.0
    else:
        r2 = 1 - (ss_res / ss_tot)
    
    # Calcular correlación de Pearson
    try:
        pearson_r, pearson_p = pearsonr(y_real, y_pred)
        if np.isnan(pearson_r):
            pearson_r, pearson_p = 0.0, 1.0
    except:
        pearson_r, pearson_p = 0.0, 1.0
    
    # Calcular correlación de Spearman
    try:
        spearman_r, spearman_p = spearmanr(y_real, y_pred)
        if np.isnan(spearman_r):
            spearman_r, spearman_p = 0.0, 1.0
    except:
        spearman_r, spearman_p = 0.0, 1.0
    
    return {
        'R2': float(r2),
        'pearson_r': float(pearson_r),
        'pearson_p': float(pearson_p),
        'spearman_r': float(spearman_r),
        'spearman_p': float(spearman_p)
    }

# --- Funciones de Análisis y Gráficos ---

def cargar_datos(self, archivo_datos) -> None:
    """
    Carga datos desde archivo Excel o DataFrame.

    Columnas requeridas:
      - 'TE': Tiempos de eco en microsegundos (µs).
      - 'Promedio': Señal media de magnitud en la ROI del tejido.
      - 'Desviación Estándar' (o 'STD Tejido', 'Desviacion_Std'):
        Variabilidad intra-ROI. Usada para barras de error.

    Columnas opcionales:
      - 'STD Ruido': σ del ruido de fondo (de una ROI en aire/fondo).
        Si está disponible, se usa como estimación directa de σ para el
        modelo Rician. Más confiable que estimar σ indirectamente.
      - 'SNR': Si no existe, se calcula como 20·log₁₀(Señal/Ruido) [dB].
      - 'Promedio Medula': Señal de ROI de médula (referencia T2 largo).
    """
    if isinstance(archivo_datos, pd.DataFrame):
        self.datos_originales = archivo_datos.copy()
        self.archivo_datos = "DataFrame_Memoria"
    else:
        self.datos_originales = pd.read_excel(archivo_datos)
        self.archivo_datos = archivo_datos
    
    if 'Desviación Estándar' not in self.datos_originales.columns:
        if 'STD Tejido' in self.datos_originales.columns:
            self.datos_originales['Desviación Estándar'] = self.datos_originales['STD Tejido']
        elif 'Desviacion_Std' in self.datos_originales.columns:
            self.datos_originales['Desviación Estándar'] = self.datos_originales['Desviacion_Std']
        else:
            raise ValueError(
                "❌ Error Crítico: No se encontró la columna de 'Desviación Estándar'.\n"
                "   El modelo Rician requiere este valor para estimar el ruido correctamente.\n"
                "   Asegúrese de que el Excel tenga una columna llamada 'Desviación Estándar', 'STD Tejido' o 'Desviacion_Std'."
            )
    
    if 'SNR' not in self.datos_originales.columns:
        # Calcular SNR en dB si no existe o forzar recálculo correcto
        # SNR (dB) = 20 * log10(Signal / Noise)
        signal = self.datos_originales['Promedio']
        
        # Determinar fuente de ruido (Prioridad: STD Ruido > Desviación Estándar)
        if 'STD Ruido' in self.datos_originales.columns:
            noise = self.datos_originales['STD Ruido']
            print("   ℹ️ Usando 'STD Ruido' para cálculo de SNR (dB).")
        else:
            noise = self.datos_originales['Desviación Estándar']
            print("   ℹ️ Usando 'Desviación Estándar' para cálculo de SNR (dB) - STD Ruido no disponible.")

        # Evitar división por cero
        noise_safe = noise.replace(0, 1e-10)
        
        # Calcular ratio lineal
        snr_linear = signal / noise_safe
        
        # Convertir a dB (20 * log10)
        self.datos_originales['SNR'] = 20 * np.log10(snr_linear + 1e-10)
        print("   ✅ SNR calculado en dB (20*log10(Señal/Ruido))")

def interpretar_resultados_clinicos(self, resultados_modelos: Dict) -> None:
    """Proporciona interpretación clínica específica para los modelos ajustados"""
    # Filtrar modelos MLE si mostrar_mle=False
    mostrar_mle = getattr(self, 'mostrar_mle', True)
    if not mostrar_mle:
        resultados_modelos = {k: v for k, v in resultados_modelos.items() if 'MLE' not in k}
    
    print(f"\n🩺 INTERPRETACIÓN CLÍNICA:")
    
    if 'Mono' in resultados_modelos:
        mono = resultados_modelos['Mono']
        tejido = getattr(self, 'tipo_tejido', 'Tejido').capitalize()
        print(f"\n📋 Modelo Mono-exponencial (LS Rician) - {tejido}:")
        print(f"   • T2* = {mono['T2']/1000.0:.2f} ms")
        print(f"   • R² = {mono['R2']:.4f}")
        
        if mono['R2'] > 0.95: print(f"   ✅ Excelente ajuste mono-exponencial (LS)")
        elif mono['R2'] > 0.90: print(f"   🟢 Muy buen ajuste mono-exponencial (LS)")
        else: print(f"   🟡 Ajuste mono-exponencial (LS) aceptable")

    if 'MLE-Mono' in resultados_modelos:
        mle_mono = resultados_modelos['MLE-Mono']
        tejido = getattr(self, 'tipo_tejido', 'Tejido').capitalize()
        print(f"\n📋 Modelo Mono-exponencial (MLE Rician) - {tejido}:")
        print(f"   • T2* = {mle_mono['T2']/1000.0:.2f} ms")
        print(f"   • R² = {mle_mono['R2']:.4f}")
        
        if mle_mono['R2'] > 0.95: print(f"   ✅ Excelente ajuste mono-exponencial (MLE)")
        elif mle_mono['R2'] > 0.90: print(f"   🟢 Muy buen ajuste mono-exponencial (MLE)")
        else: print(f"   🟡 Ajuste mono-exponencial (MLE) aceptable")



    if '3-Comp-CS' in resultados_modelos:
        tc = resultados_modelos['3-Comp-CS']
        print(f"\n📋 Modelo 3-Componentes + Chemical Shift (LSQ):")
        print(f"   • T2* BW (bound water) = {tc['T2_bw']/1000.0:.4f} ms ({tc['frac_bw']:.1f}% cortical)")
        print(f"   • T2* PW (pore water)  = {tc['T2_pw']/1000.0:.2f} ms ({tc['frac_pw']:.1f}% cortical)")
        print(f"   • T2* BM (médula, contam.) = {tc['T2_bm']/1000.0:.2f} ms ({tc['frac_bm']:.1f}% total)")
        print(f"   • R² = {tc['R2']:.6f}")
        if tc['R2'] > 0.99: print(f"   ✅ Excelente ajuste 3-componentes (LSQ)")
        elif tc['R2'] > 0.95: print(f"   🟢 Muy buen ajuste 3-componentes (LSQ)")
        else: print(f"   🟡 Ajuste 3-componentes (LSQ) aceptable")

    if 'MLE-3-Comp-CS' in resultados_modelos:
        tc_mle = resultados_modelos['MLE-3-Comp-CS']
        print(f"\n📋 Modelo 3-Componentes + Chemical Shift (MLE Rician):")
        print(f"   • T2* BW (bound water) = {tc_mle['T2_bw']/1000.0:.4f} ms ({tc_mle['frac_bw']:.1f}% cortical)")
        print(f"   • T2* PW (pore water)  = {tc_mle['T2_pw']/1000.0:.2f} ms ({tc_mle['frac_pw']:.1f}% cortical)")
        print(f"   • T2* BM (médula, contam.) = {tc_mle['T2_bm']/1000.0:.2f} ms ({tc_mle['frac_bm']:.1f}% total)")
        print(f"   • R² = {tc_mle['R2']:.6f} / NLL = {tc_mle.get('nll', 0):.2f}")
        if tc_mle['R2'] > 0.99: print(f"   ✅ Excelente ajuste 3-componentes (MLE)")
        elif tc_mle['R2'] > 0.95: print(f"   🟢 Muy buen ajuste 3-componentes (MLE)")
        else: print(f"   🟡 Ajuste 3-componentes (MLE) aceptable")

        # Usamos los datos del MLE preferentemente para el indicador si convergió
        tc = tc_mle

        # --- INDICADOR DE CALIDAD: CONTAMINACIÓN DE MÉDULA ---
        frac_bm = tc.get('frac_bm', 0)
        frac_bw = tc.get('frac_bw', 0)
        print(f"\n   🔬 INDICADOR DE CALIDAD DE ROI (Contaminación de Médula):")
        print(f"   {'─'*55}")

        if frac_bm < 10:
            print(f"   🟢 Contaminación: {frac_bm:.1f}% — EXCELENTE")
            print(f"      ROI cortical limpia. Resultados de BW/PW confiables.")
        elif frac_bm < 30:
            print(f"   🟡 Contaminación: {frac_bm:.1f}% — ACEPTABLE")
            print(f"      Contaminación moderada. Resultados de BW/PW razonables.")
            print(f"      Considere refinar la segmentación de la ROI.")
        elif frac_bm < 50:
            print(f"   🟠 Contaminación: {frac_bm:.1f}% — ELEVADA")
            print(f"      T2* BW puede estar sesgado. Usar con precaución.")
            print(f"      Recomendación: reducir el radio de la ROI cortical.")
        else:
            print(f"   🔴 Contaminación: {frac_bm:.1f}% — EXCESIVA")
            print(f"      ⚠️  La ROI es predominantemente médula, no cortical.")
            print(f"      Los valores de BW/PW NO son confiables.")
            print(f"      Acción requerida: redibujar la ROI excluyendo vóxeles de borde.")

        if frac_bw < 5 and frac_bm > 30:
            print(f"\n   ⚠️  Bound water NO detectado (BW = {frac_bw:.1f}%)")
            print(f"      La señal de médula enmascara el componente de agua ligada.")
            print(f"      Para detectar BW se necesita una ROI con <30% contaminación.")

        print(f"   {'─'*55}")

    # Solo las entradas que son MODELOS ajustados. En este mismo diccionario se
    # guarda tambien 'comparacion_ic', que es el resultado de comparar el 3-comp
    # con el 2-comp por criterio de informacion y no tiene 'R2'. Recorrer las
    # claves a ciegas reventaba con KeyError: 'R2' al elegir el mejor modelo.
    #
    # El fallo estaba latente: 'comparacion_ic' solo se guarda si el 3-comp Y el
    # 2-comp convergen, y desde que se cuantifica sobre numpy/complex el 3-comp
    # abortaba antes por un problema de escala, asi que nunca se llegaba aqui.
    modelos_disponibles = [k for k, v in resultados_modelos.items()
                           if isinstance(v, dict) and 'R2' in v]
    if len(modelos_disponibles) >= 2:
        print(f"\n🔍 COMPARACIÓN DE MODELOS:")
        
        # Comparar Mono LS vs MLE (para tejidos no cortical)
        if 'Mono' in resultados_modelos and 'MLE-Mono' in resultados_modelos:
            r2_ls = resultados_modelos['Mono']['R2']
            r2_mle = resultados_modelos['MLE-Mono']['R2']
            diff = r2_mle - r2_ls
            print(f"   • Mono(LS) vs Mono(MLE): ΔR² = {diff:.4f}")
        
        if 'MLE-3-Comp-CS' in resultados_modelos and '3-Comp-CS' in resultados_modelos:
            r2_mle_3c = resultados_modelos['MLE-3-Comp-CS']['R2']
            r2_lsq_3c = resultados_modelos['3-Comp-CS']['R2']
            diff_3c = r2_mle_3c - r2_lsq_3c
            print(f"   • 3-Comp(LSQ) vs 3-Comp(MLE): ΔR² = {diff_3c:.6f}")
            
        if 'MLE-3-Comp-CS' in resultados_modelos and 'MLE-Mono' in resultados_modelos:
            r2_mono = resultados_modelos['MLE-Mono']['R2']
            r2_3c = resultados_modelos['MLE-3-Comp-CS']['R2']
            mejora_3c = r2_3c - r2_mono
            print(f"   • Mejora Mono(MLE)→3-Comp-CS(MLE): ΔR² = {mejora_3c:.6f}")
            if mejora_3c > 0.05: print(f"     ✅ El modelo 3-comp MLE mejora significativamente")
            elif mejora_3c > 0.02: print(f"     🟢 El modelo 3-comp MLE mejora el ajuste")

        mejor_modelo = max(modelos_disponibles, key=lambda x: resultados_modelos[x]['R2'])
        mejor_r2 = resultados_modelos[mejor_modelo]['R2']
        print(f"\n🏆 MODELO RECOMENDADO: {mejor_modelo} (R² = {mejor_r2:.6f})")
    else:
        print(f"\n⚪ Solo se ajustó un modelo exitosamente")

def analizar_modelos(self, tipo_tejido: str = None) -> None:
    """
    Pipeline principal de ajuste para relajación transversal T2*.

    Todos los tejidos:
      1. Mono-exponencial Rician (LS):  min Σ[M - E_Rice(ν, σ)]²
      2. Mono-exponencial Rician (MLE): min -Σ log p_Rice(M | ν, σ)

    Solo hueso cortical (tipo_tejido='cortical'):
      3. Bi-exponencial Rician (LS + Prior anatómico)
      4. Bi-exponencial Rician (MLE + Prior anatómico)

    Args:
        tipo_tejido: 'cortical', 'medula', 'tejido', 'grasa'.
    """
    datos = self.datos_originales.sort_values('TE')
    TE = np.array(datos['TE'])       # En µs
    M = np.array(datos['Promedio'])   # Magnitud media de la ROI
    desviacion = np.array(datos['Desviación Estándar'])
    
    print("📋 Diagnóstico de datos:")
    print(f"   • TE rango: {TE.min()/1000.0:.2f} - {TE.max()/1000.0:.2f} ms")
    print(f"   • Señal rango: {M.min():.1f} - {M.max():.1f}")
    print(f"   • Puntos totales: {len(TE)}")
    if tipo_tejido:
        print(f"   • Tipo de tejido: {tipo_tejido}")
    
    self.resultados_modelos = {}
    es_cortical = tipo_tejido and tipo_tejido.lower() == 'cortical'
    
    # Factores del mono (priors editables, 2026-08-15): válidos para
    # cualquier tejido; el bloque cortical de abajo recalcula el dict
    # completo para su camino.
    _priors_mono = priors_efectivos(self.configuracion)
    _mono_kw = dict(
        factor_techo=_priors_mono['t2_mono_factor_techo'],
        factor_suelo=_priors_mono['t2_mono_factor_suelo'],
        techo_absoluto_us=_priors_mono['t2_mono_techo_absoluto_us'],
    )

    print("\n🔬 Ajustando modelos ...")
    
    # 1. Mono-Exponencial LS Rician (todos los tejidos)
    if hasattr(self, 'ajustar_modelo_ls_mono'):
        print("   • Ajustando modelo Mono-Exponencial (LS Rician)...")
        resultado_ls_mono = self.ajustar_modelo_ls_mono(TE, M, **_mono_kw)
        if resultado_ls_mono:
            self.resultados_modelos['Mono'] = resultado_ls_mono
            print(f"     ✅ Convergió: T2*={resultado_ls_mono['T2']/1000.0:.2f} ms, R²={resultado_ls_mono['R2']:.4f}")
    
    # 2. Mono-Exponencial MLE Rician (todos los tejidos)
    if hasattr(self, 'ajustar_modelo_mle_mono'):
        print("   • Ajustando modelo Mono-Exponencial (MLE Rician)...")
        resultado_mle_mono = self.ajustar_modelo_mle_mono(TE, M, **_mono_kw)
        if resultado_mle_mono:
            self.resultados_modelos['MLE-Mono'] = resultado_mle_mono
            print(f"     ✅ Convergió: T2*={resultado_mle_mono['T2']/1000.0:.2f} ms, R²={resultado_mle_mono['R2']:.4f}")
    
    # 3. Modelos multi-componente: solo para hueso cortical
    if es_cortical:
        t2_long_ref = self.configuracion.get('t2_long_referencia')

        # ── De dónde sale T2_bm ──────────────────────────────────────────────
        # `fijo` (defecto): ancla declarada, T2_bm se CONGELA y el ajuste queda
        # con 5 parámetros libres. `roi_medula`: se mide de la ROI del sujeto y
        # acota T2_bm a ±50 %, como se venía haciendo.
        #
        # Antes esto no era una elección: si había ROI de médula se usaba, y si
        # no, la ventana [30-120] ms. El 61 % de los análisis guardados acabó con
        # T2_bm clavado en un tope de esa ventana, así que el "prior medido" ya
        # era de facto un valor fijo — sólo que arbitrario y sin declarar.
        # Todos los priors del modelo en un sitio, ya validados y con los
        # defectos puestos. Se guardan en `configuracion` para que el servicio
        # pueda persistirlos con el análisis: un prior editable que no se
        # registra hace los resultados irreproducibles.
        priors = priors_efectivos(self.configuracion)
        origen_t2_bm = priors['origen_t2_bm']
        t2_bm_fijo_us = priors['t2_bm_fijo_us']
        t2_bw_pw_split = priors['t2_bw_pw_split_us']
        delta_f = priors['delta_f_hz']
        # ── Extendidos (2026-08-15): los ex-bounds hardcodeados ──
        t2_bw_suelo_us = priors['t2_bw_suelo_us']
        t2_pw_techo_factor = priors['t2_pw_techo_factor']
        # ── P6: tope explícito del pool largo (0 = inactivo) ──
        t2_pw_techo_us = priors['t2_pw_techo_us']
        ventana_prior_relativa = priors['ventana_prior_relativa']
        t2_bm_rango_fisiologico_us = tuple(priors['t2_bm_rango_fisiologico_us'])
        t2_mono_factor_techo = priors['t2_mono_factor_techo']
        t2_mono_factor_suelo = priors['t2_mono_factor_suelo']
        t2_mono_techo_absoluto_us = priors['t2_mono_techo_absoluto_us']
        # ── P7: modo de bandas libres ──
        modo_bandas_t2 = priors['modo_bandas_t2']
        bandas_libres = (modo_bandas_t2 == MODO_BANDAS_LIBRE)
        t2_libre_suelo_us = priors['t2_libre_suelo_us']
        t2_libre_techo_us = priors['t2_libre_techo_us']

        if bandas_libres:
            _cong_libre = bool(priors.get('congelar_ancla_medida'))
            print(f"   🔓 Bandas LIBRES (P7): los T2* ajustan en "
                  f"[{t2_libre_suelo_us/1000:g}, {t2_libre_techo_us/1000:g}] ms. "
                  + ("Con CONGELADO del ancla: los DOS pools de agua libres "
                     "y T2_bm congelado al bi-comp de la ROI (la 'opción 3 "
                     "sin límites')." if _cong_libre
                     else "Bandas y prior de médula ANULADOS: libre y "
                          "contiguo no son comparables entre sí."))

        if origen_t2_bm == ORIGEN_T2BM_FIJO:
            print(f"   📌 T2_bm en modo FIJO: {t2_bm_fijo_us/1000:.1f} ms "
                  f"(ancla declarada, no medida). No se usa la ROI de médula "
                  f"para el prior.")
        print(f"   🎛️  Priors del modelo: frontera BW/PW = "
              f"{t2_bw_pw_split/1000:.3f} ms, Δf agua-grasa = {delta_f:.1f} Hz")
        print(f"       suelo T2_bw = {t2_bw_suelo_us:g} µs · techo PW = "
              f"max(suelo BM, frontera × {t2_pw_techo_factor:g}"
              + (f", tope PW explícito = {t2_pw_techo_us/1000:g} ms" if t2_pw_techo_us else "")
              + ") · ventana prior BM = "
              f"±{ventana_prior_relativa*100:.0f} % · fisiológico BM = "
              f"[{t2_bm_rango_fisiologico_us[0]/1000:g}, "
              f"{t2_bm_rango_fisiologico_us[1]/1000:g}] ms · mono "
              f"{t2_mono_factor_techo:g}×/{t2_mono_factor_suelo:g}× TE "
              f"(tope {t2_mono_techo_absoluto_us/1000:g} ms)")
        self.configuracion['origen_t2_bm'] = origen_t2_bm
        self.configuracion['t2_bm_ancla_us'] = t2_bm_fijo_us
        self.configuracion['priors_usados'] = priors

        # ── sigma y grados de libertad efectivos, desde la ROI de fondo ──────
        # Este bloque vivía dentro del ajuste tri-componente; ahora se calcula
        # ANTES del prior de médula porque el bi-componente de la ROI de médula
        # ajusta con la MISMA σ que el resto del análisis. Una σ distinta por
        # modelo sería un análisis distinto por modelo, y el ancla mediría con
        # otra regla que la que luego lo usa.
        #
        # Antes se usaba la STD del fondo tal cual como sigma. El fondo es
        # Rayleigh (o chi, si hubo suma de cuadrados), cuya STD vale
        # 0.655*sigma para N=1: sigma salia subestimada x1.53. Ademas eso
        # daba por hecho ruido Rician, cierto solo para reconstrucciones
        # que combinan canales LINEALMENTE (SENSE). Sobre RSS el ruido es
        # chi no central con 2N gdl y el piso es ~5x mas alto con 20
        # canales.
        #
        # Con media y STD del fondo se despejan sigma y N — PERO sólo
        # cuando la combinación de canales es no lineal (RSS) o desconocida.
        # Para cs/sense la combinación es LINEAL: N=1 por física, y el
        # cociente del fondo no debe hablar (el TV del CS aplana el fondo y
        # el estimador confundiría ese aplanamiento con grados de libertad
        # extra). Ver estimar_ruido_desde_fondo(n_forzado=...).
        sigma_val = None
        n_coils_ef = 1.0
        _media_fondo = _std_fondo = None
        _algoritmo = str(self.configuracion.get('algoritmo') or '').strip().lower()
        n_fijo = 1.0 if _algoritmo in ("cs", "sense", "control", "m1", "m2", "m3", "m4", "w4d", "uniform", "weighted", "fisher") else None

        if 'Promedio Ruido' in self.datos_originales.columns:
            _s = pd.to_numeric(self.datos_originales['Promedio Ruido'], errors='coerce')
            if np.isfinite(_s).any():
                _media_fondo = float(np.nanmean(_s))
        if 'STD Ruido' in self.datos_originales.columns:
            _s = pd.to_numeric(self.datos_originales['STD Ruido'], errors='coerce')
            if np.isfinite(_s).any():
                _std_fondo = float(np.nanmean(_s))

        if _media_fondo is not None and _std_fondo is not None:
            try:
                sigma_val, n_coils_ef = estimar_ruido_desde_fondo(
                    _media_fondo, _std_fondo, n_forzado=n_fijo)
                _modelo = ("Rician" if n_coils_ef < 1.5
                           else f"chi no central ({2*n_coils_ef:.0f} gdl)")
                print(f"   🔇 Ruido desde ROI de fondo: σ={sigma_val:.3f}, "
                      f"N efectivo={n_coils_ef:.2f} → {_modelo}")
                if n_coils_ef >= 1.5:
                    print(f"      ℹ️ Combinacion no lineal detectada (tipo RSS): "
                          f"el ajuste usará la media de la chi, no la Rician.")
            except T2EngineError:
                raise
            except Exception as _exc:
                print(f"   ⚠️ No se pudo deducir el modelo de ruido del fondo: {_exc}")
                sigma_val = None

        # Respaldo: sin 'Promedio Ruido' no se puede despejar N. Se asume
        # Rician (N=1) y se corrige la STD por el factor de Rayleigh, que
        # es lo mejor disponible con un solo momento.
        if sigma_val is None and _std_fondo is not None and _std_fondo > 0:
            sigma_val = _std_fondo / np.sqrt(2.0 - np.pi / 2.0)
            n_coils_ef = 1.0
            print(f"   ⚠️ Sin 'Promedio Ruido': se asume Rician y se corrige "
                  f"la STD por Rayleigh → σ={sigma_val:.3f}")
        elif sigma_val is None and 'Desviación Estándar' in self.datos_originales.columns:
            _s = pd.to_numeric(self.datos_originales['Desviación Estándar'], errors='coerce')
            if np.isfinite(_s).any():
                sigma_val = float(np.nanmean(_s))
                n_coils_ef = 1.0

        # --- AUTO-CÁLCULO DEL PRIOR DESDE DATOS DE MÉDULA (bi-comp + mono) ---
        # Sólo en modo `roi_medula`. En modo fijo no se toca aunque la ROI de
        # médula venga en los datos: el ancla la eligió quien lanzó el análisis.
        # En bandas LIBRES (P7) tampoco: no hay ventana de médula que alimentar
        # — T2_bm es un parámetro libre más.
        #
        # El ANCLA es el bi-componente |agua + grasa·e^(j2πΔfTE)| en bandas
        # libres. El mono histórico ajusta una magnitud que ONDULA (la grasa
        # entra y sale de fase cada 12.2 ms a 82 Hz) con un modelo que no
        # ondula, y absorbe la interferencia como decaimiento aparente — un
        # T2* sesgado para exactamente el uso que más duele: anclar la ventana
        # de T2_bm. El bi-comp lleva la oscilación dentro del modelo, así que
        # su T2 de grasa sale limpio. El mono sigue corriendo como REFERENCIA
        # (curva en el gráfico, comparación de sesgo a la vista) y como
        # respaldo LEGADO si el bi-comp no pasa las compuertas — avisando que
        # el ancla cayó al estimador sesgado.
        t2_medido = None          # también visible para el fallback de libre+congelar
        if (origen_t2_bm == ORIGEN_T2BM_ROI
                and (not bandas_libres
                     or bool(priors.get('congelar_ancla_medida')))
                and t2_long_ref is None and 'Promedio Medula' in datos.columns):
            M_medula = np.array(datos['Promedio Medula'])
            if np.mean(M_medula) > 0:
                print("   📌 Prior no configurado manualmente — calculando T2* de médula con MLE Mono Rician...")
                from relajacionTransversalMono import RelajacionTransversalMono
                analyzer_mono = RelajacionTransversalMono(tipo_tejido='medula')
                # Construir DataFrame con columnas de médula como señal principal
                df_medula = pd.DataFrame({
                    'TE': TE,
                    'Promedio': M_medula,
                    'Desviación Estándar': np.array(datos.get('STD Medula', datos['Desviación Estándar'])),
                })
                if 'STD Ruido' in datos.columns:
                    df_medula['STD Ruido'] = np.array(datos['STD Ruido'])
                analyzer_mono.datos_originales = df_medula
                
                res_mle_medula = analyzer_mono.ajustar_modelo_mle_mono(TE, M_medula)
                # Un prior sacado de un ajuste que no ajusta es peor que no
                # tener prior: ancla los limites de T2_bm a ruido. Visto sobre
                # datos reales, la medula salia con R2 = -0.11 (peor que una
                # recta plana) y +-31119 ms, y aun asi se usaba para fijar la
                # ventana del tricomponente. `converged` no basta: dice que el
                # optimizador termino, no que el modelo describa los datos.
                R2_MINIMO_PRIOR = 0.5
                r2_medula = (res_mle_medula or {}).get('R2')
                if (res_mle_medula and res_mle_medula.get('converged')
                        and r2_medula is not None and not np.isfinite(r2_medula)):
                    r2_medula = None
                # Un prior sacado de un ajuste PEGADO A UN BORDE es todavía peor
                # que uno con R² bajo: no es una medida imprecisa, es el límite
                # del optimizador disfrazado de medida — y de ahí saldrían los
                # bounds de T2_bm del tricomponente. Antes esto no podía
                # comprobarse porque el mono no detectaba topes; ahora sí.
                #
                # Se mira `fiable`, NO `params_en_tope` en crudo. La diferencia
                # es σ: está EXCLUIDO de la fiabilidad a propósito —dice algo del
                # modelo de ruido, no de si T2* es una medida— y mirar la lista
                # entera contradecía esa decisión. Medido sobre los tres sujetos
                # de la verificación: los tres traían `sigma@max(~1e-6)` y los
                # tres perdían el prior por eso, con T2* de médula perfectamente
                # ajustados (R² 0.86-0.90). El modo `roi_medula` quedaba
                # inservible por un criterio que ya se había decidido no aplicar.
                topes_relevantes = [t for t in (res_mle_medula or {}).get('params_en_tope', [])
                                    if not t.startswith('sigma@')]
                if (res_mle_medula and res_mle_medula.get('converged')
                        and topes_relevantes):
                    print(f"   ⚠️  El ajuste de médula quedó en el límite "
                          f"({', '.join(topes_relevantes)}): su T2* "
                          f"es el borde del rango de búsqueda, no una medida, así "
                          f"que NO se usa como prior. Considerar "
                          f"origen_t2_bm='fijo'.")
                    self.configuracion['t2_prior_descartado_por_tope'] = True
                    res_mle_medula = None

                if (res_mle_medula and res_mle_medula.get('converged')
                        and (r2_medula is None or r2_medula < R2_MINIMO_PRIOR)):
                    print(f"   ⚠️  Ajuste de médula con R²="
                          f"{'n/d' if r2_medula is None else f'{r2_medula:.4f}'}"
                          f" (< {R2_MINIMO_PRIOR}): NO describe los datos, así que "
                          f"no se usa como prior. El tricomponente corre con la "
                          f"ventana de médula por defecto [30-120] ms en vez de "
                          f"anclarse a un valor sin respaldo.")
                    self.configuracion['t2_prior_descartado_por_r2'] = True
                    res_mle_medula = None

                # ── Bi-componente de la médula: agua + grasa con CS, bandas ──
                # libres. La σ es la MISMA del análisis (fondo) — ver el bloque
                # de σ más arriba. Sin σ válida no hay bi-comp: el modelo de
                # ruido manda, y el ancla caería al mono, avisado.
                res_bicomp = None
                if hasattr(self, 'ajustar_modelo_biexponencial_cs'):
                    if sigma_val is not None and np.isfinite(sigma_val) and sigma_val > 0:
                        res_bicomp = self.ajustar_modelo_biexponencial_cs(
                            TE, M_medula, sigma=sigma_val, delta_f=delta_f,
                            t2_bm_ref=None, n_coils=n_coils_ef,
                            modo_bandas_t2=MODO_BANDAS_LIBRE,
                            t2_libre_suelo_us=t2_libre_suelo_us,
                            t2_libre_techo_us=t2_libre_techo_us,
                            contexto="médula (ancla)")
                    else:
                        print("   ⚠️  Sin σ válida del fondo: no se ajusta el "
                              "bi-componente de médula.")

                # Se guarda SIEMPRE que corrió (también el rechazado): un
                # ancla descartada por una compuerta es información de
                # verificación, y el informe la tiene que poder mostrar.
                ancla_bicomp = None
                if res_bicomp is not None:
                    self.configuracion['resultado_bicomp_medula'] = res_bicomp
                    topes_bc = list(res_bicomp.get('params_en_tope') or [])
                    r2_bc = res_bicomp.get('R2')
                    if res_bicomp.get('converged') and topes_bc:
                        print(f"   ⚠️  Bi-comp de médula en el límite "
                              f"({', '.join(topes_bc)}): su T2 de grasa es el "
                              f"borde del rango de búsqueda, no una medida. "
                              f"NO se usa como ancla.")
                        self.configuracion['t2_prior_bicomp_descartado_por_tope'] = True
                    elif res_bicomp.get('converged') and (
                            r2_bc is None or not np.isfinite(r2_bc)
                            or r2_bc < R2_MINIMO_PRIOR):
                        print(f"   ⚠️  Bi-comp de médula con R²="
                              f"{'n/d' if r2_bc is None else f'{r2_bc:.4f}'} "
                              f"(< {R2_MINIMO_PRIOR}): no describe los datos. "
                              f"NO se usa como ancla.")
                        self.configuracion['t2_prior_bicomp_descartado_por_r2'] = True
                    elif res_bicomp.get('converged'):
                        ancla_bicomp = res_bicomp

                # ── Selección del ancla: bi-comp si calificó; si no, mono ──
                t2_medido = None
                modelo_prior = None
                if ancla_bicomp is not None:
                    signal=self.configuracion.get("fase_ancla")
                    swap=ancla_bicomp["T2_w"]>ancla_bicomp["T2_bm"]
                    assignment=None
                    if signal and len(signal["te"])==len(TE) and np.allclose(signal["te"],np.sort(TE),rtol=0,atol=.001):
                        assignment=evaluate("marrow_label",**signal,hz=delta_f,
                            aw=ancla_bicomp["S_w"],af=ancla_bicomp["S_bm"],
                            tw=ancla_bicomp["T2_w"],tf=ancla_bicomp["T2_bm"])
                    if assignment and assignment["identified"]:
                        swap=assignment["swap"]
                        self.configuracion["aviso_asignacion"]="grasa asignada por fase y espectro medular"
                    elif assignment:
                        self.configuracion["aviso_asignacion"]="fase ambigua, bi-comp excluido del ancla"
                        ancla_bicomp=None
                    else:
                        self.configuracion["aviso_asignacion"]="sin fase verificable, T2* mayor por convención de magnitud (grasa indeterminada)"
                    if ancla_bicomp and swap:
                        ancla_bicomp={**ancla_bicomp,"S_w":ancla_bicomp["S_bm"],
                            "T2_w":ancla_bicomp["T2_bm"],"S_bm":ancla_bicomp["S_w"],
                            "T2_bm":ancla_bicomp["T2_w"]}
                        ancla_bicomp["params"]=[ancla_bicomp[k] for k in ("S_w","T2_w","S_bm","T2_bm")]
                        self.configuracion["resultado_bicomp_medula"]=ancla_bicomp
                if ancla_bicomp is not None:
                    t2_medido = float(ancla_bicomp['T2_bm'])
                    modelo_prior = 'bi-comp'
                    _s_w = float(ancla_bicomp.get('S_w') or 0.0)
                    _s_bm = float(ancla_bicomp.get('S_bm') or 0.0)
                    self.configuracion['t2_w_medula_us'] = float(ancla_bicomp['T2_w'])
                    self.configuracion['fraccion_grasa_medula'] = (
                        100.0 * _s_bm / (_s_w + _s_bm)) if (_s_w + _s_bm) > 0 else None
                elif res_mle_medula is not None and res_mle_medula.get('converged'):
                    t2_medido = float(res_mle_medula['T2'])
                    modelo_prior = 'mono'
                    print("   ⚠️  Ancla LEGADO: el bi-componente no calificó y "
                          "la ventana se ancla al MONO de médula — el "
                          "estimador que absorbe la oscilación de la grasa "
                          "como decaimiento aparente. Interpretar con margen.")
                self.configuracion['modelo_prior_medula'] = modelo_prior

                if t2_medido is not None:
                    # El prior se recorta al rango fisiologico de medula
                    # [30-120 ms]. Pero recortar es sustituir una MEDICION por
                    # una SUPOSICION, y hacerlo en silencio es lo que no puede
                    # ser: la UI mostraba "Marrow Prior = 17.73 ms" —el valor
                    # medido— mientras el ajuste usaba 30 ms, con lo que los
                    # bounds de T2_bm salian de un numero que no aparecia por
                    # ninguna parte y T2_bm terminaba pegado a 45 ms = 1.5x30.
                    #
                    # Que la medula mida FUERA de su rango fisiologico no es un
                    # detalle a normalizar: o la ROI de medula no es medula, o
                    # la serie tiene el mismo problema que se detecta con
                    # comprobar_decaimiento. En cualquier caso hay que decirlo.
                    _rango_min, _rango_max = t2_bm_rango_fisiologico_us
                    if bandas_libres and modelo_prior=="bi-comp" and assignment and assignment["identified"]:
                        _rango_min,_rango_max=t2_libre_suelo_us,t2_libre_techo_us
                    t2_long_ref = float(np.clip(t2_medido, _rango_min, _rango_max))
                    fuera_de_rango = not (_rango_min <= t2_medido <= _rango_max)

                    self.configuracion['t2_long_referencia'] = t2_long_ref
                    self.configuracion['t2_medula_medido'] = t2_medido
                    self.configuracion['t2_prior_recortado'] = fuera_de_rango
                    # Guardar resultado completo para visualización
                    self.configuracion['resultado_mle_medula'] = res_mle_medula
                    t2_std_info = ""
                    if (modelo_prior == 'mono'
                            and res_mle_medula.get('T2_std') is not None):
                        t2_std_info = f" ± {res_mle_medula['T2_std']/1000:.2f}"
                    _r2_ancla = (ancla_bicomp or res_mle_medula or {}).get('R2')
                    _r2_txt = 'n/d' if _r2_ancla is None else f"{_r2_ancla:.4f}"
                    if fuera_de_rango:
                        print(f"   ⚠️  Prior de médula MEDIDO en {t2_medido/1000:.2f}"
                              f"{t2_std_info} ms ({modelo_prior}), FUERA del rango "
                              f"fisiológico [{_rango_min/1000:.0f}-{_rango_max/1000:.0f}] ms. "
                              f"Se usa {t2_long_ref/1000:.2f} ms como prior, así que "
                              f"los límites de T2_bm NO salen de la medida.")
                        print(f"      → Esto es un valor fijo DISFRAZADO de medida, y "
                              f"es lo que produjo el 61 % de análisis con T2_bm "
                              f"clavado en un tope. Si va a ser fijo, que lo sea a "
                              f"la vista: relanzar con origen_t2_bm='fijo'. Y "
                              f"revisar la ROI: si no es médula, el tricomponente "
                              f"está anclado a un valor inventado.")
                    else:
                        print(f"   ✅ Ancla de médula ({modelo_prior}): "
                              f"T2*={t2_long_ref/1000:.2f}{t2_std_info} ms "
                              f"(R²={_r2_txt})")

                    # ── Congelar el ancla MEDIDO (decisión del usuario) ──────
                    # El bi-comp ya curó el sesgo del mono, y con 12 ecos
                    # gastar una 6ª incógnita en un T2_bm que ya se midió en
                    # la ROI del propio sujeto es caro. Congelar reusá la
                    # maquinaria del modo fijo: 5 libres, el 2-comp centra su
                    # ventana en el MISMO ancla (AICc comparables, k=5 contado
                    # honesto), y `priors_usados.congelar_ancla_medida`
                    # registra la regla que corrió.
                    if priors.get('congelar_ancla_medida'):
                        if modelo_prior == 'bi-comp':
                            t2_bm_fijo_us = t2_long_ref
                            self.configuracion['t2_bm_ancla_us'] = t2_long_ref
                            print(f"   🧊 T2_bm CONGELADO en el ancla MEDIDO: "
                                  f"{t2_long_ref/1000:.2f} ms ({modelo_prior}) — "
                                  f"5 libres, sin ventana ±50 %.")
                        else:
                            # Congelar un ancla SESGADO (mono legado) es la
                            # peor combinación — pero REVENTAR el análisis
                            # quemaba lotes enteros (54/58 en el primer masivo
                            # congelado: la médula real suele degenerar el
                            # bi-comp, p.ej. T2_w fugado al techo con amplitud
                            # mínima). El compromiso honesto: NADA se congela
                            # sesgado — el ajuste corre con la VENTANA ±50 %
                            # del ancla disponible y el aviso lo registra.
                            self.configuracion['congelar_ancla_fallback'] = True
                            print(f"   ⚠️  Congelar solicitado pero el ancla no "
                                  f"es bi-comp ({modelo_prior}): nada se "
                                  f"congela — el ajuste corre con VENTANA "
                                  f"±50 %. El aviso viaja con el análisis.")
                else:
                    print("   ⚠️  Ni bi-comp ni mono describen la ROI de médula "
                          "— prior no disponible")
        
        # 3-Componentes + Chemical Shift (LSQ)
        if hasattr(self, 'ajustar_modelo_triexponencial_cs'):
            # σ y N efectivo ya se calcularon ARRIBA, antes del prior de
            # médula: el bi-componente del ancla ajusta con esta misma σ.

            # Elegir `roi_medula` y quedarse sin prior NO puede resolverse
            # cayendo a la ventana por defecto: sería exactamente la clase de
            # fallo invisible que este cambio existe para eliminar. Quien pidió
            # medir el prior tiene que enterarse de que no se midió.
            # (En bandas libres no aplica: no hay prior de médula que medir.)
            if (origen_t2_bm == ORIGEN_T2BM_ROI and not bandas_libres
                    and t2_long_ref is None):
                raise ValueError(
                    "origen_t2_bm='roi_medula' pero no se pudo obtener el prior "
                    "de la ROI de médula (ausente, o su ajuste mono no describe "
                    "los datos). El análisis NO cae al valor fijo por su cuenta: "
                    "relanzar con origen_t2_bm='fijo' si eso es lo que se quiere."
                )

            # Libre + congelar SIN ancla disponible (bi-comp y mono fallaron,
            # o sin ROI de médula): no hay ventana a la que caer — T2_bm
            # queda LIBRE en el rango único, con el aviso registrado.
            if (origen_t2_bm == ORIGEN_T2BM_ROI and bandas_libres
                    and priors.get('congelar_ancla_medida')
                    and t2_long_ref is None):
                self.configuracion['congelar_ancla_fallback'] = True
                print("   ⚠️  Congelar solicitado en LIBRE sin ancla "
                      "disponible: T2_bm queda LIBRE en el rango único "
                      "(aviso registrado en el análisis).")

            if bandas_libres and t2_bm_fijo_us is not None:
                print(f"   • Ajustando modelo 3-Componentes + Chemical Shift (LSQ) "
                      f"— bandas LIBRES + T2_bm CONGELADO en "
                      f"{t2_bm_fijo_us/1000:.2f} ms (ancla medido)")
            elif bandas_libres:
                print("   • Ajustando modelo 3-Componentes + Chemical Shift (LSQ) "
                      "— bandas LIBRES, T2_bm sin prior")
            elif t2_bm_fijo_us is not None:
                print(f"   • Ajustando modelo 3-Componentes + Chemical Shift (LSQ) "
                      f"— T2_bm CONGELADO en {t2_bm_fijo_us/1000:.1f} ms")
            else:
                print(f"   • Ajustando modelo 3-Componentes + Chemical Shift (LSQ) "
                      f"— Prior médula T2*={t2_long_ref/1000:.2f} ms")
            t2_bm_ref = t2_long_ref if es_cortical else None
            if sigma_val is not None and np.isfinite(sigma_val) and sigma_val > 0:
                resultado_3comp = self.ajustar_modelo_triexponencial_cs(
                    TE, M, sigma=sigma_val, delta_f=delta_f, t2_bm_ref=t2_bm_ref,
                    n_coils=n_coils_ef, t2_bm_fijo_us=t2_bm_fijo_us,
                    t2_bw_pw_split=t2_bw_pw_split,
                    t2_bw_suelo_us=t2_bw_suelo_us,
                    t2_pw_techo_factor=t2_pw_techo_factor,
                    t2_pw_techo_us=t2_pw_techo_us,
                    t2_bm_rango_fisiologico_us=t2_bm_rango_fisiologico_us,
                    ventana_prior_relativa=ventana_prior_relativa,
                    modo_bandas_t2=modo_bandas_t2,
                    t2_libre_suelo_us=t2_libre_suelo_us,
                    t2_libre_techo_us=t2_libre_techo_us)
            else:
                print(f"     ⚠️ LSQ 3-comp omitido: no se pudo estimar sigma válido desde ROI de ruido. sigma_val={sigma_val}")
                resultado_3comp = None
            if resultado_3comp:
                self.resultados_modelos['3-Comp-CS'] = resultado_3comp

                # ── 2 componentes, como referencia para AIC/BIC ──────────────
                # No se anade para "tener otro modelo", sino para poder
                # responder si los datos soportan tres pools. El 3-comp SIEMPRE
                # dara R2 mayor o igual por tener dos parametros libres mas, asi
                # que el R2 no puede decidir entre ellos: hay que penalizar la
                # libertad extra.
                if hasattr(self, 'ajustar_modelo_biexponencial_cs'):
                    # En modo fijo el 2-comp NO congela T2_bm (sigue con sus 4
                    # parámetros), pero sí centra su ventana en el ancla. Si se
                    # quedara con la ventana ancha [30-120] ms mientras el
                    # 3-comp está anclado, los dos AICc compararían modelos que
                    # además difieren en el supuesto sobre la médula — y esa
                    # diferencia es la que decide cuántos pools se reportan.
                    resultado_2comp = self.ajustar_modelo_biexponencial_cs(
                        TE, M, sigma=sigma_val, delta_f=delta_f,
                        t2_bm_ref=t2_bm_ref if t2_bm_ref is not None else t2_bm_fijo_us,
                        n_coils=n_coils_ef,
                        t2_bw_suelo_us=t2_bw_suelo_us,
                        t2_bm_rango_fisiologico_us=t2_bm_rango_fisiologico_us,
                        ventana_prior_relativa=ventana_prior_relativa,
                        modo_bandas_t2=modo_bandas_t2,
                        t2_libre_suelo_us=t2_libre_suelo_us,
                        t2_libre_techo_us=t2_libre_techo_us)
                    if resultado_2comp:
                        self.resultados_modelos['2-Comp-CS'] = resultado_2comp
                        cmp = comparar_modelos_ic({
                            '3-Comp-CS': resultado_3comp,
                            '2-Comp-CS': resultado_2comp,
                        })
                        self.resultados_modelos['comparacion_ic'] = cmp
                        print(f"   ⚖️  Comparacion de modelos: {cmp['veredicto']}")
                        for nom, d in sorted(cmp['delta'].items(), key=lambda x: x[1]):
                            marca = " <- mejor" if d == 0 else ""
                            print(f"        {nom}: dAICc = {d:+.2f}{marca}")
                        if cmp['recomendado'] == '2-Comp-CS':
                            print(f"        ⚠️  Los datos NO respaldan tres pools "
                                  f"separados. Reportar 2 componentes.")
                print(f"     ✅ Convergió (LSQ): T2*bw={resultado_3comp['T2_bw']/1000.0:.4f} ms, "
                      f"T2*pw={resultado_3comp['T2_pw']/1000.0:.2f} ms, "
                      f"T2*bm={resultado_3comp['T2_bm']/1000.0:.2f} ms, "
                      f"R²={resultado_3comp['R2']:.6f}")
                
                # Intentar MLE si se ha generado el modelo LSQ correctamente
                if hasattr(self, 'ajustar_modelo_mle_triexponencial_cs'):
                    print("   • Ajustando modelo 3-Componentes + Chemical Shift (MLE Rician)...")
                    if sigma_val is not None and sigma_val > 0:
                         resultado_mle_3comp = self.ajustar_modelo_mle_triexponencial_cs(
                             TE, M, sigma=sigma_val, res_lsq=resultado_3comp,
                             delta_f=delta_f, t2_bm_ref=t2_bm_ref, n_coils=n_coils_ef,
                             t2_bm_fijo_us=t2_bm_fijo_us,
                             t2_bw_pw_split=t2_bw_pw_split,
                             t2_bw_suelo_us=t2_bw_suelo_us,
                             t2_pw_techo_factor=t2_pw_techo_factor,
                             t2_pw_techo_us=t2_pw_techo_us,
                             t2_bm_rango_fisiologico_us=t2_bm_rango_fisiologico_us,
                             ventana_prior_relativa=ventana_prior_relativa,
                             modo_bandas_t2=modo_bandas_t2,
                             t2_libre_suelo_us=t2_libre_suelo_us,
                             t2_libre_techo_us=t2_libre_techo_us
                         )
                         if resultado_mle_3comp:
                             self.resultados_modelos['MLE-3-Comp-CS'] = resultado_mle_3comp
                    else:
                         print(f"     ⚠️ MLE omitido: no se pudo estimar sigma válido. sigma_val={sigma_val}")
    else:
        print(f"   ℹ️ Modelos multi-componente omitidos: solo aplican para hueso cortical (actual: {tipo_tejido})")

    self.conjunto = None
    if es_cortical and self.configuracion.get("priors_usados", {}).get("ajuste_conjunto"):
        from priors import techo_pw_efectivo
        marrow = datos.get("Promedio Medula")
        if (marrow is None or len(np.unique(TE)) < 8 or not sigma_val or sigma_val <= 0
                or not np.isfinite(marrow).all() or min(marrow) < 0 or max(marrow) <= 0):
            self.conjunto = {"error": "Se requieren dos ROI válidas, ruido y al menos ocho TE distintos"}
        else:
            top = techo_pw_efectivo(t2_bm_rango_fisiologico_us[0], t2_bw_pw_split,
                                    t2_pw_techo_factor, t2_pw_techo_us)
            self.conjunto = evaluate("joint", te=TE, y=M, marrow=marrow.to_numpy(),
                                     sigma=sigma_val, coils=n_coils_ef, hz=delta_f,
                                     free=[t2_libre_suelo_us, t2_libre_techo_us] if bandas_libres else None,
                                     bands=[t2_bw_suelo_us, t2_bw_pw_split, top,
                                            *t2_bm_rango_fisiologico_us])
    interpretar_resultados_clinicos(self, self.resultados_modelos)
