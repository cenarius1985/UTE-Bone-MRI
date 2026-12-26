"""
Endpoints de configuración de la segmentación metaheurística.

Etapa 4:
  GET  /segmentation/options    → opciones disponibles (algoritmos/objetivos/dims)
  POST /segmentation/validate   → valida la combinación antes de ejecutar

Etapa 5 (siguiente) añadirá:
  POST /segmentation/run        → lanza el job metaheurístico (async)
  GET  /segmentation/{seg_id}   → polling de status + resultados
"""

from fastapi import APIRouter, BackgroundTasks, HTTPException, status

from app.core.seg_job_manager import seg_job_manager
from app.schemas.segmentation import (
    SegJobResponse,
    SegLaunchResponse,
    SegmentationOptions,
    SegRunRequest,
    ValidateRequest,
    ValidateResponse,
)
from app.services.segmentation_meta_service import (
    get_options,
    run_segmentation,
    validate_config,
)

router = APIRouter()


def _status_message(s: str) -> str:
    return {
        "PENDING":   "Job en cola, esperando inicio.",
        "RUNNING":   "Segmentación metaheurística en curso (Mealpy).",
        "COMPLETED": "Segmentación completada. Seleccione el nivel del hueso (Etapa 6).",
        "FAILED":    "La segmentación falló. Revise el campo 'error'.",
    }.get(s, "")


def _job_to_response(job) -> SegJobResponse:
    return SegJobResponse(
        seg_id=job.job_id,
        status=job.status,
        poll_url=job.poll_url,
        created_at=job.created_at,
        completed_at=job.completed_at,
        thresholds=job.thresholds,
        thresholds_16bit=job.thresholds_16bit,
        bounds=job.bounds,
        roi_area_px=job.roi_area_px,
        n_levels=job.n_levels,
        levels_preview_url=job.levels_preview_url,
        level_urls=job.level_urls,
        level_preview_urls=job.level_preview_urls,
        labels_url=job.labels_url,
        convergence_url=job.convergence_url,
        metrics=job.metrics,
        elapsed_s=job.elapsed_s,
        parse_id=job.parse_object_id,
        error=job.error,
        message=_status_message(job.status),
    )


@router.get(
    "/segmentation/options",
    response_model=SegmentationOptions,
    summary="Opciones de la segmentación metaheurística",
    description=(
        "Retorna las metaheurísticas (Mealpy), funciones objetivo (Kapur/Otsu/"
        "Tsallis), dimensiones (nº de umbrales) y la combinación por defecto. "
        "Las metaheurísticas se derivan de `src/configuracion.Config.ALGORITHMS`."
    ),
)
async def segmentation_options() -> SegmentationOptions:
    return get_options()


@router.post(
    "/segmentation/validate",
    response_model=ValidateResponse,
    summary="Validar combinación de segmentación",
    description=(
        "Valida metaheurística, función objetivo, dimensión, pop_size y epochs "
        "antes de lanzar el job. Devuelve errores (bloqueantes) y advertencias "
        "(de costo/calidad, no bloqueantes)."
    ),
)
async def segmentation_validate(req: ValidateRequest) -> ValidateResponse:
    return validate_config(req)


@router.post(
    "/segmentation/run",
    response_model=SegLaunchResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar segmentación metaheurística (async)",
    description=(
        "Inicia la umbralización multinivel con la metaheurística elegida sobre "
        "la imagen indicada. El job corre en background; usar `poll_url` para "
        "seguir el estado. Al completar, devuelve los umbrales y los `dim+1` "
        "niveles para que el usuario seleccione el del hueso (Etapa 6)."
    ),
    responses={
        202: {"description": "Job iniciado — usar poll_url"},
        400: {"description": "Combinación inválida"},
    },
)
async def segmentation_run(
    req: SegRunRequest,
    background_tasks: BackgroundTasks,
) -> SegLaunchResponse:
    # Validación de la combinación (reusa validate_config)
    v = validate_config(ValidateRequest(
        metaheuristic=req.metaheuristic,
        objective=req.objective,
        dimension=req.dimension,
        pop_size=req.pop_size,
        epochs=req.epochs,
    ))
    if not v.valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="; ".join(v.errores),
        )

    job = seg_job_manager.create(
        date=req.date,
        folder=req.folder,
        algorithm=req.algorithm,
        image_type=req.image_type,
        filename=req.filename,
        metaheuristic=req.metaheuristic,
        objective=req.objective,
        dimension=req.dimension,
        pop_size=req.pop_size,
        epochs=req.epochs,
        mode=req.mode,
    )
    background_tasks.add_task(run_segmentation, job.job_id, req)

    return SegLaunchResponse(
        seg_id=job.job_id,
        poll_url=job.poll_url,
        message="Segmentación metaheurística iniciada en background.",
    )


@router.get(
    "/segmentation/{seg_id}",
    response_model=SegJobResponse,
    summary="Consultar estado de una segmentación",
    responses={
        200: {"description": "Estado del job"},
        404: {"description": "Job no encontrado"},
    },
)
async def get_segmentation_job(seg_id: str) -> SegJobResponse:
    job = seg_job_manager.get(seg_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job de segmentación '{seg_id}' no encontrado.",
        )
    return _job_to_response(job)
