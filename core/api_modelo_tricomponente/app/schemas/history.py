"""
Schemas para el historial de análisis T2* (Etapa 5).
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel

from app.schemas.analysis import T2StarResults


def complex_verdict(doc, component=None):
    unified = doc.get("unified")
    if not isinstance(unified, dict):
        return None
    sectors = unified.get("sectors")
    if not isinstance(sectors, list) or len(sectors) != 1 or not isinstance(sectors[0],dict):
        return None
    if component is not None:
        values = sectors[0].get("components")
        result = values.get(component) if isinstance(values, dict) else None
    else:
        result = sectors[0].get("reliability")
    return result.get("reliable") if isinstance(result,dict) else None


class AnalysisHistoryItem(BaseModel):
    """Resumen de un análisis T2* almacenado en Parse Server."""
    object_id: str          # Parse objectId
    analysis_id: str        # job_id del servicio
    paciente_id: str
    fecha_reconstruccion: str
    carpeta_reconstruccion: str
    algoritmo: str
    fase_m2: Optional[bool] = None
    tipo_tejido: str
    usar_alineadas: bool
    usar_mle_rician: bool
    # Resultados compactos para listado
    t2_bw_us: Optional[float] = None
    t2_pw_us: Optional[float] = None
    t2_bm_us: Optional[float] = None
    t2_mono_us: Optional[float] = None
    r2_ajuste: Optional[float] = None
    rmse: Optional[float] = None
    converged: bool = False
    # None = analisis anterior a la comprobacion de topes (no se sabe).
    fiable: Optional[bool] = None
    fiable_complejo: Optional[bool] = None
    fiable_bw: Optional[bool] = None
    fiable_pw: Optional[bool] = None
    fiable_fat: Optional[bool] = None
    params_en_tope: List[str] = []
    motivos_fiabilidad: List[str] = []
    # Con qué supuestos se ajustó. El historial es donde los análisis se
    # comparan entre sí, así que es donde más falta hace distinguir un T2* de
    # médula MEDIDO de uno ASUMIDO. None = análisis anterior al selector; en
    # todos ellos el origen fue la ROI.
    origen_t2_bm: Optional[str] = None
    motor_ajuste: Optional[str] = None
    estimador_tricomp: Optional[str] = None
    sigma_ancla_us: Optional[float] = None
    t2_bm_ancla_us: Optional[float] = None
    priors_usados: Optional[Dict[str, Any]] = None
    modelo_recomendado: Optional[str] = None
    modelo_principal: str = "Mono"
    plot_url: Optional[str] = None
    created_at: Optional[str] = None   # ISO string desde Parse
    # Feature "selección por decaimiento rápido" — trazabilidad y fracciones
    modo_tejido: Optional[str] = None            # 'circulo' | 'libre' | 'pixeles'
    seleccion_percentile: Optional[float] = None
    seleccion_umbral_t2_us: Optional[float] = None
    seleccion_n_pixeles: Optional[int] = None
    # PRD 11: 'lineas_segmentacion' distingue las líneas del Mapa T2 (ambos
    # viajan como modo_tejido='pixeles'; None = Mapa T2 o análisis clásico).
    seleccion_origen: Optional[str] = None
    fraccion_agua: Optional[float] = None         # bw + pw
    fraccion_grasa: Optional[float] = None        # bm
    # Trazabilidad del lote multi-recon (una ROI → varias recons). None =
    # análisis single o anterior a M2; en ambos casos, lote no aplica.
    batch_id: Optional[str] = None
    batch_total: Optional[int] = None
    # M3: qué sección del set fue (multi-ROI cortical). None = single/anterior.
    roi_indice: Optional[int] = None
    etiqueta_roi: Optional[str] = None
    # M7-A: sitio anatómico EFECTIVO (análisis > registro) y de dónde salió.
    # None = análisis anterior a M7 (el sitio venía del registro si existía).
    sitio_anatomico: Optional[str] = None
    sitio_anatomico_origen: Optional[str] = None
    # M9: analysis_id del original si esto es un recálculo.
    recalculo_de: Optional[str] = None


class HistoryResponse(BaseModel):
    """Respuesta del endpoint GET /history."""
    total: int
    items: List[AnalysisHistoryItem]
