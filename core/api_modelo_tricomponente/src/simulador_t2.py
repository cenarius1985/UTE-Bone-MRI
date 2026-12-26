"""
Simulador de series T2* — fantasmas con la verdad conocida por construcción.

QUÉ ES Y POR QUÉ EXISTE
-----------------------
Genera la MISMA tabla que produce el extractor a partir de imágenes reales
(`extraerRoi.py:283-295`), pero sintética y con la verdad sabida de antemano. Eso
permite dos cosas que con datos reales no se pueden:

  1. **Probar que el modelo funciona.** Si no se sabe la respuesta correcta, un
     ajuste que no coincide con el dato no dice si falla el modelo o el dato.
  2. **Probar que el modelo AVISA cuando no funciona.** Se inyecta el defecto a
     propósito y se comprueba que sale marcado.

EL CONTRATO: UNA TABLA, NADA MÁS
--------------------------------
El punto de entrada `cargar_datos` acepta un DataFrame directamente
(`relajacionTransversalMono.py:120-126`), así que sintético, Excel del usuario y
producción entran **por el mismo sitio**:

    sintético ─┐
    Excel     ─┼──▶  tabla TE + señal  ──▶  mono / tricomponente
    producción ┘

Que el banco use exactamente la ruta de producción no es elegancia: es lo que
hace que probarlo signifique algo. Un camino propio probaría el banco.

DE DÓNDE SALE ESTE CÓDIGO
-------------------------
No es física nueva. Estaba **duplicada en cuatro ficheros de test** con nombres
distintos (`señal_ideal`, `_senal_ideal`, `_medida`, `_fantasma`). Aquí se
unifica, y los tests pasan a importarla — así el banco enseña exactamente lo que
la suite verifica, y no dos cosas parecidas que pueden divergir.

LAS DOS COLUMNAS QUE NO SON LO MISMO
------------------------------------
`STD Ruido` es la dispersión del **fondo** (aire). Como el fondo de una imagen de
magnitud es Rayleigh, vale `0,655·σ` y **no σ**.
`Desviación Estándar` es la dispersión **intra-ROI** del tejido, y sólo alimenta
las barras de error.

Intercambiarlas produce resultados que parecen razonables y no lo son. Pasó
durante la corrección del core y llevó a una conclusión falsa sobre σ que sólo se
deshizo con un fantasma. Este módulo las rellena bien, por separado.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from priors import DELTA_F_HZ_055T, FACTOR_RAYLEIGH
from t2_julia import evaluate

# ── Protocolo de referencia ──────────────────────────────────────────────────
#: Los 12 TE del estudio (µs). El de 12 200 µs es el de agua y grasa EN FASE a
#: 0,55 T: 1/(3,5 ppm × 42,577 MHz/T × 0,55 T) = 12,2 ms.
TE_PROTOCOLO = np.array([20, 50, 100, 200, 500, 1000, 2500, 4000,
                         8000, 12200, 20000, 25000], dtype=float)

#: Ruido gaussiano por canal, en las unidades de la señal.
SIGMA_DEFECTO = 2.0

#: Tejido cortical sano: tres pools separables. Es la verdad que usan los tests.
VERDAD_CORTICAL = dict(S_bw=100.0, T2_bw=280.0,      # agua ligada / colágeno
                       S_pw=60.0,  T2_pw=6000.0,     # agua de poro
                       S_bm=40.0,  T2_bm=60000.0)    # médula (grasa)


# ── Física ───────────────────────────────────────────────────────────────────

def senal_ideal(verdad: Dict[str, float],
                te_us: np.ndarray = TE_PROTOCOLO,
                delta_f_hz: float = DELTA_F_HZ_055T) -> np.ndarray:
    """
    Señal tricomponente con desplazamiento químico explícito, sin ruido.

        |S_bw·e^(-TE/T2_bw) + S_pw·e^(-TE/T2_pw) + S_bm·e^(-TE/T2_bm)·e^(j2πΔf·TE)|

    La médula entra con **fase**, no sumada en módulo: a 0,55 T la grasa y el agua
    entran y salen de fase cada 12,2 ms, y esa oscilación es justo lo que el
    modelo de tres componentes usa para separarlas. Sumarla sin fase daría un
    fantasma más fácil que la realidad.
    """
    return np.asarray(evaluate("simulate", mode="ideal", te=te_us, base=verdad, hz=delta_f_hz))


def senal_mono(s0: float, t2_us: float,
               te_us: np.ndarray = TE_PROTOCOLO) -> np.ndarray:
    """Decaimiento de un solo pool, sin ruido."""
    return np.asarray(evaluate("simulate", mode="mono", te=te_us, s0=s0, t2=t2_us))


def senal_medula(verdad: Dict[str, float],
                 te_us: np.ndarray = TE_PROTOCOLO,
                 delta_f_hz: float = DELTA_F_HZ_055T) -> np.ndarray:
    """
    ROI de médula del fantasma: agua minoritaria + grasa con shift químico.

    Misma forma que el modelo bi-comp del ancla, `|agua + grasa·e^(j2πΔfTE)|`,
    con la grasa dominante (S_bm·6, como siempre) y un 15 % de agua con T2
    corto. Así el bi-comp tiene DOS pools que separar, sus amplitudes quedan
    lejos del suelo y el ancla puede medirse y congelarse de verdad.
    """
    return np.asarray(evaluate("simulate", mode="marrow", te=te_us, base=verdad, hz=delta_f_hz))


def medir(nu: np.ndarray, sigma: float = SIGMA_DEFECTO,
          n_canales: int = 1, semilla: int = 0) -> np.ndarray:
    """
    Magnitud medida: añade ruido y combina `n_canales` por suma de cuadrados.

    Con `n_canales=1` el resultado es Rician. Con más, es chi no central con
    2N grados de libertad — que es lo que sale de una reconstrucción RSS, donde
    el piso de ruido es mucho más alto. El modelo lo despeja del fondo, así que
    el fantasma tiene que poder generar ambos o no probaría esa rama.
    """
    nu = np.asarray(nu, dtype=float)
    return np.asarray(evaluate("simulate", mode="measure", y=nu.ravel(), sigma=sigma,
                               channels=int(n_canales), seed=int(semilla))).reshape(nu.shape)


def fondo(sigma: float = SIGMA_DEFECTO, n_canales: int = 1,
          n: int = 200_000, semilla: int = 1) -> np.ndarray:
    """
    ROI de ruido: píxeles de aire, sin señal.

    De su media y su desviación se despejan σ y el nº efectivo de canales sin
    necesidad de saber qué reconstrucción se usó — los datos lo dicen.
    """
    return np.asarray(evaluate("simulate", mode="background", n=int(n), sigma=sigma,
                               channels=int(n_canales), seed=int(semilla)))


def construir_tabla(te_us: np.ndarray,
                    senal: np.ndarray,
                    sigma: float = SIGMA_DEFECTO,
                    n_canales: int = 1,
                    senal_medula: Optional[np.ndarray] = None,
                    semilla_fondo: int = 1) -> pd.DataFrame:
    """
    La tabla que entiende el ajuste. Mismas columnas que escribe el extractor.

    `STD Ruido` y `Promedio Ruido` salen de un fondo SIMULADO, no de σ: así el
    ajuste tiene que despejarlos igual que hace con datos reales, y el fantasma
    ejercita esa ruta en vez de saltársela.
    """
    result = evaluate("simulate", mode="table", y=senal, sigma=sigma,
                      channels=int(n_canales), seed=int(semilla_fondo))
    return _tabla(te_us, sigma, senal_medula, result)


def _tabla(te_us, sigma, senal_medula, result):
    te = np.asarray(te_us, dtype=float)
    m = result["y"]
    std_fondo, media_fondo = result["noise_std"], result["noise_mean"]
    snr_db = result["snr"]
    datos: Dict[str, Any] = {
        "TE": te,
        "Promedio": m,
        # Dispersión INTRA-ROI del tejido: no es el ruido del fondo.
        "Desviación Estándar": np.full_like(te, sigma),
        "STD Ruido": np.full_like(te, std_fondo),
        "Promedio Ruido": np.full_like(te, media_fondo),
        "SNR": snr_db,
    }
    if senal_medula is not None:
        datos["Promedio Medula"] = np.asarray(senal_medula, dtype=float)
        datos["STD Medula"] = np.full_like(te, sigma)
    return pd.DataFrame(datos)


# ── Catálogo de escenarios ───────────────────────────────────────────────────
#
# Cada escenario declara QUÉ DEBE PASAR. Eso es lo que lo convierte en prueba y
# no en demostración: un banco que sólo genera casos fáciles confirma, no prueba.

ESCENARIOS: Dict[str, Dict[str, Any]] = {
    # ── Sanos: el modelo debe acertar ────────────────────────────────────────
    "S1_tricomponente_sano": {
        "titulo": "Tricomponente separable",
        "familia": "sano",
        "descripcion": "Tres pools bien distintos y SNR alto. El caso de libro.",
        "espera": "Recupera los tres T2* con menos de un 15 % de error.",
        "params": {"n_canales": 1, "sigma": SIGMA_DEFECTO},
        "rangos": {"sigma": (0.5, 6.0), "n_canales": (1, 1)},
    },
    "S2_mono_puro": {
        "titulo": "Mono-exponencial puro",
        "familia": "sano",
        "descripcion": "Un solo pool. No hay tres componentes que encontrar.",
        "espera": "Recupera T2* con <10 %; el AICc debe preferir el modelo simple.",
        # OJO: si se le fuerza el TRICOMPONENTE, este escenario sale con topes y
        # no fiable — y es CORRECTO: no hay tres pools que separar, así que las
        # amplitudes sobrantes caen a cero. Se juzga por el AICc y por el mono,
        # no por si el tricomponente sale limpio.
        "se_juzga_en": "aicc",
        "params": {"t2_us": 3000.0, "s0": 1000.0, "sigma": SIGMA_DEFECTO},
        "rangos": {"t2_us": (200.0, 60000.0), "sigma": (0.5, 6.0)},
    },
    "S3_grasa_variable": {
        "titulo": "Contaminación de grasa variable",
        "familia": "sano",
        "descripcion": "La fracción de médula sube de testimonial a dominante.",
        "espera": "`fraccion_bm` sigue a la verdad.",
        "params": {"fraccion_bm": 0.20, "sigma": SIGMA_DEFECTO},
        "rangos": {"fraccion_bm": (0.05, 0.40), "sigma": (0.5, 6.0)},
    },
    "S4_snr_bajo": {
        "titulo": "SNR bajo",
        "familia": "sano",
        "descripcion": "El mismo tejido con mucho más ruido.",
        "espera": "El error crece con el ruido, sin saltos ni topes.",
        "params": {"sigma": 15.0},
        "rangos": {"sigma": (5.0, 40.0)},
    },
    "S5_ruido_rss": {
        "titulo": "Ruido chi no central (RSS)",
        "familia": "sano",
        "descripcion": "Reconstrucción que combina canales por suma de cuadrados.",
        "espera": "El σ efectivo y el N se despejan del fondo; el ajuste aguanta.",
        "params": {"n_canales": 20, "sigma": SIGMA_DEFECTO},
        "rangos": {"n_canales": (2, 32), "sigma": (0.5, 6.0)},
    },

    # ── Patológicos: el modelo debe MARCARLO ─────────────────────────────────
    "P1_sin_agua_ligada": {
        "titulo": "Sin agua ligada",
        "familia": "patologico",
        "descripcion": "S_bw = 0: el componente rápido no existe.",
        "espera": "`S_bw` en tope al mínimo y `frac_bw ≈ 0`.",
        "params": {"sigma": SIGMA_DEFECTO},
        "rangos": {"sigma": (0.5, 6.0)},
    },
    "P2_serie_plana": {
        "titulo": "La serie no decae",
        "familia": "patologico",
        "descripcion": "Señal constante: no hay T2* que medir.",
        "espera": "`serie_monotona = false` y el ajuste marcado como no fiable.",
        "params": {"nivel": 500.0, "sigma": SIGMA_DEFECTO},
        "rangos": {"nivel": (100.0, 1000.0), "sigma": (0.5, 6.0)},
    },
    "P3_primer_eco_caido": {
        "titulo": "Eco corto caído",
        "familia": "patologico",
        "descripcion": (
            "El primer eco pierde señal: retardos de gradiente, ringdown de RF o "
            "errores de trayectoria, todos peores en el TE más corto de una UTE."
        ),
        "espera": "Aviso de decaimiento — la curva sube donde no puede subir.",
        "params": {"atenuacion": 0.45, "sigma": SIGMA_DEFECTO},
        "rangos": {"atenuacion": (0.2, 0.8), "sigma": (0.5, 6.0)},
    },
    "P4_componentes_juntos": {
        "titulo": "Componentes no separables",
        "familia": "patologico",
        "descripcion": "T2_bw y T2_pw casi iguales: no hay dos pools distinguibles.",
        "espera": "El AICc debe recomendar 2 componentes, no 3.",
        "params": {"separacion": 1.5, "sigma": SIGMA_DEFECTO},
        "rangos": {"separacion": (1.1, 3.0), "sigma": (0.5, 6.0)},
    },
    "P5_te_corrupto": {
        "titulo": "TE fuera de sitio",
        "familia": "patologico",
        "descripcion": (
            "Un TE mal leído: el caso real de 12 200 µs escrito como 812 200. Ese "
            "punto tiene una palanca enorme en la regresión."
        ),
        "espera": "Se avisa del TE fuera del rango del protocolo.",
        # El AJUSTE no lo marca, y no tiene por qué: un TE fuera de sitio es un
        # problema del DATO, no del modelo. Lo caza `validar_serie` antes de
        # ajustar. Medido: el ajuste sale limpio con R²=0.973 y un T2_bw casi
        # exacto, porque el punto corrupto queda tan lejos que apenas pesa sobre
        # el componente rápido. Por eso hace falta la validación: el ajuste solo
        # nunca lo detectaría.
        "se_juzga_en": "validacion",
        "params": {"factor": 100.0, "indice": 9},
        "rangos": {"factor": (10.0, 100.0)},
    },
    "P6_ruido_puro": {
        "titulo": "Ruido puro",
        "familia": "patologico",
        "descripcion": "Sin señal: sólo fondo.",
        "espera": "`fiable = false`. Un T2* de aquí no es una medida.",
        "params": {"sigma": SIGMA_DEFECTO},
        "rangos": {"sigma": (0.5, 6.0)},
    },
    "P7_senal_aplanada": {
        "titulo": "Decaimiento aplanado",
        "familia": "patologico",
        "descripcion": "Un factor por eco aplana la curva antes de ajustar.",
        "espera": "R² no interpretable, y avisado como tal.",
        "params": {"factor_escala": 0.5, "sigma": SIGMA_DEFECTO},
        "rangos": {"factor_escala": (0.2, 0.9), "sigma": (0.5, 6.0)},
    },
}

FAMILIAS = ("sano", "patologico")


def generar_serie(escenario: str,
                  params: Optional[Dict[str, Any]] = None,
                  semilla: int = 0,
                  te_us: Optional[np.ndarray] = None,
                  delta_f_hz: float = DELTA_F_HZ_055T,
                  con_medula: bool = False) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Construye la tabla de un escenario y devuelve `(df, verdad)`.

    `verdad` lleva los parámetros con los que se generó — es contra lo que se
    compara el ajuste— y `None` en los que no aplican al escenario.

    Reproducible: misma semilla y mismos parámetros → misma tabla, bit a bit.
    Sin eso, un caso interesante no se puede volver a mirar.
    """
    if escenario not in ESCENARIOS:
        raise ValueError(
            f"Escenario {escenario!r} no existe. Disponibles: {sorted(ESCENARIOS)}")

    cfg = ESCENARIOS[escenario]
    p = {**cfg["params"], **(params or {})}
    te = np.asarray(te_us if te_us is not None else TE_PROTOCOLO, dtype=float)
    sigma = float(p.get("sigma", SIGMA_DEFECTO))
    n_canales = int(p.get("n_canales", 1))

    verdad: Dict[str, Any] = {
        "escenario": escenario, "familia": cfg["familia"], "espera": cfg["espera"],
        "semilla": int(semilla), "sigma": sigma, "n_canales": n_canales,
        "delta_f_hz": float(delta_f_hz),
    }
    if not 1 <= n_canales <= 256 or sigma < 0 or semilla < 0:
        raise ValueError("Se requieren 1 a 256 canales, sigma y semilla no negativos.")
    result = evaluate("simulate", mode="series", id=escenario, params=p,
                      te=te, hz=delta_f_hz, base=VERDAD_CORTICAL, marrow=con_medula,
                      sigma=sigma, channels=n_canales, seed=int(semilla))
    verdad.update(result["truth"], generador=result["generator"])
    return _tabla(result["te"], sigma, result["marrow"], result), verdad


