"""
Servicio nuevo (Etapa 2): inspección de elegibilidad T2 de una serie multi-TE.

Lee el primer PNG con PIL para detectar bit-depth (modo `I;16` = 16-bit).
Extrae los TEs (µs) de los nombres de archivo. Aplica las dos validaciones
documentadas para mapas T2:
  - bit_depth ≥ 16
  - te_count ≥ 4 (TEs distintos)

NO se modifica la imagen. Sólo se lee `Image.open(path).mode` (operación O(1)
que no decodifica los píxeles).
"""

from pathlib import Path
from typing import List

from PIL import Image

from app.core.config import RESULTS_DIR
from app.schemas.patient_t2 import (
    T2_MIN_BIT_DEPTH,
    T2_MIN_ECHO_COUNT,
    T2SeriesInfo,
    T2SeriesValidation,
)
from app.services.patient_service import (
    _PATIENT_RE,
    _extract_te_us,
    _read_image_dimensions,
)


# Pillow mode → bit-depth por canal del primer plano (uint).
_BIT_DEPTH_BY_MODE = {
    "1":    1,
    "L":    8,
    "P":    8,
    "RGB":  8,
    "RGBA": 8,
    "I;16": 16,
    "I":    32,   # int32
    "F":    32,   # float32
}


def _detect_bit_depth(path: Path) -> tuple[int, str]:
    """
    Retorna (bit_depth, image_mode) usando PIL. NO decodifica los píxeles
    (Image.open es lazy hasta que se accede a `load()` o se itera).
    """
    with Image.open(str(path)) as img:
        mode = img.mode
    return _BIT_DEPTH_BY_MODE.get(mode, 0), mode


def get_series_t2_info(
    date: str,
    folder: str,
    algorithm: str,
    image_type: str = "magnitude",
) -> T2SeriesInfo | None:
    """
    Escanea la carpeta de PNGs y construye T2SeriesInfo con validación.
    Retorna None si la carpeta no existe o no contiene PNGs.
    """
    png_dir = (
        Path(RESULTS_DIR)
        / date
        / folder
        / algorithm.lower()
        / "png"
        / image_type.lower()
    )
    if not png_dir.exists():
        return None

    pngs = sorted(list(png_dir.glob("*.png")) + list(png_dir.glob("*.PNG")))
    if not pngs:
        return None

    # Dimensiones desde el primer PNG (reusa el helper del patient_service C-V)
    width, height = _read_image_dimensions(pngs[0])

    # Bit-depth desde el primer PNG con PIL
    bit_depth, image_mode = _detect_bit_depth(pngs[0])

    # TEs distintos, ordenados
    te_set: set[float] = set()
    for p in pngs:
        te = _extract_te_us(p.name)
        if te is not None:
            te_set.add(te)
    te_us_list: List[float] = sorted(te_set)

    # patient_id desde el nombre de la carpeta
    m = _PATIENT_RE.match(folder)
    patient_id = m.group(2) if m else folder

    # Validaciones
    reasons: List[str] = []
    if bit_depth < T2_MIN_BIT_DEPTH:
        reasons.append(
            f"bit_depth={bit_depth} (modo PIL '{image_mode}') menor al requerido "
            f"({T2_MIN_BIT_DEPTH}). Series degradadas a 8-bit destruyen el "
            f"decaimiento T2*."
        )
    if len(te_us_list) < T2_MIN_ECHO_COUNT:
        reasons.append(
            f"te_count={len(te_us_list)} TEs distintos detectados, "
            f"se requieren al menos {T2_MIN_ECHO_COUNT} para ajuste estable."
        )

    return T2SeriesInfo(
        date=date,
        folder=folder,
        patient_id=patient_id,
        algorithm=algorithm.lower(),
        image_type=image_type.lower(),
        width=width,
        height=height,
        n_images=len(pngs),
        bit_depth=bit_depth,
        image_mode=image_mode,
        te_us_list=te_us_list,
        te_count=len(te_us_list),
        te_us_min=te_us_list[0] if te_us_list else None,
        te_us_max=te_us_list[-1] if te_us_list else None,
        validation=T2SeriesValidation(
            eligible=not reasons,
            reasons=reasons,
            bit_depth=bit_depth,
            te_count=len(te_us_list),
        ),
    )
