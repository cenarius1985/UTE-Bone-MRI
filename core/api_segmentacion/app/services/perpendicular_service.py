"""
Grosor cortical por perfiles perpendiculares al borde (método de test.m).

Runbook: docs/runbooks/grosor-cortical-perpendicular.md. Tercera opción del
paso 5 de /admin/segmentacion («Perpendicular»), ADITIVA a Punto (cruz) y
Tramo: no usa la máscara, mide sobre la intensidad original de la imagen.

Qué hace test.m (y se conserva):
  1. rastrea línea a línea el primer píxel oscuro (< umbral) con continuidad
     desde una semilla → borde cortical (último píxel claro);
  2. ajusta una recta al borde;
  3. en cada línea traza la perpendicular y mide entre el cruce de entrada y
     el de salida del umbral (interpolados);
  4. Ct.Th = estadística de los grosores del tramo.

Qué cambia (runbook §4 y §5):
  - el rastreo corre en los dos sentidos desde la semilla y, si el borde es más
    horizontal que vertical, columna por columna (marco de trabajo);
  - el sentido del perfil lo da el lado oscuro, no el signo de la pendiente;
  - un perfil sin medida lleva su motivo (nunca un NaN mudo);
  - por defecto el perfil se muestrea en sub-píxel sobre la NORMAL LOCAL del
    borde; `sampling="replica"` reproduce el muestreo literal de test.m.

`measure_core` y sus helpers son PUROS (numpy/scipy, sin I/O) → se prueban con
sintéticos y con los vectores de MATLAB. `thickness_service.py` (Punto/Tramo)
no se modifica: sólo se importan sus helpers.
"""

import base64
import json
import math
from collections import Counter
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from scipy.ndimage import map_coordinates

from app.core.config import TIMEZONE
from app.core.id_utils import gen_id
from app.core.storage import build_job_path, public_file_url, resolve_job_path
from app.schemas.thickness import (
    Center,
    PerpendicularHeadline,
    PerpendicularParams,
    PerpendicularPreviewRequest,
    PerpendicularProfile,
    PerpendicularReplica,
    PerpendicularRequest,
    PerpendicularResponse,
    PerpendicularResult,
    PerpendicularStats,
    PerpendicularThresholdPreview,
    PerpendicularThresholdRequest,
    Roi,
    RoiHistogram,
    ThicknessOverlayResponse,
    ThicknessSummary,
)
from app.services.input_resolver import resolve_image_path_from_meta
from app.services.overlay_service import normalize_to_8bit
from app.services.thickness_service import (
    _MASK_ID_RE,
    _read_meta,
    _resolve_thk,
    ThicknessMaskNotFoundError,
    ThicknessNotFoundError,
)

# Marco de trabajo: eje de rastreo (línea a línea) y eje de barrido.
FRAME_ROWS = "rows"   # fila a fila, como test.m (i = fila, j = columna)
FRAME_COLS = "cols"   # columna a columna, borde más horizontal que vertical

STATUS_VALID = "valid"
STATUS_RANGE = "out_of_range"
STATUS_OUTLIER = "outlier"
STATUS_INVALID = "invalid"

# Color RGB por estado — coincide con la leyenda del canvas del frontend.
STATUS_RGB: Dict[str, Tuple[int, int, int]] = {
    STATUS_VALID: (34, 197, 94),     # verde
    STATUS_RANGE: (245, 158, 11),    # ámbar
    STATUS_OUTLIER: (255, 140, 0),   # naranja
    STATUS_INVALID: (239, 68, 68),   # rojo
}

FIGURE_NAME = "ctth_figure.png"
DOC_NAME = "perpendicular.json"

# A partir de este número de píxeles por muestra, el muestreo literal de test.m
# (una línea entera del eje de rastreo por paso) es demasiado grueso para resolver
# la banda y se avisa: la distancia entre muestras crece como 1/|B1| cuando el
# borde se vuelve paralelo al eje de rastreo. En los tramos de referencia de
# test.m el paso va de 1,1 a 1,6 píxeles.
PASO_REPLICA_AVISO_PX = 3.0


class PerpendicularGeometryError(Exception):
    """La medición no se puede calcular con la entrada dada (→ 422 con el motivo)."""


# ── Marco de trabajo ─────────────────────────────────────────────────────────


def _frame_view(img: np.ndarray, frame: str, sign: int) -> np.ndarray:
    """Matriz de trabajo A[i, j]: i = eje de rastreo, j = eje de barrido con la
    banda oscura hacia j creciente (sign = -1 espeja el eje de barrido)."""
    a = img if frame == FRAME_ROWS else img.T
    return np.ascontiguousarray(a if sign > 0 else a[:, ::-1])


def _to_frame(frame: str, sign: int, n_s: int, row: int, col: int) -> Tuple[int, int]:
    """(row, col) de la imagen → (i, j) del marco de trabajo."""
    i, s = (row, col) if frame == FRAME_ROWS else (col, row)
    return i, (s if sign > 0 else n_s - 1 - s)


def _to_image_arr(frame: str, sign: int, n_s: int, i_arr, j_arr):
    """(i, j) del marco → (rows, cols) de la imagen; admite arrays (float)."""
    s = j_arr if sign > 0 else (n_s - 1) - j_arr
    if frame == FRAME_ROWS:
        return i_arr, s
    return s, i_arr


def mround(x):
    """round de MATLAB (la mitad se aleja de cero; np.round iría al par)."""
    return np.sign(x) * np.floor(np.abs(x) + 0.5)


# ── Orientación y rastreo del borde ──────────────────────────────────────────


def _nearest(
    img: np.ndarray, r: int, c: int, roi: Sequence[int], thr: float, dark: bool = True,
) -> Optional[Tuple[int, int, int]]:
    """Píxel oscuro (o claro, con `dark=False`) más cercano a (r, c) barriendo
    por la fila (±col) y por la columna (±fila) dentro del rectángulo.
    Devuelve (distancia, row, col); None si no hay. Los empates favorecen las
    filas (el marco de test.m)."""
    x0, y0, x1, y1 = (int(v) for v in roi)

    def find(seg: np.ndarray, invertido: bool = False) -> Optional[int]:
        if seg.size == 0:
            return None
        k = np.flatnonzero(seg < thr) if dark else np.flatnonzero(seg >= thr)
        if not len(k):
            return None
        return int(k[-1] if invertido else int(k[0]))

    out = []
    k = find(img[r, c + 1:x1 + 1])
    if k is not None:
        out.append((k + 1, r, c + 1 + k))
    k = find(img[r, x0:c], invertido=True)
    if k is not None:
        out.append((c - (x0 + k), r, x0 + k))
    k = find(img[r + 1:y1 + 1, c])
    if k is not None:
        out.append((k + 1, r + 1 + k, c))
    k = find(img[y0:r, c], invertido=True)
    if k is not None:
        out.append((r - (y0 + k), y0 + k, c))
    if not out:
        return None
    dmin = min(x[0] for x in out)
    return next(x for x in out if x[0] == dmin)


def orient(img: np.ndarray, seed: Tuple[int, int], roi: Sequence[int], thr: float) -> Dict:
    """Marco de trabajo a partir de la semilla: (frame, sign, snap, seed).

    El píxel oscuro más cercano a la semilla da el eje de barrido (fila o
    columna) y el sentido (del lado claro hacia la banda): es la dirección en
    que el punto «entra» al hueso, así que el rastreo corre por el otro eje.
    Si la semilla cayó dentro de la banda oscura, se sale primero al píxel
    claro más cercano y se sigue desde allí (test.m ahí rastrea una escalera
    falsa)."""
    r, c = int(seed[1]), int(seed[0])          # la semilla llega como (x, y)
    if img[r, c] < thr:
        claro = _nearest(img, r, c, roi, thr, dark=False)
        if claro is None:
            raise PerpendicularGeometryError(
                "El punto semilla está dentro de una zona oscura y no hay ningún píxel claro en su "
                "fila ni en su columna dentro del rectángulo. Márcalo justo al lado del borde cortical.")
        r, c = claro[1], claro[2]
        seed = (c, r)
    oscuro = _nearest(img, r, c, roi, thr, dark=True)
    if oscuro is None:
        raise PerpendicularGeometryError(
            f"No hay ningún píxel oscuro (intensidad < {thr:g}) en la fila ni en la columna del punto "
            "semilla dentro del rectángulo. Marca el punto justo al lado del borde cortical o baja el umbral.")
    _dist, rd, cd = oscuro
    frame = FRAME_ROWS if rd == r else FRAME_COLS
    hacia_adelante = (cd > c) if frame == FRAME_ROWS else (rd > r)
    return {"frame": frame, "sign": 1 if hacia_adelante else -1, "snap": (rd, cd), "seed": (c, r)}


