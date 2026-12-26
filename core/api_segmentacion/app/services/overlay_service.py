"""
Servicio de overlay de máscaras sobre la imagen anatómica.

Adaptado de `core/api_mapas_t2/app/services/overlay_service.py` (independencia de
core): se reutiliza `normalize_to_8bit` y se reemplaza el overlay por-colormap de
T2 por un overlay de **máscara binaria** en color sólido (lo que necesita la
segmentación ósea — Etapas 6, 7, 13). El overlay es DERIVADO: el `.npy` de la
máscara es la fuente de verdad; se regenera on-demand con distinto color/alpha.
"""

from pathlib import Path
from typing import Tuple

import numpy as np
from PIL import Image


# Colores nombrados → RGB (para el overlay de máscara)
COLORS = {
    "red":     (255, 0, 0),
    "green":   (0, 200, 0),
    "blue":    (0, 90, 255),
    "yellow":  (255, 220, 0),
    "cyan":    (0, 220, 220),
    "magenta": (230, 0, 230),
    "orange":  (255, 140, 0),
}


def normalize_to_8bit(data: np.ndarray, percentile_clip: float = 99.5) -> np.ndarray:
    """8-bit con percentil — sólo para visualización (cp de mapas_t2)."""
    vmin = np.percentile(data, 0.5)
    vmax = np.percentile(data, percentile_clip)
    out = np.clip((data - vmin) / max(vmax - vmin, 1e-10), 0, 1)
    return (out * 255).astype(np.uint8)


def _color_rgb(color: str) -> Tuple[int, int, int]:
    return COLORS.get(color.lower(), COLORS["red"])


def overlay_mask_on_image(
    base_img: np.ndarray,        # (H, W) cualquier profundidad — imagen anatómica original
    mask: np.ndarray,            # (H, W) bool/uint8 — máscara a superponer
    output_path: Path,
    color: str = "red",
    alpha: float = 0.5,
) -> Path:
    """
    Genera un PNG RGB con la anatomía en gris + la máscara teñida en `color`
    superpuesta con opacidad `alpha`. Píxeles fuera de la máscara muestran sólo
    la anatomía. Coordenadas 1:1 con la imagen original (sin reescalado).
    """
    base8 = normalize_to_8bit(base_img)
    base_rgb = np.stack([base8] * 3, axis=-1)  # (H, W, 3) uint8

    rgb = np.array(_color_rgb(color), dtype=np.float32)
    m = mask.astype(bool)

    out = base_rgb.copy()
    if m.any():
        out[m] = (alpha * rgb + (1 - alpha) * base_rgb[m].astype(np.float32)).astype(np.uint8)

    Image.fromarray(out, mode="RGB").save(str(output_path))
    return output_path
