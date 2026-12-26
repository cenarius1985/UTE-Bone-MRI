"""
input_resolver — punto de convergencia ÚNICO de la fuente de imagen.

Etapa 6 de la 3ª actualización (fuente DICOM). Ver runbook
docs/runbooks/contexto-segmentacion-fuente-dicom-t1-localizer.md.

El protocolo de segmentación (metaheurístico y manual) es agnóstico a la fuente: sólo
necesita una imagen 2D 16-bit (coords 1:1) y, opcionalmente, un pixel_spacing. Hasta
ahora la imagen salía siempre de la reconstrucción UTE (`get_image_path`). Este resolver
generaliza ESE único punto para soportar también la fuente DICOM (job `src_`), SIN tocar
la lógica de segmentación aguas abajo:

  - source_type="reconstruction" → comportamiento idéntico al actual (UTE).
  - source_type="dicom"          → lee la imagen preparada del job src_ (corte materializado).

Ambas devuelven un `ResolvedInput` con: ruta de la imagen, (date, folder) para
`build_job_path`, sujeto_id, pixel_spacing y el bloque `input` para metadata.json.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from app.core.config import DICOM_GROUP, SEGMENTACION_DIR
from app.services.image_service import (
    ImageNotFoundError,
    InvalidPathError,
    get_image_path,
)


class InputResolveError(Exception):
    """No se pudo resolver la imagen de entrada (fuente inválida o inexistente)."""


@dataclass
class ResolvedInput:
    image_path: Path
    job_parent: Tuple[str, str]          # (date, folder) → build_job_path(job_id, *job_parent)
    sujeto_id: str
    source_type: str                     # "reconstruction" | "dicom"
    input_meta: dict                     # bloque para metadata.json["input"]
    pixel_spacing_mm: Optional[List[float]] = None
    pixel_spacing_source: str = "none"   # "dicom_header" | "none" | "fov_nx_manual"
    src_id: Optional[str] = None


def _resolve_reconstruction(
    date: Optional[str],
    folder: Optional[str],
    algorithm: Optional[str],
    image_type: str,
    filename: Optional[str],
) -> ResolvedInput:
    try:
        path = get_image_path(date, folder, algorithm, image_type, filename)
    except (InvalidPathError, ImageNotFoundError) as exc:
        raise InputResolveError(str(exc)) from exc
    sujeto_id = (
        folder.split("_Paciente-")[-1] if folder and "_Paciente-" in folder else (folder or "")
    )
    return ResolvedInput(
        image_path=path,
        job_parent=(date, folder),
        sujeto_id=sujeto_id,
        source_type="reconstruction",
        input_meta={
            "source_type": "reconstruction",
            "date": date,
            "folder": folder,
            "algoritmo": algorithm,
            "image_type": image_type,
            "filename": filename,
        },
    )


def _src_dir(src_id: str) -> Path:
    return Path(SEGMENTACION_DIR) / DICOM_GROUP / src_id


def _resolve_dicom(src_id: Optional[str]) -> ResolvedInput:
    if not src_id:
        raise InputResolveError("source_type='dicom' requiere src_id.")
    job_dir = _src_dir(src_id)
    meta_path = job_dir / "metadata.json"
    img_path = job_dir / "image.png"
    if not meta_path.is_file() or not img_path.is_file():
        raise InputResolveError(f"Imagen DICOM preparada no encontrada: {src_id}")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise InputResolveError(f"metadata.json de {src_id} ilegible: {exc}") from exc

    source = meta.get("source", {}) or {}
    corte = meta.get("corte") or {}
    sujeto_id = source.get("codigo_estudio") or src_id
    return ResolvedInput(
        image_path=img_path,
        job_parent=(DICOM_GROUP, src_id),
        sujeto_id=sujeto_id,
        source_type="dicom",
        pixel_spacing_mm=meta.get("pixel_spacing_mm"),
        pixel_spacing_source=meta.get("pixel_spacing_source", "none"),
        src_id=src_id,
        input_meta={
            "source_type": "dicom",
            # Campos compat con el shape de reconstrucción (date/folder/...) para que el
            # historial y Parse no necesiten ramas especiales:
            "date": DICOM_GROUP,
            "folder": src_id,
            "algoritmo": None,
            "image_type": "dicom",
            "filename": source.get("nombre_original"),
            # Procedencia DICOM completa (trazabilidad — Etapa 10):
            "dicom": {
                "src_id": src_id,
                "file_id": source.get("file_id"),
                "codigo_estudio": source.get("codigo_estudio"),
                "paciente_id": source.get("paciente_id"),
                "modality": source.get("modality"),
                "es_3d": source.get("es_3d"),
                "eje": corte.get("eje"),
                "indice": corte.get("indice"),
            },
        },
    )


def resolve_input(
    source_type: str,
    *,
    src_id: Optional[str] = None,
    date: Optional[str] = None,
    folder: Optional[str] = None,
    algorithm: Optional[str] = None,
    image_type: str = "magnitude",
    filename: Optional[str] = None,
) -> ResolvedInput:
    """Resuelve la imagen de entrada según la fuente. Lanza InputResolveError si no existe."""
    if source_type == "dicom":
        return _resolve_dicom(src_id)
    return _resolve_reconstruction(date, folder, algorithm, image_type, filename)


def resolve_image_path_from_meta(input_meta: Optional[dict]) -> Optional[Path]:
    """Ruta de la imagen original desde el bloque `input` de un metadata.json ya escrito.

    Source-aware (reconstrucción o DICOM). Lo usan mask_service/thickness_service para
    el overlay anatómico y el grosor. Retorna None si no se puede resolver (mismo
    comportamiento tolerante que tenían con get_image_path). Compatible con jobs viejos
    sin `source_type` → se trata como reconstrucción.
    """
    inp = input_meta or {}
    try:
        if inp.get("source_type") == "dicom":
            src_id = inp.get("folder") or (inp.get("dicom") or {}).get("src_id")
            return _resolve_dicom(src_id).image_path
        return _resolve_reconstruction(
            inp.get("date"),
            inp.get("folder"),
            inp.get("algoritmo"),
            inp.get("image_type", "magnitude"),
            inp.get("filename"),
        ).image_path
    except InputResolveError:
        return None