def trace_edge(
    img: np.ndarray, frame: str, sign: int, roi: Sequence[int],
    seed: Tuple[int, int], thr: float, salto_max: int,
) -> Dict:
    """Rastreo del borde con la regla de continuidad de test.m, en los dos
    sentidos desde la semilla y acotado al rectángulo. En cada línea se toma el
    primer píxel oscuro desde el borde de la línea anterior; el borde es el
    píxel claro inmediatamente anterior."""
    a = _frame_view(img, frame, sign)
    n_t, n_s = a.shape
    ti0, sj0 = _to_frame(frame, sign, n_s, int(roi[1]), int(roi[0]))
    ti1, sj1 = _to_frame(frame, sign, n_s, int(roi[3]), int(roi[2]))
    ti0, ti1 = sorted((ti0, ti1))
    sj0, sj1 = sorted((sj0, sj1))
    ti0, ti1 = max(ti0, 0), min(ti1, n_t - 1)
    sj0, sj1 = max(sj0, 0), min(sj1, n_s - 1)
    ti_seed, j_seed = _to_frame(frame, sign, n_s, int(seed[1]), int(seed[0]))
    if not (ti0 <= ti_seed <= ti1 and sj0 <= j_seed <= sj1):
        raise PerpendicularGeometryError("El punto semilla quedó fuera del rectángulo.")
    eje = "fila" if frame == FRAME_ROWS else "columna"

    def first_dark(i: int, j_from: int) -> Tuple[Optional[int], Optional[str]]:
        """(primer píxel oscuro de la línea i desde j_from, motivo de corte).

        Regla de test.m: se barre desde el borde de la línea anterior. Si ese
        píxel ya es oscuro el borde se alejó hacia el lado claro; ahí test.m
        avanza 1 px por línea y queda atrapado dentro de la banda, así que aquí
        se retrocede hasta el inicio de esa banda oscura (a lo más `salto_max`
        px, si no el rastreo se corta con su motivo)."""
        j_from = max(j_from, sj0)
        if j_from > sj1:
            return None, None
        if j_from == sj0 and a[i, sj0] < thr:
            # la banda llega hasta el borde del rectángulo: el borde real quedó fuera
            return None, f"{eje} {i}: la banda oscura llega hasta el borde del rectángulo del lado claro"
        k = np.flatnonzero(a[i, j_from:sj1 + 1] < thr)
        if not len(k):
            return None, None
        jd = j_from + int(k[0])
        if jd == j_from:
            piso = max(sj0, j_from - int(salto_max) + 1)
            while jd > piso and a[i, jd - 1] < thr:
                jd -= 1
            if jd > sj0 and a[i, jd - 1] < thr:
                return None, f"{eje} {i}: el borde retrocede más de {salto_max} px hacia el lado claro"
        return jd, None

    # línea semilla: se barre desde el punto marcado; si cayó dentro de la
    # banda oscura, se retrocede hasta el píxel claro antes de la banda
    j_from = j_seed
    if a[ti_seed, j_seed] < thr:
        while j_from > sj0 and a[ti_seed, j_from - 1] < thr:
            j_from -= 1
    jd, _ = first_dark(ti_seed, j_from)
    if jd is None:
        raise PerpendicularGeometryError(
            f"No hay ningún píxel oscuro desde el punto semilla hasta el borde del rectángulo "
            f"({eje} {ti_seed}). Marca el punto junto al borde cortical o baja el umbral.")
    s_by_i: Dict[int, int] = {ti_seed: max(jd - 1, 0)}
    stops: Dict[str, Optional[str]] = {}
    for step, side in ((-1, "before"), (1, "after")):
        i, s_prev = ti_seed, s_by_i[ti_seed]
        while True:
            i += step
            if i < ti0 or i > ti1:
                stops[side] = None      # llegó al borde del rectángulo: fin normal
                break
            jd, corte = first_dark(i, s_prev)
            if corte:
                stops[side] = corte
                break
            if jd is None:
                stops[side] = f"{eje} {i}: no sigue habiendo píxel oscuro desde el borde anterior"
                break
            if jd - s_prev > salto_max:
                stops[side] = f"{eje} {i}: el borde salta {jd - s_prev} px (máximo {salto_max})"
                break
            s_prev = max(jd - 1, 0)
            s_by_i[i] = s_prev
    i_lo, i_hi = min(s_by_i), max(s_by_i)
    s_arr = np.array([s_by_i[i] for i in range(i_lo, i_hi + 1)], dtype=float)
    return {"i_lo": i_lo, "i_hi": i_hi, "s": s_arr, "stops": stops, "n_t": n_t, "n_s": n_s}


# ── Perfiles ─────────────────────────────────────────────────────────────────


def _crossings(x: np.ndarray, y: np.ndarray, thr: float) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    """Cruces de umbral interpolados de un perfil: (x_in, x_out, motivo)."""
    ok = np.isfinite(y)
    below = ok & (y < thr)
    if not below.any():
        return None, None, "la banda oscura no aparece a lo largo del perfil"
    k = int(np.flatnonzero(below)[0])
    kp = k - 1
    while kp >= 0 and not ok[kp]:
        kp -= 1
    if kp < 0:
        return None, None, "el perfil arranca dentro de una zona oscura (aumenta el margen de arranque)"
    above = ok & (y >= thr)
    above[: k + 1] = False
    if not above.any():
        return None, None, "sin cruce de salida dentro del largo del perfil (alarga el perfil)"
    j = int(np.flatnonzero(above)[0])
    jp = j - 1
    while jp >= 0 and not ok[jp]:
        jp -= 1
    x_in = float(x[kp] + (thr - y[kp]) * (x[k] - x[kp]) / (y[k] - y[kp]))
    x_out = float(x[jp] + (thr - y[jp]) * (x[j] - x[jp]) / (y[j] - y[jp]))
    return x_in, x_out, None


def _replica_thickness(x: np.ndarray, y: np.ndarray, thr: float) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    """Grosor de UN perfil con la regla literal de test.m (`ind(2)`, cruce de
    entrada entre las dos primeras muestras). `y` lleva NaN fuera de la imagen."""
    if not (np.isfinite(y[0]) and np.isfinite(y[1])) or y[1] == y[0]:
        return None, None, "la 1.ª muestra no es clara o la 2.ª no es oscura (muestreo por líneas enteras)"
    x_in = float((x[1] - x[0]) * (thr - y[0]) / (y[1] - y[0]))
    ind = np.where(y > thr)[0] + 1          # 1-based, como MATLAB
    if len(ind) < 2:
        return None, None, "sin segundo cruce del umbral en el perfil (muestreo por líneas enteras)"
    i2 = int(ind[1])
    if y[i2 - 1] == y[i2 - 2]:
        return None, None, "cruce degenerado (muestreo por líneas enteras)"
    x_out = float(x[i2 - 2] + (x[i2 - 1] - x[i2 - 2]) * (thr - y[i2 - 2]) / (y[i2 - 1] - y[i2 - 2]))
    return x_in, x_out, None


def _stat_mean(mm: List[float], px: List[float], members: List[int]) -> PerpendicularStats:
    """Media ± DE (ddof = 1, como MATLAB std) de los perfiles `members`."""
    if not mm:
        return PerpendicularStats(n=0)
    arr = np.asarray(mm, dtype=float)
    return PerpendicularStats(
        value_mm=round(float(arr.mean()), 4),
        std_mm=round(float(arr.std(ddof=1)), 4) if len(mm) >= 2 else None,
        min_mm=round(float(arr.min()), 4),
        max_mm=round(float(arr.max()), 4),
        mean_px=round(float(np.mean(px)), 4),
        n=len(mm),
        members=sorted(int(i) for i in members),
    )


def _stat_median(mm: List[float], px: List[float], members: List[int]) -> PerpendicularStats:
    if not mm:
        return PerpendicularStats(n=0)
    arr = np.asarray(mm, dtype=float)
    return PerpendicularStats(
        value_mm=round(float(np.median(arr)), 4),
        min_mm=round(float(arr.min()), 4),
        max_mm=round(float(arr.max()), 4),
        mean_px=round(float(np.mean(px)), 4),
        n=len(mm),
        members=sorted(int(i) for i in members),
    )


