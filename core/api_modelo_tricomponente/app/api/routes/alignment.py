"""
Endpoints de alineación de imágenes.

POST /api/v1/align
    → Lanza alineación ECC en background. Retorna 202 + job_id.

GET  /api/v1/align/{job_id}
    → Estado del job: PENDING | RUNNING | COMPLETED | FAILED
    → Si COMPLETED: aligned_folder (URL nginx) y métricas de desplazamiento.
"""

from fastapi import APIRouter, BackgroundTasks, HTTPException, status

from app.core.align_job_manager import align_job_manager
from app.core.config import API_PREFIX
from app.schemas.alignment import (
    AlignJobResponse,
    AlignLaunchResponse,
    AlignMetrics,
    AlignRequest,
    AlignStatus,
)
from app.services.alignment_service import (
    AlignError,
    check_existing_alignment,
    get_aligned_nginx_url,
    run_alignment,
    _validate_path_components,
)

router = APIRouter()


def _status_message(s: AlignStatus) -> str:
    return {
        AlignStatus.PENDING:   "Job en cola, esperando inicio.",
        AlignStatus.RUNNING:   "Alineando imágenes con ECC, por favor espere (30-90 s).",
        AlignStatus.COMPLETED: "Alineación completada. Las imágenes están disponibles.",
        AlignStatus.FAILED:    "La alineación falló. Revise el campo 'error'.",
    }[s]


def _job_to_response(job) -> AlignJobResponse:
    return AlignJobResponse(
        job_id=job.job_id,
        status=job.status,
        poll_url=job.poll_url,
        created_at=job.created_at,
        completed_at=job.completed_at,
        aligned_folder=job.aligned_folder,
        metrics=job.metrics,
        error=job.error,
        message=_status_message(job.status),
    )


@router.post(
    "/align",
    response_model=AlignLaunchResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar alineación de serie de imágenes",
    description=(
        "Inicia la alineación ECC de la serie de PNGs especificada en background. "
        "Las imágenes alineadas se guardan en `{algorithm}/png/{image_type}_alineadas/` "
        "dentro del árbol de resultados (nginx las sirve automáticamente). "
        "Los archivos originales nunca se modifican. "
        "Si la carpeta `_alineadas` ya existe, retorna las métricas previas sin recalcular "
        "(usar `force: true` para forzar re-alineación)."
    ),
    responses={
        202: {"description": "Alineación iniciada — usar poll_url para seguir el progreso"},
        200: {"description": "Alineación previa encontrada — no se re-ejecutó"},
        400: {"description": "Parámetros inválidos"},
        404: {"description": "Carpeta de imágenes no encontrada"},
    },
)
async def launch_alignment(
    request: AlignRequest,
    background_tasks: BackgroundTasks,
) -> AlignLaunchResponse:
    # Validar componentes de ruta
    try:
        _validate_path_components(
            request.date, request.folder, request.algorithm, request.image_type
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    # Verificar si ya existe alineación previa
    if not request.force:
        exists, prev_metrics = check_existing_alignment(
            request.date, request.folder, request.algorithm, request.image_type
        )
        if exists:
            # Crear un job sintético COMPLETED para mantener consistencia
            job = align_job_manager.create(
                request.date, request.folder, request.algorithm, request.image_type
            )
            nginx_url = get_aligned_nginx_url(
                request.date, request.folder, request.algorithm, request.image_type
            )
            align_job_manager.mark_completed(
                job.job_id,
                aligned_folder=nginx_url,
                metrics=prev_metrics
                or AlignMetrics(
                    desplazamiento_promedio=0.0,
                    desplazamiento_max=0.0,
                    n_imagenes=0,
                ),
            )
            return AlignLaunchResponse(
                job_id=job.job_id,
                poll_url=job.poll_url,
                message="Alineación previa encontrada. Consulta poll_url para las métricas.",
            )

    # Crear job y lanzar en background
    job = align_job_manager.create(
        request.date, request.folder, request.algorithm, request.image_type
    )
    background_tasks.add_task(
        run_alignment,
        job_id=job.job_id,
        date=request.date,
        folder=request.folder,
        algorithm=request.algorithm,
        image_type=request.image_type,
        force=request.force,
    )

    return AlignLaunchResponse(
        job_id=job.job_id,
        poll_url=job.poll_url,
        message="Alineación iniciada en background. Haz polling a poll_url cada 3 s.",
    )


@router.get(
    "/align/{job_id}",
    response_model=AlignJobResponse,
    summary="Consultar estado de alineación",
    description=(
        "Retorna el estado del job de alineación. "
        "Cuando `status` sea `COMPLETED`, el campo `aligned_folder` contiene "
        "la URL nginx para servir las imágenes alineadas y `metrics` incluye "
        "los desplazamientos medidos."
    ),
    responses={
        200: {"description": "Estado del job"},
        404: {"description": "Job no encontrado"},
    },
)
async def get_alignment_job(job_id: str) -> AlignJobResponse:
    job = align_job_manager.get(job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job de alineación '{job_id}' no encontrado.",
        )
    return _job_to_response(job)


from pydantic import BaseModel,Field
from app.core.config import ReconstructionAlgorithm
from app.services import series_field


class PrepareField(BaseModel):
    date: str
    folder: str
    algorithm: ReconstructionAlgorithm
    tesla: float = Field(.55,ge=.1,le=7)


@router.post("/b0/prepare",status_code=202)
def prepare_field(request: PrepareField):
    try:
        return series_field.prepare(**request.model_dump())
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc


@router.get("/b0/prepare/{job_id}")
def field_status(job_id: str):
    result=series_field.status(job_id)
    if result is None:
        raise HTTPException(404,"Verificación B₀ caducada. Vuelve a comprobar la serie.")
    return result
