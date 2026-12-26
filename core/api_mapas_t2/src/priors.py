"""
Priors del modelo tricomponente — una sola fuente de verdad.

POR QUÉ EXISTE ESTE MÓDULO
--------------------------
Los mismos números estaban escritos tres veces en `relajacionTransversalTri.py`
(bounds del LSQ, bounds del MLE y bounds del 2-comp) y una cuarta en el `clip`
de `utils_relajacion.py`. Cuatro copias que pueden divergir sin que nadie se
entere, de un valor que **decide el resultado**.

Y no eran sólo copias: eran copias ESCONDIDAS. Un supuesto que manda sobre el
ajuste no puede vivir en la línea 561 de una función de 300 líneas.

EL PROBLEMA QUE MOTIVÓ EL CAMBIO
--------------------------------
El prior de médula se medía de la ROI del propio sujeto y se aplastaba con
`np.clip(t2_medido, 30, 120 ms)`. Resultado medido sobre los análisis guardados:
**49 de 80 (61 %) tienen `T2_bm` clavado exactamente en un tope** — 180,00 ms
×13, 60,00 ×21, 45,00 ×11, 15,00 ×4, que son `1.5×` y `0.5×` de los valores de
clip. Con dos decimales repetidos 21 veces eso no es una medida: es el borde de
la caja.

O sea que el comportamiento habitual ya era de facto un valor fijo, sólo que
arbitrario y oculto. Poner el fijo por defecto no cambia lo que pasa: lo hace
visible y elegible.

LOS DOS MODOS
-------------
    fijo        (defecto)  T2_bm se CONGELA en `T2_BM_FIJO_US_DEFECTO`.
                           El ajuste pasa de 6 parámetros libres a 5.
                           ROIs necesarias: cortical + ruido.

    roi_medula             T2_bm se acota a ±50 % del valor medido en la ROI
                           de médula del sujeto, como se venía haciendo.
                           ROIs necesarias: cortical + médula + ruido.

`S_bm` sigue libre en AMBOS modos: la CANTIDAD de grasa varía entre sujetos, su
T2* no. Congelar la amplitud sería un supuesto muy distinto y mucho peor.
"""

from __future__ import annotations

from typing import Literal, Tuple

# ── Modos ────────────────────────────────────────────────────────────────────

OrigenT2BM = Literal["fijo", "roi_medula"]

ORIGEN_T2BM_FIJO: OrigenT2BM = "fijo"
ORIGEN_T2BM_ROI: OrigenT2BM = "roi_medula"
ORIGENES_T2BM = (ORIGEN_T2BM_FIJO, ORIGEN_T2BM_ROI)

ORIGEN_T2BM_DEFECTO: OrigenT2BM = ORIGEN_T2BM_FIJO


# ── Ancla de T2_bm en modo `fijo` ────────────────────────────────────────────

#: Valor por defecto del ancla, decidido el 2026-07-22: **50 ms**.
#:
#: Es el centro del rango [30, 120] ms que el código ya usaba como ventana
#: fisiológica de médula. Se descartó usar los 80 ms de
#: `T2_FAT_MARROW_055T_US` (api_mapas_t2) porque **no está validado en estos
#: datos**, y ponerlo por inercia repetiría el error de fondo: dar por buena una
#: cifra sin respaldo sólo porque ya estaba escrita en algún sitio.
#:
#: Editable desde la petición de análisis, así que puede cambiarse sin tocar
#: código en cuanto haya una medida mejor.
T2_BM_FIJO_US_DEFECTO: float = 50_000.0

#: Rango admitido para el ancla editable. No es fisiología fina: es un cinturón
#: contra el dedo gordo — un 50 escrito en µs en vez de ms, o un 5000 en ms.
#: 10 ms (no 20): la médula TRABECULAR real de los sujetos mide
#: 10-20 ms (susceptibilidad de las trabéculas) y el ancla congelado
#: debe poder caer ahí — ver el rango fisiológico editable.
T2_BM_FIJO_US_MIN: float = 10_000.0
T2_BM_FIJO_US_MAX: float = 150_000.0


# ── Ventana del prior en modo `roi_medula` ───────────────────────────────────

#: Anchura relativa de la ventana alrededor del valor MEDIDO: ±50 %.
#: Con el prior fijo no se usa; con el medido, decide cuánta libertad queda.
VENTANA_PRIOR_RELATIVA: float = 0.5