def _replica_perfiles(
    a: np.ndarray, tt: np.ndarray, ss: np.ndarray, b1: float,
    sp_t: float, sp_s: float, params: PerpendicularParams,
) -> Tuple[PerpendicularReplica, List[dict]]:
    """Perfiles con el muestreo LITERAL de test.m (líneas enteras + redondeo
    MATLAB, perpendicular (−1/B1, 1)). Sólo sirve con B1 < 0."""
    thr = float(params.thr)
    n_t, n_s = a.shape
    if b1 >= 0:
        reason = (
            f"la recta del borde tiene pendiente {b1:.3f} ≥ 0 en el marco de rastreo: la "
            "perpendicular de test.m, (−1/B1, 1), apuntaría fuera de la banda oscura"
        )
        return PerpendicularReplica(available=False, reason=reason, n_total=int(tt.size)), []
    d = -1.0 / b1                       # Δj por unidad de i: entra en la banda (j creciente)
    m = np.arange(0, int(math.floor(float(params.length_px))) + 1)
    x = np.hypot(m * sp_t, d * m * sp_s)
    perfiles: List[dict] = []
    for k in range(int(tt.size)):
        rows = tt[k] + m
        cols = mround(d * m + ss[k]).astype(int)
        inside = (rows >= 0) & (rows < n_t) & (cols >= 0) & (cols < n_s)
        y = np.full(m.shape, np.nan)
        y[inside] = a[rows[inside].astype(int), cols[inside]]
        x_in, x_out, motivo = _replica_thickness(x, y, thr)
        perfiles.append({"k": k, "x": x, "y": y, "x_in": x_in, "x_out": x_out, "reason": motivo})
    return PerpendicularReplica(available=True, n_total=int(tt.size)), perfiles


def _roi_clip(img: np.ndarray, roi: Sequence[int]) -> Tuple[int, int, int, int]:
    """Rectángulo (x0, y0, x1, y1) ordenado, inclusivo y recortado a la imagen."""
    h, w = img.shape
    x0, x1 = sorted((int(roi[0]), int(roi[2])))
    y0, y1 = sorted((int(roi[1]), int(roi[3])))
    x0, y0 = max(x0, 0), max(y0, 0)
    x1, y1 = min(x1, w - 1), min(y1, h - 1)
    if x1 - x0 < 3 or y1 - y0 < 3:
        raise PerpendicularGeometryError("El rectángulo es demasiado pequeño (mínimo 4×4 píxeles).")
    return x0, y0, x1, y1


