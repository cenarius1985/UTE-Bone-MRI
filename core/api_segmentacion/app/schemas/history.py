"""
Schemas del historial persistente (Etapa 15).
"""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class HistoryResponse(BaseModel):
    total: int
    source: str                       # "parse" | "disk"
    items: List[Dict[str, Any]]


class HistoryFacets(BaseModel):
    sujetos: List[str]
    fechas: List[str]
    kinds: List[str]


class HistoryDoc(BaseModel):
    object_id: Optional[str] = None
    doc: Dict[str, Any]
