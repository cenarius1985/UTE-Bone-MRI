"""Schemas del endpoint de historial."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class HistoryEntry(BaseModel):
    job_id: str
    source: Optional[str] = None
    consumer_ref: Optional[str] = None
    model: Optional[str] = None
    status: Optional[str] = None
    tokens_input: Optional[int] = None
    tokens_output: Optional[int] = None
    latency_ms: Optional[float] = None
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    parse_object_id: Optional[str] = None
    prompt_preview: Optional[str] = None


class HistoryPage(BaseModel):
    items: List[HistoryEntry]
    total: int
    limit: int
    offset: int
