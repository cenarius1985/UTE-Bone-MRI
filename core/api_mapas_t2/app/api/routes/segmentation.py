"""
Endpoints de Etapa 4 — Segmentación cortical (polígono externo + interno).

POST   /api/v1/segmentation/cortical    → rasteriza polígonos, persiste, devuelve seg_id
POST   /api/v1/segmentation/validate    → valida polígonos SIN persistir (preview rápido)
GET    /api/v1/segmentation/{seg_id}    → metadata del job (coords + areas + paths)
POST   /api/v1/segmentation/{seg_id}/preview  → vuelve a pintar la vista previa (encuadre)
DELETE /api/v1/segmentation/{seg_id}    → borra carpeta {seg_id} en MAPAS_T2_DIR
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, status

from app.schemas.segmentation import (
    CorticalSegmentationRequest,
    SegmentationPreviewRequest,
    SegmentationPreviewResponse,
    SegmentationResponse,
    SegmentationValidationResult,
    ValidateSegmentationRequest,
)
from app.services.segmentation_service import (
    SegmentationError,
    SegmentationFolderNotFoundError,
    SegmentationInvalidIdError,
    SegmentationReferenceNotFoundError,
    delete_segmentation,
    get_segmentation,
    perform_cortical_segmentation,
    regenerar_preview_segmentacion,
    validate_polygons,
)


router = APIRouter()


@router.post(
    "/segmentation/cortical",
    response_model=SegmentationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Rasterizar polígonos cortical (externo + interno) → máscara anular",
    description=(
        "Toma dos polígonos en coords píxel original y produce:\n"
        "- `mask_cortical = (mask_externo - mask_interno)` (región anular)\n"
        "- `mask_marrow   = mask_interno`\n\n"
        "Persistido en `{MAPAS_T2_DIR}/{seg_id}/` con prefijo `seg_`. "
        "El `seg_id` resultante es **prerequisito obligatorio** de las Etapas 5, 6 y 7."
    ),
    responses={
        201: {"description": "Segmentación creada"},
        400: {"description": "Polígonos inválidos (vértices, contención, intersección)"},
        404: {"description": "Carpeta `magnitude_alineadas/` o `reference_te_us` no encontrados"},
        409: {"description": "Prerequisito Etapa 3 no cumplido (no hay magnitude_alineadas/)"},
    },
)
async def create_cortical_segmentation(
    request: CorticalSegmentationRequest,
) -> SegmentationResponse:
    try:
        return perform_cortical_segmentation(
            date=request.date,
            folder=request.folder,
            algorithm=request.algorithm,
            image_type=request.image_type,
            reference_te_us=request.reference_te_us,
            polygon_external=request.polygon_external,
            polygon_internal=request.polygon_internal,
            escala_canvas=request.escala_canvas,
        )
    except SegmentationFolderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except SegmentationReferenceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/segmentation/validate",
    response_model=SegmentationValidationResult,
    summary="Validar polígonos sin persistir (preview de errores en frontend)",
    description=(
        "Devuelve la lista de errores/advertencias sin rasterizar ni guardar "
        "nada a disco. Útil para feedback inmediato mientras el usuario dibuja."
    ),
)
async def validate_segmentation(
    request: ValidateSegmentationRequest,
) -> SegmentationValidationResult:
    return validate_polygons(
        polygon_external=request.polygon_external,
        polygon_internal=request.polygon_internal,
        image_width=request.image_width,
        image_height=request.image_height,
        escala_canvas=request.escala_canvas,
    )


@router.get(
    "/segmentation/{seg_id}",
    summary="Recuperar metadata de una segmentación previa",
    responses={
        200: {"description": "Metadata del job (coords, áreas, paths)"},
        400: {"description": "seg_id inválido"},
        404: {"description": "Segmentación no encontrada"},
    },
)
async def get_segmentation_endpoint(seg_id: str) -> dict:
    try:
        return get_segmentation(seg_id)
    except SegmentationInvalidIdError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.post(
    "/segmentation/{seg_id}/preview",
    response_model=SegmentationPreviewResponse,
    summary="Volver a pintar la vista previa con un encuadre",
    description=(
        "Relee la imagen de referencia y los polígonos que la segmentación "
        "guardó, y rehace `preview.png`: por defecto encuadrada en la caja "
        "cuadrada de los dos polígonos con 30 % de margen a cada lado (zoom en "
        "la máscara, agrandada sin interpolar); con `encuadre=completa`, la "
        "imagen entera. No cambia las máscaras ni las áreas. Queda registrado "
        "en el `metadata.json` de la segmentación."
    ),
    responses={
        200: {"description": "Vista previa rehecha"},
        400: {"description": "seg_id inválido o encuadre inválido"},
        404: {"description": "Segmentación no encontrada"},
        409: {"description": "La imagen de referencia ya no está en disco"},
    },
)
async def regenerate_segmentation_preview(
    seg_id: str,
    request: Optional[SegmentationPreviewRequest] = None,
) -> SegmentationPreviewResponse:
    try:
        return regenerar_preview_segmentacion(
            seg_id, (request or SegmentationPreviewRequest()).encuadre,
        )
    except SegmentationInvalidIdError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except SegmentationFolderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except SegmentationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.delete(
    "/segmentation/{seg_id}",
    summary="Eliminar una segmentación con borrado en cascada (Etapa 10)",
    description=(
        "Si Parse está configurado, también borra el doc en SegmentacionCortical. "
        "Si la segmentación tiene jobs T2/WF derivados, se rechaza con 409 — "
        "el cliente debe borrar primero los jobs hijos."
    ),
    responses={
        200: {"description": "Segmentación eliminada"},
        400: {"description": "seg_id inválido"},
        404: {"description": "Segmentación no encontrada"},
        409: {"description": "Existen jobs derivados que aún la referencian"},
    },
)
async def delete_segmentation_endpoint(seg_id: str) -> dict:
    from app.services import parse_service as _ps

    # Si Parse está configurado, rechazar si hay jobs derivados
    if _ps._is_configured():
        derived = _ps.list_jobs_by_segmentation(seg_id)
        n_derived = len(derived["t2_maps"]) + len(derived["wf_separations"])
        if n_derived > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"La segmentación '{seg_id}' tiene {n_derived} jobs derivados "
                    f"(T2 maps o separaciones). Bórralos primero antes de eliminarla."
                ),
            )

    try:
        result = delete_segmentation(seg_id)
        parse_deleted = _ps.delete_segmentation_doc(seg_id) if _ps._is_configured() else 0
        result["parse_deleted"] = parse_deleted
        return result
    except SegmentationInvalidIdError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
