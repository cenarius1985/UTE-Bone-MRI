"""
Corrección de saturación T1 por TR variable — ACTUALMENTE DESACTIVADA.

╔══════════════════════════════════════════════════════════════════════════╗
║  NO ENCENDER SIN LEER "POR QUÉ ESTÁ APAGADA".                            ║
║  En datos multicomponente empeora la médula: −43 % pasa a +76 %.         ║
║  El camino correcto está en "CÓMO SE HACE BIEN".                         ║
╚══════════════════════════════════════════════════════════════════════════╝

QUÉ COMPENSA
------------
El generador de secuencias tenía un bug (corregido en `192470b`) por el que el
TR **encogía al subir el TE**, en vez de mantenerse en el valor pedido:

    TR real = 58.040 ms − TE          (en vez de 60 ms constantes)

o sea de 58.0 ms en el primer eco a 33.0 ms en el último. Confirmado por tres
vías independientes: el `t_excitation` de los `.mat` de trayectoria, los
`mdh.TimeStamp` de los `.dat` ya adquiridos, y el `TotalDuration` que el propio
generador escribe en el `.seq`.

POR QUÉ IMPORTA
---------------
La señal en estado estacionario de un eco de gradiente estropeado es

    S(TE) = M0 · sinα · (1−E1)/(1−cosα·E1) · exp(−TE/T2*),    E1 = exp(−TR/T1)

Con TR constante, todo el primer bloque es una CONSTANTE: el ajuste la absorbe
en la amplitud y el T2* sale intacto. Con el TR encogiendo, ese factor **decrece
con el TE** y se disfraza de decaimiento: el ajuste lo absorbe y devuelve un T2*
sistemáticamente corto.

Magnitud medida (α=30°, T1=700 ms): el eco de 25 ms pierde un 32 % de señal sin
que el T2* intervenga. El sesgo NO es uniforme —despreciable hasta TE=500 µs,
>10 % desde TE=8 ms—, así que en un modelo multicomponente no desplaza un número:
redistribuye amplitud entre componentes.

POR QUÉ ESTÁ APAGADA
--------------------
**Corregir la señal CRUDA con un T1 único no vale para datos multicomponente**, y
en la médula ósea salía PEOR que no corregir. Medido sobre los T2* que usa el
propio modelo:

    componente             T1      T2* real   sin corr   con T1=700
    agua ligada/colágeno   250 ms     400 µs     398        401      ok
    agua de poro           700 ms    3000 µs    2870       3000      ok
    MÉDULA (grasa)         250 ms   80000 µs   45171     140952      ← ROTO

La médula junta los dos peores casos: **T2* larguísimo** —donde el sesgo del TR
es máximo— y **T1 corto de grasa**, muy lejos del T1 promedio que hay que asumir.
Dividir por un factor calculado con un T1 tres veces mayor la sobrecorrige, y el
error pasa de −43 % a +76 %. Sin corregir es menos malo.

Y no es cuestión de calibrar mejor el T1: **cada componente se satura según el
suyo**, así que ningún valor único acierta con los tres a la vez. Con el T1
correcto de cada uno, los tres salen exactos — pero eso no se puede aplicar antes
de separarlos, que es donde vive esta función.

CÓMO SE HACE BIEN (pendiente)
-----------------------------
Meter la saturación **dentro del modelo**, no antes:

    S(TE) = Σ_i  A_i · k(TR(TE), T1_i) · exp(−TE/T2*_i)

con `k` la función de estado estacionario que ya está aquí (`_senal_estacionaria`)
y un T1 por componente. Así cada uno se corrige con el suyo y el ajuste sale
exacto, como demuestra la última columna de la tabla.

Requiere: fijar los T1 de los tres componentes a 0.55 T (bibliografía o medida
propia) y tocar la función del modelo en `relajacionTransversalTri.py`. Las
constantes y `_senal_estacionaria` de este módulo se reutilizan tal cual.

Mientras tanto **el sesgo sigue ahí, sin corregir**: la médula sale ~43 % corta y
el agua de poro ~4 %. El agua ligada —el 20 % de píxeles más rápidos, que es lo
que se reporta hoy— apenas se mueve (400 → 398 µs, −0.5 %).

SI ALGÚN DÍA SE VUELVE A ENCENDER
---------------------------------
Sólo tiene sentido para un ajuste **mono-exponencial de un tejido con un T1
conocido**, poniendo ese T1 en `T1_ASUMIDO_US`. Para el modelo de dos o tres
componentes NO sirve: hay que ir por la vía del modelo, arriba.

Y en cuanto se adquiera con la secuencia corregida (TR fijo) deja de aplicar del
todo: dividiría por un factor que ya no existe e inflaría el T2* justo lo que en
el protocolo viejo lo desinfla. Con `PROTOCOLO_TR_VARIABLE = False` la corrección
es la identidad EXACTA —lo cubre `test_apagada_es_exactamente_la_identidad`—, así
que no hay que borrar nada ni tocar los sitios que la llaman.

MEZCLA DE ESTUDIOS
------------------
Si alguna vez se enciende con datos de los dos protocolos conviviendo, una
bandera global se queda corta: habría que decidir por serie. Hoy no hay dónde
leer el TR (la cabecera no lo registra: los campos del protocolo Siemens son
marcadores del intérprete Pulseq) y deducirlo de los `mdh.TimeStamp` en cada
análisis sería caro.
"""

