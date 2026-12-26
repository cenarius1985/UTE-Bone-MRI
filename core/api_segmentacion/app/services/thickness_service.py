"""
Servicio de medición de grosor cortical con la cruz (Etapa 11).

El usuario centra una cruz en la cavidad medular. En cada uno de los 4 brazos
(arriba, abajo, izquierda, derecha) se hace ray-casting desde el centro hacia
afuera sobre la máscara final, detectando:
  - primer 0→1 = borde INTERNO del hueso cortical (médula → hueso)
  - primer 1→0 = borde EXTERNO del hueso cortical (hueso → tejido blando)
  grosor_px = outer_px - inner_px  →  grosor_mm = grosor_px × pixel_spacing

Métrica simple y trazable. Conversión px→mm con el mismo origen de `PixelSpacing`
que usa `api_mapas_t2` para el área (el `*_metadata.json` de la reconstrucción).
"""

import json
import math
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from app.core.config import TIMEZONE
from app.core.id_utils import gen_id
from app.core.storage import build_job_path, public_file_url, resolve_job_path
from app.schemas.thickness import (
    ArmThickness,
    Center,
    ThicknessMeasureRequest,
    ThicknessOverlayResponse,
    ThicknessResponse,
    ThicknessSummary,
    TramoMeasureRequest,
    TramoResponse,
    TramoSample,
    TramoSideStats,
)
from app.services.input_resolver import resolve_image_path_from_meta
from app.services.overlay_service import normalize_to_8bit
from app.services.stats_service import export_thickness_excel


_MASK_ID_RE = re.compile(r"^mask_\d{8}_\d{6}_[0-9a-f]{6}$")
_THK_ID_RE = re.compile(r"^thk_\d{8}_\d{6}_[0-9a-f]{6}$")

# (dx, dy) y eje de spacing que aplica a cada brazo
DIRECTIONS: Dict[str, Tuple[int, int, str]] = {
    "up":    (0, -1, "y"),
    "down":  (0, 1, "y"),
    "left":  (-1, 0, "x"),
    "right": (1, 0, "x"),
}


class ThicknessMaskNotFoundError(Exception):
    """La máscara no existe o no tiene mask_final.npy (no confirmada)."""


class ThicknessNotFoundError(Exception):
    """El thk_id no existe en disco."""


def grosor_en_linea(
    mask: np.ndarray, cx: int, cy: int, dx: float, dy: float, length: int
) -> Tuple[Optional[int], Optional[int], Optional[Tuple[int, int]], Optional[Tuple[int, int]]]:
    """
    Helper COMPARTIDO de medición por rayo (cruz y tramo — runbook
    grosor-cortical-tramo §3.1). Camina desde el punto a lo largo de un vector
    unitario `(dx, dy)` (posiblemente rotado → componentes float) y detecta el
    borde interno (0→1) y el externo (1→0). Devuelve
    (inner_px, outer_px, inner_pt, outer_pt). Como el vector es unitario, el
    índice `i` equivale a la distancia en píxeles.
    """
    return _rays(mask, [(cx,cy,dx,dy)], length)[0]


def _rays(mask, lines, length):
    from app.core.julia_worker import execute
    h, w = mask.shape
    data = np.r_[w, h, length, mask.ravel(), np.asarray(lines).ravel()]
    result = execute("rays", data, 6*len(lines)).reshape(-1,6)
    def point(v):
        return (None, None) if np.isnan(v[0]) else (int(v[0]), (int(v[1]), int(v[2])))
    rays = []
    for row in result:
        inner, first = point(row[:3])
        outer, last = point(row[3:])
        rays.append((inner,outer,first,last))
    return rays


def _rotated_directions(rotation_deg: float) -> Dict[str, Tuple[float, float]]:
    """Rota los 4 brazos base (up/down/left/right) por `rotation_deg` (horario)."""
    import math
    theta = math.radians(rotation_deg or 0.0)
    cos, sin = math.cos(theta), math.sin(theta)
    out: Dict[str, Tuple[float, float]] = {}
    for arm, (dx, dy, _axis) in DIRECTIONS.items():
        # rotación horaria en coords de imagen (y hacia abajo)
        rx = dx * cos - dy * sin
        ry = dx * sin + dy * cos
        out[arm] = (rx, ry)
    return out


# Color (RGB) por brazo — coincide con la leyenda del frontend (ThicknessResultCanvas)
ARM_RGB: Dict[str, Tuple[int, int, int]] = {
    "up":    (239, 68, 68),    # rojo
    "down":  (59, 130, 246),   # azul
    "left":  (34, 197, 94),    # verde
    "right": (245, 158, 11),   # ámbar
}


def _draw_cross_overlay(
    out_path: Path,
    base_img: np.ndarray,
    mask: np.ndarray,
    center: Tuple[int, int],
    arms: Dict[str, dict],
    mask_color: str = "red",
    cross_color: str = "yellow",
    alpha: float = 0.5,
    show_labels: bool = False,
) -> None:
    """
    Dibuja un overlay LIMPIO: la máscara teñida (tenue) + el segmento cortical
    medido en cada brazo resaltado con un color propio (interno→externo), sin
    texto encimado. Los valores se muestran aparte (leyenda del frontend / Excel).
    """
    from PIL import Image

    from app.services.overlay_service import COLORS

    mask_rgb = np.array(COLORS.get(mask_color.lower(), COLORS["red"]), dtype=np.float32)

    base8 = normalize_to_8bit(base_img)
    rgb = np.stack([base8] * 3, axis=-1).astype(np.uint8)
    m = mask.astype(bool)
    # Máscara tenue para no competir con los segmentos de medición
    rgb[m] = (0.30 * mask_rgb + 0.70 * rgb[m].astype(np.float32)).astype(np.uint8)

    cx, cy = center
    for arm, info in arms.items():
        color = ARM_RGB.get(arm, (255, 220, 0))
        inner_pt = info.get("inner_pt")
        outer_pt = info.get("outer_pt")
        # Guía tenue centro → borde interno (gris)
        if inner_pt is not None:
            cv2.line(rgb, (cx, cy), inner_pt, (130, 130, 130), 1, cv2.LINE_AA)
        # Segmento MEDIDO (interno → externo) grueso y en el color del brazo
        if inner_pt is not None and outer_pt is not None:
            cv2.line(rgb, inner_pt, outer_pt, color, 2, cv2.LINE_AA)
            cv2.circle(rgb, inner_pt, 3, (255, 255, 255), -1)   # extremo interno (blanco)
            cv2.circle(rgb, outer_pt, 3, color, -1)             # extremo externo (color brazo)
    cv2.circle(rgb, (cx, cy), 3, (255, 0, 255), -1)             # centro magenta

    Image.fromarray(rgb, mode="RGB").save(str(out_path))


