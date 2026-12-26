"""
Servicio de la máscara consolidada (Etapas 6-10).

Etapa 6 — selección del nivel del hueso: de los `dim+1` niveles producidos por la
segmentación metaheurística (Etapa 5), el usuario elige el que corresponde al
hueso cortical. Genera `mask_raw` (binaria, todavía con huecos/bordes difusos —
se corrigen en Etapas 8-9).

Operación SÍNCRONA (no requiere job manager). El estado vive en el
`metadata.json` del job `mask_`; `GET /mask/{mask_id}` lo relee de disco.
"""

import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np

from app.core.config import TIMEZONE
from app.core.id_utils import gen_id
from app.core.storage import (
    build_job_path,
    iter_job_dirs,
    public_file_url,
    resolve_job_path,
)
from app.schemas.mask import (
    ConfirmResponse,
    DeleteResponse,
    FillResponse,
    MaskResponse,
    OverlayResponse,
    SmoothResponse,
)
from app.services.input_resolver import resolve_image_path_from_meta
from app.services.overlay_service import COLORS, overlay_mask_on_image
from app.services.patient_service import _read_pixel_spacing_mm


_SEG_ID_RE = re.compile(r"^seg_\d{8}_\d{6}_[0-9a-f]{6}$")
_MASK_ID_RE = re.compile(r"^mask_\d{8}_\d{6}_[0-9a-f]{6}$")

# stage → archivo de máscara en disco
_STAGE_FILES = {
    "raw":    "mask_raw.npy",
    "filled": "mask_filled.npy",
    "final":  "mask_final.npy",
}


class SegNotFoundError(Exception):
    """El seg_id no existe en disco."""


class InvalidLevelError(Exception):
    """El nivel solicitado está fuera de rango o no existe."""


class MaskNotFoundError(Exception):
    """El mask_id no existe en disco."""


class StageMaskNotFoundError(Exception):
    """La máscara de la etapa solicitada (raw/filled/final) aún no existe."""


class MaskHasDependentsError(Exception):
    """La máscara tiene jobs thk_ que la referencian — no se puede borrar."""
    def __init__(self, blockers: List[str]):
        self.blockers = blockers
        super().__init__(
            f"La máscara tiene mediciones de grosor que la referencian: "
            f"{', '.join(blockers)}. Bórrelas primero."
        )


def _read_metadata(job_dir: Path) -> dict:
    return json.loads((job_dir / "metadata.json").read_text(encoding="utf-8"))


def _load_level(seg_dir: Path, index: int) -> np.ndarray:
    p = seg_dir / "levels" / f"level_{index:02d}.npy"
    if not p.is_file():
        raise InvalidLevelError(f"El nivel {index} no existe en la segmentación.")
    return np.load(p)


def _load_original_from_meta(meta: dict) -> Optional[np.ndarray]:
    """Carga la imagen anatómica original referenciada en el metadata del job.

    Source-aware (reconstrucción UTE o DICOM src_) vía input_resolver.
    """
    img_path = resolve_image_path_from_meta(meta.get("input", {}))
    if img_path is None:
        return None
    return cv2.imread(str(img_path), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)


