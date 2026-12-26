"""
Endpoints de la máscara consolidada.

Etapa 6:
  POST /mask/select       → selecciona el nivel del hueso → mask_raw + overlay
  GET  /mask/{mask_id}    → recupera la máscara (para reusar en Etapas 7-11)

Etapas 8-10 (siguientes) añadirán:
  POST /mask/{mask_id}/fill     → relleno de huecos (OpenCV)
  POST /mask/{mask_id}/smooth   → suavizado de bordes (OpenCV)
  POST /mask/{mask_id}/confirm  → consolidación de la máscara final
"""

from fastapi import APIRouter, HTTPException, Query, status

from app.schemas.mask import (
    AreaRequest,
    AreaResponse,
    ConfirmResponse,
    DeleteResponse,
    FillRequest,
    FillResponse,
    MaskResponse,
    MaskSelectRequest,
    OverlayResponse,
    SmoothRequest,
    SmoothResponse,
)
from app.services.area_service import compute_area
from app.services.mask_service import (
    InvalidLevelError,
    MaskHasDependentsError,
    MaskNotFoundError,
    SegNotFoundError,
    StageMaskNotFoundError,
    confirm_mask,
    delete_mask,
    fill_mask,
    get_mask,
    get_mask_coords,
    regenerate_overlay,
    select_mask,
    smooth_mask,
)

router = APIRouter()


@router.post(
    "/mask/select",
    response_model=MaskResponse,
    summary="Seleccionar el nivel del hueso (Etapa 6)",
    description=(
        "De los `dim+1` niveles producidos por la segmentación metaheurística, "
        "selecciona el que corresponde al hueso cortical (o combina varios con "
        "`combine_levels`). Genera `mask_raw` (binaria, aún con huecos/bordes "
        "difusos — se corrigen en las Etapas 8-9) y un overlay sobre la imagen "
        "original."
    ),
    responses={
        200: {"description": "Máscara creada"},
        404: {"description": "Segmentación no encontrada"},
        422: {"description": "Nivel fuera de rango"},
    },
)
async def mask_select(req: MaskSelectRequest) -> MaskResponse:
    try:
        return select_mask(req.seg_id, req.level_index, req.combine_levels)
    except SegNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except InvalidLevelError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))


