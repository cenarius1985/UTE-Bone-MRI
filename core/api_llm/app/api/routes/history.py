"""
GET /api/v1/history — listado paginado de análisis previos.

Estrategia:
  • Si Parse está configurado → leer de Parse (autoritativo, mejor indexado).
  • Si no → escanear disco (`LLM_ANALYSIS_DIR`) y armar la lista desde
    `metadata.json` de cada job.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.core.auth import require_api_key
from app.core.storage import scan_disk_history
from app.schemas.history import HistoryEntry, HistoryPage
from app.services import parse_service


router = APIRouter(prefix="/history", tags=["Historial"])


def _normalize_parse_doc(doc: dict) -> dict:
    """Mapea campos de Parse (camelCase) al schema de HistoryEntry."""
    return {
        "job_id": doc.get("jobId"),
        "source": doc.get("source"),
        "consumer_ref": doc.get("consumerRef"),
        "model": doc.get("model"),
        "status": doc.get("status"),
        "tokens_input": doc.get("tokensInput"),
        "tokens_output": doc.get("tokensOutput"),
        "latency_ms": doc.get("latencyMs"),
        "created_at": doc.get("createdAt"),
        "completed_at": doc.get("updatedAt"),
        "parse_object_id": doc.get("objectId"),
        "prompt_preview": None,   # Parse no guarda el preview — viene de disco si lo querés
    }


@router.get(
    "",
    response_model=HistoryPage,
    dependencies=[Depends(require_api_key)],
)
async def history(
    source: Optional[str] = Query(default=None),
    consumer_ref: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    parse_items = await parse_service.query_history(
        source=source, consumer_ref=consumer_ref, limit=limit, skip=offset,
    )
    if parse_items:
        entries = [HistoryEntry(**_normalize_parse_doc(d)) for d in parse_items]
        return HistoryPage(items=entries, total=len(entries), limit=limit, offset=offset)

    # Fallback: disco
    disk_items = scan_disk_history(
        source=source, consumer_ref=consumer_ref, limit=limit, offset=offset,
    )
    entries = [HistoryEntry(**d) for d in disk_items]
    return HistoryPage(items=entries, total=len(entries), limit=limit, offset=offset)
