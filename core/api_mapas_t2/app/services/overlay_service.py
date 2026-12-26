"""
Servicio de overlay T2 sobre la imagen anatómica.

Implementa el requisito del usuario en la doc Etapa 5 / Etapa 8:
  "el mapa t2 se pone en la imagen el primero original sobre esa para ver
   los pixeles que decaen mas rapidos o mas lentos segun su color"

El overlay es **derivado** — los `.npy` siguen siendo la fuente de verdad. Se
regenera en Etapa 8 con `vmin/vmax/colormap/alpha` configurables sin re-correr
el ajuste.
"""

from pathlib import Path
import re
from typing import Optional, Tuple

import cv2
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from app.core.config import RESULTS_DIR
from app.services.encuadre import (
    LADO_OBJETIVO_FIGURA_PX,
    LADO_OBJETIVO_PX,
    Recorte,
    ampliar,
    factor_de_ampliacion,
    recortar,
)


class AnatomiaNoDisponible(Exception):
    """Falta la carpeta de anatomía alineada (404) o su imagen no se pudo leer
    (500). `status_code` es el que la ruta devuelve."""

    def __init__(self, mensaje: str, status_code: int = 500):
        super().__init__(mensaje)
        self.status_code = status_code


def cargar_anatomia(
    date: str, folder: str, algorithm: str,
    image_type: str = "magnitude", base_te_us: Optional[int] = None,
) -> np.ndarray:
    """
    El eco alineado que sirve de base al overlay —y ahora también al informe
    PDF, para que ambos muestren la MISMA imagen:

        {RESULTS_DIR}/{date}/{folder}/{algorithm}/png/{image_type}_alineadas/

    Con `base_te_us` se toma el eco de ese TE si existe; si no, el primero.
    Devuelve uint16 (Ny, Nx). Levanta AnatomiaNoDisponible.
    """
    aligned_dir = (
        Path(RESULTS_DIR) / date / folder / algorithm / "png"
        / f"{image_type}_alineadas"
    )
    pngs = sorted(aligned_dir.glob("*.png"))
    if not pngs:
        raise AnatomiaNoDisponible(
            f"Carpeta de anatomía no encontrada o vacía: {aligned_dir}",
            status_code=404,
        )

    te_re = re.compile(r"TE_?(\d+)us", re.IGNORECASE)
    pngs_with_te = []
    for p in pngs:
        m = te_re.search(p.name)
        if m:
            pngs_with_te.append((int(m.group(1)), p))
    pngs_with_te.sort()

    if base_te_us is not None:
        match = [p for te, p in pngs_with_te if te == base_te_us]
        if match:
            chosen = match[0]
        else:
            chosen = pngs_with_te[0][1]   # fallback al primer TE
    else:
        chosen = pngs_with_te[0][1] if pngs_with_te else pngs[0]

    img = cv2.imread(str(chosen), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise AnatomiaNoDisponible(f"No se pudo leer la anatomía: {chosen.name}")
    return img.astype(np.uint16)


def _normalize_to_8bit(data: np.ndarray, percentile_clip: float = 99.5) -> np.ndarray:
    """8-bit con percentil — sólo para visualización."""
    vmin = np.percentile(data, 0.5)
    vmax = np.percentile(data, percentile_clip)
    out = np.clip((data - vmin) / max(vmax - vmin, 1e-10), 0, 1)
    return (out * 255).astype(np.uint8)


def auto_vmin_vmax(t2_map: np.ndarray, valid_mask: np.ndarray) -> Tuple[float, float]:
    """Percentil 5-95 de los píxeles válidos."""
    vals = t2_map[valid_mask & np.isfinite(t2_map)]
    if vals.size == 0:
        return 0.0, 1.0
    return float(np.percentile(vals, 5)), float(np.percentile(vals, 95))


def generate_overlay(
    t2_map: np.ndarray,                # (Ny, Nx) float32 — NaN fuera de máscara
    anatomy_img: np.ndarray,            # (Ny, Nx) uint16 — primer TE alineado
    valid_mask: np.ndarray,             # (Ny, Nx) bool
    output_path: Path,
    vmin_us: float,
    vmax_us: float,
    colormap: str = "viridis",
    alpha: float = 0.65,
    recorte: Optional[Recorte] = None,
    lado_objetivo_px: int = LADO_OBJETIVO_PX,
) -> Path:
    """
    Genera un PNG RGB con la anatomía en gris + mapa T2 colorizado superpuesto
    en los píxeles válidos. Píxeles fuera de `valid_mask` muestran sólo la
    anatomía sin tinte.

    Con `recorte` (y0, y1, x0, x1) la imagen sale encuadrada en esa caja —el
    zoom en la máscara— y agrandada con NEAREST hasta ~`lado_objetivo_px` de
    lado. El gris de la anatomía y el color se calculan sobre la imagen
    COMPLETA y sólo al final se recorta: así un mismo píxel tiene el mismo
    tono con y sin zoom. Sin `recorte` la imagen sale completa (256×256).
    """
    base8 = _normalize_to_8bit(anatomy_img)
    base_rgb = np.stack([base8] * 3, axis=-1)  # (Ny, Nx, 3) uint8

    cmap = matplotlib.colormaps[colormap]
    denom = max(vmax_us - vmin_us, 1e-10)
    t2_norm = np.clip((t2_map - vmin_us) / denom, 0, 1)
    # cmap(t2_norm) → (Ny, Nx, 4) RGBA float [0,1]
    t2_rgb = (cmap(t2_norm)[..., :3] * 255).astype(np.uint8)

    m = valid_mask & np.isfinite(t2_map)
    out = base_rgb.copy()
    if m.any():
        out[m] = (alpha * t2_rgb[m] + (1 - alpha) * base_rgb[m]).astype(np.uint8)

    if recorte is not None:
        rec = recortar(out, recorte)
        out = ampliar(rec, factor_de_ampliacion(rec.shape[0], lado_objetivo_px))

    Image.fromarray(out, mode="RGB").save(str(output_path))
    return output_path


def generate_preview_png(
    t2_map: np.ndarray,
    valid_mask: np.ndarray,
    output_path: Path,
    colormap: str = "viridis",
    recorte: Optional[Recorte] = None,
) -> Path:
    """
    Preview PURO del mapa T2 (sin anatomía) con colorbar. Para QA rápida.
    Usa matplotlib con savefig — bbox tight para que no haya bordes.
    Con `recorte` muestra sólo esa caja (zoom en la máscara).
    """
    matplotlib.use("Agg", force=False)  # ya está fijado en main.py
    if recorte is not None:
        t2_map, valid_mask = recortar(t2_map, recorte), recortar(valid_mask, recorte)
    fig, ax = plt.subplots(figsize=(4, 4), dpi=100)
    t2_display = np.where(valid_mask & np.isfinite(t2_map), t2_map, np.nan)
    im = ax.imshow(t2_display, cmap=colormap, interpolation="nearest")
    ax.axis("off")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="T2* (µs)")
    fig.savefig(str(output_path), bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    return output_path


def generate_colorbar_png(
    vmin_us: float,
    vmax_us: float,
    colormap: str,
    output_path: Path,
    width: int = 320,
    height: int = 80,
    label: str = "T2* (µs)",
    title: Optional[str] = None,
) -> Path:
    """
    Genera un PNG horizontal con la barra de colores y la escala.
    Acompaña al overlay para que el frontend pueda mostrar la leyenda sin
    re-renderizar. `label`/`title` permiten reusarla para otras magnitudes
    (p. ej. el PI en % del PRD 12).
    """
    matplotlib.use("Agg", force=False)
    fig, ax = plt.subplots(figsize=(width / 100, height / 100), dpi=100)
    cmap = matplotlib.colormaps[colormap]
    gradient = np.linspace(0, 1, 256).reshape(1, -1)
    ax.imshow(gradient, aspect="auto", cmap=cmap,
              extent=[vmin_us, vmax_us, 0, 1])
    ax.set_yticks([])
    ax.set_xlabel(label)
    if title is None:
        title = f"{colormap}  [{vmin_us:.0f}, {vmax_us:.0f}] µs"
    ax.set_title(title, fontsize=9)
    fig.tight_layout()
    fig.savefig(str(output_path), bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    return output_path


def generate_pi_figure_png(
    pi_map: np.ndarray,               # (Ny, Nx) float32 — NaN fuera de máscara
    anatomy_img: np.ndarray,          # (Ny, Nx) uint16 — anatomía (primer TE)
    valid_mask: np.ndarray,           # (Ny, Nx) bool
    output_path: Path,
    vmin: float,
    vmax: float,
    colormap: str = "viridis",
    alpha: float = 0.65,
    te_corto_us: Optional[float] = None,
    te_largo_us: Optional[float] = None,
    scale: int = 4,
    recorte: Optional[Recorte] = None,
) -> Path:
    """
    Figura de PUBLICACIÓN del mapa PI (PRD 12): composición única con la
    anatomía en gris + PI coloreado + COLORBAR VERTICAL A LA DERECHA dentro de
    la misma imagen, lista para artículo de investigación (etiquetas en
    inglés). La matriz se agranda `scale`× con interpolación NEAREST — cada
    píxel de la matriz es un bloque n×n contiguo; nunca se interpolan valores
    que no existen en los datos (bilinear inventaría píxeles intermedios).
    256×256 → 1024×1024 con scale=4.

    Con `recorte` la figura muestra sólo esa caja —el zoom en la máscara— y el
    factor es el que deja el mapa en ~1024 px de lado, como siempre. El gris de
    la anatomía se calcula sobre la imagen completa y se recorta al final.

    Los ejes se posicionan EXPLÍCITAMENTE (sin márgenes por defecto ni
    bbox_inches="tight", que encogían el mapa a ~0.78×): el área de imagen
    mide exactamente Ny·scale × Nx·scale píxeles en el PNG final.
    """
    matplotlib.use("Agg", force=False)
    base8 = _normalize_to_8bit(anatomy_img)
    if recorte is not None:
        pi_map, valid_mask = recortar(pi_map, recorte), recortar(valid_mask, recorte)
        base8 = recortar(base8, recorte)
        scale = factor_de_ampliacion(pi_map.shape[0], LADO_OBJETIVO_FIGURA_PX)
    Ny, Nx = pi_map.shape
    dpi = 100
    S_in = (Ny * scale) / dpi           # lado del mapa (pulgadas) → Ny·scale px

    # Bandas: título arriba, padding izquierdo/inferior, colorbar a la derecha
    top_in, bottom_in, left_in = 0.50, 0.06, 0.06
    cbar_gap_in, cbar_w_in = 0.22, 1.00
    W = left_in + S_in + cbar_gap_in + cbar_w_in
    H = top_in + S_in + bottom_in

    fig = plt.figure(figsize=(W, H), dpi=dpi)

    ax = fig.add_axes([left_in / W, bottom_in / H, S_in / W, S_in / H])
    ax.imshow(base8, cmap="gray", interpolation="nearest")

    pi_display = np.where(valid_mask & np.isfinite(pi_map), pi_map, np.nan)
    im = ax.imshow(
        pi_display, cmap=colormap, vmin=vmin, vmax=vmax,
        alpha=alpha, interpolation="nearest",
    )
    ax.set_xticks([])
    ax.set_yticks([])
    if te_corto_us and te_largo_us:
        ax.set_title(
            f"Porosity index map — TE {te_corto_us:.0f} → {te_largo_us:.0f} µs",
            fontsize=12, pad=6,
        )

    # Colorbar vertical a la derecha, a la misma altura que el mapa,
    # DENTRO de la figura exportada
    cax = fig.add_axes([
        (left_in + S_in + cbar_gap_in) / W,
        bottom_in / H,
        0.35 / W,                       # grosor de la barra (~0.35 in)
        S_in / H,
    ])
    cbar = fig.colorbar(im, cax=cax)
    cbar.set_label("Porosity index (%)", fontsize=12)
    cbar.ax.tick_params(labelsize=10)

    fig.savefig(str(output_path), dpi=dpi, facecolor="white")
    plt.close(fig)
    return output_path
