"""
Servicio de persistencia Parse Server / MongoDB (Etapa 10).

Colecciones (3):
  SegmentacionCortical   → un doc por segmentación (Etapa 4)
  SeparacionAguaGrasa    → un doc por job hmrGC (Etapa 6)
  MapasT2                → un doc por mapa T2 (Etapa 5 total / Etapa 7 water/fat)

Patrón:
- httpx.Client (sync) para compatibilidad con BackgroundTasks síncronos.
- Desde route handlers async usar `asyncio.to_thread()`.
- Si Parse no está configurado (env vars vacíos), todas las operaciones son
  no-op silenciosos y devuelven None / lista vacía — los tests sin Parse no fallan.
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import (
    MAPAS_T2_DIR,
    PARSE_APP_ID,
    PARSE_CLASS_PACIENTE,
    PARSE_CLASS_SEGMENTATION,
    PARSE_CLASS_T2MAP,
    PARSE_CLASS_WF,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
)
from app.core.identidad import id_sujeto_de


logger = logging.getLogger(__name__)


# ── Configuración / Headers ──────────────────────────────────────────────────


def _is_configured() -> bool:
    return bool(PARSE_APP_ID and PARSE_MASTER_KEY and PARSE_SERVER_URL)


def _headers() -> Dict[str, str]:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key": PARSE_MASTER_KEY,
        "Content-Type": "application/json",
    }


def _extract_patient_id(folder: str) -> str:
    """Extrae el ID del paciente desde el nombre de carpeta HHMMSS_Paciente-{id}."""
    if "_Paciente-" in folder:
        return folder.split("_Paciente-")[-1]
    return folder


# ── POST / GET / DELETE genéricos a Parse ────────────────────────────────────


def _post(class_name: str, doc: Dict[str, Any]) -> Optional[str]:
    """POST a /classes/{class_name}. Devuelve objectId o None si falla."""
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


def _query(
    class_name: str,
    where: Optional[Dict[str, Any]] = None,
    limit: int = 100,
    order: str = "-createdAt",
) -> List[Dict[str, Any]]:
    """Consulta Parse y retorna la lista de docs."""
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
            logger.warning("Parse GET %s falló %d", class_name, resp.status_code)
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
    """Borra todos los docs que matchean `where`. Devuelve el conteo borrado."""
    if not _is_configured():
        return 0
    deleted = 0
    docs = _query(class_name, where=where, limit=1000)
    for d in docs:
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


# ── Persistencia: segmentación ───────────────────────────────────────────────


def save_segmentation(segmentation_response: Dict[str, Any]) -> Optional[str]:
    """Persiste un doc en SegmentacionCortical. Devuelve objectId o None."""
    if not _is_configured():
        return None
    doc = {
        "segmentation_id":      segmentation_response["segmentation_id"],
        "paciente_id":          _extract_patient_id(segmentation_response["folder"]),
        "fecha_reconstruccion": segmentation_response["date"],
        "carpeta_reconstruccion": segmentation_response["folder"],
        "algoritmo":            segmentation_response["algorithm"],
        "image_type":           segmentation_response["image_type"],
        "reference_te_us":      segmentation_response["reference_te_us"],
        "image_width":          segmentation_response["image_width"],
        "image_height":         segmentation_response["image_height"],
        "polygon_external":     [list(v) for v in segmentation_response["polygon_external"]],
        "polygon_internal":     [list(v) for v in segmentation_response["polygon_internal"]],
        "area_cortical_px":     segmentation_response["area_cortical_px"],
        "area_marrow_px":       segmentation_response["area_marrow_px"],
        "files": {
            "mask_cortical": segmentation_response["mask_cortical_url"],
            "mask_marrow":   segmentation_response["mask_marrow_url"],
            "preview":       segmentation_response["preview_url"],
        },
    }
    return _post(PARSE_CLASS_SEGMENTATION, doc)


# ── Persistencia: mapa T2 (Etapas 5 + 7) ─────────────────────────────────────


def save_t2_map(
    t2_map_id: str,
    metadata: Dict[str, Any],
    serie: Optional[str] = None,    # "water" | "fat" | None (total)
) -> Optional[str]:
    """Persiste un doc en MapasT2. Lee la metadata generada por el pipeline."""
    if not _is_configured():
        return None
    inp = metadata.get("input", {})
    params = metadata.get("params", {})
    refs = metadata.get("refs", {})
    stats = metadata.get("stats", {})

    folder = inp.get("folder", "")
    fuente = inp.get("fuente") or {}
    doc = {
        "t2_map_id":            t2_map_id,
        "paciente_id":          _extract_patient_id(folder),
        # El id con el que se cruzan análisis y fichas: la carpeta sin la hora de
        # adquisición (`TIBIA-YYYYMMDDHHMMSS`). `paciente_id` se mantiene por las
        # consultas ya existentes.
        "id_sujeto":            id_sujeto_de(folder),
        "fecha_reconstruccion": inp.get("date"),
        "carpeta_reconstruccion": folder,
        "algoritmo":            inp.get("algoritmo"),
        "modo":                 "no_separation" if serie is None else serie,
        "serie":                serie,
        "wf_separation_ref":    refs.get("wf_ref"),
        "segmentation_ref":     refs.get("segmentation_ref"),
        "modelo":               params.get("modelo"),
        "threshold_snr":        params.get("threshold_snr"),
        # Espacio de origen (Etapa 6). `fuente_formato` es lo que decide si dos
        # mapas se pueden comparar: PNG infla el T2 y NPY no.
        "fuente_formato":       fuente.get("formato"),
        "fuente_alineadas":     fuente.get("alineadas"),
        "decaimiento_intacto":  fuente.get("decaimiento_intacto"),
        # Series separadas (water/fat): reconstruidas por hmrGC con un R2*
        # compartido. None en el mapa total, que se ajusta sobre ecos medidos.
        "origen_serie":         fuente.get("origen"),
        "r2_compartido":        fuente.get("r2_compartido"),
        "n_pixels_fit":         stats.get("n_pixels_fitted"),
        "n_pixels_failed":      stats.get("n_pixels_failed"),
        "elapsed_s":            metadata.get("elapsed_s"),
        "files": {
            "t2_map":  f"/mapas-t2-files/{t2_map_id}/T2_map.npy",
            "t2_std":  f"/mapas-t2-files/{t2_map_id}/T2_std_map.npy",
            "r2":      f"/mapas-t2-files/{t2_map_id}/R2_map.npy",
            "mask":    f"/mapas-t2-files/{t2_map_id}/valid_mask.npy",
            "preview": f"/mapas-t2-files/{t2_map_id}/T2_map.png",
            "overlay": f"/mapas-t2-files/{t2_map_id}/T2_overlay.png",
        },
    }
    return _post(PARSE_CLASS_T2MAP, doc)


# ── Persistencia: WF separation ──────────────────────────────────────────────


def save_wf_separation(wf_id: str, metadata: Dict[str, Any]) -> Optional[str]:
    if not _is_configured():
        return None
    inp = metadata.get("input", {})
    params = metadata.get("params", {})
    folder = inp.get("folder", "")
    entrada = inp.get("entrada_hmrgc") or {}
    modelo = metadata.get("modelo_serie") or {}
    doc = {
        "wf_id":                wf_id,
        "paciente_id":          _extract_patient_id(folder),
        "id_sujeto":            id_sujeto_de(folder),
        "fecha_reconstruccion": inp.get("date"),
        "carpeta_reconstruccion": folder,
        "algoritmo":            inp.get("algoritmo"),
        "field_strength_T":     params.get("field_strength_T"),
        "center_freq_Hz":       params.get("center_freq_Hz"),
        "r2s_correction":       params.get("r2s_correction"),
        "segmentation_ref":     metadata.get("refs", {}).get("segmentation_ref"),
        "n_echoes":             metadata.get("stats", {}).get("n_echoes"),
        "elapsed_s":            metadata.get("elapsed_s"),
        # Qué entró a hmrGC y de qué nacen las series separadas.
        "entrada_hmrgc":        entrada.get("tipo"),
        "fase_preservada":      entrada.get("fase_preservada"),
        "serie_compleja_disponible": entrada.get("serie_compleja_disponible"),
        "r2_compartido":        modelo.get("r2_compartido"),
        "r2s_paso_rejilla_s_inv": (modelo.get("rejilla_r2s_hmrgc") or {}).get("r2s_paso_s_inv"),
        "files": {
            "water_complex":   f"/mapas-t2-files/{wf_id}/water_complex.npy",
            "fat_complex":     f"/mapas-t2-files/{wf_id}/fat_complex.npy",
            "df_hz":           f"/mapas-t2-files/{wf_id}/df_hz.npy",
            "r2s":             f"/mapas-t2-files/{wf_id}/R2s_s_inv.npy",
            "pdff":            f"/mapas-t2-files/{wf_id}/PDFF_percent.npy",
            "pdff_png":        f"/mapas-t2-files/{wf_id}/PDFF_percent.png",
            "collage":         f"/mapas-t2-files/{wf_id}/collage_wf.png",
            "collage_resumen": f"/mapas-t2-files/{wf_id}/collage_wf_resumen.txt",
        },
    }
    return _post(PARSE_CLASS_WF, doc)


# ── Consulta: historial ──────────────────────────────────────────────────────


def list_history(
    paciente_id: Optional[str] = None,
    limit: int = 200,
) -> List[Dict[str, Any]]:
    """
    Lista combinada de los 3 tipos (segmentación, WF, T2 maps) ordenados por
    createdAt descendente. Cada item lleva un campo `_kind`.

    - Si Parse está configurado: consulta las 3 colecciones y combina.
      Filtra docs HUÉRFANOS (sin carpeta en disco) para evitar 404 al descargar.
    - Si Parse NO está configurado: escanea `metadata.json` en MAPAS_T2_DIR
      como fallback — así el historial persistente está disponible sin Parse.
    """
    from app.core.storage import resolve_job_path, scan_disk_history

    if _is_configured():
        items: List[Dict[str, Any]] = []
        where = {"paciente_id": paciente_id} if paciente_id else None
        for cls, kind in (
            (PARSE_CLASS_SEGMENTATION, "segmentation"),
            (PARSE_CLASS_T2MAP, "t2_map"),
            (PARSE_CLASS_WF, "wf"),
        ):
            docs = _query(cls, where=where, limit=limit)
            for d in docs:
                # Filtrar huérfanos: docs cuyo job_id ya no existe en disco
                job_id = (
                    d.get("segmentation_id")
                    or d.get("t2_map_id")
                    or d.get("wf_id")
                )
                if not job_id:
                    continue
                job_dir = resolve_job_path(job_id)
                if job_dir is None:
                    logger.info(
                        "list_history: skipping orphan Parse doc %s (job_id=%s, "
                        "carpeta no existe en disco)",
                        d.get("objectId"), job_id,
                    )
                    continue
                # Anotar el `_disk_path` para que `_doc_to_item` construya
                # base_url consistente con scan_disk_history
                from app.core.config import MAPAS_T2_DIR
                from pathlib import Path
                try:
                    d["_disk_path"] = str(job_dir.relative_to(Path(MAPAS_T2_DIR)))
                except Exception:
                    pass
                d["_kind"] = kind
                items.append(d)
        items.sort(key=lambda d: d.get("createdAt") or "", reverse=True)
        return items[:limit]

    # Fallback sin Parse — escaneo de disco
    items = scan_disk_history()
    if paciente_id:
        items = [i for i in items if i.get("paciente_id") == paciente_id]
    return items[:limit]


def list_t2_maps_by_wf(wf_id: str) -> List[Dict[str, Any]]:
    """Lista los mapas T2 (water/fat) que referencian un wf_id dado."""
    return _query(PARSE_CLASS_T2MAP, where={"wf_separation_ref": wf_id}, limit=100)


def list_jobs_by_segmentation(seg_id: str) -> Dict[str, List[Dict[str, Any]]]:
    """Lista jobs (T2 maps + WF separations) que referencian un seg_id."""
    return {
        "t2_maps":  _query(PARSE_CLASS_T2MAP, where={"segmentation_ref": seg_id}, limit=100),
        "wf_separations": _query(PARSE_CLASS_WF, where={"segmentation_ref": seg_id}, limit=100),
    }


# ── Consulta: fichas de los sujetos de prueba ────────────────────────────────

#: Claves internas de Parse / mongo que no le dicen nada a quien lee una ficha.
_CLAVES_INTERNAS = {"objectId", "createdAt", "updatedAt", "ACL", "_id", "_created_at", "_updated_at"}


def _plano(v: Any) -> Any:
    """Las fechas de Parse vienen como `{"__type": "Date", "iso": …}`: se
    dejan como la fecha en texto, también dentro de objetos anidados."""
    if isinstance(v, dict):
        if v.get("__type") == "Date" and "iso" in v:
            return v["iso"]
        return {k: _plano(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plano(x) for x in v]
    return v


def listar_pacientes() -> List[Dict[str, Any]]:
    """
    Las fichas de `Paciente` —los sujetos de prueba— sin las claves internas de
    Parse, ordenadas por `codigo_estudio`. Lista vacía si Parse no está
    configurado.

    `codigo_estudio` (TIBIA-YYYYMMDDHHMMSS) es el id con el que se cruzan los
    análisis: coincide con la carpeta de reconstrucción sin la hora de adquisición.
    """
    return [
        {k: _plano(v) for k, v in d.items() if k not in _CLAVES_INTERNAS}
        for d in _query(PARSE_CLASS_PACIENTE, limit=1000, order="codigo_estudio")
    ]


# ── Borrado por id (cascade) ─────────────────────────────────────────────────


def delete_segmentation_doc(seg_id: str) -> int:
    return _delete_where(PARSE_CLASS_SEGMENTATION, where={"segmentation_id": seg_id})


def delete_t2_map_doc(t2_map_id: str) -> int:
    return _delete_where(PARSE_CLASS_T2MAP, where={"t2_map_id": t2_map_id})


def delete_wf_doc(wf_id: str) -> int:
    return _delete_where(PARSE_CLASS_WF, where={"wf_id": wf_id})


# ── Helper: leer metadata.json desde disco (fuente de verdad si Parse no está) ──


def load_metadata_json(job_id: str) -> Optional[Dict[str, Any]]:
    """Lee el `metadata.json` del job desde `MAPAS_T2_DIR/{job_id}/`."""
    p = Path(MAPAS_T2_DIR) / job_id / "metadata.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
