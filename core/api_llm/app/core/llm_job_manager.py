"""
Gestor in-memory de jobs LLM asíncronos.

Mismo patrón que `t2_job_manager.py` de mapas_t2 (FSM PENDING → RUNNING →
COMPLETED/FAILED + soporte de cancelación cooperativa).
"""

import asyncio
from datetime import datetime
from typing import Dict, Optional

from app.core.config import API_PREFIX, TIMEZONE
from app.core.id_utils import gen_id


class LLMJob:
    """Estructura interna de un job LLM."""

    def __init__(
        self,
        *,
        source: str,
        model: str,
        prompt_preview: str,
        consumer_ref: Optional[str] = None,
    ) -> None:
        self.job_id: str = gen_id("llm")
        self.status: str = "PENDING"
        self.created_at: datetime = datetime.now(tz=TIMEZONE)
        self.completed_at: Optional[datetime] = None
        # Input echo
        self.source = source
        self.model = model
        self.consumer_ref = consumer_ref
        self.prompt_preview = prompt_preview[:200]
        # Result echo
        self.response: Optional[str] = None
        self.tokens_input: Optional[int] = None
        self.tokens_output: Optional[int] = None
        self.latency_ms: Optional[float] = None
        self.parse_object_id: Optional[str] = None
        self.error: Optional[str] = None
        # Cancelación cooperativa
        self.cancel_event: asyncio.Event = asyncio.Event()

    @property
    def poll_url(self) -> str:
        return f"{API_PREFIX}/analyze/{self.job_id}"

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "source": self.source,
            "model": self.model,
            "consumer_ref": self.consumer_ref,
            "prompt_preview": self.prompt_preview,
            "response": self.response,
            "tokens_input": self.tokens_input,
            "tokens_output": self.tokens_output,
            "latency_ms": self.latency_ms,
            "parse_object_id": self.parse_object_id,
            "error": self.error,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "poll_url": self.poll_url,
        }


class LLMJobManager:
    """Almacén singleton de jobs LLM en memoria."""

    def __init__(self) -> None:
        self._store: Dict[str, LLMJob] = {}

    def create(self, **kwargs) -> LLMJob:
        job = LLMJob(**kwargs)
        self._store[job.job_id] = job
        return job

    def get(self, job_id: str) -> Optional[LLMJob]:
        return self._store.get(job_id)

    def mark_running(self, job_id: str) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = "RUNNING"

    def mark_completed(self, job_id: str, **fields) -> None:
        job = self._store.get(job_id)
        if not job:
            return
        job.status = "COMPLETED"
        job.completed_at = datetime.now(tz=TIMEZONE)
        for k, v in fields.items():
            if hasattr(job, k):
                setattr(job, k, v)

    def mark_failed(self, job_id: str, error: str) -> None:
        job = self._store.get(job_id)
        if not job:
            return
        job.status = "FAILED"
        job.completed_at = datetime.now(tz=TIMEZONE)
        job.error = error

    def cancel(self, job_id: str) -> bool:
        """Solicita cancelación cooperativa. Retorna True si el job existe."""
        job = self._store.get(job_id)
        if not job:
            return False
        job.cancel_event.set()
        return True

    def remove(self, job_id: str) -> bool:
        """Elimina el job del store en memoria."""
        return self._store.pop(job_id, None) is not None


# Singleton compartido
llm_job_manager = LLMJobManager()
