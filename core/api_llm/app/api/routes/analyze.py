"""
Endpoints de inferencia: sync, stream SSE, async job pattern.
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import AsyncIterator, Optional

import aiofiles
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from app.core.auth import require_api_key, require_source
from app.core.identity import Identidad, resolve_identity
from app.core.config import TIMEZONE
from app.core.llm_job_manager import llm_job_manager
from app.core.storage import build_job_path, delete_job, is_valid_job_id
from app.schemas.analyze import (
    AnalyzeAsyncResponse,
    AnalyzeRequest,
    AnalyzeResponse,
    JobStatusResponse,
    UpdateResponseRequest,
    UpdateResponseResult,
)
from app.services import llm_service, parse_service
from app.services.ollama_client import OllamaError, OllamaModelError, OllamaUnreachable


logger = logging.getLogger(__name__)


router = APIRouter(prefix="/analyze", tags=["Análisis"])


# ── POST /api/v1/analyze (sync) ──────────────────────────────────────────────


@router.post(
    "",
    response_model=AnalyzeResponse,
    dependencies=[Depends(require_api_key)],
)
async def analyze_sync(
    request: AnalyzeRequest,
    source: str = Depends(require_source),
    identidad: Identidad = Depends(resolve_identity),
):
    try:
        result = await llm_service.run_sync(
            request, source=source, user_id=identidad.clave_config
        )
    except OllamaUnreachable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))
    except OllamaModelError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    except OllamaError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))
    except llm_service.LLMServiceError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    return AnalyzeResponse(**result)


# ── POST /api/v1/analyze/stream (SSE) ────────────────────────────────────────


def _sse_format(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _sse_generator(
    request: AnalyzeRequest,
    source: str,
    user_id: Optional[str] = None,
) -> AsyncIterator[bytes]:
    try:
        async for evt, payload in llm_service.run_stream(request, source=source, user_id=user_id):
            yield _sse_format(evt, payload).encode("utf-8")
    except OllamaUnreachable as exc:
        yield _sse_format("error", {"error": str(exc), "kind": "unreachable"}).encode("utf-8")
    except OllamaModelError as exc:
        yield _sse_format("error", {"error": str(exc), "kind": "model_not_found"}).encode("utf-8")
    except OllamaError as exc:
        yield _sse_format("error", {"error": str(exc), "kind": "ollama_error"}).encode("utf-8")
    except llm_service.LLMServiceError as exc:
        yield _sse_format("error", {"error": str(exc), "kind": "bad_request"}).encode("utf-8")
    except Exception as exc:
        logger.exception("Stream LLM falló inesperadamente")
        yield _sse_format("error", {"error": str(exc), "kind": "internal"}).encode("utf-8")


@router.post(
    "/stream",
    dependencies=[Depends(require_api_key)],
)
async def analyze_stream(
    request: AnalyzeRequest,
    source: str = Depends(require_source),
    identidad: Identidad = Depends(resolve_identity),
):
    """SSE token-a-token. El frontend consume con fetch+ReadableStream o EventSource."""
    return StreamingResponse(
        _sse_generator(request, source, identidad.clave_config),
        media_type="text/event-stream",
        headers={
            # Importante para Nginx: ya está documentado proxy_buffering off
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ── POST /api/v1/analyze/async + GET / DELETE ────────────────────────────────


@router.post(
    "/async",
    response_model=AnalyzeAsyncResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_api_key)],
)
async def analyze_async(
    request: AnalyzeRequest,
    background_tasks: BackgroundTasks,
    source: str = Depends(require_source),
    identidad: Identidad = Depends(resolve_identity),
):
    try:
        job = await llm_service.run_async(request, source=source, user_id=identidad.clave_config)
    except llm_service.LLMServiceError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    background_tasks.add_task(
        llm_service.run_async_task, job.job_id, request, source,
        identidad.clave_config,
    )
    return AnalyzeAsyncResponse(job_id=job.job_id, poll_url=job.poll_url)


@router.get(
    "/{job_id}",
    response_model=JobStatusResponse,
    dependencies=[Depends(require_api_key)],
)
async def get_job(job_id: str):
    job = llm_job_manager.get(job_id)
    # SIEMPRE intentar cargar metadatos de disco para conocer edited/edited_at
    # (in-memory job no los rastrea — sólo viven en metadata.json).
    from app.core.storage import read_job_artifacts
    disk = None
    if is_valid_job_id(job_id):
        disk = read_job_artifacts(job_id)

    if job is None:
        if not is_valid_job_id(job_id):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"job_id inválido: {job_id!r}")
        if disk is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Job {job_id} no encontrado")
        m = disk["metadata"]
        return JobStatusResponse(
            job_id=job_id,
            status=m.get("status", "completed").upper(),
            poll_url=f"/api/v1/analyze/{job_id}",
            source=m.get("source", "unknown"),
            model=m.get("model", "unknown"),
            consumer_ref=m.get("consumer_ref"),
            prompt_preview=m.get("prompt_preview"),
            response=disk.get("response"),
            tokens_input=m.get("tokens_input"),
            tokens_output=m.get("tokens_output"),
            latency_ms=m.get("latency_ms"),
            parse_object_id=m.get("parse_object_id"),
            error=m.get("error"),
            created_at=m.get("created_at"),
            completed_at=m.get("completed_at"),
            edited=m.get("edited"),
            edited_at=m.get("edited_at"),
            edited_by=m.get("edited_by"),
        )

    # Job in-memory: merge con metadata de disco (si existe) para traer flags edited
    base = job.to_dict()
    if disk is not None:
        m = disk["metadata"]
        if m.get("edited"):
            base["response"] = disk.get("response") or base.get("response")
            base["edited"] = True
            base["edited_at"] = m.get("edited_at")
            base["edited_by"] = m.get("edited_by")
    return JobStatusResponse(**base)


@router.put(
    "/{job_id}/response",
    response_model=UpdateResponseResult,
    dependencies=[Depends(require_api_key)],
)
async def update_response(job_id: str, body: UpdateResponseRequest):
    """
    Sobrescribe `response.txt` con un texto editado por humano y marca
    `edited: true` en `metadata.json`. NO llama al modelo. Idempotente.
    """
    if not is_valid_job_id(job_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"job_id inválido: {job_id!r}")
    try:
        job_dir = build_job_path(job_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    if not job_dir.is_dir():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Job {job_id} no existe en disco")

    meta_path = job_dir / "metadata.json"
    if not meta_path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"metadata.json no encontrado para {job_id}")

    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR,
                            f"metadata.json corrupto: {exc}")

    edited_at = datetime.now(tz=TIMEZONE)
    meta["edited"] = True
    meta["edited_at"] = edited_at.isoformat()
    meta["edited_by"] = body.edited_by or "frontend"
    if body.note:
        meta["edit_note"] = body.note
    # Guardar preview del response editado (los 200 primeros chars)
    meta["response_preview"] = body.response[:200]

    # Escritura atómica simple: response primero, metadata después
    async with aiofiles.open(job_dir / "response.txt", "w", encoding="utf-8") as f:
        await f.write(body.response)
    async with aiofiles.open(meta_path, "w", encoding="utf-8") as f:
        await f.write(json.dumps(meta, ensure_ascii=False, indent=2))

    # Actualizar también el job in-memory si existe
    job = llm_job_manager.get(job_id)
    if job is not None:
        job.response = body.response

    return UpdateResponseResult(
        job_id=job_id,
        response=body.response,
        edited=True,
        edited_at=edited_at,
        edited_by=meta["edited_by"],
        note=body.note,
    )


@router.delete(
    "/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_api_key)],
)
async def delete_job_endpoint(job_id: str):
    job = llm_job_manager.get(job_id)
    parse_oid = job.parse_object_id if job else None
    if job and job.status == "RUNNING":
        llm_job_manager.cancel(job_id)
    llm_job_manager.remove(job_id)
    try:
        delete_job(job_id)  # disco
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"job_id inválido: {job_id!r}")
    if parse_oid:
        await parse_service.delete_analysis(parse_oid)
    return None