def measure_core(
    img: np.ndarray,
    roi: Sequence[int],
    seed: Tuple[int, int],
    limit_a: Optional[int],
    limit_b: Optional[int],
    params: PerpendicularParams,
    spacing: Sequence[float],
    intensities: str = "none",
    detail_index: Optional[int] = None,
) -> PerpendicularResult:
    """Núcleo PURO del método perpendicular.

    img          imagen 2D en unidades crudas (no la máscara)
    roi          (x0, y0, x1, y1) inclusivo, píxeles originales
    seed         (x, y) punto junto al borde cortical
    limit_a/b    límites del tramo sobre el eje de rastreo (None = todo lo rastreado)
    spacing      (sy, sx) mm/px — obligatorio: sin él no hay milímetros
    intensities  none | index (sólo `detail_index`) | all
    """
    thr = float(params.thr)
    sy, sx = float(spacing[0]), float(spacing[1])
    if not (sy > 0.0 and sx > 0.0):
        raise PerpendicularGeometryError("El tamaño de píxel debe ser mayor que cero.")
    if img.ndim != 2:
        raise PerpendicularGeometryError("La imagen debe ser 2D.")
    h, w = img.shape
    x0, y0, x1, y1 = _roi_clip(img, roi)
    roi_n = (x0, y0, x1, y1)
    seed = (int(seed[0]), int(seed[1]))
    if not (0 <= seed[0] < w and 0 <= seed[1] < h):
        raise PerpendicularGeometryError(
            f"El punto semilla ({seed[0]}, {seed[1]}) está fuera de la imagen ({w}×{h}).")

    ori = orient(img, seed, roi_n, thr)
    frame, sign = ori["frame"], ori["sign"]
    tr = trace_edge(img, frame, sign, roi_n, ori["seed"], thr, int(params.salto_max))
    a = _frame_view(img, frame, sign)
    n_t, n_s = a.shape
    eje = "fila" if frame == FRAME_ROWS else "columna"
    i_lo, i_hi, s_all = int(tr["i_lo"]), int(tr["i_hi"]), tr["s"]

    # ── tramo: límites sobre el eje de rastreo; por defecto todo lo rastreado ──
    if (limit_a is None) != (limit_b is None):
        raise PerpendicularGeometryError("Indica los dos límites del tramo o ninguno.")
    t_lo, t_hi = i_lo, i_hi
    if limit_a is not None:
        t_lo, t_hi = sorted((int(limit_a), int(limit_b)))
        t_lo, t_hi = max(t_lo, i_lo), min(t_hi, i_hi)
    if t_hi - t_lo < 1:
        raise PerpendicularGeometryError(
            f"El tramo quedó vacío o de una sola línea: los límites deben abarcar al menos 2 líneas del "
            f"borde rastreado ({eje}s {i_lo} a {i_hi}).")
    tt = np.arange(t_lo, t_hi + 1, dtype=float)
    ss = s_all[t_lo - i_lo: t_hi - i_lo + 1]
    n = int(tt.size)
    sp_t, sp_s = (sy, sx) if frame == FRAME_ROWS else (sx, sy)

    # ── borde en coordenadas de imagen ──
    r_e, c_e = _to_image_arr(frame, sign, n_s, tt, ss)
    edge = [[int(round(float(cc))), int(round(float(rr)))] for rr, cc in zip(r_e, c_e)]
    r_a, c_a = _to_image_arr(frame, sign, n_s, np.arange(i_lo, i_hi + 1, dtype=float), s_all)
    edge_all = [[int(round(float(cc))), int(round(float(rr)))] for rr, cc in zip(r_a, c_a)]

    # ── recta global del borde (en px, como test.m) y residuos ──
    b1, b0 = np.polyfit(tt, ss, 1)
    resid = np.abs(ss - (b1 * tt + b0)) / math.hypot(1.0, b1)
    f_r, f_c = _to_image_arr(
        frame, sign, n_s, np.array([t_lo, t_hi], dtype=float),
        np.array([b1 * t_lo + b0, b1 * t_hi + b0], dtype=float))
    fit_line = [[round(float(f_c[0]), 2), round(float(f_r[0]), 2)],
                [round(float(f_c[1]), 2), round(float(f_r[1]), 2)]]
    if frame == FRAME_ROWS:
        dir_x, dir_y = sign * b1 * sx, sy
    else:
        dir_x, dir_y = sx, sign * b1 * sy
    angle = math.degrees(math.atan2(-dir_y, dir_x))
    if angle > 90.0:
        angle -= 180.0
    elif angle <= -90.0:
        angle += 180.0

    # ── borde atípico: residuo respecto de la recta global (el `regress` de test.m) ──
    atipico = resid > float(params.resid_max_px)

    # ── normales locales (en mm: soporta espaciado anisótropo). El ajuste de cada
    # punto usa sólo puntos NO atípicos de su ventana, para que un borde corrido
    # no incline la normal de sus vecinos ──
    u = tt * sp_t
    v = ss * sp_s
    from app.core.julia_worker import execute
    win = 0 if params.normals == "global" else int(params.window)
    b_mm = execute("tangents", np.r_[win, np.column_stack((u,v,atipico)).ravel()], n)

    nrm = np.hypot(1.0, b_mm)
    nu, nv = -b_mm / nrm, 1.0 / nrm       # (u, v): apunta hacia +v = hacia la banda oscura

    def punto(k: int, xval: float) -> List[float]:
        """(x, y) de imagen sobre el perfil k a la distancia xval (mm)."""
        rr, cc = _to_image_arr(
            frame, sign, n_s,
            np.array([(u[k] + xval * nu[k]) / sp_t]), np.array([(v[k] + xval * nv[k]) / sp_s]))
        return [round(float(cc[0]), 2), round(float(rr[0]), 2)]

    # Línea de la réplica de test.m: una línea ENTERA del eje de rastreo por paso,
    # perpendicular (−1/B1, 1) a la recta ajustada del tramo. `paso_rep` es la
    # distancia (mm) entre dos muestras; None si B1 ≥ 0 (ahí la réplica no sirve).
    d_rep = -1.0 / float(b1) if float(b1) < 0.0 else None
    paso_rep = math.hypot(sp_t, d_rep * sp_s) if d_rep is not None else None

    def punto_rep(k: int, xval: float) -> List[float]:
        """(x, y) de imagen sobre la línea que MUESTREA la réplica. No vale la
        normal local: con la réplica «Dirección del perfil» no interviene."""
        m = xval / paso_rep
        rr, cc = _to_image_arr(
            frame, sign, n_s, np.array([tt[k] + m]), np.array([ss[k] + d_rep * m]))
        return [round(float(cc[0]), 2), round(float(rr[0]), 2)]

    dist_mm = np.hypot((tt - tt[0]) * sp_t, (ss - ss[0]) * sp_s)
    min_mm, max_mm = float(params.min_mm), float(params.max_mm)

    def estado(th_mm: Optional[float], k: int, motivo: Optional[str]) -> Tuple[str, Optional[str]]:
        if th_mm is None:
            return STATUS_INVALID, motivo
        if atipico[k]:
            return STATUS_OUTLIER, f"borde atípico: residuo {resid[k]:.1f} px > {float(params.resid_max_px):g}"
        if th_mm < min_mm or th_mm > max_mm:
            return STATUS_RANGE, f"grosor {th_mm:.2f} mm fuera del rango [{min_mm:g}, {max_mm:g}]"
        return STATUS_VALID, None

    def perfil(k: int, y: np.ndarray, x_in: Optional[float], x_out: Optional[float],
               motivo: Optional[str], start: List[float], end: List[float],
               a_imagen=punto) -> dict:
        # `a_imagen` lleva (perfil, distancia en mm) a la imagen: es la línea del
        # muestreo que dio esos cruces (la normal local, o la línea de la réplica)
        entry = a_imagen(k, x_in) if x_in is not None else None
        exit_ = a_imagen(k, x_out) if x_out is not None else None
        th_mm = (x_out - x_in) if x_in is not None else None
        th_px = math.hypot(entry[0] - exit_[0], entry[1] - exit_[1]) if (entry and exit_) else None
        st, why = estado(th_mm, k, motivo)
        return {"k": k, "entry": entry, "exit": exit_, "th_mm": th_mm, "th_px": th_px,
                "status": st, "reason": why, "start": start, "end": end,
                # None (no NaN) para las muestras fuera de la imagen: JSON estricto
                "y": [None if not np.isfinite(vv) else round(float(vv), 1) for vv in y]}

    if params.sampling == "subpixel":
        step = float(params.step_px) * min(sp_t, sp_s)
        x_start = -float(params.start_offset_px) * sp_s
        x_end = float(params.length_px) * sp_s
        m = int(math.floor((x_end - x_start) / step + 1e-9)) + 1
        x_mm = x_start + step * np.arange(m)
        uu = u[:, None] + x_mm[None, :] * nu[:, None]
        vv = v[:, None] + x_mm[None, :] * nv[:, None]
        rr, cc = _to_image_arr(frame, sign, n_s, uu / sp_t, vv / sp_s)
        yy = map_coordinates(img, [rr, cc], order=1, mode="constant", cval=np.nan)
        raw = []
        for k in range(n):
            x_in, x_out, motivo = _crossings(x_mm, yy[k], thr)
            raw.append(perfil(k, yy[k], x_in, x_out, motivo, punto(k, float(x_mm[0])), punto(k, float(x_mm[-1]))))
        rep, rep_perfiles = _replica_perfiles(a, tt, ss, float(b1), sp_t, sp_s, params)
    elif params.sampling == "replica":
        rep, rep_perfiles = _replica_perfiles(a, tt, ss, float(b1), sp_t, sp_s, params)
        if not rep.available:
            raise PerpendicularGeometryError(
                "El muestreo «réplica exacta» no sirve en este borde: " + (rep.reason or "") +
                ". Usa el muestreo sub-píxel.")
        raw = []
        for p in rep_perfiles:
            raw.append(perfil(p["k"], p["y"], p["x_in"], p["x_out"], p["reason"],
                              punto_rep(p["k"], float(p["x"][0])), punto_rep(p["k"], float(p["x"][-1])),
                              a_imagen=punto_rep))
    else:
        raise PerpendicularGeometryError(f"Muestreo desconocido: '{params.sampling}'.")
    x_common = rep_perfiles[0]["x"] if (params.sampling == "replica" and rep_perfiles) else x_mm

    profiles: List[PerpendicularProfile] = []
    for r in raw:
        k = r["k"]
        profiles.append(PerpendicularProfile(
            index=k,
            edge_x=edge[k][0], edge_y=edge[k][1],
            dist_mm=round(float(dist_mm[k]), 3),
            status=r["status"], reason=r["reason"],
            thickness_px=round(r["th_px"], 4) if r["th_px"] is not None else None,
            thickness_mm=round(r["th_mm"], 4) if r["th_mm"] is not None else None,
            start=r["start"], end=r["end"], entry=r["entry"], exit=r["exit"],
            in_statistic=False,
            intensity=None,
        ))

    # ── estadísticas ──
    valid_idx = [p.index for p in profiles if p.status == STATUS_VALID]
    smallest = sorted(valid_idx, key=lambda i: profiles[i].thickness_mm)[: int(params.n_smallest)]

    def valores(idx: List[int]) -> Tuple[List[float], List[float]]:
        return ([profiles[i].thickness_mm for i in idx], [profiles[i].thickness_px for i in idx])

    stats: Dict[str, PerpendicularStats] = {
        "mean_all": _stat_mean(*valores(valid_idx), valid_idx),
        "n_smallest": _stat_mean(*valores(smallest), smallest),
        "median": _stat_median(*valores(valid_idx), valid_idx),
    }
    stat = params.statistic
    if stat not in stats:
        raise PerpendicularGeometryError(f"Estadística desconocida: '{stat}'.")
    head_stat = stats[stat]
    miembros = set(head_stat.members)
    for p in profiles:
        p.in_statistic = p.index in miembros
    headline = PerpendicularHeadline(
        statistic=stat, value_mm=head_stat.value_mm, std_mm=head_stat.std_mm, n=head_stat.n)

    # ── réplica exacta de test.m, siempre como valor comparable ──
    if params.sampling == "replica":
        rep.n_valid = len(valid_idx)
        rep.stats = stats["n_smallest"]
    elif rep.available:
        vals_mm, vals_px, idx = [], [], []
        for p in rep_perfiles:
            if p["x_in"] is None:
                continue
            th = p["x_out"] - p["x_in"]
            if min_mm <= th <= max_mm:
                e = punto_rep(p["k"], p["x_in"])
                s_ = punto_rep(p["k"], p["x_out"])
                idx.append(p["k"])
                vals_mm.append(th)
                vals_px.append(math.hypot(e[0] - s_[0], e[1] - s_[1]))
        orden = sorted(range(len(vals_mm)), key=lambda i: vals_mm[i])[: int(params.n_smallest)]
        rep.n_valid = len(idx)
        rep.stats = _stat_mean([vals_mm[i] for i in orden], [vals_px[i] for i in orden],
                               [idx[i] for i in orden])
    # con qué paso muestrea test.m en este tramo (lo muestra la interfaz y el Excel)
    rep.step_mm = round(float(paso_rep), 4) if (rep.available and paso_rep is not None) else None

    # ── perfil representativo (el más cercano al valor principal) ──
    if head_stat.members:
        rep_idx = min(head_stat.members,
                      key=lambda i: abs(profiles[i].thickness_mm - (head_stat.value_mm or 0.0)))
    else:
        con_grosor = [p.index for p in profiles if p.thickness_mm is not None]
        rep_idx = con_grosor[len(con_grosor) // 2] if con_grosor else 0

    if intensities == "all":
        for p, r in zip(profiles, raw):
            p.intensity = r["y"]
    elif intensities == "index":
        k = detail_index if (detail_index is not None and 0 <= detail_index < n) else rep_idx
        profiles[k].intensity = raw[k]["y"]

    # ── advertencias visibles ──
    counts = Counter(p.status for p in profiles)
    warnings: List[str] = []
    if tr["stops"]["before"]:
        warnings.append(f"El rastreo del borde se cortó antes de la semilla — {tr['stops']['before']}.")
    if tr["stops"]["after"]:
        warnings.append(f"El rastreo del borde se cortó después de la semilla — {tr['stops']['after']}.")
    if counts[STATUS_OUTLIER]:
        warnings.append(
            f"{counts[STATUS_OUTLIER]} perfil(es) con borde atípico (residuo > "
            f"{float(params.resid_max_px):g} px) quedan fuera de la estadística.")
    if counts[STATUS_RANGE]:
        warnings.append(
            f"{counts[STATUS_RANGE]} perfil(es) con grosor fuera de [{min_mm:g}, {max_mm:g}] mm "
            "quedan fuera de la estadística.")
    if counts[STATUS_INVALID]:
        warnings.append(
            f"{counts[STATUS_INVALID]} perfil(es) sin medida: revisa el umbral, el largo del perfil "
            "o el punto semilla.")
    if stat == "n_smallest" and valid_idx and len(valid_idx) < int(params.n_smallest):
        warnings.append(
            f"Hay menos de {int(params.n_smallest)} grosores válidos: «{int(params.n_smallest)} menores» "
            f"usa los {len(valid_idx)} que hay.")
    if not rep.available:
        warnings.append("Réplica exacta de test.m no disponible: " + (rep.reason or "") + ".")
    elif paso_rep is not None and paso_rep > PASO_REPLICA_AVISO_PX * 0.5 * (sy + sx):
        # el borde es casi paralelo al eje de rastreo: cada muestra de la réplica
        # queda muy lejos de la anterior y sus cruces no significan nada
        que = ("la medición con el muestreo réplica no es fiable: usa el muestreo sub-píxel"
               if params.sampling == "replica" else "el valor comparable con test.m no es fiable")
        warnings.append(
            f"El muestreo de test.m avanza {paso_rep:.2f} mm por muestra en este tramo "
            f"({paso_rep / (0.5 * (sy + sx)):.0f} veces el píxel; se avisa a partir de "
            f"{PASO_REPLICA_AVISO_PX:g}): va una {eje} entera por muestra y el borde es casi "
            f"paralelo a las {eje}s. Con ese paso, {que}.")

    return PerpendicularResult(
        roi=Roi(x0=x0, y0=y0, x1=x1, y1=y1),
        seed=Center(x=seed[0], y=seed[1]),
        frame=frame,
        limit_a=t_lo, limit_b=t_hi,
        traced_from=i_lo, traced_to=i_hi,
        stop_before=tr["stops"]["before"], stop_after=tr["stops"]["after"],
        edge=edge, edge_all=edge_all, fit_line=fit_line,
        angle_deg=round(float(angle), 2),
        profile_x_mm=[round(float(v), 4) for v in x_common],
        profiles=profiles,
        stats=stats,
        headline=headline,
        replica=rep,
        representative_index=rep_idx,
        warnings=warnings,
    )


# ── I/O: preview, medición persistida, vista ────────────────────────────────


def _read_image_file(img_path) -> Optional[np.ndarray]:
    """Imagen 2D en unidades crudas (float32) desde un archivo; None si no se puede leer."""
    if img_path is None:
        return None
    try:
        img = cv2.imread(str(img_path), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)
    except Exception:  # noqa: BLE001 — ruta inválida o formato no soportado
        return None
    return None if img is None else img.astype(np.float32)


def _load_image(mask_id: str) -> Tuple[np.ndarray, dict]:
    """Imagen original (unidades crudas, float32) + metadata de la máscara confirmada."""
    if not _MASK_ID_RE.match(mask_id):
        raise ThicknessMaskNotFoundError(f"mask_id inválido: '{mask_id}'")
    mask_dir = resolve_job_path(mask_id)
    if mask_dir is None or not mask_dir.is_dir():
        raise ThicknessMaskNotFoundError(f"Máscara '{mask_id}' no encontrada.")
    if not (mask_dir / "mask_final.npy").is_file():
        raise ThicknessMaskNotFoundError(
            f"La máscara '{mask_id}' no está confirmada (falta mask_final.npy).")
    mask_meta = _read_meta(mask_dir)
    img_path = resolve_image_path_from_meta(mask_meta.get("input", {}))
    if img_path is None or not Path(img_path).is_file():
        raise ThicknessMaskNotFoundError("No se encontró la imagen original asociada a la máscara.")
    img = _read_image_file(img_path)
    if img is None:
        raise ThicknessMaskNotFoundError("No se pudo leer la imagen original asociada a la máscara.")
    return img, mask_meta


def _resolve_perp_spacing(
    req_ps: Optional[List[float]], mask_meta: dict,
) -> Tuple[List[float], str]:
    """Tamaño de píxel del método perpendicular (decisión D4 del runbook):
    1) el que viene en el .dcm (guardado en la máscara) — si el pedido lo repite
       es el mismo dato, no uno manual;
    2) el ingresado a mano (imágenes sin PixelSpacing, p. ej. las UTE);
    sin ninguno → error explícito: no se mide en píxeles “a ciegas”."""
    meta_ps = mask_meta.get("pixel_spacing_mm")
    meta_ok = bool(meta_ps) and len(meta_ps) == 2 and all(
        v is not None and float(v) > 0 for v in meta_ps)
    if req_ps:
        req = [float(req_ps[0]), float(req_ps[1])]
        if req[0] <= 0 or req[1] <= 0:
            raise PerpendicularGeometryError("El tamaño de píxel debe ser mayor que cero.")
        if meta_ok and all(abs(req[i] - float(meta_ps[i])) <= 1e-9 for i in (0, 1)):
            return req, (mask_meta.get("pixel_spacing_source") or "dicom_header")
        return req, "manual"
    if meta_ok:
        return [float(meta_ps[0]), float(meta_ps[1])], (mask_meta.get("pixel_spacing_source") or "dicom_header")
    raise PerpendicularGeometryError(
        "Falta el tamaño de píxel: esta imagen no lo trae en el header. Ingrésalo a mano "
        "(FOV ÷ matriz, en mm/px) para medir en milímetros.")


def _roi_tuple(roi: Roi) -> Tuple[int, int, int, int]:
    return (int(roi.x0), int(roi.y0), int(roi.x1), int(roi.y1))


def threshold_preview(req: PerpendicularThresholdRequest) -> PerpendicularThresholdPreview:
    """Ayuda para elegir el umbral (no mide nada): sobre la imagen original recorta
    el rectángulo y devuelve (1) un PNG del tamaño del rectángulo con los píxeles
    «oscuros» (intensidad < umbral) pintados en rojo semitransparente y (2) el
    histograma de intensidades crudas del rectángulo, para ver los dos niveles de
    la imagen y dónde cae el umbral."""
    img, _mask_meta = _load_image(req.mask_id)
    roi = _roi_clip(img, _roi_tuple(req.roi))
    x0, y0, x1, y1 = roi
    thr = float(req.thr)
    crop = img[y0:y1 + 1, x0:x1 + 1]

    from PIL import Image

    rgba = np.zeros((crop.shape[0], crop.shape[1], 4), dtype=np.uint8)
    rgba[crop < thr] = (255, 40, 40, 110)
    buf = BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG", optimize=True)

    plano = crop.astype(np.float64).ravel()
    vmin, vmax = float(plano.min()), float(plano.max())
    counts, edges = np.histogram(plano, bins=64, range=(vmin, vmax if vmax > vmin else vmin + 1.0))
    return PerpendicularThresholdPreview(
        roi=Roi(x0=x0, y0=y0, x1=x1, y1=y1),
        thr=thr,
        thr_mask_png="data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"),
        roi_hist=RoiHistogram(
            counts=[int(c) for c in counts],
            edges=[round(float(e), 3) for e in edges],
            dark_fraction=round(float((plano < thr).mean()), 4),
        ),
    )


