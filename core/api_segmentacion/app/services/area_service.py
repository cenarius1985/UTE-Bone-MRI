"""
Servicio de cálculo de área (Etapa 3 — área/manual).

Calcula el área del **hueso cortical** (la máscara confirmada = el anillo) y de la
**médula ósea** (la cavidad interior), en **px** y en **mm²**, usando el mismo
tamaño de píxel que el grosor: `pixel = FOV / Nx` (isotrópico). La fórmula
`area_mm2 = px × pixel²` es idéntica a `CorticalAreaCalculator` de mapas_t2.

Persiste el resultado en `area.json` (cache) y lo refleja en `metadata.json`
(`stats.area_cortical_*`, `stats.area_marrow_*`, `fov_mm`, `nx`) para que viaje
junto al grosor y al historial (Etapa 6).
"""

import json
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from app.core.storage import public_file_url, resolve_job_path
from app.schemas.mask import AreaResponse
from app.services.mask_service import (
    MaskNotFoundError,
    StageMaskNotFoundError,
    _MASK_ID_RE,
    _extract_ring_contours,
    _read_metadata,
)


def _load_cortical_mask(job_dir: Path) -> np.ndarray:
    """Carga la máscara cortical confirmada (final → filled → raw)."""
    for name in ("mask_final.npy", "mask_filled.npy", "mask_raw.npy"):
        p = job_dir / name
        if p.is_file():
            return (np.load(p) > 0).astype(np.uint8)
    raise StageMaskNotFoundError(
        "No hay ninguna máscara cortical (final/filled/raw) para calcular el área."
    )


def _load_marrow_mask(job_dir: Path, cortical: np.ndarray) -> np.ndarray:
    """
    Carga la máscara medular. Prioridad:
      1. mask_marrow.npy (persistida en fill/confirm).
      2. Derivarla del contorno interno del anillo (fillPoly − cortical).
      3. Si no hay anillo → médula vacía (área 0).
    """
    marrow_path = job_dir / "mask_marrow.npy"
    if marrow_path.is_file():
        return (np.load(marrow_path) > 0).astype(np.uint8)

    _, intr = _extract_ring_contours(cortical)
    if intr is not None:
        marrow = np.zeros_like(cortical, dtype=np.uint8)
        cv2.drawContours(marrow, [intr], -1, 1, thickness=cv2.FILLED)
        marrow = (marrow.astype(bool) & ~cortical.astype(bool)).astype(np.uint8)
        np.save(marrow_path, marrow)  # cachear para reusos posteriores
        return marrow

    return np.zeros_like(cortical, dtype=np.uint8)


def compute_area(mask_id: str, fov_mm: Optional[float], nx: Optional[int]) -> AreaResponse:
    """
    Calcula y persiste el área cortical + medular de una máscara.

    Spacing efectivo (mm/px):
      - FOV/Nx (si se pasan, >0) → isotrópico `s = fov/nx`  [override manual, fuente UTE].
      - si se omiten → `pixel_spacing_mm` del header DICOM guardado en el metadata
        (puede ser anisótropo, p.ej. coronal/sagital `[2.0, 0.3125]`).
      - si no hay ninguno → sólo px (mm² = None).

    `area_mm2 = area_px × (row × col)` (producto del spacing; isotrópico ⇒ s²).
    """
    if not _MASK_ID_RE.match(mask_id):
        raise MaskNotFoundError(f"mask_id inválido: '{mask_id}'")
    job_dir = resolve_job_path(mask_id)
    if job_dir is None or not job_dir.is_dir():
        raise MaskNotFoundError(f"Máscara '{mask_id}' no encontrada.")

    cortical = _load_cortical_mask(job_dir)
    marrow = _load_marrow_mask(job_dir, cortical)

    area_cortical_px = int(cortical.sum())
    area_marrow_px = int(marrow.sum())

    meta = _read_metadata(job_dir)

    # Spacing [row, col] efectivo según la fuente.
    pixel_spacing_xy: Optional[list] = None
    pixel_spacing_source = "none"
    if fov_mm and fov_mm > 0 and nx and nx > 0:
        s = fov_mm / nx
        pixel_spacing_xy = [s, s]
        pixel_spacing_source = "fov_nx_manual"
    else:
        meta_ps = meta.get("pixel_spacing_mm")
        if meta_ps and len(meta_ps) == 2:
            pixel_spacing_xy = [float(meta_ps[0]), float(meta_ps[1])]
            pixel_spacing_source = meta.get("pixel_spacing_source", "dicom_header")

    pixel_spacing_scalar: Optional[float] = None
    area_cortical_mm2: Optional[float] = None
    area_marrow_mm2: Optional[float] = None
    if pixel_spacing_xy:
        px_area = pixel_spacing_xy[0] * pixel_spacing_xy[1]
        area_cortical_mm2 = round(area_cortical_px * px_area, 4)
        area_marrow_mm2 = round(area_marrow_px * px_area, 4)
        if abs(pixel_spacing_xy[0] - pixel_spacing_xy[1]) < 1e-9:
            pixel_spacing_scalar = round(pixel_spacing_xy[0], 6)

    # area.json (cache)
    area_doc = {
        "mask_id": mask_id,
        "fov_mm": fov_mm,
        "nx": nx,
        "pixel_spacing_mm": pixel_spacing_scalar,
        "pixel_spacing_mm_xy": pixel_spacing_xy,
        "pixel_spacing_source": pixel_spacing_source,
        "area_cortical_px": area_cortical_px,
        "area_cortical_mm2": area_cortical_mm2,
        "area_marrow_px": area_marrow_px,
        "area_marrow_mm2": area_marrow_mm2,
    }
    (job_dir / "area.json").write_text(
        json.dumps(area_doc, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Reflejar en metadata.json (para grosor/Excel/historial — Etapa 6). NO se pisa
    # `pixel_spacing_mm` del header; se registra la fuente usada para el área.
    stats = meta.setdefault("stats", {})
    stats["area_cortical_px"] = area_cortical_px
    stats["area_cortical_mm2"] = area_cortical_mm2
    stats["area_marrow_px"] = area_marrow_px
    stats["area_marrow_mm2"] = area_marrow_mm2
    meta["fov_mm"] = fov_mm
    meta["nx"] = nx
    meta["area_pixel_spacing_source"] = pixel_spacing_source
    files = meta.setdefault("files", {})
    files["area"] = "area.json"
    if (job_dir / "mask_marrow.npy").is_file():
        files["mask_marrow"] = "mask_marrow.npy"
    (job_dir / "metadata.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    return AreaResponse(
        mask_id=mask_id,
        area_cortical_px=area_cortical_px,
        area_cortical_mm2=area_cortical_mm2,
        area_marrow_px=area_marrow_px,
        area_marrow_mm2=area_marrow_mm2,
        pixel_spacing_mm=pixel_spacing_scalar,
        pixel_spacing_mm_xy=pixel_spacing_xy,
        pixel_spacing_source=pixel_spacing_source,
        fov_mm=fov_mm,
        nx=nx,
    )
