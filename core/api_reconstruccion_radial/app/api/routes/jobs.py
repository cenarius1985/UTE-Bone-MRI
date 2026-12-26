"""
Endpoints de gestión de jobs.

GET /jobs            → lista todos los jobs (filtrable por fecha)
GET /jobs/{job_id}   → detalle y estado de un job específico
"""

from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query, status

from app.core import job_manager
from app.schemas.job import JobDetail, JobSummary

router = APIRouter()


@router.get(
    "/jobs",
    response_model=List[JobSummary],
    summary="Listar jobs de reconstrucción",
    description=(
        "Devuelve todos los jobs conocidos, ordenados del más reciente al más antiguo. "
        "Filtra por `date` (YYYY-MM-DD, timezone Chile) para ver solo los del día."
    ),
)
async def list_jobs(
    date: Optional[str] = Query(
        default=None,
        description="Filtrar por fecha en formato YYYY-MM-DD (timezone Chile)",
        example="2026-03-22",
    )
) -> List[JobSummary]:
    jobs = job_manager.list_jobs(date=date)
    return [
        JobSummary(
            job_id=j.job_id,
            job_name=j.job_name,
            status=j.status,
            input_path=j.input_path,
            output_path=j.output_path,
            created_at=j.created_at,
            algorithms=j.algorithms,
        )
        for j in jobs
    ]


@router.get(
    "/jobs/{job_id}",
    response_model=JobDetail,
    summary="Estado detallado de un job",
    description=(
        "Devuelve el estado completo del job, incluyendo progreso (0-100), "
        "tiempos de inicio/fin y mensaje de error si aplica. "
        "Haz polling a este endpoint cada 5-10 s mientras status sea 'running'."
    ),
)
async def get_job(job_id: str) -> JobDetail:
    job = job_manager.get_job(job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' no encontrado.",
        )
    return job