def _calc(req: PerpendicularRequest, img: np.ndarray, spacing: Sequence[float], **kw) -> PerpendicularResult:
    return measure_core(
        img, _roi_tuple(req.roi), (req.seed.x, req.seed.y), req.limit_a, req.limit_b,
        req.params, spacing, **kw)


def preview_perpendicular(req: PerpendicularPreviewRequest) -> PerpendicularResponse:
    """Calcula sin persistir; trae las intensidades de UN sólo perfil."""
    img, mask_meta = _load_image(req.mask_id)
    spacing, source = _resolve_perp_spacing(req.pixel_spacing_mm, mask_meta)
    res = _calc(req, img, spacing, intensities="index", detail_index=req.detail_index)
    data = res.model_dump()
    return PerpendicularResponse(
        **data,
        mask_ref=req.mask_id,
        image_width=int(img.shape[1]), image_height=int(img.shape[0]),
        pixel_spacing_mm=spacing, pixel_spacing_source=source,
        params=req.params,
        analysis_id=req.analysis_id or mask_meta.get("analysis_id"),
        sujeto_id=req.sujeto_id or mask_meta.get("sujeto_id"),
    )


def measure_perpendicular(req: PerpendicularRequest) -> PerpendicularResponse:
    """Mide y persiste el job `thk_` (metadata + perpendicular.json + overlay +
    figura + Excel + Parse best-effort). No toca ninguna otra medición."""
    img, mask_meta = _load_image(req.mask_id)
    spacing, source = _resolve_perp_spacing(req.pixel_spacing_mm, mask_meta)
    res = _calc(req, img, spacing, intensities="all")
    if res.headline.value_mm is None:
        raise PerpendicularGeometryError(
            "Ningún perfil del tramo tiene un grosor válido: no hay nada que guardar. Revisa el "
            "umbral, el rango válido, el punto semilla o el rectángulo.")

    inp = mask_meta.get("input", {})
    sujeto_id = req.sujeto_id or mask_meta.get("sujeto_id")
    analysis_id = req.analysis_id or mask_meta.get("analysis_id")
    date, folder = inp.get("date"), inp.get("folder")
    thk_id = gen_id("thk")
    job_dir = build_job_path(thk_id, date, folder)
    job_dir.mkdir(parents=True, exist_ok=True)
    params_dump = req.params.model_dump()

    doc = {
        "medicion": "perpendicular",
        "mask_ref": req.mask_id,
        "sujeto_id": sujeto_id,
        "analysis_id": analysis_id,
        "image": {"width": int(img.shape[1]), "height": int(img.shape[0])},
        "pixel_spacing_mm": spacing,
        "pixel_spacing_source": source,
        "params": params_dump,
        # el bloque `input` de la máscara, entero (source_type y procedencia DICOM
        # incluidos): es lo que permite reencontrar la imagen original después
        "input": dict(inp),
        "result": res.model_dump(),
    }
    (job_dir / DOC_NAME).write_text(
        json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")

    head = res.headline
    st = res.stats[head.statistic]
    summary = ThicknessSummary(
        mean_mm=head.value_mm, min_mm=st.min_mm, max_mm=st.max_mm,
        std_mm=head.std_mm, mean_px=st.mean_px)
    counts = Counter(p.status for p in res.profiles)
    metadata = {
        "job_id": thk_id,
        "tipo": "grosor_cortical",
        "medicion": "perpendicular",
        # `modo` es el modo de la SEGMENTACIÓN de la máscara (manual/metaheuristic);
        # el tipo de medición viaja en `medicion` (no pisarlo).
        "modo": mask_meta.get("modo", "metaheuristic"),
        "created_at": datetime.now(tz=TIMEZONE).isoformat(),
        "input": dict(inp),
        "params": {"center": {"x": res.seed.x, "y": res.seed.y},
                   "roi": {"x0": res.roi.x0, "y0": res.roi.y0, "x1": res.roi.x1, "y1": res.roi.y1},
                   "limit_a": res.limit_a, "limit_b": res.limit_b,
                   "pixel_spacing_mm": spacing, "pixel_spacing_source": source,
                   "perpendicular": params_dump},
        "refs": {"mask_ref": req.mask_id, "seg_ref": mask_meta.get("refs", {}).get("seg_ref")},
        "stats": {"summary": summary.model_dump(), "n_samples": len(res.profiles),
                  "perpendicular": {
                      "statistic": head.statistic, "value_mm": head.value_mm,
                      "std_mm": head.std_mm, "n": head.n,
                      "frame": res.frame, "angle_deg": res.angle_deg,
                      "counts": {k: int(v) for k, v in counts.items()},
                      "replica_value_mm": res.replica.stats.value_mm if res.replica.stats else None,
                      "replica_std_mm": res.replica.stats.std_mm if res.replica.stats else None,
                      "replica_n": res.replica.stats.n if res.replica.stats else 0,
                  }},
        "sujeto_id": sujeto_id, "analysis_id": analysis_id,
        "parse_object_id": None,
    }
    (job_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")

    # Persistencia Parse (best-effort; no-op si no está configurado)
    from app.services import parse_service
    parse_oid = parse_service.save_grosor(thk_id)
    if parse_oid:
        metadata["parse_object_id"] = parse_oid
        (job_dir / "metadata.json").write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")

    warnings = list(res.warnings)
    overlay_url = figure_url = excel_url = ""
    try:
        _draw_overlay(job_dir / "thickness_overlay.png", img, res)
        overlay_url = public_file_url(job_dir, "thickness_overlay.png")
    except Exception as exc:  # noqa: BLE001 — la medición ya está guardada; se avisa
        warnings.append(f"No se pudo generar el overlay: {exc}")
    try:
        _draw_figure(job_dir / FIGURE_NAME, img, res, req.params, spacing)
        figure_url = public_file_url(job_dir, FIGURE_NAME)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"No se pudo generar la figura: {exc}")
    try:
        export_perpendicular_excel(job_dir / "thickness.xlsx", doc, meta=metadata)
        excel_url = public_file_url(job_dir, "thickness.xlsx")
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"No se pudo generar el Excel: {exc}")

    data = res.model_dump()
    data["warnings"] = warnings
    return PerpendicularResponse(
        **data,
        thk_id=thk_id,
        mask_ref=req.mask_id,
        image_width=int(img.shape[1]), image_height=int(img.shape[0]),
        pixel_spacing_mm=spacing, pixel_spacing_source=source,
        params=req.params,
        overlay_url=overlay_url, excel_url=excel_url, figure_url=figure_url,
        analysis_id=analysis_id, sujeto_id=sujeto_id,
        parse_id=parse_oid,
        created_at=metadata["created_at"],
    )