#: Rango fisiológico de médula al que se recortaba el valor medido. El recorte
#: se conserva —un prior fuera de aquí no es médula— pero **deja de ser
#: silencioso**: ver `utils_relajacion`, que ahora avisa y sugiere el modo fijo.
T2_BM_RANGO_FISIOLOGICO_US: Tuple[float, float] = (30_000.0, 120_000.0)


# ── Otros priors del modelo (inventario) ─────────────────────────────────────

#: Frontera agua ligada / agua de poro. **Es el prior más influyente del
#: modelo**, más que el de médula, y hasta ahora estaba igual de escondido: se
#: observó `T2_bw` pegado EXACTAMENTE aquí sobre datos reales — y se volvió a
#: observar en la verificación de la Etapa 5, en 2 de 3 sujetos.
T2_BW_PW_SPLIT_US_DEFECTO: float = 1_500.0
T2_BW_PW_SPLIT_US_MIN: float = 300.0
T2_BW_PW_SPLIT_US_MAX: float = 5_000.0

#: Desplazamiento químico agua-grasa a 0,55 T. NO es arbitrario: sale de
#: 3,5 ppm × 42,577 MHz/T × 0,55 T = 81,96 Hz.
#:
#: Es editable porque el campo real de un escáner no es exactamente su valor
#: nominal, y porque el desplazamiento en ppm varía algo con la composición de
#: la grasa. Pero **no es un parámetro de ajuste**: moverlo sin recalcular la
#: física es cambiar un dato conocido por uno inventado. El rango admitido es
#: estrecho a propósito.
DELTA_F_HZ_055T: float = 82.0
DELTA_F_HZ_MIN: float = 60.0
DELTA_F_HZ_MAX: float = 110.0


# ── Priors extendidos (2026-08-15: NADA hardcodeado en los bounds) ───────────
#
# Antes de esta sección, el suelo de T2_bw (20 µs), el factor del techo de
# T2_pw (×2), la ventana ±50 % del prior de médula, el rango fisiológico y los
# tres factores del mono vivían hardcodeados en las listas de bounds (el suelo
# y el factor ×2, DUPLICADOS en LSQ y MLE). Ahora son priors como los demás:
# elegibles, con rango validado, y viajan en `priors_usados` con cada análisis.
#
# Los DEFAULTS son exactamente los valores de antes — esta etapa no cambia
# ningún ajuste que use los defectos; los hace visibles y elegibles.

#: Suelo del pool ultrashort (agua ligada). Antes `20.0` en dos bounds.
T2_BW_SUELO_US_DEFECTO: float = 20.0
T2_BW_SUELO_US_MIN: float = 5.0
T2_BW_SUELO_US_MAX: float = 500.0

#: (El factor del techo del pool corto vivía aquí como prior editable.
#: P6-bis lo retiró: ver T2_PW_TECHO_FACTOR_ESTRUCTURAL más abajo.)

#: Anchura relativa de la ventana del prior medido (±). Rango de edición.
VENTANA_PRIOR_RELATIVA_MIN: float = 0.1
VENTANA_PRIOR_RELATIVA_MAX: float = 0.9

#: Cinturón de edición del rango fisiológico de médula [lo, hi] µs.
T2_BM_RANGO_FISIOLOGICO_EDICION_US: Tuple[float, float] = (10_000.0, 200_000.0)

#: Factores del mono: rango de edición (el defecto es el valor histórico).

# ── P6 (2026-08-15): el techo del pool largo, visible y editable ─────────────
#
# Un ajuste real salió con T2_pw = 15.000 ms — EXACTAMENTE el techo derivado
# max(suelo_BM, frontera × factor): en modo roi_medula con ref = 30 ms y
# ventana ±50 %, el suelo de BM vale 15 ms y manda sobre frontera×factor.
# Ese 15 no estaba en NINGÚN panel: era un límite derivado, invisible, y el
# usuario no podía ni verlo ni editarlo. Dos cosas entran aquí:
#
#   1. `t2_pw_techo_us` — tope EXPLÍCITO del pool largo. Entra al max() como
#      un ingrediente más, así que sólo puede LEVANTAR el techo: nunca crea
#      los huecos del eje T2* que las bandas contiguas eliminaron. Con 0
#      queda inactivo y el comportamiento es el histórico.
#   2. `t2_bw_pw_split_rango_edicion_us` — el RANGO dentro del cual se puede
#      mover la frontera. Antes eran los MIN/MAX fijos (300–5000 µs): el
#      usuario que necesitaba 8 ms se estrellaba con el 5000. Mismo tratamiento
#      que el rango fisiológico de médula: par editable con cinturón externo.
#
# El FACTOR del techo sigue siendo prior EDITABLE (petición expresa del
# usuario tras retractarse de retirarlo: "no quiero que quede hardcodeado").
# Lo que se retiró el mismo día fue su RANGO DE EDICIÓN (el meta-rango que
# decidía entre qué valores se podía mover): sólo produjo estados inválidos
# (rango que no contenía al valor, cinturones invisibles). El factor admite
# directamente [1, 10]×, FIJO y visible en la nota del panel.