def _read_meta(job_dir: Path) -> dict:
    return json.loads((job_dir / "metadata.json").read_text(encoding="utf-8"))


def _resolve_spacing(
    fov_mm: Optional[float],
    nx: Optional[int],
    pixel_spacing_mm: Optional[List[float]],
    mask_meta: dict,
) -> Tuple[Optional[List[float]], str]:
    """
    Tamaño de píxel compartido por cruz y tramo (semántica original de la cruz):
    1) FOV/Nx isotrópico (lo que ingresa el usuario, como en mapas_t2);
    2) pixel_spacing_mm directo;
    3) PixelSpacing del header DICOM guardado en el metadata de la máscara.
    Sin ninguno → (None, 'none'): el grosor se reporta sólo en píxeles.
    """
    if fov_mm and nx and fov_mm > 0 and nx > 0:
        ps = fov_mm / nx
        return [ps, ps], "fov_nx_manual"
    if pixel_spacing_mm and len(pixel_spacing_mm) == 2:
        return list(pixel_spacing_mm), "manual"
    meta_ps = mask_meta.get("pixel_spacing_mm")
    if meta_ps and len(meta_ps) == 2:
        return [float(meta_ps[0]), float(meta_ps[1])], mask_meta.get("pixel_spacing_source", "dicom_header")
    return None, "none"


