"""
Endpoints de consulta de resultados.

GET /results                          → fechas disponibles en /results
GET /results/{date}                   → reconstrucciones de ese día
GET /results/{date}/{reconstruction_id} → árbol completo de archivos
"""

import json
import os
from typing import List

from fastapi import APIRouter, HTTPException, status

from app.core.config import RESULTS_DIR
from app.schemas.reconstruction import (
    AlgorithmFiles,
    FileTree,
    ReconstructionDetail,
    ReconstructionSummary,
)

router = APIRouter()

# Algoritmos y formatos que produce guardar.py (radial) + el módulo
# cartesiano (fft: sólo magnitude en png/dcm, magnitude+complex en numpy).
from app.core.config import AVAILABLE_ALGORITHMS as _ALGORITHMS
_FORMATS = ("png", "numpy", "dcm")
_TYPES = {
    "png":   ("magnitude", "phase", "real"),
    "numpy": ("magnitude", "phase", "real", "imaginary", "complex"),
    "dcm":   ("magnitude", "phase", "real"),
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _safe_join(base: str, *parts: str) -> str:
    """
    Une partes a base y verifica que la ruta resultante esté
    dentro de base (previene directory traversal).
    """
    path = os.path.realpath(os.path.join(base, *parts))
    if not path.startswith(os.path.realpath(base)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ruta no válida.",
        )
    return path


def _read_metadata(reconstruction_path: str) -> dict:
    meta_file = os.path.join(reconstruction_path, "metadata.json")
    if not os.path.exists(meta_file):
        return {}
    try:
        with open(meta_file, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _build_file_tree(reconstruction_path: str) -> dict:
    """
    Recorre la estructura de directorios y devuelve el árbol de archivos
    indexado por algoritmo → formato → tipo → lista de nombres.
    """
    tree: dict = {}
    for algo in _ALGORITHMS:
        algo_dir = os.path.join(reconstruction_path, algo)
        if not os.path.isdir(algo_dir):
            continue
        algo_files: dict = {}
        for fmt in _FORMATS:
            fmt_dir = os.path.join(algo_dir, fmt)
            if not os.path.isdir(fmt_dir):
                continue
            fmt_files: dict = {}
            for typ in _TYPES.get(fmt, ()):
                typ_dir = os.path.join(fmt_dir, typ)
                if not os.path.isdir(typ_dir):
                    continue
                files = sorted(
                    f for f in os.listdir(typ_dir)
                    if not f.startswith(".") and f.lower().endswith({"png": ".png", "numpy": ".npy", "dcm": ".dcm"}[fmt])
                )
                if files:
                    # 'complex' es palabra reservada en el modelo (campo
                    # complex_ con alias "complex"); en pydantic v2 el ALIAS
                    # es el nombre de entrada aceptado — usar el nombre del
                    # campo complex_ deja el valor en None silenciosamente.
                    key = "complex" if typ == "complex" else typ
                    fmt_files[key] = files
            if fmt_files:
                algo_files[fmt] = FileTree(**fmt_files)
        if algo_files:
            tree[algo] = AlgorithmFiles(**algo_files)
    return tree


def _reconstruction_summary(date: str, folder_name: str) -> ReconstructionSummary:
    path = _safe_join(RESULTS_DIR, date, folder_name)
    meta = _read_metadata(path)
    return ReconstructionSummary(
        reconstruction_id=folder_name,
        job_name=meta.get("job_name", folder_name),
        date=date,
        created_at=meta.get("created_at", ""),
        algorithms_completed=meta.get("algorithms_completed", []),
        output_path=path,
    )


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get(
    "/results",
    response_model=List[str],
    summary="Fechas con resultados disponibles",
    description="Lista las fechas (YYYY-MM-DD, timezone Chile) que tienen resultados.",
)
async def list_result_dates() -> List[str]:
    if not os.path.isdir(RESULTS_DIR):
        return []
    dates = sorted(
        d for d in os.listdir(RESULTS_DIR)
        if os.path.isdir(os.path.join(RESULTS_DIR, d))
        and len(d) == 10  # YYYY-MM-DD
    )
    return dates


@router.get(
    "/results/{date}",
    response_model=List[ReconstructionSummary],
    summary="Reconstrucciones de un día",
    description="Lista todas las reconstrucciones completadas (o en curso) de la fecha dada.",
)
async def list_results_by_date(date: str) -> List[ReconstructionSummary]:
    date_dir = _safe_join(RESULTS_DIR, date)
    if not os.path.isdir(date_dir):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No hay resultados para la fecha '{date}'.",
        )
    folders = sorted(
        f for f in os.listdir(date_dir)
        if os.path.isdir(os.path.join(date_dir, f))
    )
    return [_reconstruction_summary(date, f) for f in folders]


@router.get(
    "/results/{date}/{reconstruction_id}",
    response_model=ReconstructionDetail,
    summary="Detalle completo de una reconstrucción",
    description=(
        "Devuelve el árbol completo de archivos generados, "
        "organizado por algoritmo → formato → tipo. "
        "Usa los nombres de archivo con GET /files/... para obtenerlos."
    ),
)
async def get_reconstruction_detail(
    date: str, reconstruction_id: str
) -> ReconstructionDetail:
    path = _safe_join(RESULTS_DIR, date, reconstruction_id)
    if not os.path.isdir(path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Reconstrucción '{reconstruction_id}' no encontrada para la fecha '{date}'.",
        )
    meta = _read_metadata(path)
    tree = _build_file_tree(path)
    return ReconstructionDetail(
        reconstruction_id=reconstruction_id,
        job_name=meta.get("job_name", reconstruction_id),
        date=date,
        created_at=meta.get("created_at", ""),
        algorithms_completed=meta.get("algorithms_completed", []),
        output_path=path,
        files=tree,
        parametros_usados=meta.get("parametros_usados") or {},
        reconstruction=meta.get("reconstruction") or meta.get("serie") or {},
    )