#: Tope explícito del pool largo (µs). 0 = desactivado.
T2_PW_TECHO_US_DEFECTO: float = 0.0
#: Cinturón externo del tope explícito: hasta 200 ms (rango de médula incluido).
T2_PW_TECHO_EDICION_US: Tuple[float, float] = (0.0, 200_000.0)

#: Rango de edición de la frontera BW/PW (µs). Defecto = los MIN/MAX históricos.
T2_BW_PW_SPLIT_RANGO_EDICION_DEFECTO_US: Tuple[float, float] = (300.0, 5_000.0)
#: Cinturón externo: la frontera sigue siendo un T2* de agua ligada/poro temprana.
T2_BW_PW_SPLIT_CINTURON_US: Tuple[float, float] = (50.0, 50_000.0)

#: Factor del techo del pool largo (× la frontera). Editable con rango FIJO
#: y visible: <1 invierte las bandas (techo bajo el suelo del propio pool);
#: >10 con frontera de 5 ms pone el techo en 50 ms, territorio de médula.
T2_PW_TECHO_FACTOR_DEFECTO: float = 2.0
T2_PW_TECHO_FACTOR_MIN: float = 1.0
T2_PW_TECHO_FACTOR_MAX: float = 10.0


# ── P7 (2026-08-24): modo de bandas libres ───────────────────────────────────
#
# El modo contiguo ata el techo del agua de poro al prior de médula
# (techo_pw = max(suelo BM, frontera × factor)) y produce paredes derivadas
# que ningún campo configura: el T2_pw = 15.000 ms clavado del 24-08 (suelo =
# frontera propia, pool vacío) y el del 23-08 (techo = suelo de la ventana de
# médula tras el clip a 30 ms). El modo libre es la referencia diagnóstica:
# los TRES T2* buscan en un rango único editable y todo lo demás
# (frontera, suelo BW, factor, tope explícito, origen_t2_bm completo) queda
# anulado. Si libre y contiguo coinciden, los priors no están decidiendo; si
# difieren, sí.
#
# El suelo NO es 0 aunque se pida "0 a 120": el primer eco del protocolo está
# a 30 µs y una componente más rápida ya decayó antes de medir nada — no es
# información, es ruido para el optimizador. El campo admite valores bajos,
# pero el defecto es 30 µs.

MODO_BANDAS_CONTIGUAS = "contiguas"
MODO_BANDAS_LIBRE = "libre"
MODOS_BANDAS_T2 = (MODO_BANDAS_CONTIGUAS, MODO_BANDAS_LIBRE)
MODO_BANDAS_T2_DEFECTO: str = MODO_BANDAS_CONTIGUAS

#: Rango único de los tres T2* en modo libre (µs). El techo sigue el mismo
#: cinturón de cordura que el tope absoluto del mono: por encima de 300 ms
#: no hay tejido que esta secuencia (ventana de ~25 ms) pueda medir.
T2_LIBRE_SUELO_US_DEFECTO: float = 30.0
T2_LIBRE_SUELO_EDICION_US: Tuple[float, float] = (1.0, 5_000.0)
T2_LIBRE_TECHO_US_DEFECTO: float = 300_000.0
T2_LIBRE_TECHO_EDICION_US: Tuple[float, float] = (10_000.0, 300_000.0)