def select_mask(seg_id: str, level_index: int, combine_levels: Optional[List[int]]) -> MaskResponse:
    """Selecciona el/los nivel(es) del hueso y genera mask_raw + overlay."""
    if not _SEG_ID_RE.match(seg_id):
        raise SegNotFoundError(f"seg_id inválido: '{seg_id}'")

    seg_dir = resolve_job_path(seg_id)
    if seg_dir is None or not seg_dir.is_dir():
        raise SegNotFoundError(f"Segmentación '{seg_id}' no encontrada.")

    seg_meta = _read_metadata(seg_dir)
    n_levels = int(seg_meta.get("n_levels", 0))
    inp = seg_meta.get("input", {})

    # Determinar índices a combinar
    indices = list(combine_levels) if combine_levels else [level_index]
    for idx in indices:
        if not (0 <= idx < n_levels):
            raise InvalidLevelError(
                f"Nivel {idx} fuera de rango [0, {n_levels - 1}]."
            )

    # Construir mask_raw = OR de los niveles elegidos
    mask = None
    for idx in indices:
        lvl = _load_level(seg_dir, idx).astype(bool)
        mask = lvl if mask is None else (mask | lvl)
    mask_raw = mask.astype(np.uint8)

    # Crear job mask_
    mask_id = gen_id("mask")
    date = inp.get("date")
    folder = inp.get("folder")
    job_dir = build_job_path(mask_id, date, folder)
    job_dir.mkdir(parents=True, exist_ok=True)

    np.save(job_dir / "mask_raw.npy", mask_raw)

    # Overlay sobre la imagen original (anatomía) — source-aware (UTE o DICOM)
    overlay_url = ""
    img_path = resolve_image_path_from_meta(inp)
    if img_path is not None:
        original = cv2.imread(str(img_path), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)
        if original is not None:
            overlay_mask_on_image(original, mask_raw, job_dir / "overlay_raw.png",
                                  color="red", alpha=0.5)
            overlay_url = public_file_url(job_dir, "overlay_raw.png")

    area_px = int(mask_raw.sum())

    # metadata.json (fuente de verdad — Parse en Etapa 15)
    # Se copia el bloque `input` del seg VERBATIM (conserva source_type + procedencia
    # DICOM), y se hereda el pixel_spacing del header → área/grosor lo usan (Etapa 7).
    metadata = {
        "job_id": mask_id,
        "tipo": "mask_seleccion",
        "created_at": datetime.now(tz=TIMEZONE).isoformat(),
        "input": inp,
        "params": {
            "level_index": level_index,
            "combine_levels": combine_levels,
        },
        "refs": {"seg_ref": seg_id, "mask_ref": None},
        "stats": {"area_px": area_px},
        "files": {
            "mask_raw": "mask_raw.npy",
            "overlay_raw": "overlay_raw.png" if overlay_url else None,
        },
        "pixel_spacing_mm": seg_meta.get("pixel_spacing_mm"),
        "pixel_spacing_source": seg_meta.get("pixel_spacing_source"),
        "sujeto_id": seg_meta.get("sujeto_id"),
        "analysis_id": seg_meta.get("analysis_id"),
        "parse_object_id": None,
    }
    (job_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    return MaskResponse(
        mask_id=mask_id,
        seg_ref=seg_id,
        level_index=level_index,
        combine_levels=combine_levels,
        mask_raw_url=public_file_url(job_dir, "mask_raw.npy"),
        overlay_url=overlay_url,
        area_px=area_px,
        parse_id=None,
    )


def get_mask(mask_id: str) -> MaskResponse:
    """Recupera el doc de un mask_ desde disco."""
    if not _MASK_ID_RE.match(mask_id):
        raise MaskNotFoundError(f"mask_id inválido: '{mask_id}'")
    job_dir = resolve_job_path(mask_id)
    if job_dir is None or not job_dir.is_dir():
        raise MaskNotFoundError(f"Máscara '{mask_id}' no encontrada.")

    meta = _read_metadata(job_dir)
    params = meta.get("params", {})
    stats = meta.get("stats", {})
    files = meta.get("files", {})
    overlay_url = (
        public_file_url(job_dir, files["overlay_raw"]) if files.get("overlay_raw") else ""
    )
    return MaskResponse(
        mask_id=mask_id,
        seg_ref=meta.get("refs", {}).get("seg_ref", ""),
        level_index=params.get("level_index", 0),
        combine_levels=params.get("combine_levels"),
        mask_raw_url=public_file_url(job_dir, files.get("mask_raw", "mask_raw.npy")),
        overlay_url=overlay_url,
        area_px=int(stats.get("area_px", 0)),
        parse_id=meta.get("parse_object_id"),
    )


def get_mask_coords(mask_id: str, stage: str = "final") -> dict:
    """
    Devuelve las coordenadas de los píxeles en primer plano de la máscara como
    JSON `{shape, n_pixels, coords: [[x,y],...]}`. Pensado para que otros módulos
    (p.ej. análisis-t2 → /pixel-analysis) consuman la máscara metaheurística como
    conjunto de píxeles sin tener que parsear el `.npy` binario.

    `stage`: 'final' (default) | 'filled' | 'raw'. Si el stage pedido no existe,
    cae al primero disponible (final → filled → raw).
    """
    if not _MASK_ID_RE.match(mask_id):
        raise MaskNotFoundError(f"mask_id inválido: '{mask_id}'")
    if stage not in _STAGE_FILES:
        raise StageMaskNotFoundError(
            f"stage inválido: '{stage}'. Opciones: {', '.join(_STAGE_FILES)}."
        )
    job_dir = resolve_job_path(mask_id)
    if job_dir is None or not job_dir.is_dir():
        raise MaskNotFoundError(f"Máscara '{mask_id}' no encontrada.")

    mask_path = job_dir / _STAGE_FILES[stage]
    if not mask_path.is_file():
        for alt in ("mask_final.npy", "mask_filled.npy", "mask_raw.npy"):
            if (job_dir / alt).is_file():
                mask_path = job_dir / alt
                break
    if not mask_path.is_file():
        raise StageMaskNotFoundError(f"No hay máscara en disco para '{mask_id}'.")

    mask = np.load(mask_path)
    ys, xs = np.where(mask > 0)
    h, w = mask.shape[:2]
    coords = [[int(x), int(y)] for x, y in zip(xs.tolist(), ys.tolist())]
    return {
        "mask_id": mask_id,
        "stage": stage,
        "file": mask_path.name,
        "shape": [int(h), int(w)],
        "n_pixels": len(coords),
        "coords": coords,
    }


def regenerate_overlay(
    mask_id: str,
    stage: str = "raw",
    color: str = "red",
    alpha: float = 0.5,
) -> OverlayResponse:
    """
    Regenera (on-demand) el overlay de la máscara sobre la imagen original con
    `color`/`alpha` configurables (Etapa 7). `stage` elige qué máscara superponer
    (raw/filled/final) según el avance del refinamiento. Reemplaza el PNG in-place.
    """
    if stage not in _STAGE_FILES:
        raise StageMaskNotFoundError(
            f"stage inválido: '{stage}'. Opciones: {', '.join(_STAGE_FILES)}."
        )
    if not _MASK_ID_RE.match(mask_id):
        raise MaskNotFoundError(f"mask_id inválido: '{mask_id}'")

    job_dir = resolve_job_path(mask_id)
    if job_dir is None or not job_dir.is_dir():
        raise MaskNotFoundError(f"Máscara '{mask_id}' no encontrada.")

    mask_file = job_dir / _STAGE_FILES[stage]
    if not mask_file.is_file():
        raise StageMaskNotFoundError(
            f"La máscara '{stage}' aún no existe para '{mask_id}'. "
            f"Ejecute la etapa correspondiente (fill/smooth/confirm)."
        )

    meta = _read_metadata(job_dir)
    original = _load_original_from_meta(meta)
    if original is None:
        raise MaskNotFoundError(
            "No se pudo cargar la imagen original referenciada por la máscara."
        )

    mask = np.load(mask_file)
    out_name = f"overlay_{stage}.png"
    overlay_mask_on_image(original, mask, job_dir / out_name, color=color, alpha=alpha)

    return OverlayResponse(
        mask_id=mask_id,
        stage=stage,
        overlay_url=public_file_url(job_dir, out_name),
        color=color,
        alpha=alpha,
    )


def fill_mask(mask_id: str, close_kernel: int = 3, keep_marrow: bool = True) -> FillResponse:
    """
    Rellena los píxeles aislados (huecos) DENTRO de la banda ósea para que la
    máscara quede sólida, con cierre OpenCV y componentes conexas de ocho vecinos en Julia.

    Si `keep_marrow=True` (default) se preserva la cavidad interior MÁS GRANDE
    (la médula) — imprescindible para que el anillo cortical conserve su borde
    interno (la Etapa 11 lo necesita). El resto de huecos interiores se rellenan.
    """
    if not _MASK_ID_RE.match(mask_id):
        raise MaskNotFoundError(f"mask_id inválido: '{mask_id}'")
    job_dir = resolve_job_path(mask_id)
    if job_dir is None or not job_dir.is_dir():
        raise MaskNotFoundError(f"Máscara '{mask_id}' no encontrada.")

    raw_path = job_dir / "mask_raw.npy"
    if not raw_path.is_file():
        raise StageMaskNotFoundError(f"mask_raw.npy no existe para '{mask_id}'.")

    mask_raw = (np.load(raw_path) > 0).astype(np.uint8)
    area_before = int(mask_raw.sum())

    # 1. Cierre morfológico para unir microhuecos (función OpenCV)
    m = mask_raw
    if close_kernel and close_kernel > 1:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close_kernel, close_kernel))
        m = cv2.morphologyEx(mask_raw, cv2.MORPH_CLOSE, kernel)

    from app.core.julia_worker import execute
    h, w = m.shape
    filled = execute("fill", np.r_[w, h, int(keep_marrow), m.ravel()], 2*m.size)
    mask_filled, mask_marrow = filled.reshape(2, h, w).astype(np.uint8)
    marrow_area = int(mask_marrow.sum()) or None
    area_after = int(mask_filled.sum())

    np.save(job_dir / "mask_filled.npy", mask_filled)

    # Persistir la cavidad medular (la componente preservada) como mask_marrow.npy
    if marrow_area is not None:
        np.save(job_dir / "mask_marrow.npy", mask_marrow)
    else:
        (job_dir / "mask_marrow.npy").unlink(missing_ok=True)

    # Overlay sobre el original
    meta = _read_metadata(job_dir)
    overlay_url = ""
    original = _load_original_from_meta(meta)
    if original is not None:
        overlay_mask_on_image(original, mask_filled, job_dir / "overlay_filled.png",
                              color="red", alpha=0.5)
        overlay_url = public_file_url(job_dir, "overlay_filled.png")

    # Actualizar metadata.json
    meta.setdefault("files", {})["mask_filled"] = "mask_filled.npy"
    if marrow_area is not None:
        meta["files"]["mask_marrow"] = "mask_marrow.npy"
    else:
        meta["files"].pop("mask_marrow", None)
    if overlay_url:
        meta["files"]["overlay_filled"] = "overlay_filled.png"
    meta.setdefault("params", {})["fill"] = {
        "close_kernel": close_kernel,
        "keep_marrow": keep_marrow,
        "holes_filled": area_after - area_before,
        "marrow_area_px": marrow_area,
    }
    (job_dir / "metadata.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    return FillResponse(
        mask_id=mask_id,
        mask_filled_url=public_file_url(job_dir, "mask_filled.npy"),
        overlay_url=overlay_url,
        holes_filled=area_after - area_before,
        area_px_after=area_after,
        kept_marrow=bool(marrow_area is not None),
        marrow_area_px=marrow_area,
    )


