"""
Endpoint de servicio de archivos.

GET /files/{date}/{reconstruction_id}/{algorithm}/{format}/{type}/{filename}
    → Sirve el archivo con el Content-Type correcto.

GET /files/{date}/{reconstruction_id}/metadata
    → Devuelve el metadata.json de esa reconstrucción.

Diseñado para ser consumido directamente desde Next.js:
  - PNG → <Image src="/api/reconstruct/api/v1/files/..." />
  - NPY / DICOM → descarga directa
  - metadata → fetch JSON
"""

import json
import os
from typing import Dict

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse, JSONResponse

from app.core.config import RESULTS_DIR

router = APIRouter()

# ── Content-Types por extensión ───────────────────────────────────────────────
_CONTENT_TYPES: Dict[str, str] = {
    ".png":  "image/png",
    ".npy":  "application/octet-stream",
    ".dcm":  "application/dicom",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pdf":  "application/pdf",
    ".json": "application/json",
    ".npz":  "application/octet-stream",
}


def _safe_path(base: str, *parts: str) -> str:
    """
    Construye una ruta absoluta y verifica que esté dentro de `base`.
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


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get(
    "/files/{date}/{reconstruction_id}/metadata",
    summary="Metadatos de una reconstrucción",
    description="Devuelve el metadata.json de la reconstrucción (estado, tiempos, parámetros).",
)
async def get_metadata(date: str, reconstruction_id: str) -> JSONResponse:
    meta_path = _safe_path(RESULTS_DIR, date, reconstruction_id, "metadata.json")
    if not os.path.isfile(meta_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="metadata.json no encontrado para esta reconstrucción.",
        )
    with open(meta_path, encoding="utf-8") as f:
        data = json.load(f)
    return JSONResponse(content=data)


@router.get(
    "/files/{date}/{reconstruction_id}/{algorithm}/{fmt}/{data_type}/{filename}",
    summary="Servir archivo de resultado",
    description=(
        "Devuelve un archivo de resultado individual.\n\n"
        "**Parámetros de ruta:**\n"
        "- `date`: YYYY-MM-DD\n"
        "- `reconstruction_id`: ej. `143025_paciente_01`\n"
        "- `algorithm`: identificador de algoritmo devuelto por results\n"
        "- `fmt`: `png` | `numpy` | `dcm`\n"
        "- `data_type`: `magnitude` | `phase` | `real` | `imaginary` | `complex`\n"
        "- `filename`: nombre del archivo con extensión\n\n"
        "**Uso desde Next.js:**\n"
        "```\n"
        "<Image src='/api/reconstruct/api/v1/files/2026-03-22/"
        "143025_pac01/cs/png/magnitude/slice_001.png' />\n"
        "```"
    ),
)
async def serve_file(
    date: str,
    reconstruction_id: str,
    algorithm: str,
    fmt: str,
    data_type: str,
    filename: str,
) -> FileResponse:
    # Validaciones básicas de parámetros para fail-fast antes de tocar el FS
    from app.core.config import RESULT_ALGORITHMS as AVAILABLE_ALGORITHMS
    if algorithm not in AVAILABLE_ALGORITHMS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Algoritmo '{algorithm}' no válido. Use {AVAILABLE_ALGORITHMS}.",
        )
    if fmt not in ("png", "numpy", "dcm"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Formato '{fmt}' no válido. Use: png, numpy, dcm.",
        )
    valid_types = ("magnitude", "phase", "real", "imaginary", "complex")
    if data_type not in valid_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tipo de dato '{data_type}' no válido. Use: {valid_types}.",
        )

    file_path = _safe_path(
        RESULTS_DIR, date, reconstruction_id, algorithm, fmt, data_type, filename
    )

    if not os.path.isfile(file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Archivo no encontrado: {filename}",
        )

    content_type = _get_content_type(filename)
    return FileResponse(
        path=file_path,
        media_type=content_type,
        filename=filename,
    )


@router.get(
    "/files/{date}/{reconstruction_id}/metrics",
    summary="Descargar métricas Excel",
    description="Devuelve el archivo metrics_summary.xlsx generado por la reconstrucción.",
)
async def serve_metrics(date: str, reconstruction_id: str) -> FileResponse:
    file_path = _safe_path(
        RESULTS_DIR, date, reconstruction_id, "metrics_summary.xlsx"
    )
    if not os.path.isfile(file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="metrics_summary.xlsx no encontrado. La reconstrucción puede no haber terminado.",
        )
    return FileResponse(
        path=file_path,
        media_type=_CONTENT_TYPES[".xlsx"],
        filename=f"metrics_{reconstruction_id}.xlsx",
    )