def techo_pw_efectivo(t2_bm_min: float, t2_bw_pw_split_us: float,
                      t2_pw_techo_factor: float = T2_PW_TECHO_FACTOR_DEFECTO,
                      t2_pw_techo_us: float = 0.0) -> float:
    """
    El TECHO real del pool largo (µs): max(suelo de BM, frontera × factor,
    tope explícito).

    Los tres ingredientes son priors editables (el suelo de BM llega aquí desde
    `bounds_t2_bm`); el resultado es DERIVADO, y por eso se imprime y se
    registra con el análisis — un límite que nadie configuró fue justo lo que
    motivó esta etapa (T2_pw clavado en 15.000 ms sin rastro de dónde salía).
    """
    return max(t2_bm_min, t2_bw_pw_split_us * t2_pw_techo_factor, t2_pw_techo_us)


T2_MONO_FACTOR_TECHO_MIN: float = 4.0
T2_MONO_FACTOR_TECHO_MAX: float = 20.0
T2_MONO_FACTOR_SUELO_MIN: float = 0.2
T2_MONO_FACTOR_SUELO_MAX: float = 1.0
T2_MONO_TECHO_ABSOLUTO_EDICION_US: Tuple[float, float] = (100_000.0, 1_000_000.0)


# ── Límites del ajuste mono-exponencial ──────────────────────────────────────
#
# Los de antes NO eran físicos, eran del protocolo por accidente:
#
#     t2_min = TE[1] - TE[0]        ← la separación entre los dos primeros ecos
#     t2_max = max(TE) * 20         ← veinte veces el último eco, sin motivo
#
# Con los TE del estudio salía [30, 500 000] µs: un techo de medio segundo para
# una secuencia que observa 25 ms. Cambiar el protocolo movía los dos límites sin
# que nadie lo decidiera, y un TE mal leído los movía todavía más — con el TE de
# 812 ms que se encontró en los datos, el techo se habría ido a **16 segundos**.
#
# El criterio ahora es explícito y sale de qué puede MEDIR la secuencia:
#
#   Techo. Un T2* mucho mayor que la ventana observada no se puede medir: la
#   señal apenas decae y el ajuste no lo distingue de una recta.
#
#   Suelo. Un T2* mucho menor que el primer eco ya ha decaído antes de que se
#   mida nada. La mitad del TE más corto es un suelo generoso.
#
# Siguen dependiendo del protocolo —tienen que hacerlo, es lo que se puede
# medir— pero por una razón que se puede defender, no por un factor inventado.
#
# SOBRE EL FACTOR 8, Y POR QUÉ NO ES 5
# ------------------------------------
# El primer intento fue 5 (una caída del 18 % en la ventana, que parecía el
# límite de lo que aún tiene forma de exponencial). Con los TE del estudio eso
# da un techo de 125 ms — y el banco de tejido sano lo cazó al instante: la
# GRASA, con un T2* de 120 ms perfectamente legítimo, salía marcada en tope.
#
# El criterio del 18 % era una elección mía; que la grasa tenga ~120 ms es un
# hecho físico. Cuando un umbral inventado contradice un dato conocido, el que
# se mueve es el umbral. Con 8 el techo queda en 200 ms: sigue siendo 2,5 veces
# más estrecho que el 20 de antes, y no muerde ningún tejido esperado.
#
# PENDIENTE (§7.1): el techo correcto es **por tipo de tejido**, no uno solo
# para todos. `_aplicar_configuracion_tejido` ya reparte parámetros por tejido y
# es el sitio natural. Con un techo único hay que elegir entre morder la grasa o
# ser laxo con el cortical; por tejido no habría que elegir.
T2_MONO_FACTOR_TECHO: float = 8.0
T2_MONO_FACTOR_SUELO: float = 0.5

#: Tope absoluto de cordura, por si llega un TE disparatado. 300 ms ya está muy
#: por encima de cualquier tejido que esta secuencia pueda medir.
T2_MONO_TECHO_ABSOLUTO_US: float = 300_000.0


