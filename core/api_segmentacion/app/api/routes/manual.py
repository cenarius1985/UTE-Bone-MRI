"""
Endpoints de segmentación MANUAL (Etapas 4-5 — área/manual).

POST /segmentation/manual           → 2 polígonos → máscara confirmada (modo=manual)
POST /segmentation/manual/validate  → (Etapa 5) validación de geometría
"""

from fastapi import APIRouter, HTTPException, status

from app.schemas.manual import (
    ManualSegRequest,
    ManualValidateRequest,
    ManualValidateResponse,
)
from app.schemas.mask import ConfirmResponse
from app.services.image_service import ImageNotFoundError, InvalidPathError
from app.services.manual_service import create_manual_mask, validate_polygons

router = APIRouter()


@router.post(
    "/segmentation/manual/validate",
    response_model=ManualValidateResponse,
    summary="Validar geometría de los polígonos (Etapa 5)",
    description=(
        "Valida los dos polígonos ANTES de rasterizar: ≥3 vértices, dentro de la "
        "imagen, sin vértices duplicados, sin auto-intersección, interno contenido "
        "estrictamente en el externo y anillo cortical no degenerado. Implementado "
        "con OpenCV/numpy (sin shapely). Devuelve `valid`, `errores` (bloqueantes) "
        "y `advertencias` (no bloquean)."
    ),
    responses={200: {"description": "Resultado de la validación"}},
)
async def segmentation_manual_validate(req: ManualValidateRequest) -> ManualValidateResponse:
    return validate_polygons(
        polygon_external=req.polygon_external,
        polygon_internal=req.polygon_internal,
        image_width=req.image_width,
        image_height=req.image_height,
        escala_canvas=req.escala_canvas,
    )


@router.post(
    "/segmentation/manual",
    response_model=ConfirmResponse,
    summary="Segmentación manual por 2 polígonos (Etapa 4)",
    description=(
        "Crea una máscara cortical CONFIRMADA directamente desde el contorno "
        "externo del hueso y el contorno interno (frontera con la médula), "
        "rasterizando con `cv2.fillPoly` — igual que el modo manual de mapas_t2. "
        "El resultado converge al mismo job `mask_` que el flujo metaheurístico "
        "(`modo=\"manual\"`), por lo que la cadena posterior (área, grosor, "
        "historial) se reutiliza sin cambios. Las coordenadas son de píxel "
        "ORIGINAL; `escala_canvas` revierte el zoom del visor si el canvas no fue 1:1."
    ),
    responses={
        200: {"description": "Máscara manual creada y confirmada"},
        404: {"description": "Imagen no encontrada"},
        422: {"description": "Ruta o parámetros inválidos"},
    },
)
async def segmentation_manual(req: ManualSegRequest) -> ConfirmResponse:
    try:
        return create_manual_mask(
            source_type=req.source_type,
            src_id=req.src_id,
            date=req.date,
            folder=req.folder,
            algorithm=req.algorithm,
            image_type=req.image_type,
            filename=req.filename,
            polygon_external=req.polygon_external,
            polygon_internal=req.polygon_internal,
            escala_canvas=req.escala_canvas,
            analysis_id=req.analysis_id,
            sujeto_id=req.sujeto_id,
        )
    except ImageNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except (InvalidPathError, ValueError) as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
