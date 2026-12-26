"""
Servicio de estadísticas (Etapa 8).

Provee:
- `compute_t2_stats(t2_map_id, hist_bins)` → stats globales + histograma
- `stats_de_job(job_dir, t2_map_id, hist_bins)` → lo mismo, sobre la carpeta ya resuelta
- `build_comparison(t2_id, t2w_id, t2f_id)` → tabla comparativa 3 columnas

El Excel multi-hoja vive en `export_service` (Excel por análisis y Excel general).

Stats se calculan con `np.nan*` para ignorar píxeles fuera de máscara.
NO se rellena NaN con 0 (eso falsearía mediana/percentiles).
"""

import json
import re
from pathlib import Path
from typing import Optional

import numpy as np

from app.core.storage import resolve_job_path


# ── Errores ──────────────────────────────────────────────────────────────────


class StatsInvalidIdError(Exception):
    pass


class StatsNotFoundError(Exception):
    pass


# ── Helpers ──────────────────────────────────────────────────────────────────


_T2_ID_RE = re.compile(r"^t2[wf]?_\d{8}_\d{6}_[0-9a-f]{6}$")


def _validate_t2_id(t2_map_id: str) -> None:
    """Anti path-traversal. Acepta t2_, t2w_ y t2f_."""
    if not _T2_ID_RE.match(t2_map_id):
        raise StatsInvalidIdError(f"t2_map_id inválido: '{t2_map_id}'")


def _job_dir(t2_map_id: str) -> Path:
    _validate_t2_id(t2_map_id)
    p = resolve_job_path(t2_map_id)
    if p is None or not p.exists() or not (p / "T2_map.npy").exists():
        raise StatsNotFoundError(f"Mapa T2 '{t2_map_id}' no encontrado")
    return p


def _finite_or_none(x) -> Optional[float]:
    """float(x) si es finito, None si no (nan/inf).

   np.std sobre mapas con ajustes divergidos (T2 ~1e18) desborda a inf, y
    Python se niega a serializar no-finitos en JSON ("Out of range float
    values are not JSON compliant" → HTTP 500 en el detalle). Un stat que
    desborda se reporta como None: el mapa ya dice con sus valores que el
    ajuste explotó; la API no debe caerse por eso.
    """
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


def _load_meta(job_dir: Path) -> dict:
    meta_path = job_dir / "metadata.json"
    if meta_path.exists():
        return json.loads(meta_path.read_text(encoding="utf-8"))
    return {}


# ── Clasificación de píxeles (pura, testeable) ────────────────────────────────

#: Techo físico de T2* (µs). El techo más alto del proyecto es 120 ms
#: (bandas del tricomp); 1e9 µs = ~17 MINUTOS no es una medida de tejido,
#: es un ajuste que divergió a float64-casi-inf (visto: 1e18). Estos
#: valores SON finitos —_finite_or_none no los puede cazar— y entran al
#: mean/percentiles/histograma envenenándolos (media 1e18 µs, r2 −4850).
#: Los mapas viejos ya calculados NO se recalculan: se excluyen aquí.
DIVERGED_T2_US = 1e9


def classify_pixels(T2: np.ndarray, valid_mask: np.ndarray) -> dict:
    """
    Parte un mapa T2 + máscara válida en:
      - fitted:   píxeles válidos, finitos y FÍSICAMENTE plausibles (≤ techo)
      - n_diverged: válidos+finitos pero > techo (divergencia numérica)
      - n_not_finite: válidos pero nan/inf

    Con esto las stats describen el hueso medible y la divergencia se
    REPORTA (n_pixels_diverged) en vez de esconderse dentro de una media
    de 1e18 µs.
    """
    finite_mask = valid_mask & np.isfinite(T2)
    diverged_mask = finite_mask & (np.abs(T2) > DIVERGED_T2_US)
    fitted_mask = finite_mask & ~diverged_mask
    return {
        "fitted_mask": fitted_mask,
        "pixels": T2[fitted_mask],
        "n_diverged": int(diverged_mask.sum()),
        "n_not_finite": int((valid_mask & ~np.isfinite(T2)).sum()),
    }


# ── Cálculo de stats ─────────────────────────────────────────────────────────


def compute_t2_stats(t2_map_id: str, hist_bins: int = 50) -> dict:
    """
    Lee T2_map.npy + valid_mask.npy + R2_map.npy del job y calcula:
      - n_pixels_cortical, n_pixels_fitted
      - mean / median / std / p05 / p25 / p75 / p95 sobre los píxeles convergidos
      - r2_mean
      - histograma con N bins (16 ≤ N ≤ 200)
    """
    return stats_de_job(_job_dir(t2_map_id), t2_map_id, hist_bins)


