"""
Endpoint de validación de ROI.

POST /api/v1/validate-roi
    → Valida coordenadas de ROI contra las dimensiones reales de la imagen.
    → Si alguna ROI está fuera de límites, retorna coordenadas ajustadas.
"""

from fastapi import APIRouter, HTTPException, status

from app.schemas.roi import ROIValidateRequest, ROIValidateResponse
from app.services.roi_service import ImageShapeError, validate_rois

router = APIRouter()


@router.post(
    "/validate-roi",
    response_model=ROIValidateResponse,
    summary="Validar y ajustar coordenadas de ROI",
    description=(
        "Valida que las coordenadas de ROI estén dentro de los límites de la imagen original. "
        "Si alguna ROI excede los límites, retorna coordenadas ajustadas automáticamente. "
        "Las coordenadas del request deben estar siempre en píxeles de la imagen original "
        "(sin escala de canvas). "
        "Llama internamente a roi_utils.validar_roi_en_imagen() y "
        "roi_utils.ajustar_roi_automaticamente() del módulo científico."
    ),
    responses={
        200: {"description": "Validación completada (puede incluir ajustes)"},
        400: {"description": "Parámetros de ruta inválidos"},
        404: {"description": "Imagen de referencia no encontrada"},
    },
)
async def validate_roi_endpoint(request: ROIValidateRequest) -> ROIValidateResponse:
    try:
        return validate_rois(request)
    except ImageShapeError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