def _doc(thk_id: str) -> Tuple[Path, dict, dict]:
    """(job_dir, metadata, perpendicular.json) de una medición perpendicular."""
    job_dir = _resolve_thk(thk_id)
    meta = _read_meta(job_dir)
    if meta.get("medicion") != "perpendicular":
        raise ThicknessNotFoundError(
            f"'{thk_id}' no es una medición perpendicular: usa /thickness/{thk_id}/view "
            "(cruz) o /view-tramo.")
    path = job_dir / DOC_NAME
    if not path.is_file():
        raise ThicknessNotFoundError(f"La medición '{thk_id}' no tiene {DOC_NAME}.")
    return job_dir, meta, json.loads(path.read_text(encoding="utf-8"))


def get_perpendicular_view(thk_id: str) -> PerpendicularResponse:
    """Vista de una medición PERPENDICULAR (lee metadata + perpendicular.json)."""
    job_dir, meta, doc = _doc(thk_id)

    def url(name: str) -> str:
        return public_file_url(job_dir, name) if (job_dir / name).is_file() else ""

    return PerpendicularResponse(
        **doc["result"],
        thk_id=thk_id,
        mask_ref=doc.get("mask_ref", meta.get("refs", {}).get("mask_ref", "")),
        image_width=int(doc["image"]["width"]),
        image_height=int(doc["image"]["height"]),
        pixel_spacing_mm=doc["pixel_spacing_mm"],
        pixel_spacing_source=doc["pixel_spacing_source"],
        params=PerpendicularParams(**doc["params"]),
        overlay_url=url("thickness_overlay.png"),
        excel_url=url("thickness.xlsx"),
        figure_url=url(FIGURE_NAME),
        analysis_id=meta.get("analysis_id"),
        sujeto_id=meta.get("sujeto_id"),
        parse_id=meta.get("parse_object_id"),
        created_at=meta.get("created_at"),
    )


def build_perpendicular_excel(thk_id: str) -> Path:
    """Regenera thickness.xlsx de una medición perpendicular y devuelve la ruta."""
    job_dir, meta, doc = _doc(thk_id)
    export_perpendicular_excel(job_dir / "thickness.xlsx", doc, meta=meta)
    return job_dir / "thickness.xlsx"


def regenerate_perpendicular_overlay(thk_id: str) -> ThicknessOverlayResponse:
    """Redibuja el overlay desde perpendicular.json (no recalcula nada)."""
    job_dir, meta, doc = _doc(thk_id)
    original = _read_image_file(resolve_image_path_from_meta(meta.get("input", {})))
    if original is None:
        raise ThicknessNotFoundError("No se pudo cargar la imagen original.")
    _draw_overlay(job_dir / "thickness_overlay.png", original.astype(np.float32),
                  PerpendicularResult(**doc["result"]))
    return ThicknessOverlayResponse(
        thk_id=thk_id,
        overlay_url=public_file_url(job_dir, "thickness_overlay.png"),
        alpha=1.0, mask_color="", cross_color="", show_labels=False,
    )


def find_last_perpendicular(mask_id: str) -> Optional[PerpendicularResponse]:
    """Última medición perpendicular guardada para una máscara (o None), para
    recargarla al entrar al paso 5. Usa la caché de jobs del historial."""
    from app.services.analysis_service import _collect_jobs

    best_id, best_ts = None, ""
    for job_id, rec in _collect_jobs().items():
        if rec["kind"] != "thickness":
            continue
        m = rec["meta"]
        if m.get("medicion") != "perpendicular" or m.get("refs", {}).get("mask_ref") != mask_id:
            continue
        ts = m.get("created_at") or ""
        if best_id is None or ts > best_ts:
            best_id, best_ts = job_id, ts
    return get_perpendicular_view(best_id) if best_id else None


# ── Artefactos: overlay, figura, Excel ───────────────────────────────────────


