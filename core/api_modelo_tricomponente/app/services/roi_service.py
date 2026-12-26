"""
Servicio de validación y ajuste de ROI.

Adapta las funciones científicas de roi_utils al formato de la API REST.
Nunca modifica imágenes originales — solo lee dimensiones para validar coordenadas.
"""

import re
import sys
from pathlib import Path
from typing import List, Tuple

import cv2

# ── Ruta a módulos científicos ────────────────────────────────────────────────
SCIENTIFIC_SRC = Path(__file__).parent.parent.parent / "src"
if str(SCIENTIFIC_SRC) not in sys.path:
    sys.path.insert(0, str(SCIENTIFIC_SRC))

from roi_utils import ajustar_roi_automaticamente, validar_roi_en_imagen

from app.core.config import RESULTS_DIR, VALID_ALGORITHMS, VALID_IMAGE_TYPES
from app.schemas.roi import ROIAdjusted, ROIValidateRequest, ROIValidateResponse


# ── Excepciones ───────────────────────────────────────────────────────────────

class ImageShapeError(Exception):
    """La imagen no existe o no puede leerse."""


# ── Helpers internos ──────────────────────────────────────────────────────────

def _safe_image_path(
    date: str, folder: str, algorithm: str, image_type: str, filename: str
) -> Path:
    """Construye y valida la ruta a la imagen de referencia (read-only)."""
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise ValueError(f"Formato de fecha inválido: {date}")
    if "/" in folder or "\\" in folder or ".." in folder:
        raise ValueError(f"Nombre de carpeta inválido: {folder}")
    if algorithm.lower() not in VALID_ALGORITHMS:
        raise ValueError(f"Algoritmo inválido: {algorithm}")
    if image_type.lower() not in VALID_IMAGE_TYPES:
        raise ValueError(f"Tipo de imagen inválido: {image_type}")
    if "/" in filename or "\\" in filename or ".." in filename:
        raise ValueError(f"Nombre de archivo inválido: {filename}")
    if not filename.lower().endswith(".png"):
        raise ValueError(f"Solo se permiten archivos PNG: {filename}")

    path = (
        Path(RESULTS_DIR)
        / date
        / folder
        / algorithm.lower()
        / "png"
        / image_type.lower()
        / filename
    )
    try:
        path.resolve().relative_to(Path(RESULTS_DIR).resolve())
    except ValueError:
        raise ValueError("Ruta fuera del directorio de resultados")

    return path


def _get_image_shape(
    date: str, folder: str, algorithm: str, image_type: str, filename: str
) -> Tuple[int, int]:
    """
    Retorna (height, width) de la imagen original sin modificarla.
    Lanza ImageShapeError si no existe o no puede leerse.
    """
    path = _safe_image_path(date, folder, algorithm, image_type, filename)
    if not path.exists():
        raise ImageShapeError(f"Imagen de referencia no encontrada: {filename}")

    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ImageShapeError(f"No se pudo leer la imagen: {filename}")

    return int(img.shape[0]), int(img.shape[1])  # height, width


def _validate_circle_bounds(
    cx: int, cy: int, r: int, height: int, width: int
) -> bool:
    """True si el círculo está completamente dentro de los límites de la imagen."""
    return (
        cx - r >= 0
        and cx + r < width
        and cy - r >= 0
        and cy + r < height
    )


def _adjust_circle(
    cx: int, cy: int, r: int, height: int, width: int
) -> Tuple[int, int, int]:
    """Clampea cx/cy para que el círculo quede dentro de la imagen."""
    adj_cx = max(r, min(width - r - 1, cx))
    adj_cy = max(r, min(height - r - 1, cy))
    return adj_cx, adj_cy, r


# ── Validación de bounds sin imagen de referencia ─────────────────────────────

def rois_within_bounds(rois, width: int, height: int) -> List[str]:
    """Errores de ROIs fuera de límites para unas dimensiones dadas.

    Versión de sólo lectura (sin ajuste automático) para la frontera del lote
    multi-recon: la ROI se definió sobre la recon de referencia pero se aplica
    a TODAS las marcadas, así que debe caber en cada una. La regla del círculo
    es la misma que _validate_circle_bounds; el polígono exige cada punto
    dentro de la imagen.
    """
    errores: List[str] = []
    for roi in rois:
        tipo = getattr(roi, "tipo", "")
        if tipo == "circulo":
            if not _validate_circle_bounds(roi.cx, roi.cy, roi.r, height, width):
                errores.append(
                    f"ROI {roi.nombre} (círculo) fuera de límites: "
                    f"centro=({roi.cx},{roi.cy}), radio={roi.r}, imagen={width}x{height}"
                )
        elif tipo == "libre":
            fuera = [
                p for p in roi.points
                if not (0 <= p[0] < width and 0 <= p[1] < height)
            ]
            if fuera:
                errores.append(
                    f"ROI {roi.nombre} (polígono) fuera de límites: "
                    f"{len(fuera)} punto(s) fuera de la imagen {width}x{height} "
                    f"(primero: {fuera[0]})"
                )
        elif tipo == "pixeles":
            # Set de píxeles dispersos (Mapa T2, líneas de segmentación): la
            # envolvente min/max basta — un píxel suelto fuera ya cae en ella.
            # (El lote sólo acepta píxeles con UNA recon, así que la validación
            # corre una vez, sobre la recon de referencia.)
            if not roi.pixels:
                errores.append(f"ROI {roi.nombre} (píxeles): set vacío")
                continue
            xs = [p[0] for p in roi.pixels]
            ys = [p[1] for p in roi.pixels]
            if (min(xs) < 0 or min(ys) < 0
                    or max(xs) >= width or max(ys) >= height):
                errores.append(
                    f"ROI {roi.nombre} (píxeles) fuera de límites: envolvente "
                    f"x[{min(xs)}..{max(xs)}] y[{min(ys)}..{max(ys)}] "
                    f"vs imagen {width}x{height}"
                )
    return errores


