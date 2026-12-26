"""Tests específicos de storage (escritura, lectura, escaneo de historial)."""

import json
import os
from pathlib import Path

import pytest


@pytest.mark.asyncio
async def test_write_and_read_round_trip():
    from app.core.storage import (
        build_job_path, read_job_artifacts, write_job_artifacts,
    )
    from app.core.id_utils import gen_id

    job_id = gen_id("llm")
    await write_job_artifacts(
        job_id,
        prompt="Hola, ¿qué onda?",
        response="Todo bien.",
        metadata={
            "job_id": job_id, "source": "script",
            "model": "test-model", "status": "completed",
            "tokens_input": 5, "tokens_output": 3,
            "latency_ms": 1234.5,
            "created_at": "2026-05-19T18:00:00-04:00",
            "completed_at": "2026-05-19T18:00:01-04:00",
        },
        context={"foo": "bar"},
    )

    job_dir = build_job_path(job_id)
    assert (job_dir / "prompt.txt").read_text(encoding="utf-8") == "Hola, ¿qué onda?"
    assert (job_dir / "response.txt").read_text(encoding="utf-8") == "Todo bien."
    ctx = json.loads((job_dir / "context.json").read_text(encoding="utf-8"))
    assert ctx == {"foo": "bar"}

    loaded = read_job_artifacts(job_id)
    assert loaded is not None
    assert loaded["metadata"]["tokens_input"] == 5
    assert loaded["response"] == "Todo bien."


@pytest.mark.asyncio
async def test_delete_job():
    from app.core.storage import delete_job, build_job_path, write_job_artifacts
    from app.core.id_utils import gen_id

    job_id = gen_id("llm")
    await write_job_artifacts(
        job_id, prompt="x", response="y",
        metadata={"job_id": job_id}, context=None,
    )
    assert build_job_path(job_id).is_dir()

    assert delete_job(job_id) is True
    assert not build_job_path(job_id).exists()
    assert delete_job(job_id) is False   # idempotente


@pytest.mark.asyncio
async def test_scan_disk_history_with_filters():
    from app.core.storage import scan_disk_history, write_job_artifacts
    from app.core.id_utils import gen_id

    # Crear 3 jobs con distintos sources
    jobs = []
    for source in ("frontend", "core:mapas-t2", "core:mapas-t2"):
        jid = gen_id("llm")
        await write_job_artifacts(
            jid, prompt="p", response="r",
            metadata={
                "job_id": jid, "source": source,
                "consumer_ref": "t2_xyz" if source == "core:mapas-t2" else None,
                "created_at": f"2026-05-19T18:00:00-04:00",
                "model": "test-model", "status": "completed",
            },
        )
        jobs.append(jid)

    all_items = scan_disk_history()
    sources = [it["source"] for it in all_items]
    assert "frontend" in sources
    # ≥2 porque otros tests del run comparten LLM_ANALYSIS_DIR (session-scoped tmpdir)
    assert sources.count("core:mapas-t2") >= 2

    filtered = scan_disk_history(source="frontend")
    assert all(it["source"] == "frontend" for it in filtered)

    by_ref = scan_disk_history(consumer_ref="t2_xyz")
    assert len(by_ref) >= 2
    assert all(it["consumer_ref"] == "t2_xyz" for it in by_ref)


def test_safe_path_rejects_traversal():
    from app.core.storage import safe_path
    from app.core.id_utils import gen_id

    jid = gen_id("llm")
    # Caso válido
    p = safe_path(jid, "metadata.json")
    assert p.name == "metadata.json"

    # Caso inválido
    with pytest.raises(ValueError):
        safe_path(jid, "../etc/passwd")
    with pytest.raises(ValueError):
        safe_path("not-a-real-id", "metadata.json")
