"""
Endpoints de consulta de jobs.

GET /jobs           → lista todos los jobs
GET /jobs/{job_id}  → estado y detalle de un job
"""

from fastapi import APIRouter, HTTPException, status

from app.core.config import API_PREFIX
from app.core.job_manager import job_manager
from app.schemas.job import BatchSequenceResult, FileInfo, JobListResponse, JobResponse, JobStatus, ValidationResult

router = APIRouter()


def _job_to_response(job) -> JobResponse:
    """Convierte el objeto interno _Job a JobResponse."""
    validation = None
    if job.validation:
        validation = ValidationResult(**job.validation)

    batch_results = None
    if job.batch_results:
        batch_results = [
            BatchSequenceResult(
                te_us=r["te_us"],
                validation=ValidationResult(**r["validation"]) if r.get("validation") else None,
                files=[FileInfo(**f) for f in r.get("files", [])],
            )
            for r in job.batch_results
        ]

    return JobResponse(
        job_id=job.job_id,
        status=job.status,
        created_at=job.created_at,
        completed_at=job.completed_at,
        params=job.params,
        files=job.files,
        error=job.error,
        poll_url=f"{API_PREFIX}/jobs/{job.job_id}",
        message=_status_message(job.status),
        validation=validation,
        batch_results=batch_results,
    )


def _status_message(status: JobStatus) -> str:
    return {
        JobStatus.PENDING:                   "Job en cola, esperando procesamiento.",
        JobStatus.RUNNING:                   "Generando secuencia, por favor espere.",
        JobStatus.COMPLETED:                 "Secuencia generada exitosamente.",
        JobStatus.COMPLETED_WITH_WARNINGS:   "Secuencia generada con advertencias de hardware.",
        JobStatus.COMPLETED_WITH_ERRORS:     "Secuencia generada pero con errores de timing.",
        JobStatus.FAILED:                    "La generación falló. Revise el campo 'error'.",
    }.get(status, "Estado desconocido.")


@router.get(
    "/jobs",
    response_model=JobListResponse,
    summary="Listar todos los jobs de generación",
    description="Retorna todos los jobs registrados, ordenados por fecha de creación (más reciente primero).",
)
async def list_jobs() -> JobListResponse:
    jobs = job_manager.list_all()
    return JobListResponse(
        total=len(jobs),
        jobs=[_job_to_response(j) for j in jobs],
    )


@router.delete(
    "/jobs/{job_id}",
    status_code=204,
    summary="Eliminar un job del historial",
    description="Elimina el job y sus archivos generados del disco.",
)
async def delete_job(job_id: str) -> None:
    deleted = job_manager.delete(job_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' no encontrado.",
        )


@router.get(
    "/jobs/{job_id}",
    response_model=JobResponse,
    summary="Consultar estado de un job",
    description=(
        "Retorna el estado actual del job. Cuando `status` sea `COMPLETED`, "
        "el campo `files` incluirá las URLs de descarga de los archivos `.seq` "
        "y `.npz` generados."
    ),
)
async def get_job(job_id: str) -> JobResponse:
    job = job_manager.get(job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' no encontrado.",
        )
    return _job_to_response(job)
