"""
Servicio de descubrimiento de reconstrucciones y pacientes.

Escanea RESULTS_DIR para encontrar reconstrucciones completadas.
Estructura esperada:
  RESULTS_DIR/
    YYYY-MM-DD/
      HHMMSS_Paciente-{id}/
        {algorithm}/png/{type}/*.png
"""

import re
from pathlib import Path
from typing import List, Optional

import cv2

from app.core.config import RESULTS_DIR, VALID_ALGORITHMS, VALID_IMAGE_TYPES, API_PREFIX
from app.schemas.patient import (
    AlgorithmInfo,
    ImageDimensions,
    ImageInfo,
    ReconstructionInfo,
)


_PATIENT_RE = re.compile(r"^(\d{6})_Paciente-(\w+)$")
_TE_RE = re.compile(r"TE(\d+(?:\.\d+)?)us", re.IGNORECASE)


def _extract_patient_id(folder_name: str) -> str:
    m = _PATIENT_RE.match(folder_name)
    return m.group(2) if m else folder_name


def _extract_te_us(filename: str) -> Optional[float]:
    m = _TE_RE.search(filename)
    return float(m.group(1)) if m else None


def _estimate_created_at(date_str: str, folder_name: str) -> str:
    """Estima timestamp desde el nombre del folder HHMMSS_..."""
    time_part = folder_name.split("_")[0]  # "095252"
    if len(time_part) == 6 and time_part.isdigit():
        h, m, s = time_part[:2], time_part[2:4], time_part[4:6]
        return f"{date_str}T{h}:{m}:{s}-03:00"
    return f"{date_str}T00:00:00-03:00"


def _read_image_dimensions(png_path: Path):
    """Lee width/height de un PNG sin modificarlo."""
    img = cv2.imread(str(png_path), cv2.IMREAD_UNCHANGED)
    if img is None:
        return 0, 0
    h, w = img.shape[:2]
    return w, h


def list_reconstructions() -> List[ReconstructionInfo]:
    """Escanea RESULTS_DIR y retorna todas las reconstrucciones disponibles."""
    base = Path(RESULTS_DIR)
    if not base.exists():
        return []

    reconstructions = []

    for date_dir in sorted(base.iterdir(), reverse=True):
        if not date_dir.is_dir():
            continue
        date_str = date_dir.name
        # Validar formato YYYY-MM-DD
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
            continue

        for folder_dir in sorted(date_dir.iterdir(), reverse=True):
            if not folder_dir.is_dir():
                continue
            folder_name = folder_dir.name
            patient_id = _extract_patient_id(folder_name)

            algorithms = _scan_algorithms(folder_dir, date_str, folder_name)
            if not algorithms:
                continue

            total = sum(a.image_count for a in algorithms)
            reconstructions.append(ReconstructionInfo(
                date=date_str,
                folder=folder_name,
                patient_id=patient_id,
                algorithms=algorithms,
                total_images=total,
                created_at=_estimate_created_at(date_str, folder_name),
            ))

    return reconstructions


def _scan_algorithms(folder_dir: Path, date_str: str, folder_name: str) -> List[AlgorithmInfo]:
    """Escanea los subdirectorios de algoritmos dentro de una carpeta de reconstrucción."""
    result = []
    for algo_dir in folder_dir.iterdir():
        if not algo_dir.is_dir():
            continue
        algo_name = algo_dir.name.lower()
        if algo_name not in VALID_ALGORITHMS:
            continue

        png_root = algo_dir / "png"
        if not png_root.exists():
            continue

        image_types = []
        magnitude_count = 0

        for type_dir in sorted(png_root.iterdir()):
            if not type_dir.is_dir():
                continue
            type_name = type_dir.name.lower()
            if type_name not in VALID_IMAGE_TYPES:
                continue
            pngs = list(type_dir.glob("*.png")) + list(type_dir.glob("*.PNG"))
            if pngs:
                image_types.append(type_name)
                if type_name == "magnitude":
                    magnitude_count = len(pngs)

        if image_types:
            result.append(AlgorithmInfo(
                name=algo_name,
                image_types=sorted(image_types),
                image_count=magnitude_count,
            ))
    return result


def available_algorithms(date: str, folder: str) -> List[AlgorithmInfo]:
    """Helper público: algoritmos con imágenes bajo RESULTS_DIR/{date}/{folder}.

    El mismo criterio con que /reconstructions lista carpetas (_scan_algorithms);
    expuesto para que la validación del lote multi-recon (POST /analysis/batch)
    no replique lógica ni toque el helper privado.
    """
    base = Path(RESULTS_DIR) / date / folder
    if not base.is_dir():
        return []
    return _scan_algorithms(base, date, folder)


def list_images(
    date: str,
    folder: str,
    algorithm: str,
    image_type: str = "magnitude",
) -> List[ImageInfo]:
    """Lista los PNGs de una reconstrucción/algoritmo/tipo específico."""
    png_dir = Path(RESULTS_DIR) / date / folder / algorithm / "png" / image_type
    if not png_dir.exists():
        return []

    pngs = sorted(
        list(png_dir.glob("*.png")) + list(png_dir.glob("*.PNG")),
        key=lambda p: (_extract_te_us(p.name) or 0, p.name),
    )

    images = []
    for png in pngs:
        w, h = _read_image_dimensions(png)
        te = _extract_te_us(png.name)
        images.append(ImageInfo(
            filename=png.name,
            te_us=te,
            width=w,
            height=h,
            size_bytes=png.stat().st_size,
            download_url=f"/resultados/{date}/{folder}/{algorithm}/png/{image_type}/{png.name}",
            api_url=f"{API_PREFIX}/images/{date}/{folder}/{algorithm}/{image_type}/{png.name}",
        ))
    return images


def get_image_dimensions(
    date: str,
    folder: str,
    algorithm: str,
    image_type: str = "magnitude",
) -> Optional[ImageDimensions]:
    """Retorna las dimensiones de la primera imagen de la serie."""
    png_dir = Path(RESULTS_DIR) / date / folder / algorithm / "png" / image_type
    if not png_dir.exists():
        return None

    pngs = sorted(list(png_dir.glob("*.png")) + list(png_dir.glob("*.PNG")))
    if not pngs:
        return None

    w, h = _read_image_dimensions(pngs[0])
    return ImageDimensions(
        width=w,
        height=h,
        count=len(pngs),
        algorithm=algorithm,
        image_type=image_type,
    )
