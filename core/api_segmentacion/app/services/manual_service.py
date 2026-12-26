"""
Servicio de segmentación MANUAL (Etapa 4 — área/manual).

Produce una máscara cortical confirmada directamente desde dos polígonos
(externo + interno), saltándose metaheurística/relleno/suavizado — igual que la
Etapa 4 de mapas_t2. El resultado converge al **mismo job `mask_`** que el flujo
metaheurístico: se escribe `mask_final.npy` + `mask_marrow.npy` y se delega en
`confirm_mask` para consolidar contornos, área y persistencia Parse. Así toda la
cadena posterior (área, grosor, historial) se reutiliza sin cambios.

Modelo (idéntico al runbook):
  mask_cortical = externo & ¬interno   (el ANILLO)
  mask_marrow   = interno              (la CAVIDAD)
"""

import json
from datetime import datetime
from typing import List, Optional

import cv2
import numpy as np

from app.core.config import TIMEZONE
from app.core.id_utils import gen_id
from app.core.storage import build_job_path
from app.schemas.manual import ManualValidateResponse
from app.schemas.mask import ConfirmResponse
from app.services.image_service import ImageNotFoundError
from app.services.input_resolver import InputResolveError, resolve_input
from app.services.mask_service import confirm_mask


_MIN_VERTICES = 3
_THIN_RING_FRAC = 0.005   # < 0.5% del FOV → advertencia (anillo muy delgado)


def _scale(points: List[List[float]], escala: float) -> List[tuple]:
    """[[x,y],...] (canvas) → lista de (x,y) en píxel original."""
    if escala and escala != 1.0:
        return [(p[0] / escala, p[1] / escala) for p in points]
    return [(p[0], p[1]) for p in points]


def _seg_intersect(a, b, c, d) -> bool:
    """¿Se cruzan los segmentos ab y cd? (orientaciones, sin shapely)."""
    def orient(p, q, r):
        v = (q[1] - p[1]) * (r[0] - q[0]) - (q[0] - p[0]) * (r[1] - q[1])
        return 0 if abs(v) < 1e-9 else (1 if v > 0 else 2)

    def on_seg(p, q, r):
        return (min(p[0], r[0]) <= q[0] <= max(p[0], r[0]) and
                min(p[1], r[1]) <= q[1] <= max(p[1], r[1]))

    o1, o2 = orient(a, b, c), orient(a, b, d)
    o3, o4 = orient(c, d, a), orient(c, d, b)
    if o1 != o2 and o3 != o4:
        return True
    if o1 == 0 and on_seg(a, c, b): return True
    if o2 == 0 and on_seg(a, d, b): return True
    if o3 == 0 and on_seg(c, a, d): return True
    if o4 == 0 and on_seg(c, b, d): return True
    return False


def _has_self_intersection(poly: List[tuple]) -> bool:
    """Auto-intersección: cualquier par de aristas NO adyacentes que se cruce."""
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        for j in range(i + 1, n):
            # saltar aristas adyacentes (comparten vértice) y el cierre i=0/j=n-1
            if j == i or (j + 1) % n == i or (i + 1) % n == j:
                continue
            c, d = poly[j], poly[(j + 1) % n]
            if _seg_intersect(a, b, c, d):
                return True
    return False