def bounds_t2_mono(te_us, factor_techo: float | None = None,
                   factor_suelo: float | None = None,
                   techo_absoluto_us: float | None = None) -> Tuple[float, float]:
    """
    Límites de T2* para el ajuste mono, derivados de la ventana de ecos.

    `te_us` es el vector de TE; se usan su mínimo y su máximo — **no** el primer
    y el último elemento, que asumían un orden que nadie garantiza.

    Los tres factores son priors editables (2026-08-15); sin valores usan los
    defectos históricos, así los llamadores viejos no cambian.
    """
    import numpy as _np
    f_techo = T2_MONO_FACTOR_TECHO if factor_techo is None else factor_techo
    f_suelo = T2_MONO_FACTOR_SUELO if factor_suelo is None else factor_suelo
    t_abs = T2_MONO_TECHO_ABSOLUTO_US if techo_absoluto_us is None else techo_absoluto_us
    te = _np.asarray(te_us, dtype=float)
    te = te[_np.isfinite(te) & (te > 0)]
    if te.size == 0:
        return (20.0, t_abs)
    suelo = max(1.0, float(te.min()) * f_suelo)
    techo = min(float(te.max()) * f_techo, t_abs)
    if techo <= suelo:
        techo = suelo * 10.0
    return (suelo, techo)


#: El fondo de una imagen de MAGNITUD es Rayleigh, no gaussiano: su desviación
#: típica vale `sqrt(2 - pi/2) * sigma ≈ 0.655 * sigma`. Tomar la STD del fondo
#: como sigma lo subestima en un factor 1.53.
#:
#: El tricomponente ya lo corregía (`estimar_ruido_desde_fondo`); el mono no, y
#: por eso su sigma se pegaba al techo: con bounds [0.5, 2] x STD, el sigma
#: verdadero cae al 76 % del máximo, así que el ajuste empuja contra él en cuanto
#: hay el menor sesgo. Se veía como `sigma@max(...)` en los tres sujetos reales.
FACTOR_RAYLEIGH: float = 0.6551363636  # sqrt(2 - pi/2)


def sigma_desde_std_fondo(std_fondo: float) -> float:
    """Sigma real a partir de la STD del fondo de una imagen de magnitud."""
    return float(std_fondo) / FACTOR_RAYLEIGH


def _validar_rango(nombre: str, valor: float, lo: float, hi: float,
                   unidad: str = "") -> float:
    """Comprueba y devuelve, o lanza. Nunca recorta — ver `validar_t2_bm_fijo_us`."""
    v = float(valor)
    if not (lo <= v <= hi):
        raise ValueError(
            f"{nombre} = {v:g}{unidad} fuera del rango admitido "
            f"[{lo:g}, {hi:g}]{unidad}."
        )
    return v


def validar_t2_bw_pw_split_us(valor: float,
                              rango_edicion=None) -> float:
    """
    Frontera agua ligada / agua de poro, en µs.

    Desde P6 el rango admitido es EDITABLE (como el fisiológico de médula):
    sin `rango_edicion` se usa el defecto histórico [300, 5000] µs, así los
    llamadores viejos no cambian.
    """
    lo, hi = (tuple(rango_edicion) if rango_edicion is not None
              else T2_BW_PW_SPLIT_RANGO_EDICION_DEFECTO_US)
    return _validar_rango("t2_bw_pw_split_us", valor, lo, hi, " µs")


def _validar_par(nombre: str, valor, cinturon: Tuple[float, float],
                 unidad: str = "") -> Tuple[float, float]:
    """Par [lo, hi] con lo < hi, ambos dentro del cinturón externo."""
    try:
        lo, hi = float(valor[0]), float(valor[1])
    except (TypeError, ValueError, IndexError) as exc:
        raise ValueError(
            f"{nombre} debe ser [lo, hi]; llegó {valor!r}.") from exc
    c_lo, c_hi = cinturon
    if not (c_lo <= lo < hi <= c_hi):
        raise ValueError(
            f"{nombre} = [{lo:g}, {hi:g}]{unidad} inválido: se espera "
            f"lo < hi dentro de [{c_lo:g}, {c_hi:g}]{unidad}.")
    return (lo, hi)


def validar_t2_bw_pw_split_rango_edicion_us(valor) -> Tuple[float, float]:
    """Rango de edición de la frontera BW/PW (µs), dentro del cinturón."""
    return _validar_par("t2_bw_pw_split_rango_edicion_us", valor,
                        T2_BW_PW_SPLIT_CINTURON_US, " µs")


def validar_t2_pw_techo_us(valor: float, t2_bw_pw_split_us: float) -> float:
    """
    Tope explícito del pool largo (µs). 0 = desactivado.

    Si se activa, no puede quedar por debajo de la frontera BW/PW: sería un
    techo por debajo del suelo del propio pool. Da igual que quede por debajo
    del suelo de BM o de frontera×factor: el max() simplemente lo ignora.
    """
    v = float(valor)
    if v != 0.0:
        _lo, hi = T2_PW_TECHO_EDICION_US
        _validar_rango("t2_pw_techo_us", v, t2_bw_pw_split_us, hi, " µs")
    return v