def stats_de_job(job: Path, t2_map_id: str, hist_bins: int = 50) -> dict:
    """
    Lo mismo que `compute_t2_stats`, sobre la carpeta del job ya resuelta.

    Quien ya tiene la carpeta —el Excel general pasa por decenas de mapas— no
    debe volver a buscarla por id: cada resolución recorre el árbol, y en un
    volumen de Docker sobre Windows eso se paga por cada mapa.
    """
    if not (16 <= hist_bins <= 200):
        raise ValueError(f"hist_bins debe estar en [16, 200], got {hist_bins}")

    T2 = np.load(job / "T2_map.npy")
    valid_mask = np.load(job / "valid_mask.npy").astype(bool)
    R2_path = job / "R2_map.npy"
    R2 = np.load(R2_path) if R2_path.exists() else None

    # Píxeles realmente convergidos — y físicamente plausibles: los
    # divergidos (T2 ~1e18 µs, finitos por eso _finite_or_none no los ve)
    # se excluyen de las stats y se REPORTAN aparte.
    cls = classify_pixels(T2, valid_mask)
    fitted_mask = cls["fitted_mask"]
    pixels = cls["pixels"]
    n_fitted = int(pixels.size)
    n_cortical = int(valid_mask.sum())

    if n_fitted == 0:
        return {
            "t2_map_id": t2_map_id,
            "n_pixels_cortical": n_cortical,
            "n_pixels_fitted": 0,
            "n_pixels_diverged": cls["n_diverged"],
            "t2_mean_us": None,
            "t2_median_us": None,
            "t2_std_us": None,
            "t2_p05_us": None,
            "t2_p25_us": None,
            "t2_p75_us": None,
            "t2_p95_us": None,
            "r2_mean": None,
            "histogram": {"bins_us": [], "counts": []},
        }

    p05, p25, p75, p95 = np.percentile(pixels, [5, 25, 75, 95])
    r2_mean = None
    if R2 is not None:
        r2_vals = R2[fitted_mask & np.isfinite(R2)]
        if r2_vals.size:
            r2_mean = _finite_or_none(np.mean(r2_vals))

    # Histograma con bordes [min, max] reales. Rango degenerado (todos los
    # píxeles en el MISMO valor, p. ej. clavados en un tope del ajuste) hace
    # saltar "Too many bins for data range" → sin histograma, el resto viaja.
    try:
        counts, edges = np.histogram(pixels, bins=hist_bins)
        histogram = {"bins_us": edges.tolist(), "counts": counts.astype(int).tolist()}
    except ValueError:
        histogram = {"bins_us": [], "counts": []}
    return {
        "t2_map_id": t2_map_id,
        "n_pixels_cortical": n_cortical,
        "n_pixels_fitted": n_fitted,
        "n_pixels_diverged": cls["n_diverged"],
        "t2_mean_us":   _finite_or_none(np.mean(pixels)),
        "t2_median_us": _finite_or_none(np.median(pixels)),
        "t2_std_us":    _finite_or_none(np.std(pixels)),
        "t2_p05_us":    _finite_or_none(p05),
        "t2_p25_us":    _finite_or_none(p25),
        "t2_p75_us":    _finite_or_none(p75),
        "t2_p95_us":    _finite_or_none(p95),
        "r2_mean":      r2_mean,
        "histogram":    histogram,
    }


# ── Comparación 3 columnas ───────────────────────────────────────────────────


def build_comparison(
    t2_id: Optional[str],
    t2_water_id: Optional[str],
    t2_fat_id: Optional[str],
) -> dict:
    """
    Construye la tabla comparativa con stats de los 3 mapas (cualquier
    combinación de los 3; los ausentes quedan como None).
    """
    if not (t2_id or t2_water_id or t2_fat_id):
        raise ValueError("Pasar al menos uno de t2_id, t2_water_id, t2_fat_id.")

    cols = {}
    for key, jid in (("total", t2_id), ("water", t2_water_id), ("fat", t2_fat_id)):
        if jid is None:
            cols[key] = None
            continue
        cols[key] = compute_t2_stats(jid, hist_bins=50)

    def _get(stats, k):
        return stats[k] if stats is not None else None

    def _row(label, key):
        return {
            "metrica": label,
            "total": _get(cols["total"], key),
            "water": _get(cols["water"], key),
            "fat":   _get(cols["fat"],   key),
        }

    rows = [
        _row("n_pixels_cortical", "n_pixels_cortical"),
        _row("n_pixels_fitted",   "n_pixels_fitted"),
        _row("n_pixels_diverged", "n_pixels_diverged"),
        _row("t2_mean_us",        "t2_mean_us"),
        _row("t2_median_us",      "t2_median_us"),
        _row("t2_std_us",         "t2_std_us"),
        _row("t2_p05_us",         "t2_p05_us"),
        _row("t2_p25_us",         "t2_p25_us"),
        _row("t2_p75_us",         "t2_p75_us"),
        _row("t2_p95_us",         "t2_p95_us"),
        _row("r2_mean",           "r2_mean"),
    ]

    overlays = {}
    for key, jid in (("total", t2_id), ("water", t2_water_id), ("fat", t2_fat_id)):
        overlays[key] = (
            f"/mapas-t2-files/{jid}/T2_overlay.png" if jid else None
        )

    return {
        "t2_id": t2_id,
        "t2_water_id": t2_water_id,
        "t2_fat_id": t2_fat_id,
        "rows": rows,
        "overlays": overlays,
    }