def validate_polygons(
    polygon_external: List[List[float]],
    polygon_internal: List[List[float]],
    image_width: int,
    image_height: int,
    escala_canvas: float = 1.0,
) -> ManualValidateResponse:
    """
    Valida la geometría de los dos polígonos antes de rasterizar (Etapa 5),
    replicando las comprobaciones de mapas_t2 pero con OpenCV/numpy (sin shapely):
      1. ≥3 vértices por polígono.
      2. Todos los vértices dentro de [0,W)×[0,H).
      3. Sin vértices consecutivos duplicados.
      4. Sin auto-intersección (chequeo de aristas).
      5. Interno contenido en el externo (pointPolygonTest + sin cruce de aristas).
      6. Anillo cortical no degenerado (área > 0; advertencia si < 0.5% del FOV).
    Errores → valid=False; advertencias no bloquean.
    """
    errores: List[str] = []
    advertencias: List[str] = []

    ext = _scale(polygon_external, escala_canvas)
    inn = _scale(polygon_internal, escala_canvas)

    # 1. Mínimo de vértices (defensa en profundidad; Pydantic ya filtra)
    if len(ext) < _MIN_VERTICES:
        errores.append(f"polygon_external: {len(ext)} vértices < {_MIN_VERTICES} mínimos.")
    if len(inn) < _MIN_VERTICES:
        errores.append(f"polygon_internal: {len(inn)} vértices < {_MIN_VERTICES} mínimos.")

    # 2. Vértices dentro de la imagen
    for label, poly in (("externo", ext), ("interno", inn)):
        for x, y in poly:
            if not (0 <= x < image_width and 0 <= y < image_height):
                errores.append(
                    f"Vértice ({x:.0f},{y:.0f}) del polígono {label} fuera de la "
                    f"imagen ({image_width}×{image_height})."
                )
                break

    if errores:  # errores estructurales: no seguir
        return ManualValidateResponse(valid=False, errores=errores, advertencias=advertencias)

    # 3. Vértices consecutivos duplicados
    for label, poly in (("externo", ext), ("interno", inn)):
        n = len(poly)
        if any(poly[i] == poly[(i + 1) % n] for i in range(n)):
            errores.append(f"Polígono {label}: vértices consecutivos duplicados.")

    # 4. Auto-intersección
    if _has_self_intersection(ext):
        errores.append("polygon_external no es válido (auto-intersección).")
    if _has_self_intersection(inn):
        errores.append("polygon_internal no es válido (auto-intersección).")

    if errores:
        return ManualValidateResponse(valid=False, errores=errores, advertencias=advertencias)

    # 5. Interno contenido en el externo
    ext_cnt = np.asarray(ext, dtype=np.float32).reshape(-1, 1, 2)
    outside = False
    for x, y in inn:
        if cv2.pointPolygonTest(ext_cnt, (float(x), float(y)), False) < 0:
            outside = True
            break
    # ¿alguna arista interna cruza una externa? (contención estricta)
    crosses = False
    ni, ne = len(inn), len(ext)
    for i in range(ni):
        a, b = inn[i], inn[(i + 1) % ni]
        for j in range(ne):
            c, d = ext[j], ext[(j + 1) % ne]
            if _seg_intersect(a, b, c, d):
                crosses = True
                break
        if crosses:
            break
    if outside:
        errores.append("polygon_internal no está dentro de polygon_external.")
    elif crosses:
        errores.append("polygon_internal toca/cruza el borde de polygon_external "
                       "(debe estar estrictamente dentro).")

    # 6. Anillo cortical no degenerado
    area_ext = float(cv2.contourArea(np.asarray(ext, dtype=np.float32)))
    area_inn = float(cv2.contourArea(np.asarray(inn, dtype=np.float32)))
    cortical_area = area_ext - area_inn
    fov_area = image_width * image_height
    if cortical_area <= 0:
        errores.append("Anillo cortical degenerado (área ≤ 0): revise los polígonos.")
    elif fov_area and cortical_area / fov_area < _THIN_RING_FRAC:
        advertencias.append(
            f"Anillo cortical muy delgado ({cortical_area:.0f} px² = "
            f"{100 * cortical_area / fov_area:.2f}% del FOV)."
        )

    return ManualValidateResponse(
        valid=not errores, errores=errores, advertencias=advertencias
    )


def _to_contour(points: List[List[float]], escala: float) -> np.ndarray:
    """Convierte [[x,y],...] (espacio canvas) a contorno OpenCV en píxel original."""
    arr = np.asarray(points, dtype=np.float64)
    if escala and escala != 1.0:
        arr = arr / escala
    return np.round(arr).astype(np.int32).reshape(-1, 1, 2)