def escenario_aleatorio(semilla: Optional[int] = None,
                        familia: Optional[str] = None) -> Tuple[str, Dict[str, Any], int]:
    """
    Sortea escenario, parámetros y semilla. Devuelve `(escenario, params, semilla)`.

    **La semilla se devuelve siempre** para poder reproducir el caso: sin ella,
    un resultado interesante se pierde en cuanto se pulsa el botón otra vez.
    """
    candidatos = [k for k, v in ESCENARIOS.items()
                  if familia is None or v["familia"] == familia]
    if not candidatos:
        raise ValueError(f"Familia {familia!r} no existe. Use una de {FAMILIAS}.")

    options = {k: ESCENARIOS[k].get("rangos", {}) for k in candidatos}
    result = evaluate("simulate", mode="draw", seed=semilla, options=options)
    return result["name"], result["params"], result["seed"]


# Validación de tablas importadas y sintéticas
COLUMNAS_OBLIGATORIAS = ("TE", "Promedio", "STD Ruido")
MIN_ECOS = 4


def validar_serie(df: pd.DataFrame,
                  te_max_esperado_us: float = 30_000.0) -> Dict[str, List[str]]:
    """
    Comprueba una tabla antes de ajustarla. Devuelve `{errores, avisos}`.

    **Errores** impiden ajustar. **Avisos** no: describen algo raro que el usuario
    debe saber pero que puede querer analizar igual.

    No recorta ni rellena nada. Recortar en silencio es lo que ocultó el problema
    del prior de médula durante meses: el número que se mostraba no era el que se
    usaba.
    """
    errores: List[str] = []
    avisos: List[str] = []

    if df is None or len(df) == 0:
        return {"errores": ["La tabla está vacía."], "avisos": []}

    faltan = [c for c in COLUMNAS_OBLIGATORIAS if c not in df.columns]
    if faltan:
        errores.append(f"Faltan columnas obligatorias: {', '.join(faltan)}.")
        return {"errores": errores, "avisos": avisos}

    te = pd.to_numeric(df["TE"], errors="coerce").to_numpy(dtype=float)
    m = pd.to_numeric(df["Promedio"], errors="coerce").to_numpy(dtype=float)

    if len(df) < MIN_ECOS:
        errores.append(f"Hacen falta al menos {MIN_ECOS} ecos; hay {len(df)}.")
    if not np.all(np.isfinite(te)):
        errores.append("Hay TE vacíos o no numéricos.")
    if not np.all(np.isfinite(m)):
        errores.append("Hay valores de 'Promedio' vacíos o no numéricos.")
    if np.any(te[np.isfinite(te)] <= 0):
        errores.append("Hay TE menores o iguales que cero.")
    if np.any(m[np.isfinite(m)] < 0):
        errores.append("Hay señal negativa en 'Promedio'.")

    finitos = np.isfinite(te) & np.isfinite(m)
    if finitos.sum() >= 2:
        orden = np.argsort(te[finitos])
        te_o, m_o = te[finitos][orden], m[finitos][orden]

        # Un TE repetido NO es un error: el protocolo puede repetirlo y es un
        # punto más. Sólo molesta si trae señales muy distintas.
        for val in np.unique(te_o):
            sel = m_o[te_o == val]
            # np.ptp(...), no sel.ptp(): NumPy 2.0 retiró el método del ndarray.
            if sel.size > 1 and np.ptp(sel) > 0.5 * max(abs(sel.mean()), 1e-12):
                avisos.append(
                    f"El TE {val:.0f} µs se repite con señales muy distintas "
                    f"({sel.min():.3g} … {sel.max():.3g}).")

        if te_o.max() > te_max_esperado_us:
            avisos.append(
                f"Hay un TE de {te_o.max():.0f} µs ({te_o.max()/1000:.1f} ms), muy por "
                f"encima del protocolo. Un TE mal escrito arrastra el ajuste entero.")

        n_sube = int(np.sum(np.diff(m_o) > 0))
        if n_sube > len(m_o) // 3:
            avisos.append(
                "La serie no parece un decaimiento: la señal sube en varios tramos.")

    if "STD Ruido" in df.columns:
        std = pd.to_numeric(df["STD Ruido"], errors="coerce").to_numpy(dtype=float)
        if np.all(np.isfinite(std)) and np.all(std <= 0):
            errores.append("'STD Ruido' es cero o negativo: no se puede estimar σ.")

    return {"errores": errores, "avisos": avisos}
