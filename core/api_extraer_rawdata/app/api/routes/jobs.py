"""
Endpoints del ciclo de vida de los jobs de extracción.

GET /jobs            → lista jobs (filtrable por fecha).
GET /jobs/{job_id}   → detalle de un job.
"""

from typing import List, Optional

from fastapi import APIRouter, HTTPException, status

from app.core import job_manager
from app.schemas.job import JobDetail

router = APIRouter()


@router.get(
    "/jobs",
    response_model=List[JobDetail],
    summary="Listar jobs de extracción",
    description="Lista los jobs conocidos. Filtra por fecha (YYYY-MM-DD) si se indica.",
)
async def list_jobs(date: Optional[str] = None) -> List[JobDetail]:
    return job_manager.list_jobs(date=date)


@router.get(
    "/jobs/{job_id}",
    response_model=JobDetail,
    summary="Estado de un job de extracción",
    description="Devuelve el estado, progreso y resultado de un job de extracción.",
)
async def get_job(job_id: str) -> JobDetail:
    job = job_manager.get_job(job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job no encontrado: {job_id}",
        )
    return job
