"""
Endpoints de Etapa 10 — Historial.

GET /api/v1/history?paciente_id=...&limit=200          → lista combinada
GET /api/v1/history/facets?fecha_desde=...&fecha_hasta=...  → versión compacta
GET /api/v1/history/{object_id}?kind=...               → detalle por objectId

IMPORTANTE: `/history/facets` (ruta estática) DEBE estar registrada antes de
`/history/{object_id}` (dinámica). Aquí están en este orden ya.
"""

import asyncio
from typing import List, Literal, Optional

from fastapi import APIRouter, HTTPException, Query, status

from app.core.config import (
    PARSE_CLASS_SEGMENTATION,
    PARSE_CLASS_T2MAP,
    PARSE_CLASS_WF,
)
from app.core.identidad import id_sujeto_de
from app.schemas.history import (
    HistoryFacet,
    HistoryFacetsResponse,
    HistoryItem,
    HistoryResponse,
)
from app.services import parse_service


router = APIRouter()


_KIND_TO_CLASS = {
    "segmentation": PARSE_CLASS_SEGMENTATION,
    "t2_map":       PARSE_CLASS_T2MAP,
    "wf":           PARSE_CLASS_WF,
}


def _doc_to_item(doc: dict) -> HistoryItem:
    """Mapea un doc Parse arbitrario (segmentación / T2 / WF) a HistoryItem."""
    kind = doc.get("_kind", "t2_map")
    # job_id varía según colección
    job_id = (
        doc.get("segmentation_id")
        or doc.get("t2_map_id")
        or doc.get("wf_id")
        or doc.get("objectId", "")
    )

    # base_url = prefijo nginx público de la carpeta del job
    # Prioridad: usar `_disk_path` cuando viene del scan de disco
    # (esto distingue automáticamente layout plano vs jerárquico).
    base_url: Optional[str] = None
    disk_path = doc.get("_disk_path")
    if disk_path:
        base_url = f"/mapas-t2-files/{disk_path.replace(chr(92), '/')}"
    elif doc.get("fecha_reconstruccion") and doc.get("carpeta_reconstruccion"):
        # Doc viene de Parse — usar layout jerárquico (lo que persistimos hoy)
        base_url = (
            f"/mapas-t2-files/{doc['fecha_reconstruccion']}"
            f"/{doc['carpeta_reconstruccion']}/{job_id}"
        )
    elif job_id:
        # Fallback layout plano (jobs muy antiguos)
        base_url = f"/mapas-t2-files/{job_id}"

    return HistoryItem(
        kind=kind,
        object_id=doc.get("objectId", ""),
        job_id=job_id,
        paciente_id=doc.get("paciente_id", ""),
        # La carpeta completa identifica la ADQUISICIÓN (lleva la hora); el id
        # del sujeto es la misma carpeta sin ese prefijo.
        id_sujeto=id_sujeto_de(
            doc.get("carpeta_reconstruccion") or doc.get("paciente_id", "")
        ),
        fecha_reconstruccion=doc.get("fecha_reconstruccion"),
        carpeta_reconstruccion=doc.get("carpeta_reconstruccion"),
        algoritmo=doc.get("algoritmo"),
        created_at=doc.get("createdAt"),
        modo=doc.get("modo"),
        serie=doc.get("serie"),
        modelo=doc.get("modelo"),
        n_pixels_fit=doc.get("n_pixels_fit"),
        elapsed_s=doc.get("elapsed_s"),
        n_echoes=doc.get("n_echoes"),
        area_cortical_px=doc.get("area_cortical_px"),
        area_marrow_px=doc.get("area_marrow_px"),
        wf_separation_ref=doc.get("wf_separation_ref"),
        segmentation_ref=doc.get("segmentation_ref"),
        # Sólo separaciones: qué entró a hmrGC. None en las anteriores al registro.
        entrada_hmrgc=doc.get("entrada_hmrgc"),
        fase_preservada=doc.get("fase_preservada"),
        files=doc.get("files"),
        base_url=base_url,
    )


@router.get(
    "/history",
    response_model=HistoryResponse,
    summary="Historial combinado (segmentación + WF + T2 maps)",
    description=(
        "Retorna los 3 tipos de artefactos (segmentación, separación A/G, mapas T2) "
        "ordenados por fecha de creación descendente. Si Parse Server no está "
        "configurado, devuelve lista vacía sin error."
    ),
)
async def list_history(
    paciente_id: Optional[str] = Query(None, description="Filtrar por ID de paciente"),
    limit: int = Query(200, ge=1, le=500),
) -> HistoryResponse:
    docs = await asyncio.to_thread(parse_service.list_history, paciente_id, limit)
    items = [_doc_to_item(d) for d in docs]
    return HistoryResponse(total=len(items), items=items)


@router.get(
    "/history/facets",
    response_model=HistoryFacetsResponse,
    summary="Versión compacta del historial (para selectores en cascada)",
)
async def list_history_facets(
    fecha_desde: Optional[str] = Query(None, description="YYYY-MM-DD inclusivo"),
    fecha_hasta: Optional[str] = Query(None, description="YYYY-MM-DD inclusivo"),
    limit: int = Query(500, ge=1, le=2000),
) -> HistoryFacetsResponse:
    docs = await asyncio.to_thread(parse_service.list_history, None, limit)
    facets: List[HistoryFacet] = []
    for d in docs:
        fecha = d.get("fecha_reconstruccion") or ""
        if fecha_desde and fecha < fecha_desde:
            continue
        if fecha_hasta and fecha > fecha_hasta:
            continue
        job_id = d.get("segmentation_id") or d.get("t2_map_id") or d.get("wf_id") or ""
        facets.append(HistoryFacet(
            kind=d.get("_kind", "t2_map"),
            job_id=job_id,
            paciente_id=d.get("paciente_id", ""),
            fecha_reconstruccion=fecha or None,
            algoritmo=d.get("algoritmo"),
            created_at=d.get("createdAt"),
        ))
    return HistoryFacetsResponse(total=len(facets), items=facets)


@router.get(
    "/history/{object_id}",
    response_model=HistoryItem,
    summary="Detalle de un doc por objectId de Parse",
    responses={
        404: {"description": "No encontrado en Parse"},
    },
)
async def get_history_item(
    object_id: str,
    kind: Literal["segmentation", "t2_map", "wf"] = Query(
        ..., description="Tipo del doc — necesario porque cada colección tiene su propio objectId",
    ),
) -> HistoryItem:
    cls = _KIND_TO_CLASS[kind]
    doc = await asyncio.to_thread(parse_service._get_by_id, cls, object_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{kind} con objectId '{object_id}' no encontrado en Parse",
        )
    doc["_kind"] = kind
    return _doc_to_item(doc)
