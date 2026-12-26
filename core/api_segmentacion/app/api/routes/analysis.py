"""
Endpoints de asociación al análisis (Etapa 12).

POST /analysis/start            → genera un analysis_id para una reconstrucción/sujeto
GET  /analysis                  → lista análisis (agrupados por analysis_id), filtrable por sujeto
GET  /analysis/{analysis_id}    → cadena completa seg_/mask_/thk_ + reconstrucción
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query, status

from app.schemas.analysis import (
    AnalysisDetail,
    AnalysisListResponse,
    AnalysisStartRequest,
    AnalysisStartResponse,
)
from app.services.analysis_service import (
    get_analysis,
    list_analyses,
    mint_analysis_id,
)

router = APIRouter()


@router.post(
    "/analysis/start",
    response_model=AnalysisStartResponse,
    summary="Iniciar un análisis (mint analysis_id)",
    description=(
        "Genera un `analysis_id` estable para la sesión, vinculado al `sujeto_id` "
        "(derivado de la carpeta) y a la reconstrucción. El frontend lo pasa a "
        "`/segmentation/run`, desde donde se propaga a la máscara y al grosor."
    ),
)
async def analysis_start(req: AnalysisStartRequest) -> AnalysisStartResponse:
    return mint_analysis_id(req.date, req.folder)


@router.get(
    "/analysis",
    response_model=AnalysisListResponse,
    summary="Listar análisis",
    description="Lista los análisis (cadena seg_/mask_/thk_) agrupados, con preview y resumen de grosor.",
)
async def analysis_list(
    sujeto_id: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
) -> AnalysisListResponse:
    return list_analyses(sujeto_id=sujeto_id, limit=limit)


@router.get(
    "/analysis/{analysis_id}",
    response_model=AnalysisDetail,
    summary="Detalle de un análisis",
    description="Cadena completa del análisis (seg_, mask_, thk_) con URLs de artefactos + reconstrucción.",
    responses={404: {"description": "Análisis no encontrado"}},
)
async def analysis_detail(analysis_id: str) -> AnalysisDetail:
    detail = get_analysis(analysis_id)
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Análisis '{analysis_id}' no encontrado.",
        )
    return detail
