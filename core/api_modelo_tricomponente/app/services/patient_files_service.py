"""
Servicio CRUD de archivos adjuntos a pacientes (colección Parse `PacienteArchivo`).

Separado de la colección Paciente para evitar inflar el documento principal:
cada archivo subido es un doc independiente referenciando `paciente_id` y
`codigo_estudio`. El binario vive en disco; este servicio sólo maneja
metadatos.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import (
    ANALYSIS_DIR,
    API_PREFIX,
    PARSE_APP_ID,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
)
from app.schemas.patient_files import (
    EXTENSIONES_PERMITIDAS,
    PacienteArchivoListResponse,
    PacienteArchivoResponse,
)

logger = logging.getLogger(__name__)

PARSE_CLASS_ARCHIVO = "PacienteArchivo"
PATIENT_FILES_ROOT = Path(ANALYSIS_DIR) / "patient_files"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _headers() -> Dict[str, str]:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key":     PARSE_MASTER_KEY,
        "Content-Type":           "application/json",
    }


def _is_configured() -> bool:
    return bool(PARSE_APP_ID and PARSE_MASTER_KEY and PARSE_SERVER_URL)


def _base_url() -> str:
    return f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ARCHIVO}"


def _download_url(object_id: str) -> str:
    return f"{API_PREFIX}/registro/pacientes/archivos/{object_id}/download"


def _doc_to_response(doc: Dict[str, Any]) -> PacienteArchivoResponse:
    oid = doc.get("objectId", "")
    size = doc.get("size_bytes")
    return PacienteArchivoResponse(
        object_id=oid,
        paciente_id=doc.get("paciente_id", ""),
        codigo_estudio=doc.get("codigo_estudio", ""),
        grupo=doc.get("grupo", ""),
        categoria=doc.get("categoria", ""),
        tipo=doc.get("tipo", "upload"),
        nombre_original=doc.get("nombre_original", ""),
        storage_path=doc.get("storage_path") or None,
        external_url=doc.get("external_url") or None,
        extension=doc.get("extension") or None,
        mime_type=doc.get("mime_type") or None,
        size_bytes=int(size) if size is not None else None,
        download_url=_download_url(oid),
        created_at=doc.get("createdAt"),
    )


# ── Path sanitization ─────────────────────────────────────────────────────────

def _safe_component(value: str) -> str:
    """Sanitiza un componente de ruta — sin separadores, sin traversal."""
    cleaned = value.strip().replace("/", "_").replace("\\", "_")
    if ".." in cleaned or not cleaned:
        raise ValueError(f"Componente de ruta inválido: '{value}'")
    return cleaned


def resolve_storage_path(relative_path: str) -> Path:
    """
    Resuelve `relative_path` (almacenado en Parse) a una ruta absoluta dentro
    de PATIENT_FILES_ROOT. Previene traversal (..) comparando el resultado
    resuelto contra la raíz.
    """
    candidate = (PATIENT_FILES_ROOT / relative_path).resolve()
    root = PATIENT_FILES_ROOT.resolve()
    if root not in candidate.parents and candidate != root:
        raise ValueError(f"Ruta fuera de PATIENT_FILES_ROOT: {relative_path}")
    return candidate


# ── CRUD ──────────────────────────────────────────────────────────────────────

def save_file_metadata(
    paciente_id: str,
    codigo_estudio: str,
    grupo: str,
    categoria: str,
    nombre_original: str,
    storage_path: str,
    extension: str,
    mime_type: str,
    size_bytes: int,
) -> PacienteArchivoResponse:
    """Crea el documento PacienteArchivo (tipo='upload') en Parse con los metadatos del archivo."""
    doc = {
        "paciente_id":     paciente_id,
        "codigo_estudio":  codigo_estudio,
        "grupo":           grupo,
        "categoria":       categoria,
        "tipo":            "upload",
        "nombre_original": nombre_original,
        "storage_path":    storage_path,
        "extension":       extension.lower(),
        "mime_type":       mime_type,
        "size_bytes":      size_bytes,
    }

    if not _is_configured():
        logger.warning("Parse Server no configurado — metadatos de archivo no persistidos.")
        doc["objectId"] = "offline_" + nombre_original[:8]
        return _doc_to_response(doc)

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(_base_url(), headers=_headers(), json=doc)
        resp.raise_for_status()
        doc["objectId"] = resp.json()["objectId"]

    return _doc_to_response(doc)


def _extension_from_url(url: str) -> Optional[str]:
    """Deriva la extensión (minúsculas, sin punto) del path de la URL si está en la whitelist."""
    from urllib.parse import urlparse

    path = urlparse(url).path
    if "." not in path:
        return None
    ext = path.rsplit(".", 1)[-1].lower().strip()
    return ext if ext in EXTENSIONES_PERMITIDAS else None


def add_file_url(
    paciente_id: str,
    codigo_estudio: str,
    grupo: str,
    categoria: str,
    url: str,
    nombre: Optional[str] = None,
) -> PacienteArchivoResponse:
    """
    Registra un adjunto por enlace externo (tipo='url'). No descarga ni copia el
    binario: sólo guarda la metadata con `external_url`. Valida http(s)://.
    """
    clean_url = (url or "").strip()
    if not (clean_url.startswith("http://") or clean_url.startswith("https://")):
        raise ValueError("La URL debe comenzar con http:// o https://")

    nombre_original = (nombre or "").strip() or clean_url.rsplit("/", 1)[-1] or clean_url
    extension = _extension_from_url(clean_url)

    doc: Dict[str, Any] = {
        "paciente_id":     paciente_id,
        "codigo_estudio":  codigo_estudio,
        "grupo":           grupo,
        "categoria":       categoria,
        "tipo":            "url",
        "nombre_original": nombre_original,
        "external_url":    clean_url,
    }
    if extension:
        doc["extension"] = extension

    if not _is_configured():
        logger.warning("Parse Server no configurado — metadatos de URL no persistidos.")
        doc["objectId"] = "offline_url_" + nombre_original[:8]
        return _doc_to_response(doc)

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(_base_url(), headers=_headers(), json=doc)
        resp.raise_for_status()
        doc["objectId"] = resp.json()["objectId"]

    return _doc_to_response(doc)


def list_files(
    codigo_estudio: str,
    grupo: Optional[str] = None,
    categoria: Optional[str] = None,
    limit: int = 200,
) -> PacienteArchivoListResponse:
    """Lista archivos de un paciente (por código de estudio)."""
    if not _is_configured():
        return PacienteArchivoListResponse(total=0, archivos=[])

    where: Dict[str, Any] = {"codigo_estudio": codigo_estudio}
    if grupo:
        where["grupo"] = grupo
    if categoria:
        where["categoria"] = categoria

    params = {
        "where": json.dumps(where),
        "limit": limit,
        "order": "-createdAt",
        "count": 1,
    }

    with httpx.Client(timeout=30.0) as client:
        resp = client.get(_base_url(), headers=_headers(), params=params)
        resp.raise_for_status()
        data = resp.json()

    total    = data.get("count", 0)
    archivos = [_doc_to_response(r) for r in data.get("results", [])]
    return PacienteArchivoListResponse(total=total, archivos=archivos)


def get_file(object_id: str) -> Optional[PacienteArchivoResponse]:
    """Retorna los metadatos de un archivo por objectId."""
    if not _is_configured():
        return None
    url = f"{_base_url()}/{object_id}"
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(url, headers=_headers())
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
    return _doc_to_response(resp.json())


def delete_file(object_id: str) -> bool:
    """Elimina metadatos Parse + archivo físico en disco. True si existía y se eliminó."""
    meta = get_file(object_id)
    if meta is None:
        return False

    # 1. Borrar archivo físico (best-effort). Los adjuntos por URL no tocan disco.
    if meta.tipo != "url" and meta.storage_path:
        try:
            abs_path = resolve_storage_path(meta.storage_path)
            if abs_path.exists():
                abs_path.unlink()
        except Exception as exc:
            logger.warning("No se pudo borrar archivo físico %s: %s", meta.storage_path, exc)

    # 2. Borrar doc en Parse
    if _is_configured():
        url = f"{_base_url()}/{object_id}"
        with httpx.Client(timeout=30.0) as client:
            resp = client.delete(url, headers=_headers())
            if resp.status_code not in (200, 204, 404):
                resp.raise_for_status()
    return True


def build_relative_path(
    codigo_estudio: str,
    grupo: str,
    categoria: str,
    filename: str,
) -> str:
    """
    Construye la ruta relativa donde se guardará el archivo en disco
    (relativa a PATIENT_FILES_ROOT). Sanitiza cada componente.
    """
    parts = [
        _safe_component(codigo_estudio),
        _safe_component(grupo),
        _safe_component(categoria),
        _safe_component(filename),
    ]
    return "/".join(parts)
