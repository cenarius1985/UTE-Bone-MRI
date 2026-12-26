"""
Endpoint de servicio de archivos de secuencias.

GET /files/{date}/{job_id}/{filename}
    → Sirve el archivo .seq o .npz con el Content-Type correcto.

GET /files/{date}/{job_id}/metadata
    → Devuelve el metadata.json del job.

Nota: los archivos grandes se recomiendan descargar directamente desde nginx
      usando la URL /secuencias/{date}/{job_id}/{filename} (sin pasar por FastAPI).
      Estos endpoints son útiles para el frontend cuando necesita control fino
      sobre los headers o validaciones de acceso.
"""

import json
import os
from typing import Dict

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse, JSONResponse

from app.core.config import SEQUENCES_DIR

router = APIRouter()

_CONTENT_TYPES: Dict[str, str] = {
    ".seq": "application/octet-stream",
    ".npz": "application/octet-stream",
    ".json": "application/json",
}


def _safe_path(base: str, *parts: str) -> str:
    """
    Construye ruta absoluta y verifica que esté dentro de `base`.
    Previene directory traversal.
    """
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
    "/files/{date}/{job_id}/metadata",
    summary="Metadatos de un job de generación",
    description="Devuelve el metadata.json del job (parámetros, archivos, tiempos).",
)
async def get_metadata(date: str, job_id: str) -> JSONResponse:
    meta_path = _safe_path(SEQUENCES_DIR, date, job_id, "metadata.json")
    if not os.path.isfile(meta_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="metadata.json no encontrado para este job.",
        )
    with open(meta_path, encoding="utf-8") as f:
        data = json.load(f)
    return JSONResponse(content=data)


@router.get(
    "/files/{date}/{job_id}/{filename}",
    summary="Descargar archivo de secuencia",
    description=(
        "Sirve un archivo `.seq` o `.npz` generado por un job.\n\n"
        "**Parámetros de ruta:**\n"
        "- `date`: YYYY-MM-DD\n"
        "- `job_id`: identificador del job (ej. `20260323_143025_a1b2c3`)\n"
        "- `filename`: nombre del archivo con extensión (`.seq` o `.npz`)\n\n"
        "**Alternativa recomendada para archivos grandes:**\n"
        "Usar la URL nginx directa: `/secuencias/{date}/{job_id}/{filename}`"
    ),
)
async def serve_file(date: str, job_id: str, filename: str) -> FileResponse:
    ext = os.path.splitext(filename)[1].lower()
    if ext not in (".seq", ".npz"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Extensión '{ext}' no válida. Use: .seq, .npz",
        )

    file_path = _safe_path(SEQUENCES_DIR, date, job_id, filename)

    if not os.path.isfile(file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Archivo '{filename}' no encontrado.",
        )

    return FileResponse(
        path=file_path,
        media_type=_get_content_type(filename),
        filename=filename,
    )
