"""
Schemas de asociación al análisis (Etapa 12).

Un `analysis_id` agrupa la cadena seg_ → mask_ → thk_ de una sesión, vinculada a
un `sujeto_id` (paciente) y a una reconstrucción.
"""

from typing import Dict, List, Optional
from pydantic import BaseModel


class AnalysisStartRequest(BaseModel):
    date: str
    folder: str


class AnalysisStartResponse(BaseModel):
    analysis_id: str
    sujeto_id: str
    date: str
    folder: str


class AnalysisSummary(BaseModel):
    """Resumen de un análisis (agrupación de jobs)."""
    analysis_id: str
    sujeto_id: Optional[str] = None
    date: Optional[str] = None
    folder: Optional[str] = None
    created_at: Optional[str] = None
    n_seg: int = 0
    n_mask: int = 0
    n_thk: int = 0
    preview_url: Optional[str] = None
    thickness_summary: Optional[dict] = None    # summary del último thk (tramo: overall)
    medicion: Optional[str] = None              # "punto" (cruz) | "tramo" (último thk)
    modo: Optional[str] = None                  # "metaheuristic" | "manual" (última máscara)
    area_cortical_mm2: Optional[float] = None   # área cortical de la última máscara
    area_marrow_mm2: Optional[float] = None      # área medular de la última máscara
    last_thk_id: Optional[str] = None           # último thk_ (para enlazar Excel/overlay)
    last_overlay_url: Optional[str] = None       # overlay del último grosor (preview rico)
    # Fuente de imagen (3ª actualización)
    source_type: str = "reconstruction"         # "reconstruction" | "dicom"
    dicom: Optional[dict] = None                 # {eje, indice, codigo_estudio, ...} si es DICOM


class AnalysisListResponse(BaseModel):
    total: int
    analyses: List[AnalysisSummary]


class AnalysisJob(BaseModel):
    job_id: str
    kind: str                  # segmentation | mask | thickness
    created_at: Optional[str] = None
    refs: Dict[str, Optional[str]] = {}
    files: Dict[str, str] = {}  # nombre relativo → URL pública


class AnalysisDetail(BaseModel):
    analysis_id: str
    sujeto_id: Optional[str] = None
    date: Optional[str] = None
    folder: Optional[str] = None
    reconstruccion: Optional[dict] = None
    seg: List[AnalysisJob] = []
    mask: List[AnalysisJob] = []
    thickness: List[AnalysisJob] = []