# ── Servicio principal ────────────────────────────────────────────────────────

def validate_rois(request: ROIValidateRequest) -> ROIValidateResponse:
    """
    Valida las ROIs del request contra las dimensiones reales de la imagen.

    Flujo:
    1. Lee dimensiones de la imagen de referencia (sin modificarla).
    2. Llama roi_utils.validar_roi_en_imagen() para el par TEJIDO+RUIDO.
    3. Si inválido, llama roi_utils.ajustar_roi_automaticamente().
    4. Valida MÉDULA independientemente (bounds check).
    5. Retorna ROIs validadas/ajustadas con flags y advertencias.
    """
    height, width = _get_image_shape(
        request.date, request.folder, request.algorithm,
        request.image_type, request.filename,
    )
    imagen_shape = (height, width)

    rois_by_name = {roi.nombre: roi for roi in request.rois}
    tejido = rois_by_name.get("TEJIDO")
    ruido  = rois_by_name.get("RUIDO")
    medula = rois_by_name.get("MEDULA")

    errores: List[str] = []
    advertencias: List[str] = []
    rois_ajustadas: List[ROIAdjusted] = []
    all_valid = True

    # ── Validar par TEJIDO + RUIDO con roi_utils ──────────────────────────────
    if tejido and ruido:
        result = validar_roi_en_imagen(
            imagen_shape,
            (tejido.cx, tejido.cy),
            (ruido.cx, ruido.cy),
            tejido.r,
            ruido.r,
        )
        errores.extend(result["errores"])
        advertencias.extend(result["advertencias"])

        if not result["valida"]:
            all_valid = False
            pt_adj, pr_adj, rt_adj, rr_adj = ajustar_roi_automaticamente(
                imagen_shape,
                (tejido.cx, tejido.cy),
                (ruido.cx, ruido.cy),
                tejido.r,
                ruido.r,
            )
            rois_ajustadas.append(ROIAdjusted(
                nombre="TEJIDO", tipo="circulo",
                cx=int(pt_adj[0]), cy=int(pt_adj[1]), r=int(rt_adj),
                fue_ajustada=(int(pt_adj[0]) != tejido.cx or int(pt_adj[1]) != tejido.cy),
            ))
            rois_ajustadas.append(ROIAdjusted(
                nombre="RUIDO", tipo="circulo",
                cx=int(pr_adj[0]), cy=int(pr_adj[1]), r=int(rr_adj),
                fue_ajustada=(int(pr_adj[0]) != ruido.cx or int(pr_adj[1]) != ruido.cy),
            ))
        else:
            rois_ajustadas.append(ROIAdjusted(
                nombre="TEJIDO", tipo="circulo",
                cx=tejido.cx, cy=tejido.cy, r=tejido.r, fue_ajustada=False,
            ))
            rois_ajustadas.append(ROIAdjusted(
                nombre="RUIDO", tipo="circulo",
                cx=ruido.cx, cy=ruido.cy, r=ruido.r, fue_ajustada=False,
            ))

    elif tejido:
        # ROI incompleta — validar solo bounds de TEJIDO
        if not _validate_circle_bounds(tejido.cx, tejido.cy, tejido.r, height, width):
            all_valid = False
            errores.append(
                f"ROI TEJIDO fuera de límites: centro=({tejido.cx},{tejido.cy}), "
                f"radio={tejido.r}, imagen={width}x{height}"
            )
            adj_cx, adj_cy, adj_r = _adjust_circle(tejido.cx, tejido.cy, tejido.r, height, width)
            rois_ajustadas.append(ROIAdjusted(
                nombre="TEJIDO", tipo="circulo",
                cx=adj_cx, cy=adj_cy, r=adj_r, fue_ajustada=True,
            ))
        else:
            rois_ajustadas.append(ROIAdjusted(
                nombre="TEJIDO", tipo="circulo",
                cx=tejido.cx, cy=tejido.cy, r=tejido.r, fue_ajustada=False,
            ))

    # ── Validar MÉDULA independientemente ─────────────────────────────────────
    if medula:
        if not _validate_circle_bounds(medula.cx, medula.cy, medula.r, height, width):
            all_valid = False
            errores.append(
                f"ROI MÉDULA fuera de límites: centro=({medula.cx},{medula.cy}), "
                f"radio={medula.r}, imagen={width}x{height}"
            )
            adj_cx, adj_cy, adj_r = _adjust_circle(medula.cx, medula.cy, medula.r, height, width)
            rois_ajustadas.append(ROIAdjusted(
                nombre="MEDULA", tipo="circulo",
                cx=adj_cx, cy=adj_cy, r=adj_r, fue_ajustada=True,
            ))
        else:
            rois_ajustadas.append(ROIAdjusted(
                nombre="MEDULA", tipo="circulo",
                cx=medula.cx, cy=medula.cy, r=medula.r, fue_ajustada=False,
            ))

    return ROIValidateResponse(
        valid=all_valid,
        rois_ajustadas=rois_ajustadas,
        errores=errores,
        advertencias=advertencias,
        image_width=width,
        image_height=height,
    )