def _bgr(rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
    """Color RGB → BGR (el orden que usa OpenCV)."""
    return (int(rgb[2]), int(rgb[1]), int(rgb[0]))


def _draw_overlay(out_path: Path, img: np.ndarray, res: PerpendicularResult) -> None:
    """Overlay PNG (coords 1:1): rectángulo, borde rastreado, perfiles coloreados
    por estado, recta ajustada, límites del tramo, semilla y perfil representativo."""
    from PIL import Image

    h, w = img.shape
    rgb = cv2.cvtColor(normalize_to_8bit(img), cv2.COLOR_GRAY2RGB)

    def pt(p: Sequence[float]) -> Tuple[int, int]:
        return (int(round(float(p[0]))), int(round(float(p[1]))))

    x0, y0, x1, y1 = res.roi.x0, res.roi.y0, res.roi.x1, res.roi.y1
    cv2.rectangle(rgb, (x0, y0), (x1, y1), (220, 220, 0), 1)
    for x, y in res.edge_all:
        cv2.circle(rgb, (x, y), 1, (255, 255, 255), -1)
    for p in res.profiles:
        a, b = (p.entry, p.exit) if (p.entry and p.exit) else (p.start, p.end)
        cv2.line(rgb, pt(a), pt(b), _bgr(STATUS_RGB[p.status]), 2 if p.status == STATUS_VALID else 1)
        if p.entry and p.exit:
            # los cruces del umbral, como en el lienzo de la interfaz: entrada en
            # blanco y salida en el color del estado
            cv2.circle(rgb, pt(p.entry), 2, (255, 255, 255), -1)
            cv2.circle(rgb, pt(p.exit), 2, _bgr(STATUS_RGB[p.status]), -1)
    cv2.line(rgb, pt(res.fit_line[0]), pt(res.fit_line[1]), (255, 255, 255), 1)
    for x, y in res.edge:
        cv2.circle(rgb, (x, y), 3, (255, 255, 255), 1)
    amarillo = _bgr((255, 220, 0))
    if res.frame == FRAME_ROWS:
        for yy in (res.limit_a, res.limit_b):
            cv2.line(rgb, (max(x0 - 8, 0), yy), (min(x1 + 8, w - 1), yy), amarillo, 2)
    else:
        for xx in (res.limit_a, res.limit_b):
            cv2.line(rgb, (xx, max(y0 - 8, 0)), (xx, min(y1 + 8, h - 1)), amarillo, 2)
    rp = res.profiles[res.representative_index] if res.profiles else None
    if rp is not None:
        cv2.line(rgb, pt(rp.start), pt(rp.end), (255, 255, 255), 2)
    cv2.circle(rgb, (res.seed.x, res.seed.y), 3, (255, 0, 255), -1)
    Image.fromarray(rgb, mode="RGB").save(str(out_path))


def _along_mm(p: Sequence[float], start: Sequence[float], sy: float, sx: float) -> float:
    """Distancia (mm) desde el inicio de un perfil hasta uno de sus puntos."""
    return math.hypot((float(p[0]) - float(start[0])) * sx, (float(p[1]) - float(start[1])) * sy)


def _axis_mm(p: Sequence[float], start: Sequence[float], sy: float, sx: float, x0: float) -> float:
    """Posición (mm) de un punto del perfil sobre el eje `profile_x_mm`, el de
    las intensidades. Ese eje tiene su origen en el BORDE (0 = último píxel
    claro) y arranca `start_offset_px` antes, en negativo: el inicio del perfil
    está en `x0`, no en 0. Posicionar un cruce con la sola distancia al inicio
    lo corre un margen de arranque hacia la banda."""
    return float(x0) + _along_mm(p, start, sy, sx)


def _draw_figure(
    out_path: Path, img: np.ndarray, res: PerpendicularResult,
    params: PerpendicularParams, spacing: Sequence[float],
) -> None:
    """Figura 1×3 estilo test.m (sin datos del sujeto): (a) imagen con el borde y
    los perfiles, (b) perfil representativo con el umbral, (c) Ct.Th a lo largo
    del tramo con la estadística principal. Texto en inglés, 300 dpi."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    sy, sx = float(spacing[0]), float(spacing[1])
    thr = float(params.thr)
    h, w = img.shape
    marg = 8
    cx0, cy0 = max(res.roi.x0 - marg, 0), max(res.roi.y0 - marg, 0)
    cx1, cy1 = min(res.roi.x1 + marg, w - 1), min(res.roi.y1 + marg, h - 1)
    crop = img[cy0:cy1 + 1, cx0:cx1 + 1].astype(float)
    to_x = lambda x: (float(x) - cx0 + 0.5) * sx      # noqa: E731
    to_y = lambda y: (float(y) - cy0 + 0.5) * sy      # noqa: E731
    extent = (0.0, crop.shape[1] * sx, crop.shape[0] * sy, 0.0)   # y hacia abajo

    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.6))

    # (a) imagen + borde + perfiles
    ax = axes[0]
    im = ax.imshow(
        crop, cmap="jet", interpolation="nearest", extent=extent, aspect="equal",
        vmin=float(np.percentile(crop, 0.5)), vmax=float(np.percentile(crop, 99.5)))
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
    if len(res.edge_all) > 1:
        ea = np.asarray(res.edge_all, dtype=float)
        ax.plot([to_x(v) for v in ea[:, 0]], [to_y(v) for v in ea[:, 1]],
                "o", mfc="none", mec="white", ms=2.5, mew=0.8)
    k_rep = res.representative_index
    for p in res.profiles:
        if p.entry and p.exit and p.index != k_rep:
            ax.plot([to_x(p.entry[0]), to_x(p.exit[0])], [to_y(p.entry[1]), to_y(p.exit[1])],
                    color="black", lw=0.6, alpha=0.45)
    rp = res.profiles[k_rep] if res.profiles else None
    if rp is not None:
        ax.plot([to_x(rp.start[0]), to_x(rp.end[0])], [to_y(rp.start[1]), to_y(rp.end[1])],
                color="white", lw=1.6)
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    ax.set_title("(a)", loc="left", fontweight="bold")

    # (b) perfil representativo
    ax = axes[1]
    x = list(res.profile_x_mm)
    ax.axvline(0.0, color="0.75", lw=0.8)             # el borde: origen del eje
    if rp is not None and rp.intensity is not None:
        ax.plot(x, rp.intensity, ".-", color="#1f77b4", ms=3, lw=1)
    ax.axhline(thr, color="0.6", ls="--", lw=0.8)
    if rp is not None and rp.entry and rp.exit:
        # sobre el mismo eje que la curva (origen en el borde), no desde el inicio
        x_in = _axis_mm(rp.entry, rp.start, sy, sx, x[0])
        x_out = _axis_mm(rp.exit, rp.start, sy, sx, x[0])
        ax.plot([x_in, x_out], [thr, thr], color="red", lw=3.5, solid_capstyle="butt")
        ax.plot(x_in, thr, "s", color="red", ms=6)
        ax.plot(x_out, thr, "o", mfc="none", mec="red", ms=7, mew=1.5)
    ax.set_xlabel("Distance from the edge (mm)")
    ax.set_ylabel("Signal intensity (a.u.)")
    titulo_b = "(b)"
    if rp is not None and rp.thickness_mm is not None:
        titulo_b = f"(b)  Profile {rp.index + 1}: {rp.thickness_mm:.2f} mm"
    ax.set_title(titulo_b, loc="left", fontweight="bold")

    # (c) Ct.Th a lo largo del tramo
    ax = axes[2]
    medidos = [p for p in res.profiles if p.thickness_mm is not None]
    if medidos:
        ax.plot([p.dist_mm for p in medidos], [p.thickness_mm for p in medidos], "-", color="0.6", lw=0.9)
        fuera = [p for p in medidos if not p.in_statistic]
        dentro = [p for p in medidos if p.in_statistic]
        if fuera:
            ax.plot([p.dist_mm for p in fuera], [p.thickness_mm for p in fuera],
                    "o", mfc="none", mec="black", ms=4)
        if dentro:
            ax.plot([p.dist_mm for p in dentro], [p.thickness_mm for p in dentro], "o", color="black", ms=4)
        ax.set_xlim(0.0, max(p.dist_mm for p in medidos) * 1.03)
    head = res.headline
    titulo_c = "(c)"
    if head.value_mm is not None:
        ax.axhline(head.value_mm, color="black", lw=1.0)
        if head.std_mm is not None:
            ax.axhline(head.value_mm + head.std_mm, color="black", lw=0.8, ls="--")
            ax.axhline(head.value_mm - head.std_mm, color="black", lw=0.8, ls="--")
            titulo_c = f"(c)  Ct.Th = {head.value_mm:.2f} ± {head.std_mm:.2f} mm"
        else:
            titulo_c = f"(c)  Ct.Th = {head.value_mm:.2f} mm (n = {head.n})"
    ax.set_ylim(0.0, max(8.0, math.ceil(float(params.max_mm) + 1.0)))
    ax.set_xlabel("Distance (mm)")
    ax.set_ylabel("Ct.Th (mm)")
    ax.set_title(titulo_c, loc="left", fontweight="bold")

    fig.tight_layout()
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def export_perpendicular_excel(out_path: Path, doc: dict, meta: Optional[dict] = None) -> Path:
    """Excel del método perpendicular: hojas **Resumen** (parámetros +
    estadísticas), **Perfiles** (una fila por perfil con estado y motivo),
    **Intensidades** (matriz distancia × perfil) y **Diccionario**."""
    import pandas as pd

    res = doc["result"]
    head = res["headline"]
    stats = res["stats"]
    sp = doc.get("pixel_spacing_mm")
    origen = {"dicom_header": "header del DICOM", "manual": "ingresado a mano",
              "fov_nx_manual": "FOV ÷ matriz (segmentación)"}.get(
        doc.get("pixel_spacing_source"), doc.get("pixel_spacing_source") or "")
    sp_txt = f"{sp[0]} × {sp[1]} mm/px ({origen})" if sp else "—"
    inp = doc.get("input", {})
    p = doc.get("params", {})
    roi = res["roi"]

    def fmt(st: Optional[dict]) -> str:
        if not st or st.get("value_mm") is None:
            return "—"
        v = st["value_mm"]
        sd = st.get("std_mm")
        return (f"{v:.3f} ± {sd:.3f} mm (n = {st.get('n', 0)})" if sd is not None
                else f"{v:.3f} mm (n = {st.get('n', 0)})")

    replica = res.get("replica") or {}
    rep_txt = (f"Réplica exacta de test.m: no disponible ({replica.get('reason')})"
               if not replica.get("available") else
               f"{fmt(replica.get('stats'))} ({replica.get('n_valid', 0)} de {replica.get('n_total', 0)} perfiles en el rango)")
    paso = replica.get("step_mm")
    if replica.get("available") and paso is not None:
        rep_txt += f"; paso del muestreo {paso:.2f} mm por muestra"
    counts = Counter(x.get("status") for x in res["profiles"])
    filas: list = [
        ("Sujeto", doc.get("sujeto_id")),
        ("Análisis", doc.get("analysis_id")),
        ("Máscara", doc.get("mask_ref")),
        ("Fecha recon.", inp.get("date")),
        ("Carpeta recon.", inp.get("folder")),
        ("Tipo de medición", "Perpendicular (perfiles normales al borde cortical, método de test.m)"),
        ("Tamaño de píxel", sp_txt),
        ("Rectángulo", f"x {roi['x0']}–{roi['x1']}, y {roi['y0']}–{roi['y1']} px"),
        ("Punto semilla", f"({res['seed']['x']}, {res['seed']['y']}) px"),
        ("Eje de rastreo", "fila a fila" if res["frame"] == FRAME_ROWS else "columna a columna"),
        ("Borde rastreado", f"{res['traced_from']} a {res['traced_to']} px (eje de rastreo)"),
        ("Límites del tramo", f"{res['limit_a']} a {res['limit_b']} px (eje de rastreo)"),
        ("Inclinación del borde", f"{res['angle_deg']}°"),
        ("Umbral de intensidad", p.get("thr")),
        ("Largo del perfil", f"{p.get('length_px')} px"),
        ("Margen de arranque", f"{p.get('start_offset_px')} px antes del borde"),
        ("Paso de muestreo", f"{p.get('step_px')} px" if p.get("sampling") == "subpixel" else "líneas enteras (test.m)"),
        ("Muestreo", "sub-píxel" if p.get("sampling") == "subpixel" else "réplica exacta de test.m"),
        ("Normales", "locales" if p.get("normals") == "local" else "de la recta global"),
        ("Ventana de la normal local", f"±{p.get('window')} puntos"),
        ("Residuo máximo del borde", f"{p.get('resid_max_px')} px"),
        ("Salto máximo del rastreo", f"{p.get('salto_max')} px"),
        ("Rango válido", f"[{p.get('min_mm')}, {p.get('max_mm')}] mm"),
        ("Estadística principal", {"mean_all": "media de todos los válidos", "n_smallest": "N menores",
                                   "median": "mediana"}.get(head.get("statistic"), head.get("statistic"))),
        ("Ct.Th", fmt(stats.get(head.get("statistic")))),
        ("Media de todos los válidos", fmt(stats.get("mean_all"))),
        ("N menores", f"{fmt(stats.get('n_smallest'))} — N = {p.get('n_smallest')}"),
        ("Mediana", fmt(stats.get("median"))),
        ("Valor comparable con test.m", rep_txt),
        ("Perfiles", f"{len(res['profiles'])} en el tramo"),
        ("Perfiles válidos", counts.get(STATUS_VALID, 0)),
        ("Perfiles fuera de rango", counts.get(STATUS_RANGE, 0)),
        ("Perfiles con borde atípico", counts.get(STATUS_OUTLIER, 0)),
        ("Perfiles sin medida", counts.get(STATUS_INVALID, 0)),
    ]
    for i, adv in enumerate(res.get("warnings") or [], start=1):
        filas.append((f"Advertencia {i}", adv))
    resumen = pd.DataFrame(filas, columns=["Campo", "Valor"])

    perfiles = pd.DataFrame([{
        "perfil": x["index"] + 1,
        "x_borde": x["edge_x"], "y_borde": x["edge_y"],
        "distancia_mm": x["dist_mm"],
        "entrada_x": x["entry"][0] if x.get("entry") else None,
        "entrada_y": x["entry"][1] if x.get("entry") else None,
        "salida_x": x["exit"][0] if x.get("exit") else None,
        "salida_y": x["exit"][1] if x.get("exit") else None,
        "grosor_px": x.get("thickness_px"), "grosor_mm": x.get("thickness_mm"),
        "estado": {"valid": "Válido", "out_of_range": "Fuera de rango", "outlier": "Borde atípico",
                   "invalid": "Sin medida"}.get(x["status"], x["status"]),
        "motivo": x.get("reason") or "",
        "en_estadística": "Sí" if x.get("in_statistic") else "No",
    } for x in res["profiles"]])

    eje_x = res["profile_x_mm"]
    con_int = [x for x in res["profiles"] if x.get("intensity") is not None]
    if con_int:
        intensidades = pd.DataFrame(
            {"distancia_mm": eje_x,
             **{f"P{x['index'] + 1}": x["intensity"] for x in con_int}})
    else:
        intensidades = pd.DataFrame({"distancia_mm": eje_x})

    diccionario = pd.DataFrame([
        ("Ct.Th", "Grosor cortical: distancia entre el cruce de entrada y el de salida del umbral, "
                  "medida sobre la perpendicular al borde (último píxel claro antes del hueso)."),
        ("Umbral", "Intensidad (unidades crudas de la imagen) por debajo de la cual un píxel cuenta "
                   "como cortical (oscuro)."),
        ("Perfil", "Recta perpendicular al borde, muestreada hacia la banda oscura."),
        ("Válido", "Grosor dentro del rango válido y borde sin residuo excesivo: entra a la estadística."),
        ("Fuera de rango", "El perfil tiene grosor pero cae fuera de [mín, máx] mm: no entra."),
        ("Borde atípico", "El punto del borde se aleja más del residuo máximo de la recta ajustada: no entra."),
        ("Sin medida", "El perfil no cruza dos veces el umbral (ver motivo)."),
        ("Valor comparable con test.m", "Media ± DE de los N menores grosores medidos con el muestreo "
                                         "literal de test.m (líneas enteras, perpendicular a la recta global)."),
        ("paso del muestreo", "Distancia entre dos muestras del muestreo literal de test.m: una línea entera "
                              "del eje de rastreo por paso. Crece cuando el borde es casi paralelo a ese eje; "
                              "con un paso grueso (varios píxeles por muestra) ese valor no es fiable."),
        ("distancia_mm (Perfiles)", "Distancia sobre el borde desde el primer punto del tramo."),
        ("distancia_mm (Intensidades)", "Distancia sobre la perpendicular desde el punto del borde "
                                        "(0 = borde). Negativa en el margen de arranque, del lado claro."),
    ], columns=["Término", "Descripción"])

    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        resumen.to_excel(writer, sheet_name="Resumen", index=False)
        perfiles.to_excel(writer, sheet_name="Perfiles", index=False)
        intensidades.to_excel(writer, sheet_name="Intensidades", index=False)
        diccionario.to_excel(writer, sheet_name="Diccionario", index=False)
        from openpyxl.styles import Font, PatternFill
        for nombre in ("Resumen", "Perfiles", "Intensidades", "Diccionario"):
            ws = writer.book[nombre]
            ws.freeze_panes = "A2"
            for c in ws[1]:
                c.font = Font(bold=True)
                c.fill = PatternFill("solid", fgColor="DDEBF7")
            for col in ws.columns:
                ancho = max(len(str(c.value)) if c.value is not None else 0 for c in col)
                ws.column_dimensions[col[0].column_letter].width = min(max(10, ancho + 2), 80)
    return out_path
