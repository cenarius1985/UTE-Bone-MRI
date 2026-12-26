"""
Servicio de descubrimiento de reconstrucciones y pacientes.

Escanea RESULTS_DIR para encontrar reconstrucciones completadas.
Estructura esperada:
  RESULTS_DIR/
    YYYY-MM-DD/
      HHMMSS_Paciente-{id}/
        {algorithm}/png/{type}/*.png

Copiado/adaptado de `core/api_mapas_t2/app/services/patient_service.py`
(independencia de core). Diferencias:
  - Sin filtro por nº de TEs: la segmentación opera sobre UNA sola imagen, se
    listan todas las imágenes de la serie.
  - `ImageInfo.pixel_spacing_mm`: se lee del `*_metadata.json` (campo PixelSpacing)
    que la reconstrucción deja junto al PNG, si existe; null en caso contrario. Lo
    necesita la Etapa 11 para convertir grosor px → mm. Este core NO convierte
    DICOM — sólo consume los PNG ya producidos por api_reconstruccion_radial.
"""

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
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

# ── Caché del escaneo de reconstrucciones ─────────────────────────────────────
# RESULTS_DIR vive en un volumen Docker (en Windows cada stat atraviesa el
# file-sharing: el escaneo completo medía ~8 s con ~30 recons) y esta función
# se llama en cada carga de /admin/segmentacion. La lista sólo cambia cuando
# reconstruction-api —OTRO contenedor— escribe una recon nueva, así que no hay
# evento de invalidación posible: TTL (una recon recién creada por el OTRO
# contenedor tarda ≥60 s en verse; frente a eso, los jobs de reconstrucción
# tardan HORAS, nadie llega a segmentar en menos de un minuto).
_RECON_CACHE_TTL_S = 60.0
_recon_cache: dict = {"ts": 0.0, "data": None}


def invalidate_recon_cache() -> None:
    """Fuerza re-escaneo en la próxima llamada."""
    _recon_cache["data"] = None
    _recon_cache["ts"] = 0.0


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


def _parse_pixel_spacing(raw) -> Optional[List[float]]:
    """
    Convierte el valor `PixelSpacing` del DICOM (guardado como string, p.ej.
    "[0.78125, 0.78125]" o "0.78125\\0.78125") en [sx, sy] floats. None si no
    se puede parsear.
    """
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        try:
            return [float(raw[0]), float(raw[1])]
        except (TypeError, ValueError):
            return None
    s = str(raw).strip().strip("[]")
    # pydicom MultiValue puede serializarse con "\\" o ", " como separador
    parts = re.split(r"[,\\]\s*", s)
    nums = []
    for p in parts:
        p = p.strip().strip("'\"")
        try:
            nums.append(float(p))
        except ValueError:
            continue
    if len(nums) >= 2:
        return [nums[0], nums[1]]
    if len(nums) == 1:
        return [nums[0], nums[0]]  # isotrópico
    return None


def _read_pixel_spacing_mm(png_path: Path) -> Optional[List[float]]:
    """
    Busca un `{stem}_metadata.json` hermano del PNG y extrae PixelSpacing.
    Devuelve [sx, sy] en mm/px, o None si no hay metadata o no contiene el campo.
    """
    meta_path = png_path.with_name(f"{png_path.stem}_metadata.json")
    if not meta_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    dicom_meta = meta.get("dicom_metadata", {}) if isinstance(meta, dict) else {}
    return _parse_pixel_spacing(dicom_meta.get("PixelSpacing"))


def list_reconstructions() -> List[ReconstructionInfo]:
    """Escanea RESULTS_DIR y retorna todas las reconstrucciones disponibles.

    Con caché TTL (`_RECON_CACHE_TTL_S`): ver nota del módulo. Devuelve copia
    de la lista para que los filtrados de los callers no muten la caché.
    """
    cached = _recon_cache["data"]
    if cached is not None and time.monotonic() - _recon_cache["ts"] < _RECON_CACHE_TTL_S:
        return list(cached)

    recs = _scan_reconstructions_disk()
    _recon_cache["data"] = recs
    _recon_cache["ts"] = time.monotonic()
    return list(recs)


def _scan_folder(date_str: str, folder_dir: Path) -> Optional[ReconstructionInfo]:
    """Escanea UNA carpeta de reconstrucción (unidad de paralelización)."""
    folder_name = folder_dir.name
    algorithms = _scan_algorithms(folder_dir, date_str, folder_name)
    if not algorithms:
        return None
    return ReconstructionInfo(
        date=date_str,
        folder=folder_name,
        patient_id=_extract_patient_id(folder_name),
        algorithms=algorithms,
        total_images=sum(a.image_count for a in algorithms),
        created_at=_estimate_created_at(date_str, folder_name),
    )


def _scan_reconstructions_disk() -> List[ReconstructionInfo]:
    base = Path(RESULTS_DIR)
    if not base.exists():
        return []

    carpetas: List[tuple] = []
    for date_dir in sorted(base.iterdir(), reverse=True):
        if not date_dir.is_dir():
            continue
        date_str = date_dir.name
        # Validar formato YYYY-MM-DD
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
            continue

        for folder_dir in sorted(date_dir.iterdir(), reverse=True):
            if folder_dir.is_dir():
                carpetas.append((date_str, folder_dir))

    # Escaneo I/O puro sobre el volumen: en paralelo baja de ~8 s a ~2 s.
    # ex.map preserva el orden (fecha/carpeta desc), igual que el bucle serial.
    with ThreadPoolExecutor(max_workers=8) as ex:
        resultados = list(ex.map(lambda par: _scan_folder(*par), carpetas))
    return [r for r in resultados if r is not None]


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
            pixel_spacing_mm=_read_pixel_spacing_mm(png),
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
