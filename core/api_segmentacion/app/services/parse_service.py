"""
Servicio de persistencia Parse Server / MongoDB (Etapa 15).

Colecciones (2):
  SegmentacionOsea   → un doc por máscara confirmada (Etapas 6-10)
  GrosorCortical     → un doc por medición de grosor (Etapa 11)

Adaptado del patrón de `core/api_mapas_t2/app/services/parse_service.py`
(independencia de core). Si Parse no está configurado (env vars vacíos), todas
las operaciones son no-op silenciosos → el flujo funciona igual con el fallback
a disco (`storage.scan_disk_history`).
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import (
    PARSE_APP_ID,
    PARSE_CLASS_GROSOR,
    PARSE_CLASS_PACIENTE,
    PARSE_CLASS_PACIENTE_ARCHIVO,
    PARSE_CLASS_SEGMENTACION,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
)
from app.core.storage import public_base_url, resolve_job_path


logger = logging.getLogger(__name__)


def _is_configured() -> bool:
    return bool(PARSE_APP_ID and PARSE_MASTER_KEY and PARSE_SERVER_URL)


def _headers() -> Dict[str, str]:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key": PARSE_MASTER_KEY,
        "Content-Type": "application/json",
    }


# ── POST / GET / DELETE genéricos ────────────────────────────────────────────


def _post(class_name: str, doc: Dict[str, Any]) -> Optional[str]:
    if not _is_configured():
        return None
    url = f"{PARSE_SERVER_URL}/classes/{class_name}"
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(url, headers=_headers(), json=doc)
            if resp.status_code == 201:
                return resp.json().get("objectId")
            logger.warning("Parse POST %s falló %d: %s", class_name, resp.status_code, resp.text[:200])
    except Exception as exc:
        logger.warning("Parse POST %s exception: %s", class_name, exc)
    return None


def _query(class_name: str, where: Optional[Dict[str, Any]] = None,
           limit: int = 200, order: str = "-createdAt") -> List[Dict[str, Any]]:
    if not _is_configured():
        return []
    url = f"{PARSE_SERVER_URL}/classes/{class_name}"
    params: Dict[str, Any] = {"limit": limit, "order": order}
    if where:
        params["where"] = json.dumps(where)
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(url, headers=_headers(), params=params)
            if resp.status_code == 200:
                return resp.json().get("results", []) or []
    except Exception as exc:
        logger.warning("Parse GET %s exception: %s", class_name, exc)
    return []


def _get_by_id(class_name: str, object_id: str) -> Optional[Dict[str, Any]]:
    if not _is_configured():
        return None
    url = f"{PARSE_SERVER_URL}/classes/{class_name}/{object_id}"
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(url, headers=_headers())
            if resp.status_code == 200:
                return resp.json()
    except Exception as exc:
        logger.warning("Parse GET %s/%s exception: %s", class_name, object_id, exc)
    return None


def _delete_where(class_name: str, where: Dict[str, Any]) -> int:
    if not _is_configured():
        return 0
    deleted = 0
    for d in _query(class_name, where=where, limit=1000):
        oid = d.get("objectId")
        if not oid:
            continue
        url = f"{PARSE_SERVER_URL}/classes/{class_name}/{oid}"
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.delete(url, headers=_headers())
                if resp.status_code in (200, 204):
                    deleted += 1
        except Exception as exc:
            logger.warning("Parse DELETE %s/%s exception: %s", class_name, oid, exc)
    return deleted


def _read_meta(job_id: str) -> Optional[Dict[str, Any]]:
    job_dir = resolve_job_path(job_id)
    if job_dir is None:
        return None
    try:
        return json.loads((job_dir / "metadata.json").read_text(encoding="utf-8"))
    except Exception:
        return None


# ── Descubrimiento de imágenes DICOM del paciente (registro-paciente) ────────
# Lectura (solo) de las colecciones Paciente / PacienteArchivo que escribe
# tricomponent-api. La fuente DICOM de segmentación (T1 3D / localizer 2D) descubre
# por aquí los .dcm que el usuario cargó en la categoría "Imágenes". Si Parse no está
# configurado, todo devuelve [] / None → la fuente DICOM queda deshabilitada sin
# romper el flujo de reconstrucción.


def find_pacientes(limit: int = 500) -> List[Dict[str, Any]]:
    """Lista pacientes registrados (Paciente) — para elegir el sujeto en la UI DICOM."""
    return _query(PARSE_CLASS_PACIENTE, limit=limit, order="-createdAt")


def find_patient_dicom_files(codigo_estudio: str, limit: int = 200) -> List[Dict[str, Any]]:
    """
    .dcm cargados por el paciente en la categoría 'imagenes' (PacienteArchivo).

    NO se filtra por `grupo`: el usuario puede subir el DICOM bajo 'mri' o 'us'
    (los localizers/T1 a veces caen en 'us'). Se filtra por categoría 'imagenes' +
    extensión 'dcm', y se descartan los registros sin binario local
    (`storage_path` ausente — p.ej. adjuntos remotos/por URL).
    """
    where = {
        "codigo_estudio": codigo_estudio,
        "categoria": "imagenes",
        "extension": "dcm",
    }
    docs = _query(PARSE_CLASS_PACIENTE_ARCHIVO, where=where, limit=limit)
    return [d for d in docs if d.get("storage_path")]


def get_patient_file(file_id: str) -> Optional[Dict[str, Any]]:
    """Recupera un PacienteArchivo por objectId (metadatos del .dcm)."""
    return _get_by_id(PARSE_CLASS_PACIENTE_ARCHIVO, file_id)


# ── Persistencia: SegmentacionOsea (máscara confirmada) ──────────────────────


def save_segmentation(mask_id: str) -> Optional[str]:
    """Persiste un doc en SegmentacionOsea leyendo metadata de la máscara + seg."""
    if not _is_configured():
        return None
    meta = _read_meta(mask_id)
    if meta is None:
        return None
    job_dir = resolve_job_path(mask_id)
    base = public_base_url(job_dir) if job_dir else ""
    inp = meta.get("input", {})
    params = meta.get("params", {})
    stats = meta.get("stats", {})
    seg_ref = meta.get("refs", {}).get("seg_ref")

    seg_meta = _read_meta(seg_ref) if seg_ref else None
    seg_params = (seg_meta or {}).get("params", {})

    doc = {
        "mask_id": mask_id,
        "seg_id": seg_ref,
        "analysis_id": meta.get("analysis_id"),
        "sujeto_id": meta.get("sujeto_id"),
        "fecha_reconstruccion": inp.get("date"),
        "carpeta_reconstruccion": inp.get("folder"),
        "algoritmo": inp.get("algoritmo"),
        "filename": inp.get("filename"),
        "metaheuristic": seg_params.get("metaheuristic"),
        "objective": seg_params.get("objective"),
        "dimension": seg_params.get("dimension"),
        "level_index": params.get("level_index"),
        "estado": meta.get("estado", "confirmada"),
        "modo": meta.get("modo", "metaheuristic"),
        "area_px": stats.get("area_px"),
        "area_mm2": stats.get("area_mm2"),
        # Áreas cortical + medular (Etapas 2-3; None hasta calcularse)
        "area_cortical_px": stats.get("area_cortical_px", stats.get("area_px")),
        "area_cortical_mm2": stats.get("area_cortical_mm2", stats.get("area_mm2")),
        "area_marrow_px": stats.get("area_marrow_px"),
        "area_marrow_mm2": stats.get("area_marrow_mm2"),
        "fov_mm": meta.get("fov_mm"),
        "nx": meta.get("nx"),
        # Fuente de imagen + spacing (3ª actualización) — trazabilidad DICOM
        "source_type": inp.get("source_type", "reconstruction"),
        "pixel_spacing_source": meta.get("pixel_spacing_source") or meta.get("area_pixel_spacing_source"),
        "dicom": inp.get("dicom"),
        "is_ring": stats.get("is_ring"),
        "morfologia": {"fill": params.get("fill"), "smooth": params.get("smooth")},
        "files": {
            "mask_final": f"{base}/mask_final.npy",
            "mask_marrow": f"{base}/mask_marrow.npy",
            "overlay": f"{base}/overlay_final.png",
            "contour_external": f"{base}/contour_external.npy",
            "contour_internal": f"{base}/contour_internal.npy",
        },
    }
    return _post(PARSE_CLASS_SEGMENTACION, doc)


# ── Persistencia: GrosorCortical (medición) ──────────────────────────────────


def build_grosor_doc(thk_id: str) -> Optional[Dict[str, Any]]:
    """Doc de GrosorCortical para una medición, leyendo su metadata (cruz, tramo
    o perpendicular). None si la medición no se puede leer."""
    meta = _read_meta(thk_id)
    if meta is None:
        return None
    job_dir = resolve_job_path(thk_id)
    base = public_base_url(job_dir) if job_dir else ""
    inp = meta.get("input", {})
    params = meta.get("params", {})
    stats = meta.get("stats", {})

    doc = {
        "thk_id": thk_id,
        "mask_ref": meta.get("refs", {}).get("mask_ref"),
        "seg_ref": meta.get("refs", {}).get("seg_ref"),
        "analysis_id": meta.get("analysis_id"),
        "sujeto_id": meta.get("sujeto_id"),
        "fecha_reconstruccion": inp.get("date"),
        "carpeta_reconstruccion": inp.get("folder"),
        "modo": meta.get("modo", "metaheuristic"),
        # Tipo de MEDICIÓN: 'punto' (cruz), 'tramo' o 'perpendicular'.
        # Distinto de `modo`, que es el de la segmentación.
        "medicion": meta.get("medicion", "punto"),
        "center": params.get("center"),
        "center_start": params.get("center_start"),
        "center_end": params.get("center_end"),
        "rotation_deg": params.get("rotation_deg"),
        # Perpendicular: rectángulo de trabajo y límites del tramo (en los
        # otros modos quedan None; el punto semilla viaja en `center`)
        "roi": params.get("roi"),
        "limit_a": params.get("limit_a"),
        "limit_b": params.get("limit_b"),
        "n_samples": stats.get("n_samples"),
        "pixel_spacing_mm": params.get("pixel_spacing_mm"),
        "pixel_spacing_source": params.get("pixel_spacing_source"),
        "source_type": inp.get("source_type", "reconstruction"),
        "dicom": inp.get("dicom"),
        "fov_mm": params.get("fov_mm"),
        "nx": params.get("nx"),
        "thicknesses": stats.get("thicknesses"),
        "summary": stats.get("summary"),
        # Tramo: estadística por pared + global (en modo punto quedan None)
        "sides": stats.get("sides"),
        "overall": stats.get("overall"),
        # Perpendicular: estadística, marco de rastreo, conteo por estado y el
        # valor comparable con test.m (en los otros modos queda None)
        "perpendicular": stats.get("perpendicular"),
        # Áreas cortical + medular (Etapa 6; viajan junto al grosor)
        "area_cortical_px": stats.get("area_cortical_px"),
        "area_cortical_mm2": stats.get("area_cortical_mm2"),
        "area_marrow_px": stats.get("area_marrow_px"),
        "area_marrow_mm2": stats.get("area_marrow_mm2"),
        "files": {
            "overlay": f"{base}/thickness_overlay.png",
            "excel": f"{base}/thickness.xlsx",
            # Figura Ct.Th 1×3 (sólo perpendicular)
            "figura": f"{base}/ctth_figure.png" if stats.get("perpendicular") else None,
        },
    }
    return doc


def save_grosor(thk_id: str) -> Optional[str]:
    """Persiste un doc en GrosorCortical leyendo la metadata de la medición
    (cruz, tramo o perpendicular)."""
    if not _is_configured():
        return None
    doc = build_grosor_doc(thk_id)
    if doc is None:
        return None
    return _post(PARSE_CLASS_GROSOR, doc)


# ── Historial ────────────────────────────────────────────────────────────────


def list_history(sujeto_id: Optional[str] = None, limit: int = 200) -> List[Dict[str, Any]]:
    """
    Historial combinado (SegmentacionOsea + GrosorCortical). Con Parse: consulta
    ambas colecciones, filtra huérfanos. Sin Parse: fallback a disco.
    """
    from app.core.storage import scan_disk_history

    if _is_configured():
        items: List[Dict[str, Any]] = []
        where = {"sujeto_id": sujeto_id} if sujeto_id else None
        for cls, kind, id_field in (
            (PARSE_CLASS_SEGMENTACION, "mask", "mask_id"),
            (PARSE_CLASS_GROSOR, "thickness", "thk_id"),
        ):
            for d in _query(cls, where=where, limit=limit):
                job_id = d.get(id_field)
                if not job_id or resolve_job_path(job_id) is None:
                    continue  # huérfano: sin carpeta en disco
                d["_kind"] = kind
                items.append(d)
        items.sort(key=lambda d: d.get("createdAt") or "", reverse=True)
        return items[:limit]

    # Fallback sin Parse
    items = scan_disk_history()
    if sujeto_id:
        items = [i for i in items if i.get("sujeto_id") == sujeto_id]
    return items[:limit]


def get_history_doc(object_id: str) -> Optional[Dict[str, Any]]:
    """Busca un doc por objectId en ambas colecciones."""
    for cls in (PARSE_CLASS_SEGMENTACION, PARSE_CLASS_GROSOR):
        doc = _get_by_id(cls, object_id)
        if doc is not None:
            return doc
    return None


# ── Borrado ──────────────────────────────────────────────────────────────────


def delete_segmentation_doc(mask_id: str) -> int:
    return _delete_where(PARSE_CLASS_SEGMENTACION, where={"mask_id": mask_id})


def delete_grosor_doc(thk_id: str) -> int:
    return _delete_where(PARSE_CLASS_GROSOR, where={"thk_id": thk_id})
