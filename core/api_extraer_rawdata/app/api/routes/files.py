"""
Endpoint de servicio de archivos extraídos.

GET /files/{date}/{extraction_id}/metadata
    → Devuelve el metadata.json de esa extracción.

GET /files/{date}/{extraction_id}/{filename}
    → Sirve un archivo .npy generado (descarga directa).

NOTA: en producción, los .npy también se sirven directamente por nginx vía
/rawdata-files/ (más eficiente para arrays grandes). Este endpoint existe como
fallback y para consumo programático.
"""

import json
import os
from typing import Dict

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse, JSONResponse

from app.core.config import EXTRACTED_DIR

router = APIRouter()

_CONTENT_TYPES: Dict[str, str] = {
    ".npy": "application/octet-stream",
    ".json": "application/json",
}


def _safe_path(base: str, *parts: str) -> str:
    """Construye una ruta absoluta y verifica que esté dentro de `base` (anti traversal)."""
    path = os.path.realpath(os.path.join(base, *parts))
    if not path.startswith(os.path.realpath(base)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ruta no válida.",
        )
    return path


def _get_content_type(filename: str) -> str:
    ext = os.path.splitext(filename)[1].lower()
    return _CONTENT_TYPES.get(ext, "application/octet-stream")


@router.get(
    "/files/{date}/{extraction_id}/metadata",
    summary="Metadatos de una extracción",
    description="Devuelve el metadata.json (estado, tiempos, archivos generados).",
)
async def get_metadata(date: str, extraction_id: str) -> JSONResponse:
    meta_path = _safe_path(EXTRACTED_DIR, date, extraction_id, "metadata.json")
    if not os.path.isfile(meta_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="metadata.json no encontrado para esta extracción.",
        )
    with open(meta_path, encoding="utf-8") as f:
        data = json.load(f)
    return JSONResponse(content=data)


@router.get(
    "/files/{date}/{extraction_id}/{filename}",
    summary="Servir archivo .npy extraído",
    description=(
        "Devuelve un archivo .npy generado por la extracción.\n\n"
        "- `date`: YYYY-MM-DD\n"
        "- `extraction_id`: ej. `143025_pac_11111111`\n"
        "- `filename`: nombre del .npy con extensión"
    ),
)
async def serve_file(date: str, extraction_id: str, filename: str) -> FileResponse:
    file_path = _safe_path(EXTRACTED_DIR, date, extraction_id, filename)
    if not os.path.isfile(file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Archivo no encontrado: {filename}",
        )
    return FileResponse(
        path=file_path,
        media_type=_get_content_type(filename),
        filename=filename,
    )
