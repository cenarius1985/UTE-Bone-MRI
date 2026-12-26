"""
Servicio I/O de PNG 16-bit con normalización GLOBAL entre ecos (Etapa 6 step 10).

Regla crítica de la doc:
  Las series water-only / fat-only por TE deben guardarse con normalización
  GLOBAL — un solo vmin/vmax calculados sobre TODOS los ecos — nunca local
  por imagen. Local destruye el decaimiento exponencial T2*.

Reemplaza la funcionalidad de `code-example/UTE-hmrGC-main/conversionpng.py`
(que no se importa por política de independencia del core).
"""

from pathlib import Path
from typing import Tuple

import numpy as np
from PIL import Image


def compute_global_range(arr_stack: np.ndarray) -> Tuple[float, float]:
    """
    Calcula (vmin, vmax) GLOBAL sobre el stack de ecos.

    arr_stack: (Ne, Ny, Nx) o (Ne, ...) — valores reales (magnitud).
    Usa min/max absolutos para preservar el decaimiento exponencial real
    (no percentiles, que cortan los extremos del decaimiento).
    """
    vmin = float(np.nanmin(arr_stack))
    vmax = float(np.nanmax(arr_stack))
    if not np.isfinite(vmin):
        vmin = 0.0
    if not np.isfinite(vmax) or vmax <= vmin:
        vmax = vmin + 1.0
    return vmin, vmax


def save_png16_global(
    arr: np.ndarray,
    vmin: float,
    vmax: float,
    path: Path,
) -> None:
    """
    Guarda `arr` como PNG 16-bit usando un vmin/vmax fijo (global, NO percentil).

    Pipeline: clip a [vmin, vmax] → normalizar a [0,1] → escalar a [0, 65535] →
    cast a uint16 → Image.fromarray(mode='I;16').
    """
    denom = max(vmax - vmin, 1e-10)
    x = np.clip((arr - vmin) / denom, 0.0, 1.0)
    u16 = (x * 65535).astype(np.uint16)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(u16, mode="I;16").save(str(path))


def save_pdff_png(pdff_percent: np.ndarray, path: Path) -> None:
    """
    Guarda PDFF (% de grasa, rango [0, 100]) como PNG 16-bit con escala fija.
    PDFF tiene rango físico [0, 100]% — usamos esa escala, no auto.
    """
    save_png16_global(pdff_percent, vmin=0.0, vmax=100.0, path=path)
