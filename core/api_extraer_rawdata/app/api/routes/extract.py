"""
Endpoint de extracción de raw data.

POST /extract → lanza un job de extracción (respuesta inmediata 202).
"""

from fastapi import APIRouter, status

from app.core import job_manager
from app.schemas.extraction import ExtractRequest, ExtractResponse

router = APIRouter()


@router.post(
    "/extract",
    response_model=ExtractResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar una extracción de raw data",
    description=(
        "Encola una extracción de raw data (.dat → .npy) en background. "
        "La respuesta es inmediata (202 Accepted). "
        "Usa GET /jobs/{job_id} para monitorear el progreso."
    ),
)
async def launch_extraction(body: ExtractRequest) -> ExtractResponse:
    job = job_manager.submit_job(
        job_name=body.job_name,
        input_path=body.input_path,
    )
    return ExtractResponse(
        job_id=job.job_id,
        status=job.status.value,
        output_path=job.output_path,
        message=(
            f"Extracción '{body.job_name}' encolada. "
            f"Consulta el estado en /api/v1/jobs/{job.job_id}"
        ),
    )
