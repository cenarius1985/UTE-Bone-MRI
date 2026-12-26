"""
Endpoints de estudios MRI.

POST /estudios             → crear estudio y despachar reconstruccion
GET  /estudios             → listar estudios (filtrar por paciente_id)
GET  /estudios/{object_id} → obtener estudio por ID
"""
from __future__ import annotations
import asyncio
from typing import Optional
from fastapi import APIRouter, HTTPException, Query, status
from app.schemas.study import EstudioCreate, EstudioListResponse, EstudioResponse
from app.services import study_service as svc

router = APIRouter()


@router.post(
    "/estudios",
    response_model=EstudioResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear estudio y despachar reconstruccion",
    tags=["Estudios"],
)
async def create_estudio(body: EstudioCreate) -> EstudioResponse:
    try:
        return await asyncio.to_thread(svc.create_estudio, body)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@router.get(
    "/estudios",
    response_model=EstudioListResponse,
    summary="Listar estudios",
    tags=["Estudios"],
)
async def list_estudios(
    paciente_id: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
) -> EstudioListResponse:
    try:
        return await asyncio.to_thread(svc.list_estudios, paciente_id, limit)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