def _extract_ring_contours(mask: np.ndarray):
    """
    Extrae el contorno externo (borde exterior del hueso) y el interno (borde con
    la médula) con `cv2.findContours(RETR_CCOMP)`: top-level = externos, huecos =
    internos. Devuelve `(ext, intr)` (cada uno contorno OpenCV o None).
    """
    contours, hierarchy = cv2.findContours(
        mask.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE
    )
    if not contours or hierarchy is None:
        return None, None
    hier = hierarchy[0]
    externals = [c for c, h in zip(contours, hier) if h[3] == -1]
    holes = [c for c, h in zip(contours, hier) if h[3] != -1]
    ext = max(externals, key=cv2.contourArea) if externals else None
    intr = max(holes, key=cv2.contourArea) if holes else None
    return ext, intr


def _approx_smooth(mask: np.ndarray, epsilon_frac: float) -> np.ndarray:
    """Simplifica los contornos externo/interno con approxPolyDP y los re-rasteriza."""
    ext, intr = _extract_ring_contours(mask)
    out = np.zeros_like(mask, dtype=np.uint8)
    if ext is not None:
        eps = epsilon_frac * cv2.arcLength(ext, True)
        approx = cv2.approxPolyDP(ext, eps, True)
        cv2.drawContours(out, [approx], -1, 1, thickness=cv2.FILLED)
    if intr is not None:
        eps = epsilon_frac * cv2.arcLength(intr, True)
        approx = cv2.approxPolyDP(intr, eps, True)
        cv2.drawContours(out, [approx], -1, 0, thickness=cv2.FILLED)  # recortar médula
    return out


