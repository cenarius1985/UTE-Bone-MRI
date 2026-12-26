"""
Schemas adicionales para validación de elegibilidad T2 (Etapa 2).

Extiende los schemas C-V de `patient.py` (idénticos a tricomponent) con
metadatos específicos del flujo de mapas T2:
  - bit_depth: serie debe ser 16-bit (decaimiento exponencial requiere rango dinámico)
  - te_count: ≥4 TEs distintos para que el ajuste pixel-wise sea estable
  - te_us_list: lista ordenada de TEs (µs) extraídos del nombre del archivo
  - eligible_for_t2: flag final que combina todas las validaciones
"""

from typing import List, Optional
from pydantic import BaseModel


# Validación mínima para T2: cuatro TEs (tres puntos → un ajuste 3-componente
# subdeterminado; cuatro permite estimar T2_bw, T2_pw, T2_bm, σ con 1 grado de libertad).
T2_MIN_ECHO_COUNT: int = 4

# Bit-depth mínimo para preservar el decaimiento exponencial sin truncamiento.
T2_MIN_BIT_DEPTH: int = 16


class T2SeriesValidation(BaseModel):
    """Resultado de validación de una serie para cálculo de mapas T2."""

    eligible: bool
    reasons: List[str]                  # listado vacío si eligible=True
    bit_depth: int                      # 16 = OK; 8 = inválido
    te_count: int                       # número de TEs distintos detectados
    min_te_count_required: int = T2_MIN_ECHO_COUNT
    min_bit_depth_required: int = T2_MIN_BIT_DEPTH


class T2SeriesInfo(BaseModel):
    """
    Información extendida de una serie multi-TE para validar elegibilidad para
    cálculo de mapas T2. Devuelto por GET /api/v1/series-info/{...}.
    """

    date: str
    folder: str
    patient_id: str
    algorithm: str
    image_type: str

    width: int
    height: int
    n_images: int                       # total de PNGs en la carpeta
    bit_depth: int                      # leído del primer PNG con PIL.Image.mode
    image_mode: str                     # "I;16", "L", "RGB", etc. (Pillow mode)

    te_us_list: List[float]             # ordenado ascendente, sin duplicados
    te_count: int                       # len(te_us_list)
    te_us_min: Optional[float] = None
    te_us_max: Optional[float] = None

    validation: T2SeriesValidation