from __future__ import annotations

import numpy as np

# ── Interruptor ───────────────────────────────────────────────────────────────
#: DESACTIVADA. Ver "POR QUÉ ESTÁ APAGADA" abajo antes de encenderla.
#:
#: Se activó el 2026-07-21 y se apagó el mismo día: corregir la señal CRUDA con
#: un T1 único no vale para datos multicomponente, y en la médula ósea empeoraba
#: el resultado respecto a no corregir nada. Se conserva el módulo porque el
#: diagnóstico y las constantes siguen siendo correctos, y porque el camino
#: bueno (meter la saturación DENTRO del modelo) los reutiliza.
PROTOCOLO_TR_VARIABLE: bool = False

# ── Parámetros del protocolo afectado ─────────────────────────────────────────
#: TR = TR_BASE_US − TE. Medido sobre los 12 TE del protocolo, exacto a la
#: milésima de ms en las tres vías de verificación.
TR_BASE_US: float = 58_040.0

#: Ángulo de excitación, del `.seq` (`flipAngle 30`). OJO: la cabecera Siemens
#: dice 5.0, pero es un marcador del intérprete, no el ángulo que se ejecuta.
ANGULO_GRADOS: float = 30.0

#: T1 asumido para la corrección. 700 ms es un compromiso razonable a 0.55 T
#: entre agua de poro (~700) y los componentes de T1 más corto (~250-300).
#: Ver la tabla de residuales en el docstring antes de cambiarlo.
T1_ASUMIDO_US: float = 700_000.0


def tr_de(te_us: np.ndarray) -> np.ndarray:
    """TR real (µs) que tuvo cada eco en el protocolo con TR variable."""
    return TR_BASE_US - np.asarray(te_us, dtype=np.float64)


def _senal_estacionaria(tr_us: np.ndarray, t1_us: float, alfa_grados: float) -> np.ndarray:
    """Señal relativa en estado estacionario de un eco de gradiente estropeado."""
    alfa = np.deg2rad(alfa_grados)
    e1 = np.exp(-np.asarray(tr_us, dtype=np.float64) / t1_us)
    return np.sin(alfa) * (1.0 - e1) / (1.0 - np.cos(alfa) * e1)


def factor_saturacion(
    te_us: np.ndarray,
    t1_us: float = T1_ASUMIDO_US,
    alfa_grados: float = ANGULO_GRADOS,
) -> np.ndarray:
    """
    Factor por el que el TR variable atenúa cada eco, normalizado al primero.

    Devuelve un vector de unos si `PROTOCOLO_TR_VARIABLE` es False, de modo que
    corregir sea la identidad y no haya que tocar quien llama.

    El primer eco vale 1.0 por construcción: sólo interesa la variación RELATIVA
    entre ecos, que es la que se disfraza de decaimiento. La escala absoluta la
    absorbe la amplitud del ajuste igual que siempre.
    """
    te = np.asarray(te_us, dtype=np.float64)
    if not PROTOCOLO_TR_VARIABLE or te.size == 0:
        return np.ones_like(te)

    s = _senal_estacionaria(tr_de(te), t1_us, alfa_grados)
    # Normalizar al eco MÁS CORTO, no al primero del array: el orden de llegada
    # no está garantizado y normalizar por un eco cualquiera desplazaría toda la
    # curva sin avisar.
    return s / s[np.argmin(te)]


def corregir_senal(
    te_us: np.ndarray,
    senal: np.ndarray,
    t1_us: float = T1_ASUMIDO_US,
    alfa_grados: float = ANGULO_GRADOS,
) -> np.ndarray:
    """
    Deshace la atenuación por TR variable, dividiendo cada eco por su factor.

    `senal` puede tener el eje de ecos en la ÚLTIMA dimensión —(Ny, Nx, Ne) del
    ajuste pixel-wise— o ser un vector (Ne,) de una ROI. En ambos casos el
    broadcasting de numpy alinea el factor con el último eje.

    Si la bandera está desactivada devuelve la señal intacta.
    """
    factor = factor_saturacion(te_us, t1_us, alfa_grados)
    if np.allclose(factor, 1.0):
        return senal
    return np.asarray(senal, dtype=np.float64) / factor


def descripcion() -> str:
    """Una línea para el log, que deje rastro de si la corrección está activa."""
    if not PROTOCOLO_TR_VARIABLE:
        return "Saturación T1: sin corregir (protocolo de TR fijo)."
    return (
        f"Saturación T1 CORREGIDA por TR variable "
        f"(TR = {TR_BASE_US/1000:.3f} ms − TE, α = {ANGULO_GRADOS:.0f}°, "
        f"T1 asumido = {T1_ASUMIDO_US/1000:.0f} ms). "
        "Desactivar al terminar el estudio: PROTOCOLO_TR_VARIABLE = False."
    )
