"""
Servicio de collage diagnóstico 2×3 (Etapa 6.b).

Genera UN PNG con 5 paneles 8-bit (Agua | Grasa | B0 | R2* | PDFF) + caption
por panel, inspirado en `code-example/UTE-hmrGC-main/collage_hmrgc.py` pero
reescrito fresco (sin importar code-example, sin matplotlib — sólo numpy + PIL).

NOTA: el collage es **sólo visualización**. Cada panel se normaliza 8-bit
independientemente (no es serie temporal — son mapas distintos). Los `.npy`
guardados por wf_separation_service son la fuente de verdad.
"""

from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.services.encuadre import (
    LADO_OBJETIVO_PANEL_PX,
    Recorte,
    ampliar,
    factor_de_ampliacion,
    recortar,
)


def _normalize_to_8bit(data: np.ndarray, percentile_clip: float = 99.5) -> np.ndarray:
    """8-bit con percentil — aplicado POR PANEL (sí, aquí sí; cada panel es distinto)."""
    finite = data[np.isfinite(data)]
    if finite.size == 0:
        return np.zeros(data.shape, dtype=np.uint8)
    vmin = float(np.percentile(finite, 0.5))
    vmax = float(np.percentile(finite, percentile_clip))
    denom = max(vmax - vmin, 1e-10)
    out = np.clip((np.nan_to_num(data, nan=vmin) - vmin) / denom, 0, 1)
    return (out * 255).astype(np.uint8)


def _load_font(size: int = 14) -> ImageFont.ImageFont:
    """
    Intenta arial.ttf; fallback a la fuente bitmap por defecto de Pillow.
    En contenedor Debian-slim arial.ttf no existe — está documentado que
    aceptamos el fallback (no se instala ttf-mscorefonts por licenciamiento).
    """
    for name in ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def _stamp_caption(panel_8bit: np.ndarray, text: str) -> np.ndarray:
    """Añade un caption en el borde inferior del panel (8-bit gris)."""
    img = Image.fromarray(panel_8bit, mode="L")
    draw = ImageDraw.Draw(img)
    font = _load_font(14)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = (img.width - tw) // 2
    y = img.height - th - 4
    # Fondo negro para legibilidad
    draw.rectangle([x - 2, y - 2, x + tw + 2, y + th + 2], fill=0)
    draw.text((x, y), text, fill=255, font=font)
    return np.array(img)


def generate_wf_collage(
    out_dir: Path,
    W: np.ndarray,
    F: np.ndarray,
    df: np.ndarray,
    R2s: np.ndarray,
    PDFF: np.ndarray,
    TE_s: np.ndarray,
    percentile_clip: float = 99.5,
    recorte: Optional[Recorte] = None,
) -> Tuple[Path, Path]:
    """
    Construye `collage_wf.png` (mosaico 2×3) + `collage_wf_resumen.txt`.
    Retorna las rutas de ambos archivos.

    Paneles (ordenados en grid 2 filas × 3 cols):
        fila 0: |W| (Agua)         |F| (Grasa)          df (Campo B0)
        fila 1: R2* (s⁻¹)          PDFF (%)             (vacío)

    Con `recorte` cada panel muestra sólo esa caja —el zoom en la máscara— y
    se agranda con NEAREST hasta ~256 px de lado. El rango de gris de cada
    panel se sigue calculando sobre el mapa completo: el zoom no cambia el
    tono de un píxel.
    """
    out_dir.mkdir(parents=True, exist_ok=True)

    panels_data: List[Tuple[np.ndarray, str]] = [
        (np.abs(W),  "Agua |W|"),
        (np.abs(F),  "Grasa |F|"),
        (df,         "Campo B0 (Hz)"),
        (R2s,        "R2* (s^-1)"),
        (PDFF,       "PDFF (%)"),
    ]
    forma_original = panels_data[0][0].shape

    # Procesar paneles (8-bit + caption)
    panels: List[np.ndarray] = []
    captions: List[str] = []
    for arr, caption in panels_data:
        p8 = _normalize_to_8bit(arr, percentile_clip)
        if recorte is not None:
            rec = recortar(p8, recorte)
            p8 = ampliar(rec, factor_de_ampliacion(rec.shape[0], LADO_OBJETIVO_PANEL_PX))
        p_with_caption = _stamp_caption(p8, caption)
        panels.append(p_with_caption)
        captions.append(caption)

    # Mosaico 2×3
    Ny, Nx = panels[0].shape
    rows, cols = 2, 3
    collage = np.zeros((rows * Ny, cols * Nx), dtype=np.uint8)
    for i, panel in enumerate(panels):
        if i >= rows * cols:
            break
        r, c = divmod(i, cols)
        collage[r * Ny:(r + 1) * Ny, c * Nx:(c + 1) * Nx] = panel
    # La celda 5 (índice 5, fila 1 col 2) queda en negro — intencional

    collage_path = out_dir / "collage_wf.png"
    Image.fromarray(collage, mode="L").save(str(collage_path))

    # Resumen en texto plano
    resumen_path = out_dir / "collage_wf_resumen.txt"
    te_us = (TE_s * 1e6).astype(int)
    lines = [
        "Resumen del collage hmrGC (Etapa 6.b)",
        "=" * 40,
        f"Generado: {datetime.now().isoformat()}",
        f"Número de ecos: {len(TE_s)}",
        f"Dimensiones de la imagen original: {forma_original[0]} × {forma_original[1]}",
        f"Dimensiones de cada panel: {Ny} × {Nx}",
        *(
            [
                "Encuadre: zoom en la máscara",
                f"Recorte en la imagen original: filas {recorte[0]}:{recorte[1]}, "
                f"columnas {recorte[2]}:{recorte[3]}",
            ]
            if recorte is not None else ["Encuadre: imagen completa"]
        ),
        f"Rango de TE: {te_us.min()} - {te_us.max()} µs",
        f"TEs (µs): {te_us.tolist()}",
        "",
        "Orden de paneles en collage (2×3, izq→der, arr→aba):",
    ]
    for i, c in enumerate(captions, 1):
        lines.append(f"  {i}. {c}")
    lines.append(f"  6. (panel vacío)")
    resumen_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return collage_path, resumen_path