def validar_delta_f_hz(valor: float) -> float:
    """Desplazamiento agua-grasa, en Hz."""
    return _validar_rango("delta_f_hz", valor,
                          DELTA_F_HZ_MIN, DELTA_F_HZ_MAX, " Hz")


def priors_efectivos(configuracion: dict) -> dict:
    """
    Los priors con los que se va a ajustar, ya validados y con los defectos
    puestos donde no llegó nada.

    Es lo que hay que **guardar con el análisis**. Un prior editable que no se
    registra hace los resultados irreproducibles, que es peor que tenerlo
    escondido: al menos escondido era siempre el mismo.

    Desde 2026-08-15 incluye TODOS los priores del modelo (antes sólo ancla /
    split / Δf): los bounds de LSQ/MLE/2-comp ya no tienen ningún número
    hardcodeado — leen de aquí. Desde P6 (mismo día) incluye además el tope
    explícito del pool largo y el rango de EDICIÓN de la frontera: el límite
    invisible que clavó un T2_pw en 15.000 ms ya no puede existir. El factor
    del techo sigue editable (rango fijo visible [1, 10]×); lo que se retiró
    fue su meta-rango de edición, que sólo produjo estados inválidos.
    """
    cfg = configuracion or {}
    origen = cfg.get("origen_t2_bm", ORIGEN_T2BM_DEFECTO)
    if origen not in ORIGENES_T2BM:
        raise ValueError(f"origen_t2_bm = {origen!r} no reconocido; "
                         f"esperado uno de {ORIGENES_T2BM}.")

    # El rango de edición se valida ANTES que la frontera que gobierna, y el
    # tope explícito después de ella — su suelo es la propia frontera.
    # Los DOS pares admiten None explícito: el schema de la API los declara
    # Optional=None («no llegó»), y colar ese None al validador reventaba con
    # un 500 en vez de caer al defecto. Latente en producción — la UI siempre
    # manda valores; lo veía cualquier llamada directa sin el par.
    rango_split = validar_t2_bw_pw_split_rango_edicion_us(
        cfg.get("t2_bw_pw_split_rango_edicion_us")
        or T2_BW_PW_SPLIT_RANGO_EDICION_DEFECTO_US)
    split = validar_t2_bw_pw_split_us(
        cfg.get("t2_bw_pw_split_us", T2_BW_PW_SPLIT_US_DEFECTO),
        rango_edicion=rango_split)

    return {
        "origen_t2_bm": origen,
        # Congelar el ancla medido (sólo roi_medula): 5 libres con ancla del
        # sujeto. Se registra SIEMPRE que el origen lo permita — incluso en
        # False — para que priors_usados diga qué regla corrió.
        "congelar_ancla_medida": (validar_congelar_ancla_medida(
            cfg.get("congelar_ancla_medida", CONGELAR_ANCLA_MEDIDA_DEFECTO))
            if origen == ORIGEN_T2BM_ROI else False),
        # Sólo tiene sentido en modo fijo; en el otro sale de la ROI y guardar
        # un número que no se usó induciría a error.
        "t2_bm_fijo_us": (validar_t2_bm_fijo_us(
            cfg.get("t2_bm_fijo_us", T2_BM_FIJO_US_DEFECTO))
            if origen == ORIGEN_T2BM_FIJO else None),
        "t2_bw_pw_split_us": split,
        "delta_f_hz": validar_delta_f_hz(
            cfg.get("delta_f_hz", DELTA_F_HZ_055T)),
        # ── Extendidos: los ex-bounds hardcodeados ──
        "t2_bw_suelo_us": validar_t2_bw_suelo_us(
            cfg.get("t2_bw_suelo_us", T2_BW_SUELO_US_DEFECTO)),
        "t2_pw_techo_factor": validar_t2_pw_techo_factor(
            cfg.get("t2_pw_techo_factor", T2_PW_TECHO_FACTOR_DEFECTO)),
        "sigma_prior_bm_relativa": _validar_rango(
            "sigma_prior_bm_relativa", cfg.get("sigma_prior_bm_relativa", 0.0), 0., 1.),
        "ventana_prior_relativa": validar_ventana_prior_relativa(
            cfg.get("ventana_prior_relativa", VENTANA_PRIOR_RELATIVA)),
        "t2_bm_rango_fisiologico_us": validar_t2_bm_rango_fisiologico_us(
            cfg.get("t2_bm_rango_fisiologico_us")
            or T2_BM_RANGO_FISIOLOGICO_US),
        "t2_mono_factor_techo": validar_t2_mono_factor_techo(
            cfg.get("t2_mono_factor_techo", T2_MONO_FACTOR_TECHO)),
        "t2_mono_factor_suelo": validar_t2_mono_factor_suelo(
            cfg.get("t2_mono_factor_suelo", T2_MONO_FACTOR_SUELO)),
        "t2_mono_techo_absoluto_us": validar_t2_mono_techo_absoluto_us(
            cfg.get("t2_mono_techo_absoluto_us", T2_MONO_TECHO_ABSOLUTO_US)),
        # ── P6: tope explícito + rango de edición de la frontera ──
        "t2_pw_techo_us": validar_t2_pw_techo_us(
            cfg.get("t2_pw_techo_us", T2_PW_TECHO_US_DEFECTO), split),
        "t2_bw_pw_split_rango_edicion_us": rango_split,
        # ── P7: modo de bandas + rango único en modo libre. Los priors de
        # bandas siguen validándose (el perfil guarda la forma completa y el
        # modo se puede apagar); en modo libre el ajuste no los consulta.
        "modo_bandas_t2": validar_modo_bandas_t2(
            cfg.get("modo_bandas_t2", MODO_BANDAS_T2_DEFECTO)),
        "t2_libre_suelo_us": validar_t2_libre_suelo_us(
            cfg.get("t2_libre_suelo_us", T2_LIBRE_SUELO_US_DEFECTO)),
        "t2_libre_techo_us": validar_t2_libre_techo_us(
            cfg.get("t2_libre_techo_us", T2_LIBRE_TECHO_US_DEFECTO),
            cfg.get("t2_libre_suelo_us", T2_LIBRE_SUELO_US_DEFECTO)),
    }