@router.post(
    "/mask/{mask_id}/fill",
    response_model=FillResponse,
    summary="Rellenar píxeles aislados (Etapa 8)",
    description=(
        "Rellena los huecos (píxeles en cero) DENTRO de la banda ósea para dejar "
        "la máscara sólida, usando sólo funciones OpenCV (`morphologyEx` + "
        "`connectedComponentsWithStats`). Con `keep_marrow=true` (default) preserva "
        "la cavidad medular (agujero interior más grande) para que el anillo "
        "cortical conserve su borde interno — necesario para medir grosor (Etapa 11)."
    ),
    responses={
        200: {"description": "Máscara rellenada"},
        404: {"description": "Máscara no encontrada o sin mask_raw"},
    },
)
async def mask_fill(mask_id: str, req: FillRequest) -> FillResponse:
    try:
        return fill_mask(mask_id, close_kernel=req.close_kernel, keep_marrow=req.keep_marrow)
    except StageMaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except MaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post(
    "/mask/{mask_id}/smooth",
    response_model=SmoothResponse,
    summary="Suavizar bordes difusos (Etapa 9)",
    description=(
        "Suaviza los bordes de la máscara para que queden lisos, usando sólo "
        "funciones OpenCV (`morphologyEx OPEN` + `medianBlur` + `approxPolyDP` "
        "opcional). Opera sobre `mask_filled` (Etapa 8) y extrae los contornos "
        "externo e interno del anillo cortical (necesarios para medir grosor). "
        "Si `is_ring=false`, el suavizado cerró el agujero interno — reduzca los "
        "kernels."
    ),
    responses={
        200: {"description": "Bordes suavizados"},
        404: {"description": "Máscara no encontrada o sin mask_filled"},
    },
)
async def mask_smooth(mask_id: str, req: SmoothRequest) -> SmoothResponse:
    try:
        return smooth_mask(
            mask_id,
            open_kernel=req.open_kernel,
            blur_ksize=req.blur_ksize,
            approx_epsilon=req.approx_epsilon,
        )
    except StageMaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except MaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post(
    "/mask/{mask_id}/confirm",
    response_model=ConfirmResponse,
    summary="Consolidar la máscara final (Etapa 10)",
    description=(
        "Fija la máscara definitiva del análisis (la que alimenta la medición de "
        "grosor). Usa `mask_final` (Etapas 8-9); si se omitió alguna etapa, cae a "
        "`filled`/`raw` y advierte. Calcula área en px y en mm² (si hay "
        "`pixel_spacing_mm`) y garantiza los contornos externo/interno."
    ),
    responses={
        200: {"description": "Máscara consolidada"},
        404: {"description": "Máscara no encontrada"},
    },
)
async def mask_confirm(mask_id: str) -> ConfirmResponse:
    try:
        return confirm_mask(mask_id)
    except StageMaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except MaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post(
    "/mask/{mask_id}/area",
    response_model=AreaResponse,
    summary="Calcular área cortical + medular (Etapa 3)",
    description=(
        "Calcula el área del hueso cortical (la máscara = el anillo) y de la médula "
        "ósea (la cavidad interior) en píxeles y en mm², usando `pixel = FOV / Nx` "
        "(isotrópico, misma fuente de tamaño de píxel que el grosor). Defaults "
        "`fov_mm=140`, `nx=500` (editables). Persiste `area.json` y refleja las "
        "áreas en el metadata para el grosor, el Excel y el historial."
    ),
    responses={
        200: {"description": "Área calculada"},
        404: {"description": "Máscara no encontrada o sin máscara cortical"},
    },
)
async def mask_area(mask_id: str, req: AreaRequest) -> AreaResponse:
    try:
        return compute_area(mask_id, fov_mm=req.fov_mm, nx=req.nx)
    except StageMaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except MaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.delete(
    "/mask/{mask_id}",
    response_model=DeleteResponse,
    summary="Eliminar una máscara (borrado en cascada)",
    description=(
        "Borra la carpeta de la máscara en disco. Si existen mediciones de grosor "
        "(`thk_`) que la referencian, rechaza con 409 hasta que sean borradas."
    ),
    responses={
        200: {"description": "Máscara eliminada"},
        404: {"description": "Máscara no encontrada"},
        409: {"description": "La máscara tiene mediciones de grosor dependientes"},
    },
)
async def mask_delete(mask_id: str) -> DeleteResponse:
    try:
        return delete_mask(mask_id)
    except MaskHasDependentsError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": str(e), "blockers": e.blockers},
        )
    except MaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.get(
    "/mask/{mask_id}/overlay",
    response_model=OverlayResponse,
    summary="Regenerar superposición de la máscara (Etapa 7)",
    description=(
        "Regenera on-demand el overlay de la máscara sobre la imagen original con "
        "`color`/`alpha` configurables. `stage` elige qué máscara superponer: "
        "`raw` (Etapa 6), `filled` (Etapa 8) o `final` (Etapa 9). Reemplaza el PNG "
        "in-place — el `.npy` sigue siendo la fuente de verdad."
    ),
    responses={
        200: {"description": "Overlay regenerado"},
        404: {"description": "Máscara o etapa no encontrada"},
        422: {"description": "Parámetros inválidos"},
    },
)
async def mask_overlay(
    mask_id: str,
    stage: str = Query("raw", description="raw | filled | final"),
    color: str = Query("red", description="red, green, blue, yellow, cyan, magenta, orange"),
    alpha: float = Query(0.5, ge=0.0, le=1.0),
) -> OverlayResponse:
    try:
        return regenerate_overlay(mask_id, stage=stage, color=color, alpha=alpha)
    except StageMaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except MaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.get(
    "/mask/{mask_id}/coords",
    summary="Coordenadas de los píxeles de la máscara (para consumir en otros módulos)",
    description=(
        "Devuelve `{shape, n_pixels, coords: [[x,y],...]}` de la máscara indicada "
        "(`stage`: final | filled | raw; default final). Lo usa análisis-t2 para "
        "alimentar `/pixel-analysis` con la máscara metaheurística como conjunto "
        "de píxeles, sin parsear el `.npy` binario."
    ),
    responses={
        200: {"description": "Coordenadas de la máscara"},
        404: {"description": "Máscara o stage no encontrado"},
    },
)
async def mask_coords(
    mask_id: str,
    stage: str = Query("final", description="final | filled | raw"),
) -> dict:
    try:
        return get_mask_coords(mask_id, stage=stage)
    except StageMaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except MaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.get(
    "/mask/{mask_id}",
    response_model=MaskResponse,
    summary="Recuperar una máscara",
    responses={
        200: {"description": "Máscara"},
        404: {"description": "Máscara no encontrada"},
    },
)
async def mask_get(mask_id: str) -> MaskResponse:
    try:
        return get_mask(mask_id)
    except MaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
