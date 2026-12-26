"""
Servicio de segmentación cortical (Etapa 4).

Rasteriza dos polígonos (externo + interno) en máscaras binarias y los persiste
como `.npy` en `{MAPAS_T2_DIR}/{seg_id}/`. La operación es síncrona (< 500 ms
para polígonos con cientos de vértices).

Restricciones (Etapa 4):
  - Coords píxel enteros, espacio de imagen ORIGINAL.
  - Polígono interno estrictamente dentro del externo.
  - Sin auto-intersección (shapely.is_valid).
  - ≥ 3 vértices por polígono.
  - Distancia mínima entre vértices consecutivos > 1 px (rechazar duplicados).

NO modifica las imágenes originales. El preview se genera con `cv2.polylines`
sobre una copia 8-bit normalizada (sólo para visualización; los `.npy` son la
fuente de verdad).
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image
from shapely.geometry import Point, Polygon as ShPolygon

from app.core.config import (
    API_PREFIX,
    MAPAS_T2_DIR,
    RESULTS_DIR,
    TIMEZONE,
    VALID_ALGORITHMS,
    VALID_IMAGE_TYPES,
)
from app.core.id_utils import gen_id
from app.core.storage import build_job_path, public_file_url, resolve_job_path
from app.services.encuadre import (
    ENCUADRE_COMPLETA,
    ENCUADRE_MASCARA,
    LADO_OBJETIVO_PX,
    Recorte,
    ampliar,
    factor_de_ampliacion,
    recorte_como_dict,
    recorte_de_mascara,
    recortar,
)
from app.schemas.segmentation import (
    SEG_MIN_VERTICES,
    SegmentationResponse,
    SegmentationValidationResult,
    Vertex,
)


# ── Errores ───────────────────────────────────────────────────────────────────


class SegmentationError(Exception):
    """Error genérico del servicio."""


class SegmentationFolderNotFoundError(SegmentationError):
    """Carpeta `magnitude_alineadas/` no existe — Etapa 3 no se ejecutó."""


class SegmentationReferenceNotFoundError(SegmentationError):
    """No se encontró el PNG con el `reference_te_us` solicitado."""


class SegmentationInvalidIdError(SegmentationError):
    """Anti-traversal sobre seg_id."""


# ── Helpers ──────────────────────────────────────────────────────────────────


def _validate_path_components(date: str, folder: str, algorithm: str, image_type: str) -> None:
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise ValueError(f"Formato de fecha inválido: {date}")
    if "/" in folder or "\\" in folder or ".." in folder:
        raise ValueError(f"Nombre de carpeta inválido: {folder}")
    if algorithm.lower() not in VALID_ALGORITHMS:
        raise ValueError(f"Algoritmo inválido: {algorithm}")
    if image_type.lower() not in VALID_IMAGE_TYPES:
        raise ValueError(f"Tipo de imagen inválido: {image_type}")


def _aligned_folder(date: str, folder: str, algorithm: str, image_type: str) -> Path:
    return (
        Path(RESULTS_DIR)
        / date
        / folder
        / algorithm.lower()
        / "png"
        / f"{image_type.lower()}_alineadas"
    )


def _extract_te_us(filename: str) -> Optional[int]:
    """
    Extrae TE en µs del nombre de archivo. Soporta los formatos producidos por
    los distintos reconstructores del proyecto.

    El primer patrón `TE(\\d+)us` es prioritario porque el reconstructor radial
    produce nombres como `..._UTE2DCS_TE20us_TE00020_..._magnitude.png` — sin
    él, el patrón genérico `TE_?(\\d+)` capturaría `2` (de `UTE2DCS`) antes de
    llegar a `TE20us`.
    """
    for pat in (
        r"TE(\d+)us",          # formato real: TE20us, TE12200us  ← PRIORITARIO
        r"_(\d+)_US",           # _50_US
        r"_(\d+)US[_\.]",       # _50US_ o _50US.
        r"TE_?(\d+)",           # TE20 o TE_20 (fallback genérico)
        r"echo_?(\d+)",         # echo_1
    ):
        m = re.search(pat, filename, re.IGNORECASE)
        if m:
            return int(m.group(1))
    return None


def _find_reference_png(aligned_dir: Path, reference_te_us: int) -> Path:
    """Encuentra el PNG cuyo TE en el nombre matchea reference_te_us."""
    for p in sorted(aligned_dir.glob("*.png")):
        te = _extract_te_us(p.name)
        if te == reference_te_us:
            return p
    raise SegmentationReferenceNotFoundError(
        f"No se encontró PNG con TE={reference_te_us}µs en {aligned_dir}"
    )


def _validate_seg_id(seg_id: str) -> None:
    """Anti path-traversal — sólo permite el formato seg_{ts}_{6hex}."""
    if not re.match(r"^seg_\d{8}_\d{6}_[0-9a-f]{6}$", seg_id):
        raise SegmentationInvalidIdError(f"seg_id inválido: '{seg_id}'")


def _scale_vertices(vertices: List[Vertex], factor: float) -> List[Vertex]:
    """Divide coords por `factor` (si frontend escaló el canvas) y redondea a int."""
    if factor == 1.0:
        return [(int(x), int(y)) for x, y in vertices]
    return [(int(round(x / factor)), int(round(y / factor))) for x, y in vertices]


# ── Validación pura (sin rasterizar) ─────────────────────────────────────────


def validate_polygons(
    polygon_external: List[Vertex],
    polygon_internal: List[Vertex],
    image_width: int,
    image_height: int,
    escala_canvas: float = 1.0,
) -> SegmentationValidationResult:
    """
    Aplica las 5 validaciones documentadas. Devuelve `errores` y `advertencias`.
    Errores → `valid=False`; advertencias no bloquean.
    """
    errores: List[str] = []
    advertencias: List[str] = []

    ext = _scale_vertices(polygon_external, escala_canvas)
    inn = _scale_vertices(polygon_internal, escala_canvas)

    # 1. Mínimo de vértices (Pydantic ya filtra, pero defensa en profundidad)
    if len(ext) < SEG_MIN_VERTICES:
        errores.append(
            f"polygon_external: {len(ext)} vértices < {SEG_MIN_VERTICES} mínimos."
        )
    if len(inn) < SEG_MIN_VERTICES:
        errores.append(
            f"polygon_internal: {len(inn)} vértices < {SEG_MIN_VERTICES} mínimos."
        )

    # 2. Todos los vértices dentro de la imagen
    for label, poly in (("externo", ext), ("interno", inn)):
        for x, y in poly:
            if not (0 <= x < image_width and 0 <= y < image_height):
                errores.append(
                    f"Vértice ({x},{y}) del polígono {label} fuera de la imagen "
                    f"({image_width}×{image_height})."
                )
                break  # un mensaje por polígono es suficiente

    if errores:
        # No tiene sentido seguir si ya hay errores estructurales
        return SegmentationValidationResult(valid=False, errores=errores, advertencias=advertencias)

    # 3. Distancia mínima entre vértices consecutivos > 1 px
    for label, poly in (("externo", ext), ("interno", inn)):
        for i in range(len(poly)):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % len(poly)]
            if (x1, y1) == (x2, y2):
                errores.append(
                    f"Polígono {label}: vértices consecutivos duplicados en posición {i}."
                )
                break

    # 4. Sin auto-intersección (shapely.is_valid)
    try:
        sh_ext = ShPolygon(ext)
        sh_inn = ShPolygon(inn)
    except Exception as exc:
        errores.append(f"Polígono no construible en Shapely: {exc}")
        return SegmentationValidationResult(valid=False, errores=errores, advertencias=advertencias)

    if not sh_ext.is_valid:
        errores.append(f"polygon_external no es válido (auto-intersección): {sh_ext.is_valid_reason if hasattr(sh_ext, 'is_valid_reason') else ''}".rstrip(":"))
    if not sh_inn.is_valid:
        errores.append(f"polygon_internal no es válido (auto-intersección).")

    # 5. Interno estrictamente dentro del externo
    if sh_ext.is_valid and sh_inn.is_valid:
        if not sh_ext.contains(sh_inn):
            # Diagnóstico fino: si comparte borde es "touches" — error específico
            if sh_ext.touches(sh_inn):
                errores.append(
                    "polygon_internal toca el borde de polygon_external (debe estar estrictamente dentro)."
                )
            elif sh_ext.intersects(sh_inn):
                errores.append("polygon_internal se intersecta con polygon_external sin estar contenido.")
            else:
                errores.append("polygon_internal no está dentro de polygon_external.")

        # Advertencia si el anillo cortical es muy delgado (área < 0.5% del FOV)
        cortical_area = sh_ext.area - sh_inn.area
        fov_area = image_width * image_height
        if cortical_area / fov_area < 0.005:
            advertencias.append(
                f"Anillo cortical muy delgado ({cortical_area:.0f} px² = {100*cortical_area/fov_area:.2f}% del FOV)."
            )

    return SegmentationValidationResult(
        valid=not errores, errores=errores, advertencias=advertencias
    )


# ── Operación principal: segmentar y persistir ────────────────────────────────


def perform_cortical_segmentation(
    date: str,
    folder: str,
    algorithm: str,
    image_type: str,
    reference_te_us: int,
    polygon_external: List[Vertex],
    polygon_internal: List[Vertex],
    escala_canvas: float = 1.0,
) -> SegmentationResponse:
    """
    Rasteriza polígonos, valida, persiste a disco y devuelve la respuesta.
    NO persiste a Parse aquí (se hace en el route, opcional según configuración).
    """
    _validate_path_components(date, folder, algorithm, image_type)
    algorithm = algorithm.lower()
    image_type = image_type.lower()

    aligned_dir = _aligned_folder(date, folder, algorithm, image_type)
    if not aligned_dir.exists() or not any(aligned_dir.glob("*.png")):
        raise SegmentationFolderNotFoundError(
            f"Carpeta `magnitude_alineadas/` no encontrada o vacía: {aligned_dir}. "
            f"Prerequisito: ejecutar POST /api/v1/align (Etapa 3) antes de segmentar."
        )

    ref_png = _find_reference_png(aligned_dir, reference_te_us)

    # Leer imagen referencia con OpenCV preservando bit-depth (sólo para preview)
    base_img = cv2.imread(str(ref_png), cv2.IMREAD_UNCHANGED)
    if base_img is None:
        raise SegmentationError(f"No se pudo leer la imagen de referencia: {ref_png}")
    h, w = base_img.shape[:2]

    # Validar polígonos
    val = validate_polygons(
        polygon_external, polygon_internal, w, h, escala_canvas
    )
    if not val.valid:
        # El route convierte esto en 400
        raise ValueError("; ".join(val.errores))

    # Escalar coords (post-validación)
    ext = _scale_vertices(polygon_external, escala_canvas)
    inn = _scale_vertices(polygon_internal, escala_canvas)

    # Rasterizar
    mask_external = np.zeros((h, w), dtype=np.uint8)
    mask_internal = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(mask_external, [np.array(ext, dtype=np.int32)], 1)
    cv2.fillPoly(mask_internal, [np.array(inn, dtype=np.int32)], 1)

    mask_cortical = ((mask_external > 0) & (mask_internal == 0)).astype(bool)
    mask_marrow = (mask_internal > 0).astype(bool)

    # Persistir a disco — layout JERÁRQUICO {date}/{folder}/{seg_id}/
    seg_id = gen_id("seg")
    out_dir = build_job_path(seg_id, date, folder)
    out_dir.mkdir(parents=True, exist_ok=True)

    np.save(out_dir / "mask_cortical.npy", mask_cortical)
    np.save(out_dir / "mask_marrow.npy", mask_marrow)

    # Preview RGB: anatomía + polígono externo (rojo) + interno (amarillo)
    # + sombreado cortical azul translúcido, encuadrada en la máscara
    recorte = recorte_de_mascara([mask_cortical, mask_marrow], base_img.shape[:2])
    preview_path = out_dir / "preview.png"
    _write_preview(
        preview_path,
        base_img,
        ext,
        inn,
        mask_cortical,
        recorte=recorte,
    )

    # metadata.json autodescriptivo (patrón compartido con secuencias / recon)
    created_at = datetime.now(tz=TIMEZONE)
    meta = {
        "job_id": seg_id,
        "tipo": "cortical_segmentation",
        "created_at": created_at.isoformat(),
        "input": {
            "date": date,
            "folder": folder,
            "algoritmo": algorithm,
            "image_type": image_type,
            "reference_te_us": reference_te_us,
            "reference_png": ref_png.name,
            "image_width": w,
            "image_height": h,
        },
        "polygons": {
            "polygon_external": [list(v) for v in ext],
            "polygon_internal": [list(v) for v in inn],
            "escala_canvas_aplicada": escala_canvas,
        },
        "areas_px": {
            "cortical": int(mask_cortical.sum()),
            "marrow":   int(mask_marrow.sum()),
        },
        "files": {
            "mask_cortical": "mask_cortical.npy",
            "mask_marrow":   "mask_marrow.npy",
            "preview":       "preview.png",
        },
        # Con qué encuadre se pintó la vista previa (y qué caja de la imagen
        # original ocupa), para que nadie tenga que adivinarlo mirando el PNG.
        "preview": {
            "encuadre": ENCUADRE_MASCARA,
            "recorte": recorte_como_dict(recorte),
        },
    }
    (out_dir / "metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    response = SegmentationResponse(
        segmentation_id=seg_id,
        date=date,
        folder=folder,
        algorithm=algorithm,
        image_type=image_type,
        reference_te_us=reference_te_us,
        mask_cortical_url=public_file_url(out_dir, "mask_cortical.npy"),
        mask_marrow_url=public_file_url(out_dir, "mask_marrow.npy"),
        preview_url=public_file_url(out_dir, "preview.png"),
        area_cortical_px=int(mask_cortical.sum()),
        area_marrow_px=int(mask_marrow.sum()),
        image_width=w,
        image_height=h,
        polygon_external=ext,
        polygon_internal=inn,
        created_at=created_at,
        parse_object_id=None,
    )

    # Persistencia opcional en Parse (Etapa 10)
    try:
        from app.services import parse_service as _ps
        oid = _ps.save_segmentation(response.model_dump())
        if oid:
            response = response.model_copy(update={"parse_object_id": oid})
    except Exception:
        pass  # Parse opcional — no rompe el flujo

    return response


def regenerar_preview_segmentacion(seg_id: str, encuadre: str = ENCUADRE_MASCARA) -> dict:
    """
    Vuelve a pintar `preview.png` de una segmentación ya hecha, con el encuadre
    pedido, y lo deja registrado en su metadata. Relee la imagen de referencia
    y los polígonos que el job guardó: no cambia las máscaras ni las áreas.
    Sirve para las segmentaciones anteriores al encuadre (su vista previa salió
    completa) y para volver a la imagen entera.
    """
    _validate_seg_id(seg_id)
    out_dir = resolve_job_path(seg_id)
    if out_dir is None or not (out_dir / "metadata.json").is_file():
        raise FileNotFoundError(f"Segmentación '{seg_id}' no encontrada.")
    meta = json.loads((out_dir / "metadata.json").read_text(encoding="utf-8"))
    inp = meta.get("input") if isinstance(meta.get("input"), dict) else {}
    polis = meta.get("polygons") if isinstance(meta.get("polygons"), dict) else {}
    try:
        aligned_dir = _aligned_folder(inp["date"], inp["folder"], inp["algoritmo"], inp["image_type"])
        ref_png = aligned_dir / inp["reference_png"]
        ext = [(int(x), int(y)) for x, y in polis["polygon_external"]]
        inn = [(int(x), int(y)) for x, y in polis["polygon_internal"]]
    except (KeyError, TypeError, ValueError) as exc:
        raise SegmentationError(
            f"La segmentación '{seg_id}' no registró de dónde salir para rehacer "
            f"la vista previa: falta {exc}."
        ) from exc

    base_img = cv2.imread(str(ref_png), cv2.IMREAD_UNCHANGED)
    if base_img is None:
        raise SegmentationFolderNotFoundError(
            f"No se pudo leer la imagen de referencia: {ref_png}. La vista previa "
            f"guardada es la que había al crear la segmentación."
        )
    mask_cortical = np.load(out_dir / "mask_cortical.npy").astype(bool)

    recorte = None
    if encuadre != ENCUADRE_COMPLETA:
        mask_marrow = np.load(out_dir / "mask_marrow.npy").astype(bool)
        recorte = recorte_de_mascara([mask_cortical, mask_marrow], base_img.shape[:2])
    _write_preview(out_dir / "preview.png", base_img, ext, inn, mask_cortical, recorte=recorte)

    meta["preview"] = {"encuadre": encuadre, "recorte": recorte_como_dict(recorte)}
    (out_dir / "metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "segmentation_id": seg_id,
        "preview_url": public_file_url(out_dir, "preview.png"),
        "encuadre": encuadre,
        "recorte": recorte_como_dict(recorte),
    }


def _write_preview(
    path: Path,
    base_img: np.ndarray,
    polygon_external: List[Vertex],
    polygon_internal: List[Vertex],
    mask_cortical: np.ndarray,
    recorte: Optional[Recorte] = None,
) -> None:
    """
    Construye un PNG RGB con:
      - Anatomía (base_img) escalada a 8-bit con percentil 99.5 (sólo visual)
      - Polígono externo en ROJO
      - Polígono interno en AMARILLO
      - Sombreado azul translúcido sobre la región anular cortical

    Con `recorte` la vista previa sale encuadrada en esa caja (zoom en la
    máscara), agrandada sin interpolar.
    """
    if base_img.dtype != np.uint8:
        vmin = np.percentile(base_img, 0.5)
        vmax = np.percentile(base_img, 99.5)
        base8 = np.clip(((base_img - vmin) / max(vmax - vmin, 1e-10)) * 255, 0, 255).astype(np.uint8)
    else:
        base8 = base_img
    if base8.ndim == 2:
        rgb = cv2.cvtColor(base8, cv2.COLOR_GRAY2BGR)
    else:
        rgb = base8.copy()

    # Sombreado azul translúcido sobre cortical (alpha=0.30)
    overlay = rgb.copy()
    overlay[mask_cortical] = (200, 100, 50)  # BGR — naranja-azul
    rgb = cv2.addWeighted(overlay, 0.30, rgb, 0.70, 0)

    # Polígono externo rojo, interno amarillo
    ext_pts = np.array(polygon_external, dtype=np.int32).reshape(-1, 1, 2)
    inn_pts = np.array(polygon_internal, dtype=np.int32).reshape(-1, 1, 2)
    grosor = 1
    if recorte is not None:
        # Zoom en la máscara: se recorta y se agranda SIN interpolar. Los
        # polígonos se dibujan DESPUÉS, sobre la imagen ya agrandada; dibujados
        # antes, la línea de 1 px quedaría tan gruesa como un píxel de la
        # matriz tapando el anillo cortical.
        factor = factor_de_ampliacion(recorte[1] - recorte[0], LADO_OBJETIVO_PX)
        origen = np.array([recorte[2], recorte[0]], dtype=np.int32)   # (x0, y0)
        rgb = ampliar(recortar(rgb, recorte), factor)
        # El vértice (x, y) era el CENTRO de su píxel; en la imagen agrandada el
        # centro de ese bloque está a medio bloque del borde superior/izquierdo.
        centro = factor // 2
        ext_pts = ((ext_pts - origen) * factor + centro).astype(np.int32)
        inn_pts = ((inn_pts - origen) * factor + centro).astype(np.int32)
        grosor = max(2, round(factor / 3))
    cv2.polylines(rgb, [ext_pts], isClosed=True, color=(0, 0, 255),   thickness=grosor)  # rojo BGR
    cv2.polylines(rgb, [inn_pts], isClosed=True, color=(0, 255, 255), thickness=grosor)  # amarillo BGR

    # Guardar como PNG (BGR → RGB para Pillow)
    rgb_pil = cv2.cvtColor(rgb, cv2.COLOR_BGR2RGB)
    Image.fromarray(rgb_pil, mode="RGB").save(str(path))


# ── GET y DELETE ─────────────────────────────────────────────────────────────


def get_segmentation(seg_id: str) -> dict:
    """Lee `metadata.json` y retorna el dict (para el endpoint GET)."""
    _validate_seg_id(seg_id)
    out_dir = resolve_job_path(seg_id)
    if out_dir is None:
        raise FileNotFoundError(f"Segmentación '{seg_id}' no encontrada.")
    meta_path = out_dir / "metadata.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"Segmentación '{seg_id}' no encontrada.")
    return json.loads(meta_path.read_text(encoding="utf-8"))


def delete_segmentation(seg_id: str) -> dict:
    """
    Borra la carpeta del seg_id (cualquier layout) por completo.
    No verifica referencias cruzadas (Etapa 10 hace borrado en cascada).
    Devuelve un dict con la información del borrado.
    """
    import shutil

    _validate_seg_id(seg_id)
    out_dir = resolve_job_path(seg_id)
    if out_dir is None:
        raise FileNotFoundError(
            f"Segmentación '{seg_id}' no encontrada en {MAPAS_T2_DIR} "
            f"(ni en layout plano, jerárquico, ni por escaneo de metadata.json)."
        )
    if not out_dir.exists():
        # Carpeta resuelta pero ya no existe (race condition con otro DELETE)
        raise FileNotFoundError(
            f"Segmentación '{seg_id}' resuelta a {out_dir} pero la carpeta ya no existe."
        )
    shutil.rmtree(out_dir)
    return {"segmentation_id": seg_id, "deleted": True, "path": str(out_dir)}