# ── Validadores de los priores extendidos ────────────────────────────────────

def validar_t2_bw_suelo_us(valor: float) -> float:
    return _validar_rango("t2_bw_suelo_us", valor,
                          T2_BW_SUELO_US_MIN, T2_BW_SUELO_US_MAX, " µs")


def validar_t2_pw_techo_factor(valor: float) -> float:
    """Factor del techo del pool largo (×), rango fijo y visible [1, 10]."""
    return _validar_rango("t2_pw_techo_factor", valor,
                          T2_PW_TECHO_FACTOR_MIN, T2_PW_TECHO_FACTOR_MAX, "×")


def validar_modo_bandas_t2(valor) -> str:
    """Modo de bandas de los T2*: contiguas (histórico) o libre (P7)."""
    if valor not in MODOS_BANDAS_T2:
        raise ValueError(
            f"modo_bandas_t2 = {valor!r} no reconocido; esperado uno de "
            f"{MODOS_BANDAS_T2}.")
    return valor


def validar_t2_libre_suelo_us(valor: float) -> float:
    """Suelo del rango único de T2* en modo libre (µs)."""
    lo, hi = T2_LIBRE_SUELO_EDICION_US
    return _validar_rango("t2_libre_suelo_us", valor, lo, hi, " µs")


def validar_t2_libre_techo_us(valor: float, suelo_us: float) -> float:
    """
    Techo del rango único de T2* en modo libre (µs).

    Debe quedar POR ENCIMA del suelo: un rango vacío no deja nada que ajustar.
    """
    lo, hi = T2_LIBRE_TECHO_EDICION_US
    v = _validar_rango("t2_libre_techo_us", valor, lo, hi, " µs")
    if v <= suelo_us:
        raise ValueError(
            f"t2_libre_techo_us = {v:g} µs no puede quedar por debajo del "
            f"suelo libre ({suelo_us:g} µs): el rango quedaría vacío.")
    return v


#: Congelar T2_bm en el valor MEDIDO por el bi-comp de la ROI de médula
#: (sólo aplica con origen_t2_bm='roi_medula'). El ajuste queda en 5 libres
#: con un ancla del propio sujeto en vez de la ventana ±ventana_prior_relativa.
CONGELAR_ANCLA_MEDIDA_DEFECTO: bool = False


