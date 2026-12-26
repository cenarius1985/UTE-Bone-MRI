"""
Endpoints de historial persistente (Etapa 15).

GET /history?sujeto_id=&limit=   → historial combinado (SegmentacionOsea + GrosorCortical)
GET /history/facets              → valores distintos para filtros (sujeto, fecha, kind)
GET /history/{object_id}         → un doc por objectId (Parse)

Con Parse configurado consulta Mongo; sin Parse hace fallback a disco
(`scan_disk_history`). El historial persistente está siempre disponible.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query, status

from app.schemas.history import HistoryDoc, HistoryFacets, HistoryResponse
from app.services import parse_service

router = APIRouter()


@router.get(
    "/history",
    response_model=HistoryResponse,
    summary="Historial persistente de segmentaciones y grosores",
)
async def history_list(
    sujeto_id: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
) -> HistoryResponse:
    items = parse_service.list_history(sujeto_id=sujeto_id, limit=limit)
    source = "parse" if parse_service._is_configured() else "disk"
    return HistoryResponse(total=len(items), source=source, items=items)


@router.get(
    "/history/facets",
    response_model=HistoryFacets,
    summary="Valores distintos para filtros del historial",
)
async def history_facets() -> HistoryFacets:
    items = parse_service.list_history(limit=1000)
    sujetos = sorted({i.get("sujeto_id") for i in items if i.get("sujeto_id")})
    fechas = sorted({i.get("fecha_reconstruccion") for i in items if i.get("fecha_reconstruccion")}, reverse=True)
    kinds = sorted({i.get("_kind") for i in items if i.get("_kind")})
    return HistoryFacets(sujetos=list(sujetos), fechas=list(fechas), kinds=list(kinds))


@router.get(
    "/history/{object_id}",
    response_model=HistoryDoc,
    summary="Doc del historial por objectId (Parse)",
    responses={404: {"description": "Doc no encontrado"}},
)
async def history_get(object_id: str) -> HistoryDoc:
    doc = parse_service.get_history_doc(object_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doc '{object_id}' no encontrado (¿Parse no configurado?).",
        )
    return HistoryDoc(object_id=doc.get("objectId"), doc=doc)
