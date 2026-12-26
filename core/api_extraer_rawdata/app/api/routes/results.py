"""
Endpoints de listado de extracciones completadas en /extracted.

GET /results
    → Lista las extracciones (resumen) escaneando /extracted/*/*/metadata.json.
GET /results/{date}/{extraction_id}
    → Detalle de una extracción (archivos generados + fallidos).
"""

from __future__ import annotations

import json
import os
from typing import List, Optional

from fastapi import APIRouter, HTTPException, status

from app.core.config import EXTRACTED_DIR
from app.schemas.extraction import ExtractedFile, ExtractionDetail, ExtractionSummary

router = APIRouter()


def _read_metadata(path: str) -> Optional[dict]:
    meta_file = os.path.join(path, "metadata.json")
    if not os.path.isfile(meta_file):
        return None
    try:
        with open(meta_file, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


@router.get(
    "/results",
    response_model=List[ExtractionSummary],
    summary="Listar extracciones completadas",
    description="Escanea /extracted y devuelve un resumen de cada extracción. Filtra por fecha (YYYY-MM-DD).",
)
async def list_results(date: Optional[str] = None) -> List[ExtractionSummary]:
    results: List[ExtractionSummary] = []

    if not os.path.isdir(EXTRACTED_DIR):
        return results

    for date_entry in sorted(os.scandir(EXTRACTED_DIR), key=lambda e: e.name, reverse=True):
        if not date_entry.is_dir():
            continue
        if date and date_entry.name != date:
            continue
        for extr_entry in sorted(os.scandir(date_entry.path), key=lambda e: e.name, reverse=True):
            if not extr_entry.is_dir():
                continue
            meta = _read_metadata(extr_entry.path)
            if not meta:
                continue
            results.append(ExtractionSummary(
                extraction_id=extr_entry.name,
                job_name=meta.get("job_name", ""),
                date=date_entry.name,
                created_at=meta.get("created_at", ""),
                n_extracted=meta.get("n_extracted", 0),
                output_path=meta.get("output_path", extr_entry.path),
            ))

    return results


@router.get(
    "/results/{date}/{extraction_id}",
    response_model=ExtractionDetail,
    summary="Detalle de una extracción",
    description="Devuelve los archivos .npy generados (y los .dat fallidos) de una extracción.",
)
async def get_result_detail(date: str, extraction_id: str) -> ExtractionDetail:
    path = os.path.join(EXTRACTED_DIR, date, extraction_id)
    meta = _read_metadata(path)
    if meta is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Extracción no encontrada: {date}/{extraction_id}",
        )

    files = [ExtractedFile(**f) for f in meta.get("files", [])]
    return ExtractionDetail(
        backend=meta.get("backend","twixtools"),
        extraction_id=extraction_id,
        job_name=meta.get("job_name", ""),
        date=date,
        created_at=meta.get("created_at", ""),
        output_path=meta.get("output_path", path),
        files=files,
        failed_files=meta.get("failed_files", []),
    )
