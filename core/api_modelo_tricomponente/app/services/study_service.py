"""
Servicio para el registro de estudios en Parse y despacho a reconstruction-api.

Flujo:
  1. create_estudio() → guarda Estudio en Parse (estado: pendiente)
  2. dispatch_reconstruction() → llama a reconstruction-api con el input_path
  3. Actualiza job_id en Parse
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import (
    PARSE_APP_ID, PARSE_MASTER_KEY, PARSE_SERVER_URL,
    RECONSTRUCTION_API_URL, TIMEZONE,
)
from app.schemas.study import EstadoEstudio, EstudioCreate, EstudioListResponse, EstudioResponse

PARSE_CLASS_ESTUDIO = "Estudio"
logger = logging.getLogger(__name__)


def _headers() -> Dict[str, str]:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key":     PARSE_MASTER_KEY,
        "Content-Type":           "application/json",
    }


def _is_configured() -> bool:
    return bool(PARSE_APP_ID and PARSE_MASTER_KEY and PARSE_SERVER_URL)


def _base_url() -> str:
    return f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ESTUDIO}"


def _doc_to_response(doc: Dict[str, Any]) -> EstudioResponse:
    return EstudioResponse(
        object_id=doc.get("objectId", ""),
        codigo_estudio=doc.get("codigo_estudio", ""),
        paciente_id=doc.get("paciente_id", ""),
        fecha_carga=doc.get("fecha_carga", ""),
        archivos_dat=doc.get("archivos_dat", []),
        archivo_npz=doc.get("archivo_npz", ""),
        estado=doc.get("estado", EstadoEstudio.PENDIENTE),
        job_id_reconstruccion=doc.get("job_id_reconstruccion"),
        ruta_relativa=doc.get("ruta_relativa", ""),
        error_msg=doc.get("error_msg"),
        created_at=doc.get("createdAt"),
    )


def create_estudio(data: EstudioCreate) -> EstudioResponse:
    """Crea un Estudio en Parse y despacha la reconstruccion."""
    now = datetime.now(tz=TIMEZONE).isoformat()
    doc: Dict[str, Any] = {
        "codigo_estudio": data.codigo_estudio,
        "paciente_id":    data.paciente_id,
        "fecha_carga":    now,
        "archivos_dat":   data.archivos_dat,
        "archivo_npz":    data.archivo_npz,
        "ruta_relativa":  data.ruta_relativa,
        "estado":         EstadoEstudio.PENDIENTE.value,
    }

    object_id = ""
    if _is_configured():
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(_base_url(), headers=_headers(), json=doc)
            resp.raise_for_status()
            object_id = resp.json()["objectId"]
        logger.info("Estudio %s creado en Parse: objectId=%s", data.codigo_estudio, object_id)
    else:
        object_id = "offline_" + data.codigo_estudio[:8]
        logger.warning("Parse no configurado — Estudio no persistido.")

    # Despachar reconstruccion si la API esta disponible
    job_id: Optional[str] = None
    if RECONSTRUCTION_API_URL:
        job_id = _dispatch_reconstruction(data.ruta_relativa, data.codigo_estudio)
        if job_id and _is_configured() and object_id:
            _update_estudio(object_id, {
                "estado": EstadoEstudio.RECONSTRUYENDO.value,
                "job_id_reconstruccion": job_id,
            })

    doc["objectId"] = object_id
    doc["job_id_reconstruccion"] = job_id
    doc["estado"] = EstadoEstudio.RECONSTRUYENDO.value if job_id else EstadoEstudio.PENDIENTE.value
    return _doc_to_response(doc)


def _dispatch_reconstruction(input_path: str, job_name: str) -> Optional[str]:
    """Llama a reconstruction-api para lanzar la reconstruccion."""
    url = f"{RECONSTRUCTION_API_URL}/api/v1/reconstruct"
    payload = {"input_path": input_path, "job_name": job_name, "algorithms": ["cs", "sense", "rss"]}
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            job_id = resp.json().get("job_id")
            logger.info("Reconstruccion despachada: input=%s job_id=%s", input_path, job_id)
            return job_id
    except Exception as exc:
        logger.warning("No se pudo despachar reconstruccion para '%s': %s", input_path, exc)
        return None


def _update_estudio(object_id: str, fields: Dict[str, Any]) -> None:
    url = f"{_base_url()}/{object_id}"
    try:
        with httpx.Client(timeout=10.0) as client:
            client.put(url, headers=_headers(), json=fields)
    except Exception as exc:
        logger.warning("No se pudo actualizar Estudio %s: %s", object_id, exc)


def list_estudios(paciente_id: Optional[str] = None, limit: int = 50) -> EstudioListResponse:
    if not _is_configured():
        return EstudioListResponse(total=0, estudios=[])
    import json
    params: Dict[str, Any] = {"limit": limit, "order": "-createdAt", "count": 1}
    if paciente_id:
        params["where"] = json.dumps({"paciente_id": paciente_id})
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(_base_url(), headers=_headers(), params=params)
        resp.raise_for_status()
        data = resp.json()
    return EstudioListResponse(
        total=data.get("count", 0),
        estudios=[_doc_to_response(r) for r in data.get("results", [])],
    )