def validar_congelar_ancla_medida(valor) -> bool:
    if isinstance(valor, bool):
        return valor
    raise ValueError(
        "congelar_ancla_medida debe ser booleano "
        f"(llegó {type(valor).__name__}: {valor!r})")


def validar_ventana_prior_relativa(valor: float) -> float:
    return _validar_rango("ventana_prior_relativa", valor,
                          VENTANA_PRIOR_RELATIVA_MIN,
                          VENTANA_PRIOR_RELATIVA_MAX)


def validar_t2_bm_rango_fisiologico_us(valor) -> Tuple[float, float]:
    """Par [lo, hi] µs con lo < hi, ambos dentro del cinturón de edición."""
    try:
        lo, hi = float(valor[0]), float(valor[1])
    except (TypeError, ValueError, IndexError) as exc:
        raise ValueError(
            f"t2_bm_rango_fisiologico_us debe ser [lo, hi] en µs; "
            f"llegó {valor!r}.") from exc
    cint_lo, cint_hi = T2_BM_RANGO_FISIOLOGICO_EDICION_US
    if not (cint_lo <= lo < hi <= cint_hi):
        raise ValueError(
            f"t2_bm_rango_fisiologico_us = [{lo:g}, {hi:g}] µs inválido: se "
            f"espera lo < hi dentro de [{cint_lo:g}, {cint_hi:g}] µs.")
    return (lo, hi)


def validar_t2_mono_factor_techo(valor: float) -> float:
    return _validar_rango("t2_mono_factor_techo", valor,
                          T2_MONO_FACTOR_TECHO_MIN, T2_MONO_FACTOR_TECHO_MAX, "×")


def validar_t2_mono_factor_suelo(valor: float) -> float:
    return _validar_rango("t2_mono_factor_suelo", valor,
                          T2_MONO_FACTOR_SUELO_MIN, T2_MONO_FACTOR_SUELO_MAX, "×")


def validar_t2_mono_techo_absoluto_us(valor: float) -> float:
    lo, hi = T2_MONO_TECHO_ABSOLUTO_EDICION_US
    return _validar_rango("t2_mono_techo_absoluto_us", valor, lo, hi, " µs")


def validar_t2_bm_fijo_us(valor: float) -> float:
    """
    Comprueba que el ancla cae en el rango admitido, y devuelve el valor.

    Lanza `ValueError` en vez de recortar en silencio: recortar es justo lo que
    ocultó el problema del prior medido durante meses. Si el número está mal,
    hay que decirlo, no arreglarlo por detrás.
    """
    v = float(valor)
    if not (T2_BM_FIJO_US_MIN <= v <= T2_BM_FIJO_US_MAX):
        raise ValueError(
            f"t2_bm_fijo_us = {v:.0f} µs ({v/1000:.1f} ms) fuera del rango "
            f"admitido [{T2_BM_FIJO_US_MIN/1000:.0f}, "
            f"{T2_BM_FIJO_US_MAX/1000:.0f}] ms. ¿Se pasó en ms en vez de µs?"
        )
    return v


def ventana_prior_medido(t2_bm_ref: float,
                         ventana_relativa: float | None = None) -> Tuple[float, float]:
    """Ventana [min, max] alrededor del prior MEDIDO en la ROI de médula."""
    ref = float(t2_bm_ref)
    w = VENTANA_PRIOR_RELATIVA if ventana_relativa is None else ventana_relativa
    return (ref * (1.0 - w), ref * (1.0 + w))


def bounds_t2_bm(t2_bm_ref: float | None,
                 rango_fisiologico_us: Tuple[float, float] | None = None,
                 ventana_relativa: float | None = None) -> Tuple[float, float]:
    """
    Límites de `T2_bm` cuando el parámetro sigue siendo LIBRE.

    Sin referencia se cae al rango fisiológico completo. En modo `fijo` esta
    función no interviene: allí T2_bm no tiene límites porque no es un
    parámetro — está congelado.

    Rango y ventana son priors editables (2026-08-15); sin valores, los
    defectos históricos.
    """
    if t2_bm_ref is None:
        return rango_fisiologico_us or T2_BM_RANGO_FISIOLOGICO_US
    return ventana_prior_medido(t2_bm_ref, ventana_relativa=ventana_relativa)
