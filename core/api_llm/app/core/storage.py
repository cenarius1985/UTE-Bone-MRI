"""
Helper de storage para análisis LLM.

Layout plano (un job_id por carpeta):
  {LLM_ANALYSIS_DIR}/{llm_YYYYMMDD_HHMMSS_6hex}/
      ├── prompt.txt        ← UTF-8, prompt completo enviado al modelo
      ├── response.txt      ← UTF-8, respuesta del modelo
      ├── context.json      ← opcional: payload estructurado del consumer
      └── metadata.json     ← tokens, latencia, modelo, source, refs, parse_id
"""

import json
import logging
import re
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

import aiofiles

from app.core.config import LLM_ANALYSIS_DIR


logger = logging.getLogger(__name__)


_JOB_ID_RE = re.compile(r"^llm_\d{8}_\d{6}_[0-9a-f]{6}$")


def is_valid_job_id(job_id: str) -> bool:
    """Valida que el job_id matchee el patrón estricto — anti path-traversal."""
    return bool(_JOB_ID_RE.match(job_id))


def build_job_path(job_id: str) -> Path:
    """Ruta de un job. Falla si el job_id no matchea el patrón."""
    if not is_valid_job_id(job_id):
        raise ValueError(f"job_id inválido: {job_id!r}")
    return Path(LLM_ANALYSIS_DIR) / job_id


def safe_path(job_id: str, *rel: str) -> Path:
    """Combina job_id + segmentos relativos rechazando traversal."""
    if not is_valid_job_id(job_id):
        raise ValueError(f"job_id inválido: {job_id!r}")
    for r in rel:
        if "/" in r or "\\" in r or ".." in r:
            raise ValueError(f"segmento inválido: {r!r}")
    return Path(LLM_ANALYSIS_DIR).joinpath(job_id, *rel)


# ── Escritura asíncrona ───────────────────────────────────────────────────────


async def write_job_artifacts(
    job_id: str,
    *,
    prompt: str,
    response: str,
    metadata: dict,
    context: Optional[dict] = None,
) -> Path:
    """Escribe los 3-4 archivos del job y devuelve la carpeta."""
    job_dir = build_job_path(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)

    async with aiofiles.open(job_dir / "prompt.txt", "w", encoding="utf-8") as f:
        await f.write(prompt)
    async with aiofiles.open(job_dir / "response.txt", "w", encoding="utf-8") as f:
        await f.write(response)
    async with aiofiles.open(job_dir / "metadata.json", "w", encoding="utf-8") as f:
        await f.write(json.dumps(metadata, ensure_ascii=False, indent=2))
    if context is not None:
        async with aiofiles.open(job_dir / "context.json", "w", encoding="utf-8") as f:
            await f.write(json.dumps(context, ensure_ascii=False, indent=2))
    return job_dir


def read_job_artifacts(job_id: str) -> Optional[dict]:
    """Lee los artefactos de un job de disco. Devuelve dict o None si no existe."""
    job_dir = build_job_path(job_id)
    if not job_dir.is_dir():
        return None
    meta_path = job_dir / "metadata.json"
    if not meta_path.is_file():
        return None
    try:
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("metadata.json corrupto en %s: %s", job_id, exc)
        return None

    prompt_path = job_dir / "prompt.txt"
    response_path = job_dir / "response.txt"
    context_path = job_dir / "context.json"

    return {
        "job_id": job_id,
        "metadata": metadata,
        "prompt": prompt_path.read_text(encoding="utf-8") if prompt_path.is_file() else "",
        "response": response_path.read_text(encoding="utf-8") if response_path.is_file() else "",
        "context": (
            json.loads(context_path.read_text(encoding="utf-8"))
            if context_path.is_file() else None
        ),
    }


def delete_job(job_id: str) -> bool:
    """Borra la carpeta del job en disco. Devuelve True si existía."""
    job_dir = build_job_path(job_id)
    if not job_dir.is_dir():
        return False
    for child in sorted(job_dir.rglob("*"), reverse=True):
        if child.is_file() or child.is_symlink():
            child.unlink(missing_ok=True)
        elif child.is_dir():
            child.rmdir()
    job_dir.rmdir()
    return True


# ── Iteración para historial ──────────────────────────────────────────────────


def iter_job_dirs() -> Iterable[Tuple[str, Path]]:
    """Yields (job_id, job_dir) para todos los jobs persistidos."""
    root = Path(LLM_ANALYSIS_DIR)
    if not root.exists():
        return
    for entry in sorted(root.iterdir(), reverse=True):
        if entry.is_dir() and is_valid_job_id(entry.name):
            yield entry.name, entry


def scan_disk_history(
    *,
    source: Optional[str] = None,
    consumer_ref: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> List[dict]:
    """
    Construye un listado de jobs persistidos desde `metadata.json`. Filtros
    opcionales por source/consumer_ref. Sólo devuelve metadatos (no el texto
    completo) — para eso usar GET /api/v1/analyze/{job_id}.
    """
    items: List[dict] = []
    for job_id, job_dir in iter_job_dirs():
        meta_path = job_dir / "metadata.json"
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            continue

        if source is not None and meta.get("source") != source:
            continue
        if consumer_ref is not None and meta.get("consumer_ref") != consumer_ref:
            continue

        items.append({
            "job_id": job_id,
            "source": meta.get("source"),
            "consumer_ref": meta.get("consumer_ref"),
            "model": meta.get("model"),
            "status": meta.get("status", "completed"),
            "tokens_input": meta.get("tokens_input"),
            "tokens_output": meta.get("tokens_output"),
            "latency_ms": meta.get("latency_ms"),
            "created_at": meta.get("created_at"),
            "completed_at": meta.get("completed_at"),
            "parse_object_id": meta.get("parse_object_id"),
            "prompt_preview": (meta.get("prompt_preview") or "")[:200],
        })

    items.sort(key=lambda d: d.get("created_at") or "", reverse=True)
    return items[offset : offset + limit]
