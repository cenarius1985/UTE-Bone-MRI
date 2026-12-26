"""
Schemas para Etapa 10 — Historial y facetas.
"""

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel


HistoryKind = Literal["segmentation", "t2_map", "wf"]


class HistoryItem(BaseModel):
    """Entrada individual del historial (cualquiera de los 3 tipos)."""

    kind: HistoryKind
    object_id: str
    job_id: str                              # seg_id | t2_map_id | wf_id
    paciente_id: str
    id_sujeto: str = ""                      # == Paciente.codigo_estudio (ver app/core/identidad.py)
    fecha_reconstruccion: Optional[str] = None
    carpeta_reconstruccion: Optional[str] = None
    algoritmo: Optional[str] = None
    created_at: Optional[str] = None

    # Campos opcionales según el tipo
    modo: Optional[str] = None
    serie: Optional[str] = None              # "water" | "fat" | None
    modelo: Optional[str] = None
    n_pixels_fit: Optional[int] = None
    elapsed_s: Optional[float] = None
    n_echoes: Optional[int] = None
    area_cortical_px: Optional[int] = None
    area_marrow_px: Optional[int] = None

    # Refs a otros jobs
    wf_separation_ref: Optional[str] = None
    segmentation_ref: Optional[str] = None

    # Sólo separaciones (kind="wf"): qué entró a hmrGC. `fase_preservada` es
    # None en las anteriores al registro explícito del dato.
    entrada_hmrgc: Optional[str] = None
    fase_preservada: Optional[bool] = None

    files: Optional[Dict[str, str]] = None

    # URL pública del directorio del job (nginx alias) — el frontend hace
    # `{base_url}/{filename}` para descargar archivos individuales.
    # Sin esto el cliente no puede distinguir layout plano legacy vs jerárquico
    # y termina construyendo URLs incorrectas → 404.
    base_url: Optional[str] = None


class HistoryResponse(BaseModel):
    total: int
    items: List[HistoryItem]


class HistoryFacet(BaseModel):
    """Versión compacta para selectores en cascada (fecha → paciente → job)."""

    kind: HistoryKind
    job_id: str
    paciente_id: str
    fecha_reconstruccion: Optional[str] = None
    algoritmo: Optional[str] = None
    created_at: Optional[str] = None


class HistoryFacetsResponse(BaseModel):
    total: int
    items: List[HistoryFacet]


class DeleteCascadeResponse(BaseModel):
    """Resultado de un DELETE en cascada."""

    job_id: str
    parse: Dict[str, int]                    # docs borrados por colección
    disk_deleted: bool
    disk_error: Optional[str] = None
    job_removed_from_memory: bool = False
    cascade_deleted: List[str] = []          # ids derivados borrados (water/fat de un wf)