def smooth_mask(
    mask_id: str,
    open_kernel: int = 3,
    blur_ksize: int = 5,
    approx_epsilon: float = 0.0,
) -> SmoothResponse:
    """
    Suaviza los bordes difusos de la máscara para que queden LISOS, usando sólo
    funciones OpenCV (`morphologyEx` + `medianBlur` + `approxPolyDP` opcional).
    Opera sobre `mask_filled` (Etapa 8). Extrae los contornos externo/interno del
    anillo cortical (los necesita la Etapa 11).
    """
    if not _MASK_ID_RE.match(mask_id):
        raise MaskNotFoundError(f"mask_id inválido: '{mask_id}'")
    job_dir = resolve_job_path(mask_id)
    if job_dir is None or not job_dir.is_dir():
        raise MaskNotFoundError(f"Máscara '{mask_id}' no encontrada.")

    # Opera sobre mask_filled si existe; si no, sobre mask_raw (permite "sólo suavizar").
    src_path = job_dir / "mask_filled.npy"
    if not src_path.is_file():
        src_path = job_dir / "mask_raw.npy"
    if not src_path.is_file():
        raise StageMaskNotFoundError(f"No hay máscara base (raw/filled) para '{mask_id}'.")

    m = (np.load(src_path) > 0).astype(np.uint8)

    # 1. Apertura morfológica (limar protuberancias del borde)
    if open_kernel and open_kernel > 1:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (open_kernel, open_kernel))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, kernel)

    # 2. Suavizado del borde: medianBlur (ksize debe ser impar) + re-threshold
    if blur_ksize and blur_ksize > 1:
        ksize = blur_ksize if blur_ksize % 2 == 1 else blur_ksize + 1
        blurred = cv2.medianBlur((m * 255).astype(np.uint8), ksize)
        m = (blurred > 127).astype(np.uint8)

    # 3. (Opcional) Simplificación poligonal del contorno
    if approx_epsilon and approx_epsilon > 0:
        m = _approx_smooth(m, approx_epsilon)

    mask_final = (m > 0).astype(np.uint8)
    area_final = int(mask_final.sum())

    # 4. Extraer contornos externo e interno
    ext, intr = _extract_ring_contours(mask_final)
    np.save(job_dir / "mask_final.npy", mask_final)

    contour_external_url = ""
    if ext is not None:
        np.save(job_dir / "contour_external.npy", ext.reshape(-1, 2).astype(np.int32))
        contour_external_url = public_file_url(job_dir, "contour_external.npy")
    contour_internal_url = None
    if intr is not None:
        np.save(job_dir / "contour_internal.npy", intr.reshape(-1, 2).astype(np.int32))
        contour_internal_url = public_file_url(job_dir, "contour_internal.npy")

    is_ring = ext is not None and intr is not None

    # Overlay final
    meta = _read_metadata(job_dir)
    overlay_url = ""
    original = _load_original_from_meta(meta)
    if original is not None:
        overlay_mask_on_image(original, mask_final, job_dir / "overlay_final.png",
                              color="red", alpha=0.5)
        overlay_url = public_file_url(job_dir, "overlay_final.png")

    # Actualizar metadata.json
    files = meta.setdefault("files", {})
    files["mask_final"] = "mask_final.npy"
    if contour_external_url:
        files["contour_external"] = "contour_external.npy"
    if contour_internal_url:
        files["contour_internal"] = "contour_internal.npy"
    if overlay_url:
        files["overlay_final"] = "overlay_final.png"
    meta.setdefault("params", {})["smooth"] = {
        "open_kernel": open_kernel,
        "blur_ksize": blur_ksize,
        "approx_epsilon": approx_epsilon,
        "is_ring": is_ring,
        "area_px_final": area_final,
    }
    (job_dir / "metadata.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    return SmoothResponse(
        mask_id=mask_id,
        mask_final_url=public_file_url(job_dir, "mask_final.npy"),
        overlay_url=overlay_url,
        contour_external_url=contour_external_url,
        contour_internal_url=contour_internal_url,
        is_ring=is_ring,
        area_px_final=area_final,
    )


