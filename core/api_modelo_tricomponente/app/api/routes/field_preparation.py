"""B0 preparation endpoints specific to the T2 analysis service."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.core.config import ReconstructionAlgorithm
from app.services import series_field

router = APIRouter()


class PrepareField(BaseModel):
    date: str
    folder: str
    algorithm: ReconstructionAlgorithm
    tesla: float = Field(0.55, ge=0.1, le=7)


@router.post("/b0/prepare", status_code=202)
def prepare_field(request: PrepareField):
    try:
        return series_field.prepare(**request.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/b0/prepare/{job_id}")
def field_status(job_id: str):
    result = series_field.status(job_id)
    if result is None:
        raise HTTPException(404, "Verificación B₀ caducada. Vuelve a comprobar la serie.")
    return result
