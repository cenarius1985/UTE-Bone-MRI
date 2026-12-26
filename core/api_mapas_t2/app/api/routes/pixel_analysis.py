"""
Endpoints del análisis T2* pixel-wise sobre máscara arbitraria
(feature "selección por decaimiento rápido").

POST /api/v1/pixel-analysis        → lanza job en background, 202 + pixel_analysis_id
GET  /api/v1/pixel-analysis/{id}    → estado del job (polling)

La máscara llega inline en el request (producida por el módulo de segmentación),
NO por un segmentation_id de mapas-t2. El ajuste corre una sola vez y persiste la
tabla `{x, y, T2_us, R2}`; la selección por percentil (Etapa 4) opera sobre ella.
"""

from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status

from app.core.pixel_analysis_job_manager import pixel_analysis_job_manager
from app.schemas.pixel_analysis import (
    PixelAnalysisJobResponse,
    PixelAnalysisLaunchResponse,
    PixelAnalysisRequest,
    PixelSelectionResponse,
)
from app.services.pixel_analysis_service import (
    PixelAnalysisError,
    PixelAnalysisNotFoundError,
    delete_pixel_analysis,
    run_pixel_analysis,
    select_pixels,
)


router = APIRouter()


def _status_message(s: str) -> str:
    return {
        "PENDING":   "Job en cola, esperando inicio.",
        "RUNNING":   "Ajuste pixel-wise sobre la máscara en curso.",
        "COMPLETED": "Análisis pixel-wise completado.",
        "FAILED":    "El análisis falló. Revise el campo 'error'.",
    }.get(s, "")


def _job_to_response(job) -> PixelAnalysisJobResponse:
    return PixelAnalysisJobResponse(
        pixel_analysis_id=job.job_id,
        status=job.status,
        poll_url=job.poll_url,
        created_at=job.created_at,
        completed_at=job.completed_at,
        n_pixels_mask=job.n_pixels_mask,
        n_pixels_total=job.n_pixels_total,
        t2_min_us=job.t2_min_us,
        t2_median_us=job.t2_median_us,
        t2_max_us=job.t2_max_us,
        pixel_table_url=job.pixel_table_url,
        modelo=job.modelo,
        elapsed_s=job.elapsed_s,
        parse_object_id=job.parse_object_id,
        error=job.error,
        message=_status_message(job.status),
        usar_alineadas_efectivo=job.usar_alineadas_efectivo,
        align_info=job.align_info,
    )


@router.post(
    "/pixel-analysis",
    response_model=PixelAnalysisLaunchResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar análisis T2* pixel-wise sobre una máscara arbitraria",
    description=(
        "Ajusta el T2* por píxel sobre la máscara recibida (producida por el "
        "módulo de segmentación) y persiste la tabla `{x, y, T2_us, R2}`. "
        "El cálculo corre en background; usar `poll_url` para seguir el estado.\n\n"
        "Espacio de la serie: con `usar_alineadas=true` (default) se usa "
        "`{image_type}_alineadas/` si existe; si no existe o es false, se usan las "
        "imágenes CRUDAS (mismo criterio que la ROI clásica). La alineación no es "
        "obligatoria. La respuesta reporta el espacio efectivo en `align_info`. "
        "La máscara se interpreta en el espacio de la serie efectivamente usada."
    ),
    responses={
        202: {"description": "Job iniciado — usar poll_url"},
        422: {"description": "Máscara o parámetros inválidos"},
    },
)
async def launch_pixel_analysis(
    request: PixelAnalysisRequest,
    background_tasks: BackgroundTasks,
) -> PixelAnalysisLaunchResponse:
    job = pixel_analysis_job_manager.create(
        date=request.date,
        folder=request.folder,
        algorithm=request.algorithm,
        image_type=request.image_type,
        modelo=request.modelo,
        threshold_snr=request.threshold_snr,
        usar_alineadas=request.usar_alineadas,
    )
    background_tasks.add_task(run_pixel_analysis, job.job_id, request)

    return PixelAnalysisLaunchResponse(
        pixel_analysis_id=job.job_id,
        poll_url=job.poll_url,
        message="Análisis pixel-wise iniciado en background.",
    )


@router.get(
    "/pixel-analysis/{pixel_analysis_id}",
    response_model=PixelAnalysisJobResponse,
    summary="Consultar estado de un análisis pixel-wise",
    responses={
        200: {"description": "Estado del job"},
        404: {"description": "Job no encontrado"},
    },
)
async def get_pixel_analysis_job(pixel_analysis_id: str) -> PixelAnalysisJobResponse:
    job = pixel_analysis_job_manager.get(pixel_analysis_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Análisis pixel-wise '{pixel_analysis_id}' no encontrado.",
        )
    return _job_to_response(job)


@router.get(
    "/pixel-analysis/{pixel_analysis_id}/select",
    response_model=PixelSelectionResponse,
    summary="Seleccionar el P% de píxeles que decaen más rápido (T2 más corto)",
    description=(
        "Ordena la tabla cacheada por T2 y devuelve el `percentile`% de menor T2 "
        "(los que decaen más rápido), junto con un overlay que muestra dónde caen "
        "esos píxeles sobre la anatomía. Operación barata: no re-ajusta.\n\n"
        "`percentile=100` devuelve todos (baseline). `order=desc` invierte la "
        "selección (los más lentos)."
    ),
    responses={
        200: {"description": "Selección + overlay"},
        400: {"description": "Parámetros inválidos"},
        404: {"description": "Análisis pixel-wise no encontrado"},
    },
)
async def select_pixel_analysis(
    pixel_analysis_id: str,
    percentile: float = Query(
        default=20.0, gt=0.0, le=100.0,
        description="Porcentaje de píxeles a seleccionar (default 20%).",
    ),
    order: Literal["asc", "desc"] = Query(
        default="asc",
        description="asc = más rápidos primero (T2 corto). desc = más lentos.",
    ),
) -> PixelSelectionResponse:
    try:
        result = select_pixels(pixel_analysis_id, percentile, order)
    except PixelAnalysisNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PixelAnalysisError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return PixelSelectionResponse(**result)


@router.delete(
    "/pixel-analysis/{pixel_analysis_id}",
    summary="Eliminar un análisis pixel-wise (carpeta en disco + job en memoria)",
    responses={
        200: {"description": "Eliminado"},
        400: {"description": "id inválido"},
        404: {"description": "No encontrado"},
    },
)
async def delete_pixel_analysis_job(pixel_analysis_id: str) -> dict:
    try:
        return delete_pixel_analysis(pixel_analysis_id)
    except PixelAnalysisNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PixelAnalysisError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
