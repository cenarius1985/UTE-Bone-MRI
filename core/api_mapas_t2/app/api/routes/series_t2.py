"""
Endpoint nuevo (Etapa 2): validación de elegibilidad T2.

GET /api/v1/series-info/{date}/{folder}/{algorithm}/{image_type}
    → T2SeriesInfo con bit_depth, te_us_list, te_count, y un campo `validation`
      que indica si la serie es elegible para los cálculos T2 de Etapas 5/6/7.
"""

from fastapi import APIRouter, HTTPException, status

from app.schemas.patient_t2 import T2SeriesInfo
from app.services.series_t2_service import get_series_t2_info

router = APIRouter()


@router.get(
    "/series-info/{date}/{folder}/{algorithm}/{image_type}",
    response_model=T2SeriesInfo,
    summary="Información extendida y validación de elegibilidad T2",
    description=(
        "Inspecciona la primera imagen de la serie con PIL para detectar bit-depth "
        "y extrae el listado completo de TEs (µs) desde los nombres de archivo. "
        "Aplica las dos validaciones críticas para cálculo de mapas T2:\n"
        "  1. bit_depth ≥ 16 (modo Pillow 'I;16') — series degradadas a 8-bit "
        "destruyen el decaimiento exponencial.\n"
        "  2. te_count ≥ 4 TEs distintos — el ajuste pixel-wise 3-componente "
        "es inestable con menos de 4 puntos.\n\n"
        "El campo `validation.eligible` debe ser `true` antes de invocar "
        "POST /align, /segmentation/cortical o /t2-map/*."
    ),
)
async def get_series_info(
    date: str,
    folder: str,
    algorithm: str,
    image_type: str,
) -> T2SeriesInfo:
    info = get_series_t2_info(date, folder, algorithm, image_type)
    if info is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"Serie no encontrada para "
                f"{date}/{folder}/{algorithm}/{image_type}"
            ),
        )
    return info