def measure_thickness(req: ThicknessMeasureRequest) -> ThicknessResponse:
    """Mide el grosor cortical en los 4 brazos de la cruz centrada por el usuario."""
    if not _MASK_ID_RE.match(req.mask_id):
        raise ThicknessMaskNotFoundError(f"mask_id inválido: '{req.mask_id}'")
    mask_dir = resolve_job_path(req.mask_id)
    if mask_dir is None or not mask_dir.is_dir():
        raise ThicknessMaskNotFoundError(f"Máscara '{req.mask_id}' no encontrada.")
    final_path = mask_dir / "mask_final.npy"
    if not final_path.is_file():
        raise ThicknessMaskNotFoundError(
            f"La máscara '{req.mask_id}' no está confirmada (falta mask_final.npy). "
            f"Ejecute /mask/{{id}}/confirm (Etapa 10)."
        )

    mask = (np.load(final_path) > 0).astype(np.uint8)
    h, w = mask.shape
    mask_meta = _read_meta(mask_dir)
    inp = mask_meta.get("input", {})

    # ── tamaño de píxel: helper compartido con el tramo (misma semántica) ──
    pixel_spacing, pixel_spacing_source = _resolve_spacing(
        req.fov_mm, req.nx, req.pixel_spacing_mm, mask_meta
    )

    # ── Áreas cortical + médula (Etapa 6) ──
    #    Los px vienen de la máscara (independientes del FOV); los mm² se calculan
    #    con el MISMO pixel_spacing del grosor → un único FOV/Nx por análisis.
    mstats = mask_meta.get("stats", {})
    area_cortical_px = mstats.get("area_cortical_px", mstats.get("area_px"))
    area_marrow_px = mstats.get("area_marrow_px")
    area_cortical_mm2 = area_marrow_mm2 = None
    if pixel_spacing and len(pixel_spacing) == 2:
        px_area = pixel_spacing[0] * pixel_spacing[1]
        if area_cortical_px is not None:
            area_cortical_mm2 = round(area_cortical_px * px_area, 4)
        if area_marrow_px is not None:
            area_marrow_mm2 = round(area_marrow_px * px_area, 4)
    modo = mask_meta.get("modo", "metaheuristic")

    # Imagen original (sólo para el overlay anatómico de la cruz) — source-aware
    original = None
    img_path = resolve_image_path_from_meta(inp)
    if img_path is not None:
        original = cv2.imread(str(img_path), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)

    warnings: List[str] = []
    cx, cy = int(req.center.x), int(req.center.y)
    if not (0 <= cx < w and 0 <= cy < h):
        raise ThicknessMaskNotFoundError(
            f"El centro ({cx}, {cy}) está fuera de la imagen ({w}×{h})."
        )
    if mask[cy, cx] > 0:
        warnings.append(
            "El centro de la cruz cae sobre el hueso, no en la cavidad medular. "
            "Reubique el centro dentro del agujero para medir bien el grosor."
        )

    arm_length = req.arm_length_px or max(h, w)
    rotation_deg = float(req.rotation_deg or 0.0)
    rot_dirs = _rotated_directions(rotation_deg)
    # Espaciado POR DIRECCIÓN. pixel_spacing = [sy(row), sx(col)] (mm/px). Para una
    # dirección unitaria (dx,dy), un paso de píxel cubre √((dx·sx)² + (dy·sy)²) mm.
    # Isotrópico (FOV/Nx, sx==sy) ⇒ constante; DICOM anisótropo (coronal/sagital) ⇒
    # el brazo vertical usa sy y el horizontal usa sx, correctamente.
    sy_sx = (pixel_spacing[0], pixel_spacing[1]) if (pixel_spacing and len(pixel_spacing) == 2) else None

    thicknesses: Dict[str, ArmThickness] = {}
    draw_arms: Dict[str, dict] = {}
    mm_values: List[float] = []
    px_values: List[float] = []

    rays = _rays(mask, [(cx, cy, *v) for v in rot_dirs.values()], arm_length)
    for (arm, (dx, dy)), measurement in zip(rot_dirs.items(), rays):
        inner, outer, inner_pt, outer_pt = measurement
        thickness_px = None
        thickness_mm = None
        note = None
        if inner is not None and outer is not None:
            thickness_px = float(outer - inner)
            px_values.append(thickness_px)
            if sy_sx is not None:
                sy, sx = sy_sx
                mm_per_step = math.sqrt((dx * sx) ** 2 + (dy * sy) ** 2)
                thickness_mm = round(thickness_px * mm_per_step, 4)
                mm_values.append(thickness_mm)
        else:
            note = "El brazo no cruzó ambos bordes (interno y externo)."
            warnings.append(f"Brazo '{arm}': {note}")

        thicknesses[arm] = ArmThickness(
            inner_px=float(inner) if inner is not None else None,
            outer_px=float(outer) if outer is not None else None,
            thickness_px=thickness_px,
            thickness_mm=thickness_mm,
            note=note,
        )
        # punto extremo del brazo para dibujar (si no cruzó externo, usar borde)
        arm_end = (
            int(np.clip(round(cx + dx * arm_length), 0, w - 1)),
            int(np.clip(round(cy + dy * arm_length), 0, h - 1)),
        )
        label = (
            f"{thickness_mm:.2f}mm" if thickness_mm is not None
            else (f"{thickness_px:.0f}px" if thickness_px is not None else "")
        )
        draw_arms[arm] = {
            "inner_pt": inner_pt, "outer_pt": outer_pt,
            "arm_end": (int(arm_end[0]), int(arm_end[1])), "label": label,
        }

    # ── Resumen ──
    summary = ThicknessSummary(
        mean_mm=round(float(np.mean(mm_values)), 4) if mm_values else None,
        min_mm=round(float(np.min(mm_values)), 4) if mm_values else None,
        max_mm=round(float(np.max(mm_values)), 4) if mm_values else None,
        std_mm=round(float(np.std(mm_values)), 4) if mm_values else None,
        mean_px=round(float(np.mean(px_values)), 2) if px_values else None,
    )

    # ── IDs y carpeta ──
    sujeto_id = req.sujeto_id or mask_meta.get("sujeto_id")
    analysis_id = req.analysis_id or mask_meta.get("analysis_id")
    thk_id = gen_id("thk")
    date = inp.get("date")
    folder = inp.get("folder")
    job_dir = build_job_path(thk_id, date, folder)
    job_dir.mkdir(parents=True, exist_ok=True)

    # ── Overlay con la cruz ──
    overlay_url = ""
    if original is not None:
        _draw_cross_overlay(job_dir / "thickness_overlay.png", original, mask, (cx, cy), draw_arms)
        overlay_url = public_file_url(job_dir, "thickness_overlay.png")

    # ── Áreas para persistir junto al grosor ──
    areas = {
        "modo": modo,
        "area_cortical_px": area_cortical_px,
        "area_cortical_mm2": area_cortical_mm2,
        "area_marrow_px": area_marrow_px,
        "area_marrow_mm2": area_marrow_mm2,
    }

    # ── cross.json ──
    thicknesses_dict = {k: v.model_dump() for k, v in thicknesses.items()}
    (job_dir / "cross.json").write_text(
        json.dumps({"center": {"x": cx, "y": cy}, "rotation_deg": rotation_deg,
                    "pixel_spacing_mm": pixel_spacing,
                    "pixel_spacing_source": pixel_spacing_source,
                    "thicknesses": thicknesses_dict,
                    "summary": summary.model_dump(), "areas": areas},
                   indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # ── Excel ──
    excel_doc = {
        "sujeto_id": sujeto_id, "analysis_id": analysis_id, "mask_ref": req.mask_id,
        "fecha_reconstruccion": date, "carpeta_reconstruccion": folder,
        "pixel_spacing_mm": pixel_spacing, "center": {"x": cx, "y": cy},
        "fov_mm": req.fov_mm, "nx": req.nx, "modo": modo,
        "thicknesses": thicknesses_dict, "summary": summary.model_dump(),
        # Cortical = la máscara (compat: area_px/area_mm2 = cortical)
        "area_px": area_cortical_px,
        "area_mm2": area_cortical_mm2,
        "area_cortical_px": area_cortical_px,
        "area_cortical_mm2": area_cortical_mm2,
        "area_marrow_px": area_marrow_px,
        "area_marrow_mm2": area_marrow_mm2,
    }
    export_thickness_excel(job_dir / "thickness.xlsx", excel_doc)
    excel_url = public_file_url(job_dir, "thickness.xlsx")

    # ── metadata.json ──
    metadata = {
        "job_id": thk_id,
        "tipo": "grosor_cortical",
        "created_at": datetime.now(tz=TIMEZONE).isoformat(),
        "input": {"date": date, "folder": folder, "algoritmo": inp.get("algoritmo"),
                  "image_type": inp.get("image_type"), "filename": inp.get("filename")},
        "params": {"center": {"x": cx, "y": cy}, "arm_length_px": arm_length,
                   "rotation_deg": rotation_deg,
                   "fov_mm": req.fov_mm, "nx": req.nx, "pixel_spacing_mm": pixel_spacing,
                   "pixel_spacing_source": pixel_spacing_source},
        "refs": {"mask_ref": req.mask_id, "seg_ref": mask_meta.get("refs", {}).get("seg_ref")},
        "stats": {"thicknesses": thicknesses_dict, "summary": summary.model_dump(), **areas},
        "modo": modo,
        "sujeto_id": sujeto_id, "analysis_id": analysis_id,
        "parse_object_id": None,
    }
    (job_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Persistencia Parse (best-effort; no-op si no está configurado) — Etapa 15
    from app.services import parse_service
    parse_oid = parse_service.save_grosor(thk_id)
    if parse_oid:
        metadata["parse_object_id"] = parse_oid
        (job_dir / "metadata.json").write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    return ThicknessResponse(
        thk_id=thk_id,
        mask_ref=req.mask_id,
        center=Center(x=cx, y=cy),
        pixel_spacing_mm=pixel_spacing,
        pixel_spacing_source=pixel_spacing_source,
        rotation_deg=rotation_deg,
        thicknesses=thicknesses,
        summary=summary,
        overlay_url=overlay_url,
        excel_url=excel_url,
        analysis_id=analysis_id,
        sujeto_id=sujeto_id,
        warnings=warnings,
        parse_id=parse_oid,
    )


# ── Modo TRAMO — promedio de grosor sobre un segmento ────────────────────────
# Runbook grosor-cortical-tramo.md. Dos líneas (inicio/término) con rotación
# COMPARTIDA; se interpolan N líneas de medición entre ambas y cada una se mide
# igual que un brazo de la cruz (grosor_en_linea): pared 'up' rotada y pared
# 'down' rotada. Las muestras que no cruzan ambos bordes se DESCARTAN CONTADAS,
# nunca en silencio.


def _mm_per_step(dx: float, dy: float, sy_sx: Optional[Tuple[float, float]]) -> Optional[float]:
    """mm que cubre un paso de píxel en la dirección unitaria (dx, dy):
    √((dx·sx)² + (dy·sy)²). None sin spacing (sólo px)."""
    if sy_sx is None:
        return None
    sy, sx = sy_sx
    return math.sqrt((dx * sx) ** 2 + (dy * sy) ** 2)


def _side_stats(vals_mm: List[float], vals_px: List[float], n_total: int) -> TramoSideStats:
    if not vals_mm:
        # Sin spacing el resumen mm queda vacío pero el px sigue contando.
        if vals_px:
            return TramoSideStats(
                n_total=n_total, n_valid=len(vals_px), n_discarded=n_total - len(vals_px),
                mean_px=round(float(np.mean(vals_px)), 2),
            )
        return TramoSideStats(n_total=n_total, n_valid=0, n_discarded=n_total)
    return TramoSideStats(
        n_total=n_total, n_valid=len(vals_mm), n_discarded=n_total - len(vals_mm),
        mean_mm=round(float(np.mean(vals_mm)), 4),
        std_mm=round(float(np.std(vals_mm)), 4),
        min_mm=round(float(np.min(vals_mm)), 4),
        max_mm=round(float(np.max(vals_mm)), 4),
        mean_px=round(float(np.mean(vals_px)), 2) if vals_px else None,
    )


def _tramo_core(
    mask: np.ndarray,
    start: Tuple[int, int],
    end: Tuple[int, int],
    rotation_deg: float,
    n_samples: int,
    arm_length_px: int,
    sy_sx: Optional[Tuple[float, float]],
) -> Tuple[List[TramoSample], Dict[str, TramoSideStats], ThicknessSummary, List[str]]:
    """
    Núcleo PURO del tramo (sin IO — testeable con máscaras sintéticas).
    Interpola `n_samples` centros sobre el eje inicio→término y mide cada uno
    con los brazos 'up'/'down' rotados (los mismos que la cruz).
    """
    h, w = mask.shape
    x0, y0 = start
    x1, y1 = end
    axis_len = math.hypot(x1 - x0, y1 - y0)
    rot_dirs = _rotated_directions(rotation_deg)
    mm_step = {
        arm: _mm_per_step(dx, dy, sy_sx) for arm, (dx, dy) in rot_dirs.items()
    }

    warnings: List[str] = []
    samples: List[TramoSample] = []
    vals: Dict[str, Tuple[List[float], List[float]]] = {"up": ([], []), "down": ([], [])}

    n = max(2, int(n_samples))  # extremos incluidos; un tramo necesita ≥ 2
    lines = []
    for i in range(n):
        t = i / (n - 1)
        center = (round(x0+(x1-x0)*t), round(y0+(y1-y0)*t))
        lines.extend((*center, *rot_dirs[arm]) for arm in ("up","down"))
    rays = iter(_rays(mask, lines, arm_length_px))
    for i in range(n):
        t = i / (n - 1)
        cx = int(round(x0 + (x1 - x0) * t))
        cy = int(round(y0 + (y1 - y0) * t))
        pos_px = axis_len * t
        pos_mm = pos_px * _mm_per_step(
            (x1 - x0) / axis_len if axis_len else 0.0,
            (y1 - y0) / axis_len if axis_len else 0.0,
            sy_sx,
        ) if axis_len else None

        sample = TramoSample(index=i, center=Center(x=cx, y=cy),
                             position_px=round(pos_px, 2), position_mm=pos_mm)
        notas: List[str] = []
        for arm in ("up", "down"):
            inner, outer, _, _ = next(rays)
            if inner is not None and outer is not None:
                t_px = float(outer - inner)
                t_mm = round(t_px * mm_step[arm], 4) if mm_step[arm] is not None else None
                setattr(sample, f"thickness_px_{arm}", t_px)
                setattr(sample, f"thickness_mm_{arm}", t_mm)
                if t_mm is not None:
                    vals[arm][0].append(t_mm)
                vals[arm][1].append(t_px)
            else:
                notas.append(f"pared '{arm}' sin ambos bordes")
        if notas:
            sample.note = "; ".join(notas)
        samples.append(sample)

    sides = {arm: _side_stats(vals[arm][0], vals[arm][1], n_total=n) for arm in ("up", "down")}
    all_mm = vals["up"][0] + vals["down"][0]
    all_px = vals["up"][1] + vals["down"][1]
    overall = ThicknessSummary(
        mean_mm=round(float(np.mean(all_mm)), 4) if all_mm else None,
        min_mm=round(float(np.min(all_mm)), 4) if all_mm else None,
        max_mm=round(float(np.max(all_mm)), 4) if all_mm else None,
        std_mm=round(float(np.std(all_mm)), 4) if all_mm else None,
        mean_px=round(float(np.mean(all_px)), 2) if all_px else None,
    )
    if not all_px:
        warnings.append(
            "Ninguna muestra cruzó ambos bordes: revise que el tramo atraviese "
            "la cavidad medular y que la rotación alinee las líneas con el hueso."
        )
    return samples, sides, overall, warnings


def measure_tramo(req: TramoMeasureRequest) -> TramoResponse:
    """Mide el grosor cortical PROMEDIO sobre un tramo (dos líneas, rotación
    compartida, N muestras interpoladas). Persiste metadata + tramo.json y
    devuelve la distribución completa por muestra."""
    if not _MASK_ID_RE.match(req.mask_id):
        raise ThicknessMaskNotFoundError(f"mask_id inválido: '{req.mask_id}'")
    mask_dir = resolve_job_path(req.mask_id)
    if mask_dir is None or not mask_dir.is_dir():
        raise ThicknessMaskNotFoundError(f"Máscara '{req.mask_id}' no encontrada.")
    final_path = mask_dir / "mask_final.npy"
    if not final_path.is_file():
        raise ThicknessMaskNotFoundError(
            f"La máscara '{req.mask_id}' no está confirmada (falta mask_final.npy)."
        )

    mask = (np.load(final_path) > 0).astype(np.uint8)
    h, w = mask.shape
    mask_meta = _read_meta(mask_dir)
    inp = mask_meta.get("input", {})

    pixel_spacing, pixel_spacing_source = _resolve_spacing(
        req.fov_mm, req.nx, req.pixel_spacing_mm, mask_meta
    )
    sy_sx = (pixel_spacing[0], pixel_spacing[1]) if pixel_spacing else None

    x0, y0 = int(req.center_start.x), int(req.center_start.y)
    x1, y1 = int(req.center_end.x), int(req.center_end.y)
    for (px, py, nombre) in ((x0, y0, "inicio"), (x1, y1, "término")):
        if not (0 <= px < w and 0 <= py < h):
            raise ThicknessMaskNotFoundError(
                f"El centro de {nombre} ({px}, {py}) está fuera de la imagen ({w}×{h})."
            )

    axis_len = math.hypot(x1 - x0, y1 - y0)
    if axis_len < 1:
        raise ThicknessMaskNotFoundError(
            "Las líneas de inicio y término están en el mismo punto: no hay tramo que medir."
        )

    # N de muestras: explícito o auto (1 cada ~3 px del eje), acotado 2–200.
    n_samples = req.n_samples or int(axis_len / 3.0) + 1
    n_samples = int(min(200, max(2, n_samples)))
    arm_length = req.arm_length_px or max(h, w)
    rotation_deg = float(req.rotation_deg or 0.0)

    samples, sides, overall, warnings = _tramo_core(
        mask, (x0, y0), (x1, y1), rotation_deg, n_samples, arm_length, sy_sx,
    )

    sujeto_id = req.sujeto_id or mask_meta.get("sujeto_id")
    analysis_id = req.analysis_id or mask_meta.get("analysis_id")
    thk_id = gen_id("thk")
    date = inp.get("date")
    folder = inp.get("folder")
    job_dir = build_job_path(thk_id, date, folder)
    job_dir.mkdir(parents=True, exist_ok=True)

    tramo_doc = {
        "medicion": "tramo",
        "center_start": {"x": x0, "y": y0},
        "center_end": {"x": x1, "y": y1},
        "rotation_deg": rotation_deg,
        "n_samples": n_samples,
        "pixel_spacing_mm": pixel_spacing,
        "pixel_spacing_source": pixel_spacing_source,
        "sides": {k: v.model_dump() for k, v in sides.items()},
        "overall": overall.model_dump(),
        "samples": [s.model_dump() for s in samples],
    }
    (job_dir / "tramo.json").write_text(
        json.dumps(tramo_doc, indent=2, ensure_ascii=False), encoding="utf-8",
    )

    # `modo` es el modo de la SEGMENTACIÓN de la máscara (manual/metaheuristic);
    # el tipo de medición va en `medicion` (punto/tramo) para no pisarlo.
    metadata = {
        "job_id": thk_id,
        "tipo": "grosor_cortical",
        "medicion": "tramo",
        "modo": mask_meta.get("modo", "metaheuristic"),
        "created_at": datetime.now(tz=TIMEZONE).isoformat(),
        "input": {"date": date, "folder": folder, "algoritmo": inp.get("algoritmo"),
                  "image_type": inp.get("image_type"), "filename": inp.get("filename")},
        "params": {"center_start": {"x": x0, "y": y0}, "center_end": {"x": x1, "y": y1},
                   "n_samples": n_samples, "arm_length_px": arm_length,
                   "rotation_deg": rotation_deg,
                   "fov_mm": req.fov_mm, "nx": req.nx, "pixel_spacing_mm": pixel_spacing,
                   "pixel_spacing_source": pixel_spacing_source},
        "refs": {"mask_ref": req.mask_id, "seg_ref": mask_meta.get("refs", {}).get("seg_ref")},
        "stats": {"sides": tramo_doc["sides"], "overall": tramo_doc["overall"],
                  "n_samples": n_samples},
        "sujeto_id": sujeto_id, "analysis_id": analysis_id,
        "parse_object_id": None,
    }
    (job_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8",
    )

    # Persistencia Parse (best-effort; no-op si no está configurado)
    from app.services import parse_service
    parse_oid = parse_service.save_grosor(thk_id)
    if parse_oid:
        metadata["parse_object_id"] = parse_oid
        (job_dir / "metadata.json").write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8",
        )

    # ── Overlay (banda + líneas muestrales por validez) ──
    overlay_url = ""
    img_path = resolve_image_path_from_meta(inp)
    if img_path is not None:
        original = cv2.imread(str(img_path), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)
        if original is not None:
            _draw_tramo_overlay(
                job_dir / "thickness_overlay.png", original, mask,
                (x0, y0), (x1, y1), rotation_deg, samples,
            )
            overlay_url = public_file_url(job_dir, "thickness_overlay.png")

    # ── Excel (Resumen + Distribución por muestra) ──
    export_tramo_excel(job_dir / "thickness.xlsx", {
        "sujeto_id": sujeto_id, "analysis_id": analysis_id, "mask_ref": req.mask_id,
        "fecha_reconstruccion": date, "carpeta_reconstruccion": folder,
        "pixel_spacing_mm": pixel_spacing, "pixel_spacing_source": pixel_spacing_source,
        **tramo_doc,
    })
    excel_url = public_file_url(job_dir, "thickness.xlsx")

    return TramoResponse(
        thk_id=thk_id,
        mask_ref=req.mask_id,
        center_start=Center(x=x0, y=y0),
        center_end=Center(x=x1, y=y1),
        rotation_deg=rotation_deg,
        n_samples=n_samples,
        pixel_spacing_mm=pixel_spacing,
        pixel_spacing_source=pixel_spacing_source,
        sides=sides,
        overall=overall,
        samples=samples,
        overlay_url=overlay_url,
        excel_url=excel_url,
        analysis_id=analysis_id,
        sujeto_id=sujeto_id,
        warnings=warnings,
        parse_id=parse_oid,
    )


def _draw_tramo_overlay(
    out_path: Path,
    base_img: np.ndarray,
    mask: np.ndarray,
    start: Tuple[int, int],
    end: Tuple[int, int],
    rotation_deg: float,
    samples: List[TramoSample],
    alpha: float = 0.5,
    mask_color: str = "red",
) -> None:
    """
    Overlay del tramo (runbook §3.2): máscara teñida tenue + banda entre las
    dos líneas + eje punteado + las N líneas muestrales COLOREADAS POR
    VALIDEZ (verde tenue = válida, roja punteada = descartada) + las líneas
    de inicio/término en amarillo, igual que la cruz.
    """
    from PIL import Image

    from app.services.overlay_service import COLORS

    mask_rgb = np.array(COLORS.get(mask_color.lower(), COLORS["red"]), dtype=np.float32)
    base8 = normalize_to_8bit(base_img)
    rgb = np.stack([base8] * 3, axis=-1).astype(np.uint8)
    m = mask.astype(bool)
    rgb[m] = ((1 - alpha * 0.6) * rgb[m].astype(np.float32) + alpha * 0.6 * mask_rgb).astype(np.uint8)

    x0, y0 = start
    x1, y1 = end
    axis_len = math.hypot(x1 - x0, y1 - y0)
    theta = math.radians(rotation_deg or 0.0)
    # Dirección de las líneas = brazo 'up' rotado (0,-1)
    ux, uy = math.sin(theta), -math.cos(theta)
    half = max(20, int(0.6 * axis_len)) if axis_len else 40

    def _line(p1, p2, color, thick=1, dashed=False):
        if dashed:
            # Guiones de 6 px cada 4 px sobre el segmento
            d = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            n = max(1, int(d / 10))
            for i in range(n):
                t0, t1 = i / n, min(1.0, (i + 0.6) / n)
                cv2.line(rgb,
                         (int(p1[0] + (p2[0] - p1[0]) * t0), int(p1[1] + (p2[1] - p1[1]) * t0)),
                         (int(p1[0] + (p2[0] - p1[0]) * t1), int(p1[1] + (p2[1] - p1[1]) * t1)),
                         color, thick, cv2.LINE_AA)
        else:
            cv2.line(rgb, p1, p2, color, thick, cv2.LINE_AA)

    # Banda (paralelogramo entre las dos líneas)
    banda = np.array([[
        (x0 + ux * half, y0 + uy * half),
        (x1 + ux * half, y1 + uy * half),
        (x1 - ux * half, y1 - uy * half),
        (x0 - ux * half, y0 - uy * half),
    ]], dtype=np.int32)
    overlay = rgb.copy()
    cv2.fillPoly(overlay, banda, (255, 220, 0))
    rgb = cv2.addWeighted(overlay, 0.13, rgb, 0.87, 0)

    # Líneas muestrales por validez
    for s in samples:
        cx, cy = s.center.x, s.center.y
        p1 = (int(cx - ux * half), int(cy - uy * half))
        p2 = (int(cx + ux * half), int(cy + uy * half))
        if s.note:
            _line(p1, p2, (0, 0, 255), 1, dashed=True)      # descartada: roja punteada
        else:
            _line(p1, p2, (34, 197, 94), 1)                # válida: verde tenue

    # Eje del tramo + líneas de inicio/término
    _line((x0, y0), (x1, y1), (255, 0, 255), 1, dashed=True)
    for (cx, cy) in (start, end):
        _line((int(cx - ux * half * 1.6), int(cy - uy * half * 1.6)),
              (int(cx + ux * half * 1.6), int(cy + uy * half * 1.6)),
              (255, 220, 0), 2)
    cv2.circle(rgb, (x0, y0), 4, (255, 0, 255), -1)   # inicio magenta
    cv2.circle(rgb, (x1, y1), 4, (245, 158, 11), -1)  # término naranja

    Image.fromarray(rgb, mode="RGB").save(str(out_path))


def export_tramo_excel(out_path: Path, doc: dict) -> Path:
    """
    Excel del tramo (runbook Etapa 3): hoja **Resumen** (parámetros + promedio
    ± σ por pared + global) y hoja **Distribución** (una fila por muestra con
    su pared up/down, validez y motivo de descarte).
    """
    import pandas as pd

    sp = doc.get("pixel_spacing_mm")
    sp_txt = f"{sp[0]}×{sp[1]} mm/px ({doc.get('pixel_spacing_source', '')})" if sp else "—"
    filas: list = [
        ("Sujeto", doc.get("sujeto_id")),
        ("Análisis", doc.get("analysis_id")),
        ("Máscara", doc.get("mask_ref")),
        ("Fecha recon.", doc.get("fecha_reconstruccion")),
        ("Carpeta recon.", doc.get("carpeta_reconstruccion")),
        ("Tipo de medición", "Tramo (promedio de un segmento)"),
        ("Línea inicio", f"({doc['center_start']['x']}, {doc['center_start']['y']}) px"),
        ("Línea término", f"({doc['center_end']['x']}, {doc['center_end']['y']}) px"),
        ("Rotación", f"{doc.get('rotation_deg', 0)}° (compartida)"),
        ("Muestras", doc.get("n_samples")),
        ("Tamaño de píxel", sp_txt),
    ]
    etiquetas = {"up": "Pared superior (brazo 'up' rotado)",
                 "down": "Pared inferior (brazo 'down' rotado)"}
    for arm, st in (doc.get("sides") or {}).items():
        filas += [
            (f"{etiquetas.get(arm, arm)} — promedio", st.get("mean_mm")),
            (f"{etiquetas.get(arm, arm)} — σ", st.get("std_mm")),
            (f"{etiquetas.get(arm, arm)} — mín / máx", f"{st.get('min_mm')} / {st.get('max_mm')}"),
            (f"{etiquetas.get(arm, arm)} — válidas", f"{st.get('n_valid')}/{st.get('n_total')}"
             + (f" ({st.get('n_discarded')} descartadas)" if st.get("n_discarded") else "")),
        ]
    ov = doc.get("overall") or {}
    filas += [
        ("Promedio global (ambas paredes)", ov.get("mean_mm")),
        ("σ global", ov.get("std_mm")),
    ]
    resumen = pd.DataFrame(filas, columns=["Campo", "Valor"])

    dist = pd.DataFrame([{
        "muestra": s["index"],
        "x": s["center"]["x"], "y": s["center"]["y"],
        "posición_px": s.get("position_px"), "posición_mm": s.get("position_mm"),
        "grosor_up_px": s.get("thickness_px_up"), "grosor_up_mm": s.get("thickness_mm_up"),
        "grosor_down_px": s.get("thickness_px_down"), "grosor_down_mm": s.get("thickness_mm_down"),
        # Validez POR PARED: una muestra puede tener el lado 'up' válido y el
        # 'down' descartado (el smoke test lo pilló: con una sola columna
        # global, toda fila con alguna pared fallida salía entera como "No").
        "válida_up": "Sí" if s.get("thickness_px_up") is not None else "No",
        "válida_down": "Sí" if s.get("thickness_px_down") is not None else "No",
        "nota": s.get("note") or "",
    } for s in (doc.get("samples") or [])])

    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        resumen.to_excel(writer, sheet_name="Resumen", index=False)
        dist.to_excel(writer, sheet_name="Distribución", index=False)
        from openpyxl.styles import Font, PatternFill
        for ws in (writer.book["Resumen"], writer.book["Distribución"]):
            ws.freeze_panes = "A2"
            for c in ws[1]:
                c.font = Font(bold=True)
                c.fill = PatternFill("solid", fgColor="DDEBF7")
    return out_path


def get_tramo_view(thk_id: str) -> TramoResponse:
    """Vista de una medición TRAMO (lee metadata + tramo.json de disco)."""
    job_dir = _resolve_thk(thk_id)
    meta = _read_meta(job_dir)
    tramo = json.loads((job_dir / "tramo.json").read_text(encoding="utf-8"))
    overlay_url = (
        public_file_url(job_dir, "thickness_overlay.png")
        if (job_dir / "thickness_overlay.png").is_file() else ""
    )
    excel_url = (
        public_file_url(job_dir, "thickness.xlsx")
        if (job_dir / "thickness.xlsx").is_file() else ""
    )
    return TramoResponse(
        thk_id=thk_id,
        mask_ref=meta.get("refs", {}).get("mask_ref", ""),
        center_start=Center(**tramo["center_start"]),
        center_end=Center(**tramo["center_end"]),
        rotation_deg=float(tramo.get("rotation_deg", 0.0)),
        n_samples=int(tramo.get("n_samples", len(tramo.get("samples", [])))),
        pixel_spacing_mm=tramo.get("pixel_spacing_mm"),
        pixel_spacing_source=tramo.get("pixel_spacing_source"),
        sides={k: TramoSideStats(**v) for k, v in (tramo.get("sides") or {}).items()},
        overall=ThicknessSummary(**tramo.get("overall", {})),
        samples=[TramoSample(**s) for s in tramo.get("samples", [])],
        overlay_url=overlay_url,
        excel_url=excel_url,
        analysis_id=meta.get("analysis_id"),
        sujeto_id=meta.get("sujeto_id"),
        warnings=[],
        parse_id=meta.get("parse_object_id"),
    )


def build_tramo_excel(thk_id: str) -> Path:
    """Regenera thickness.xlsx de una medición tramo y devuelve la ruta."""
    job_dir = _resolve_thk(thk_id)
    meta = _read_meta(job_dir)
    tramo = json.loads((job_dir / "tramo.json").read_text(encoding="utf-8"))
    inp = meta.get("input", {})
    export_tramo_excel(job_dir / "thickness.xlsx", {
        "sujeto_id": meta.get("sujeto_id"), "analysis_id": meta.get("analysis_id"),
        "mask_ref": meta.get("refs", {}).get("mask_ref"),
        "fecha_reconstruccion": inp.get("date"), "carpeta_reconstruccion": inp.get("folder"),
        "pixel_spacing_mm": tramo.get("pixel_spacing_mm"),
        "pixel_spacing_source": tramo.get("pixel_spacing_source"),
        **tramo,
    })
    return job_dir / "thickness.xlsx"


# ── Etapa 13 — Visualización de resultados ──────────────────────────────────


def _resolve_thk(thk_id: str) -> Path:
    if not _THK_ID_RE.match(thk_id):
        raise ThicknessNotFoundError(f"thk_id inválido: '{thk_id}'")
    job_dir = resolve_job_path(thk_id)
    if job_dir is None or not job_dir.is_dir():
        raise ThicknessNotFoundError(f"Medición '{thk_id}' no encontrada.")
    return job_dir


def _arms_from_cross(cross: dict) -> Tuple[Tuple[int, int], Dict[str, dict]]:
    """Reconstruye centro + puntos de cruce (inner/outer) desde cross.json."""
    cx, cy = int(cross["center"]["x"]), int(cross["center"]["y"])
    rot_dirs = _rotated_directions(float(cross.get("rotation_deg", 0.0)))
    arms: Dict[str, dict] = {}
    for arm, (dx, dy) in rot_dirs.items():
        t = cross["thicknesses"].get(arm, {})
        inner_px, outer_px = t.get("inner_px"), t.get("outer_px")
        inner_pt = (int(round(cx + dx * inner_px)), int(round(cy + dy * inner_px))) if inner_px is not None else None
        outer_pt = (int(round(cx + dx * outer_px)), int(round(cy + dy * outer_px))) if outer_px is not None else None
        mm, px = t.get("thickness_mm"), t.get("thickness_px")
        label = f"{mm:.2f}mm" if mm is not None else (f"{px:.0f}px" if px is not None else "")
        arms[arm] = {"inner_pt": inner_pt, "outer_pt": outer_pt,
                     "arm_end": outer_pt, "label": label}
    return (cx, cy), arms


def get_thickness_view(thk_id: str) -> ThicknessResponse:
    """Devuelve la vista de una medición (lee metadata + cross.json de disco)."""
    job_dir = _resolve_thk(thk_id)
    meta = _read_meta(job_dir)
    if meta.get("medicion") == "tramo":
        raise ThicknessNotFoundError(
            f"'{thk_id}' es una medición TRAMO: use /thickness/{thk_id}/view-tramo."
        )
    cross = json.loads((job_dir / "cross.json").read_text(encoding="utf-8"))
    thicknesses = {a: ArmThickness(**v) for a, v in cross["thicknesses"].items()}
    overlay_url = (
        public_file_url(job_dir, "thickness_overlay.png")
        if (job_dir / "thickness_overlay.png").is_file() else ""
    )
    excel_url = (
        public_file_url(job_dir, "thickness.xlsx")
        if (job_dir / "thickness.xlsx").is_file() else ""
    )
    return ThicknessResponse(
        thk_id=thk_id,
        mask_ref=meta.get("refs", {}).get("mask_ref", ""),
        center=Center(**cross["center"]),
        pixel_spacing_mm=meta.get("params", {}).get("pixel_spacing_mm"),
        rotation_deg=float(cross.get("rotation_deg", meta.get("params", {}).get("rotation_deg", 0.0))),
        thicknesses=thicknesses,
        summary=ThicknessSummary(**cross["summary"]),
        overlay_url=overlay_url,
        excel_url=excel_url,
        analysis_id=meta.get("analysis_id"),
        sujeto_id=meta.get("sujeto_id"),
        warnings=[],
        parse_id=meta.get("parse_object_id"),
    )


def regenerate_thickness_overlay(
    thk_id: str, alpha: float = 0.5, mask_color: str = "red",
    cross_color: str = "yellow", show_labels: bool = True,
) -> ThicknessOverlayResponse:
    """Regenera el overlay in-place (no recalcula grosores). Ramifica por tipo
    de medición: cruz (cross.json) o tramo (tramo.json, runbook Etapa 2)."""
    job_dir = _resolve_thk(thk_id)
    meta = _read_meta(job_dir)
    inp = meta.get("input", {})

    # Imagen original + máscara final (de la máscara referenciada) — source-aware
    original = None
    img_path = resolve_image_path_from_meta(inp)
    if img_path is not None:
        original = cv2.imread(str(img_path), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)
    if original is None:
        raise ThicknessNotFoundError("No se pudo cargar la imagen original.")

    mask_ref = meta.get("refs", {}).get("mask_ref")
    mask_dir = resolve_job_path(mask_ref) if mask_ref else None
    if mask_dir is None or not (mask_dir / "mask_final.npy").is_file():
        raise ThicknessNotFoundError("No se encontró la máscara final referenciada.")
    mask = (np.load(mask_dir / "mask_final.npy") > 0).astype(np.uint8)

    if meta.get("medicion") == "tramo":
        tramo = json.loads((job_dir / "tramo.json").read_text(encoding="utf-8"))
        _draw_tramo_overlay(
            job_dir / "thickness_overlay.png", original, mask,
            (tramo["center_start"]["x"], tramo["center_start"]["y"]),
            (tramo["center_end"]["x"], tramo["center_end"]["y"]),
            float(tramo.get("rotation_deg", 0.0)),
            [TramoSample(**s) for s in tramo.get("samples", [])],
            alpha=alpha, mask_color=mask_color,
        )
        return ThicknessOverlayResponse(
            thk_id=thk_id,
            overlay_url=public_file_url(job_dir, "thickness_overlay.png"),
            alpha=alpha, mask_color=mask_color, cross_color=cross_color,
            show_labels=show_labels,
        )

    cross = json.loads((job_dir / "cross.json").read_text(encoding="utf-8"))
    center, arms = _arms_from_cross(cross)
    _draw_cross_overlay(job_dir / "thickness_overlay.png", original, mask, center, arms,
                        mask_color=mask_color, cross_color=cross_color,
                        alpha=alpha, show_labels=show_labels)

    return ThicknessOverlayResponse(
        thk_id=thk_id,
        overlay_url=public_file_url(job_dir, "thickness_overlay.png"),
        alpha=alpha, mask_color=mask_color, cross_color=cross_color, show_labels=show_labels,
    )


def build_rich_thickness_excel(thk_id: str) -> Path:
    """Regenera thickness.xlsx con la hoja 'Máscara' (trazabilidad) y devuelve la ruta."""
    job_dir = _resolve_thk(thk_id)
    meta = _read_meta(job_dir)
    cross = json.loads((job_dir / "cross.json").read_text(encoding="utf-8"))
    refs = meta.get("refs", {})

    mask_info = {"seg_ref": refs.get("seg_ref")}
    area_px = area_mm2 = None
    area_cortical_px = area_cortical_mm2 = area_marrow_px = area_marrow_mm2 = None
    modo = "metaheuristic"
    # Áreas calculadas (Etapa 6) viajan en cross.json; fallback a stats de la máscara
    cross_areas = cross.get("areas", {}) if isinstance(cross, dict) else {}
    mask_dir = resolve_job_path(refs.get("mask_ref")) if refs.get("mask_ref") else None
    if mask_dir is not None and (mask_dir / "metadata.json").is_file():
        mm = json.loads((mask_dir / "metadata.json").read_text(encoding="utf-8"))
        p = mm.get("params", {})
        ms = mm.get("stats", {})
        modo = cross_areas.get("modo") or mm.get("modo", "metaheuristic")
        mask_info.update({
            "level_index": p.get("level_index"),
            "combine_levels": p.get("combine_levels"),
            "close_kernel": p.get("fill", {}).get("close_kernel"),
            "keep_marrow": p.get("fill", {}).get("keep_marrow"),
            "open_kernel": p.get("smooth", {}).get("open_kernel"),
            "blur_ksize": p.get("smooth", {}).get("blur_ksize"),
            "is_ring": ms.get("is_ring"),
            "modo": modo,
        })
        area_cortical_px = cross_areas.get("area_cortical_px", ms.get("area_cortical_px", ms.get("area_px")))
        area_cortical_mm2 = cross_areas.get("area_cortical_mm2", ms.get("area_cortical_mm2", ms.get("area_mm2")))
        area_marrow_px = cross_areas.get("area_marrow_px", ms.get("area_marrow_px"))
        area_marrow_mm2 = cross_areas.get("area_marrow_mm2", ms.get("area_marrow_mm2"))
        area_px = area_cortical_px
        area_mm2 = area_cortical_mm2

    seg_dir = resolve_job_path(refs.get("seg_ref")) if refs.get("seg_ref") else None
    if seg_dir is not None and (seg_dir / "metadata.json").is_file():
        sm = json.loads((seg_dir / "metadata.json").read_text(encoding="utf-8"))
        sp = sm.get("params", {})
        mask_info.update({
            "metaheuristic": sp.get("metaheuristic"),
            "objective": sp.get("objective"),
            "dimension": sp.get("dimension"),
        })

    doc = {
        "sujeto_id": meta.get("sujeto_id"), "analysis_id": meta.get("analysis_id"),
        "mask_ref": refs.get("mask_ref"),
        "fecha_reconstruccion": meta.get("input", {}).get("date"),
        "carpeta_reconstruccion": meta.get("input", {}).get("folder"),
        "pixel_spacing_mm": meta.get("params", {}).get("pixel_spacing_mm"),
        "fov_mm": meta.get("params", {}).get("fov_mm"),
        "nx": meta.get("params", {}).get("nx"),
        "center": cross["center"], "thicknesses": cross["thicknesses"],
        "summary": cross["summary"], "area_px": area_px, "area_mm2": area_mm2,
        "area_cortical_px": area_cortical_px, "area_cortical_mm2": area_cortical_mm2,
        "area_marrow_px": area_marrow_px, "area_marrow_mm2": area_marrow_mm2,
        "modo": modo, "mask_info": mask_info,
    }
    export_thickness_excel(job_dir / "thickness.xlsx", doc)
    return job_dir / "thickness.xlsx"


def delete_thickness(thk_id: str) -> dict:
    """Borra una medición de grosor (carpeta + doc Parse best-effort)."""
    job_dir = _resolve_thk(thk_id)
    shutil.rmtree(job_dir)
    from app.services import parse_service
    parse_service.delete_grosor_doc(thk_id)
    return {"thk_id": thk_id, "disk_deleted": True}