def confirm_mask(mask_id: str) -> ConfirmResponse:
    """
    Consolida la máscara definitiva del análisis (Etapa 10). Usa `mask_final`
    (Etapas 8-9); si el usuario saltó alguna etapa, cae a la última disponible
    (`filled` → `raw`), la copia a `mask_final.npy` y advierte. Calcula área en
    px y en mm² (si hay `pixel_spacing_mm`) y garantiza los contornos para la
    Etapa 11.
    """
    if not _MASK_ID_RE.match(mask_id):
        raise MaskNotFoundError(f"mask_id inválido: '{mask_id}'")
    job_dir = resolve_job_path(mask_id)
    if job_dir is None or not job_dir.is_dir():
        raise MaskNotFoundError(f"Máscara '{mask_id}' no encontrada.")

    # Elegir la mejor máscara disponible
    warning = None
    if (job_dir / "mask_final.npy").is_file():
        source_stage = "final"
        mask = np.load(job_dir / "mask_final.npy")
    elif (job_dir / "mask_filled.npy").is_file():
        source_stage = "filled"
        mask = np.load(job_dir / "mask_filled.npy")
        warning = "Se consolidó sin suavizar bordes (Etapa 9 omitida)."
    elif (job_dir / "mask_raw.npy").is_file():
        source_stage = "raw"
        mask = np.load(job_dir / "mask_raw.npy")
        warning = "Se consolidó sin rellenar huecos ni suavizar (Etapas 8-9 omitidas)."
    else:
        raise StageMaskNotFoundError(f"No hay ninguna máscara para '{mask_id}'.")

    mask = (mask > 0).astype(np.uint8)
    np.save(job_dir / "mask_final.npy", mask)  # garantiza que mask_final.npy es la oficial
    area_px = int(mask.sum())

    # Contornos (refrescar siempre para que coincidan con mask_final)
    ext, intr = _extract_ring_contours(mask)
    contour_external_url = ""
    if ext is not None:
        np.save(job_dir / "contour_external.npy", ext.reshape(-1, 2).astype(np.int32))
        contour_external_url = public_file_url(job_dir, "contour_external.npy")
    contour_internal_url = None
    if intr is not None:
        np.save(job_dir / "contour_internal.npy", intr.reshape(-1, 2).astype(np.int32))
        contour_internal_url = public_file_url(job_dir, "contour_internal.npy")
    is_ring = ext is not None and intr is not None

    # ── Médula ósea (cavidad interior del anillo) ──
    # Prioridad: mask_marrow.npy de fill_mask → fillPoly del contorno interno.
    marrow_path = job_dir / "mask_marrow.npy"
    if marrow_path.is_file():
        mask_marrow = (np.load(marrow_path) > 0).astype(np.uint8)
    elif intr is not None:
        mask_marrow = np.zeros_like(mask, dtype=np.uint8)
        cv2.drawContours(mask_marrow, [intr], -1, 1, thickness=cv2.FILLED)
        # No contar el propio anillo: la médula es lo interior que NO es hueso
        mask_marrow = (mask_marrow.astype(bool) & ~mask.astype(bool)).astype(np.uint8)
        np.save(marrow_path, mask_marrow)
    else:
        mask_marrow = None
    area_marrow_px = int(mask_marrow.sum()) if mask_marrow is not None else 0
    mask_marrow_url = public_file_url(job_dir, "mask_marrow.npy") if marrow_path.is_file() else None

    # Overlay final (regenerar para garantizar consistencia) + pixel spacing
    meta = _read_metadata(job_dir)
    overlay_url = ""
    pixel_spacing = None
    inp = meta.get("input", {})
    img_path = resolve_image_path_from_meta(inp)
    if img_path is not None:
        original = cv2.imread(str(img_path), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)
        if original is not None:
            overlay_mask_on_image(original, mask, job_dir / "overlay_final.png",
                                  color="red", alpha=0.5)
            overlay_url = public_file_url(job_dir, "overlay_final.png")
        pixel_spacing = _read_pixel_spacing_mm(img_path)
    # DICOM (o sidecar ausente): usar el pixel_spacing del header guardado en metadata.
    if not pixel_spacing:
        pixel_spacing = meta.get("pixel_spacing_mm")

    area_mm2 = None
    if pixel_spacing and len(pixel_spacing) == 2:
        area_mm2 = round(area_px * pixel_spacing[0] * pixel_spacing[1], 4)

    # Actualizar metadata.json → estado confirmada
    meta["estado"] = "confirmada"
    files = meta.setdefault("files", {})
    files["mask_final"] = "mask_final.npy"
    if contour_external_url:
        files["contour_external"] = "contour_external.npy"
    if contour_internal_url:
        files["contour_internal"] = "contour_internal.npy"
    if overlay_url:
        files["overlay_final"] = "overlay_final.png"
    if marrow_path.is_file():
        files["mask_marrow"] = "mask_marrow.npy"
    stats = meta.setdefault("stats", {})
    stats["area_px"] = area_px
    stats["area_mm2"] = area_mm2
    stats["area_cortical_px"] = area_px
    stats["area_marrow_px"] = area_marrow_px
    stats["is_ring"] = is_ring
    meta.setdefault("modo", "metaheuristic")
    meta["pixel_spacing_mm"] = pixel_spacing
    meta["source_stage"] = source_stage
    (job_dir / "metadata.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Persistencia Parse (best-effort; no-op si no está configurado) — Etapa 15
    from app.services import parse_service
    oid = parse_service.save_segmentation(mask_id)
    if oid:
        meta["parse_object_id"] = oid
        (job_dir / "metadata.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    return ConfirmResponse(
        mask_id=mask_id,
        estado="confirmada",
        source_stage=source_stage,
        modo=meta.get("modo", "metaheuristic"),
        mask_final_url=public_file_url(job_dir, "mask_final.npy"),
        overlay_url=overlay_url,
        contour_external_url=contour_external_url,
        contour_internal_url=contour_internal_url,
        area_px=area_px,
        area_mm2=area_mm2,
        mask_marrow_url=mask_marrow_url,
        area_marrow_px=area_marrow_px,
        pixel_spacing_mm=pixel_spacing,
        is_ring=is_ring,
        warning=warning,
    )


def _find_thk_dependents(mask_id: str) -> List[str]:
    """Lista los jobs thk_ cuyo metadata referencia este mask_id (refs.mask_ref)."""
    blockers = []
    for job_id, job_dir in iter_job_dirs():
        if not job_id.startswith("thk_"):
            continue
        try:
            meta = json.loads((job_dir / "metadata.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        if meta.get("refs", {}).get("mask_ref") == mask_id:
            blockers.append(job_id)
    return blockers


def delete_mask(mask_id: str) -> DeleteResponse:
    """
    Borra una máscara. Si existen jobs thk_ que la referencian, rechaza con
    MaskHasDependentsError (→ 409) hasta que sean borrados (Etapa 11).
    """
    if not _MASK_ID_RE.match(mask_id):
        raise MaskNotFoundError(f"mask_id inválido: '{mask_id}'")

    blockers = _find_thk_dependents(mask_id)
    if blockers:
        raise MaskHasDependentsError(blockers)

    job_dir = resolve_job_path(mask_id)
    if job_dir is None or not job_dir.is_dir():
        raise MaskNotFoundError(f"Máscara '{mask_id}' no encontrada.")

    shutil.rmtree(job_dir)
    from app.services import parse_service
    parse_service.delete_segmentation_doc(mask_id)  # best-effort
    return DeleteResponse(mask_id=mask_id, disk_deleted=True, blockers=[])
