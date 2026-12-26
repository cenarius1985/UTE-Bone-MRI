"""
Endpoints de descubrimiento de pacientes/reconstrucciones.

GET /reconstructions              → lista todas las reconstrucciones disponibles
GET /reconstructions/{date}/{folder}  → detalle de una reconstrucción
"""

from fastapi import APIRouter, HTTPException, status

from app.schemas.patient import ReconstructionInfo, ReconstructionListResponse
from app.services.patient_service import list_reconstructions

router = APIRouter()


@router.get(
    "/patients",
    response_model=ReconstructionListResponse,
    summary="Alias de /reconstructions (compatibilidad frontend)",
    include_in_schema=False,
)
async def get_patients_alias() -> ReconstructionListResponse:
    recs = list_reconstructions()
    return ReconstructionListResponse(total=len(recs), reconstructions=recs)


@router.get(
    "/patients/{sujeto_id}/reconstructions",
    response_model=ReconstructionListResponse,
    summary="Reconstrucciones disponibles de un sujeto (Etapa 12)",
    description=(
        "Reconstrucciones existentes del sujeto, disponibles para iniciar un "
        "nuevo análisis de segmentación. Reuso de patient_service."
    ),
)
async def get_subject_reconstructions(sujeto_id: str) -> ReconstructionListResponse:
    recs = [r for r in list_reconstructions() if r.patient_id == sujeto_id]
    return ReconstructionListResponse(total=len(recs), reconstructions=recs)


@router.get(
    "/reconstructions",
    response_model=ReconstructionListResponse,
    summary="Listar reconstrucciones disponibles",
    description=(
        "Escanea el directorio de resultados y retorna todas las reconstrucciones "
        "completadas, agrupadas por fecha y carpeta de job. "
        "Cada reconstrucción incluye los algoritmos disponibles (incluidos los métodos conjuntos UTE) "
        "y la cantidad de imágenes por serie."
    ),
)
async def get_reconstructions() -> ReconstructionListResponse:
    recs = list_reconstructions()
    return ReconstructionListResponse(total=len(recs), reconstructions=recs)


@router.get(
    "/reconstructions/{date}/{folder}",
    response_model=ReconstructionInfo,
    summary="Detalle de una reconstrucción",
)
async def get_reconstruction(date: str, folder: str) -> ReconstructionInfo:
    recs = list_reconstructions()
    for r in recs:
        if r.date == date and r.folder == folder:
            return r
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Reconstrucción '{date}/{folder}' no encontrada.",
    )