def create_manual_mask(
    *,
    source_type: str = "reconstruction",
    src_id: Optional[str] = None,
    date: Optional[str] = None,
    folder: Optional[str] = None,
    algorithm: Optional[str] = None,
    image_type: str = "magnitude",
    filename: Optional[str] = None,
    polygon_external: List[List[float]],
    polygon_internal: List[List[float]],
    escala_canvas: float = 1.0,
    analysis_id: Optional[str] = None,
    sujeto_id: Optional[str] = None,
) -> ConfirmResponse:
    """
    Rasteriza los dos polígonos sobre la primera imagen y consolida la máscara
    confirmada (`modo="manual"`). Reutiliza `confirm_mask` para contornos/área/Parse.

    La imagen se resuelve por la fuente (reconstrucción UTE o DICOM src_) vía el
    input_resolver — mismo punto de convergencia que el flujo metaheurístico.
    """
    # 1. Resolver y cargar la imagen original (valida fuente + da las dimensiones H×W)
    try:
        resolved = resolve_input(
            source_type,
            src_id=src_id,
            date=date,
            folder=folder,
            algorithm=algorithm,
            image_type=image_type,
            filename=filename,
        )
    except InputResolveError as exc:
        raise ImageNotFoundError(str(exc)) from exc
    original = cv2.imread(str(resolved.image_path), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)
    if original is None:
        raise ImageNotFoundError(f"No se pudo leer la imagen: {resolved.image_path.name}")
    h, w = original.shape[:2]

    # 1b. Validar geometría antes de rasterizar (Etapa 5). Errores → 422.
    val = validate_polygons(
        polygon_external, polygon_internal, w, h, escala_canvas=escala_canvas
    )
    if not val.valid:
        raise ValueError("; ".join(val.errores))

    # 2. Polígonos → contornos en píxel original (revierte la escala del canvas)
    ext = _to_contour(polygon_external, escala_canvas)
    intr = _to_contour(polygon_internal, escala_canvas)

    # 3. Rasterizar (cv2.fillPoly) y construir cortical (anillo) + médula (cavidad)
    mask_external = np.zeros((h, w), dtype=np.uint8)
    mask_internal = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(mask_external, [ext.reshape(-1, 2)], 1)
    cv2.fillPoly(mask_internal, [intr.reshape(-1, 2)], 1)

    mask_cortical = ((mask_external > 0) & (mask_internal == 0)).astype(np.uint8)
    mask_marrow = (mask_internal > 0).astype(np.uint8)

    # 4. Crear el job mask_ (mismo layout que el flujo metaheurístico; para DICOM,
    #    job_parent = ("dicom", src_id))
    mask_id = gen_id("mask")
    job_dir = build_job_path(mask_id, *resolved.job_parent)
    job_dir.mkdir(parents=True, exist_ok=True)

    # mask_raw == cortical para compat con overlays/stages; mask_final es la oficial
    np.save(job_dir / "mask_raw.npy", mask_cortical)
    np.save(job_dir / "mask_final.npy", mask_cortical)
    np.save(job_dir / "mask_marrow.npy", mask_marrow)

    if not sujeto_id:
        sujeto_id = resolved.sujeto_id

    metadata = {
        "job_id": mask_id,
        "tipo": "mask_manual",
        "modo": "manual",
        "estado": "pendiente",  # confirm_mask la pasa a "confirmada"
        "created_at": datetime.now(tz=TIMEZONE).isoformat(),
        "input": resolved.input_meta,
        "params": {
            "escala_canvas": escala_canvas,
            "n_vertices_external": len(polygon_external),
            "n_vertices_internal": len(polygon_internal),
        },
        "refs": {"seg_ref": None, "mask_ref": None},
        "stats": {"area_px": int(mask_cortical.sum())},
        "files": {
            "mask_raw": "mask_raw.npy",
            "mask_final": "mask_final.npy",
            "mask_marrow": "mask_marrow.npy",
        },
        "pixel_spacing_mm": resolved.pixel_spacing_mm,
        "pixel_spacing_source": resolved.pixel_spacing_source,
        "sujeto_id": sujeto_id,
        "analysis_id": analysis_id,
        "parse_object_id": None,
    }
    (job_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # 5. Consolidar reutilizando confirm_mask (contornos, área, Parse). `modo`
    #    queda "manual" porque confirm_mask usa setdefault, no lo sobreescribe.
    return confirm_mask(mask_id)
