"""
Esquemas Pydantic para el dashboard MRI-UTE.
"""

from typing import Dict, List

from pydantic import BaseModel


class MonthCount(BaseModel):
    mes: str
    n: int


class PatientStats(BaseModel):
    total_pacientes: int = 0
    por_sexo: Dict[str, int] = {}
    #: SITIOS MEDIDOS: sujetos con ≥1 análisis por sitio efectivo
    #: (AnalisisT2Star.sitio_anatomico — un sujeto medido en tibia y peroné
    #: cuenta en ambos). Antes leía el declarado del registro, que era
    #: 'Tibia' en el 100 % de las fichas y hacía el donut mentiroso.
    por_sitio: Dict[str, int] = {}
    #: El declarado en la ficha del registro (Paciente.sitio_anatomico),
    #: aparte para trazabilidad — la UI no lo grafica.
    por_sitio_registro: Dict[str, int] = {}
    por_deporte: Dict[str, int] = {}
    por_condicion_riesgo: Dict[str, int] = {}
    porcentaje_farmaco: float = 0.0
    edad_media: float = 0.0
    edad_min: int = 0
    edad_max: int = 0
    imc_medio: float = 0.0
    frax_medio: float = 0.0
    frax_n: int = 0
    adquisiciones_por_mes: List[MonthCount] = []


class StudyStats(BaseModel):
    total_estudios: int = 0
    por_estado: Dict[str, int] = {}
    estudios_por_mes: List[MonthCount] = []
    media_echos_por_estudio: float = 0.0
    tasa_error: float = 0.0


class SitioT2(BaseModel):
    t2_bw_media: float = 0.0
    t2_pw_media: float = 0.0
    n: int = 0


class T2Stats(BaseModel):
    total_analisis: int = 0
    convergidos: int = 0
    porcentaje_convergencia: float = 0.0
    t2_bw_media: float = 0.0
    t2_bw_sd: float = 0.0
    t2_pw_media: float = 0.0
    t2_pw_sd: float = 0.0
    t2_bm_media: float = 0.0
    t2_bm_sd: float = 0.0
    t2_mono_media: float = 0.0
    t2_mono_sd: float = 0.0
    fraccion_bw_media: float = 0.0
    fraccion_pw_media: float = 0.0
    fraccion_bm_media: float = 0.0
    r2_medio: float = 0.0
    rmse_medio: float = 0.0
    por_algoritmo: Dict[str, int] = {}
    por_modelo: Dict[str, int] = {}
    por_sitio: Dict[str, SitioT2] = {}

    # ── PRD 15: transparencia de la agregación ─────────────────────────────
    # La cloud function ya no promedia TODO: los agregados científicos se
    # calculan sólo sobre originales no-SIM fiables. Sin estos campos el
    # frontend no puede decir sobre QUÉ n está cada número, ni distinguir
    # «pocos análisis» de «muchos excluidos». FastAPI FILTRA lo que no está
    # en el response_model: si no están aquí, no llegan.
    #: nº de análisis sobre los que se calcularon TODAS las medias de arriba
    n_usados: int = 0
    #: recálculos del masivo (t2r_*): duplicados con otros priors, fuera de
    #: las medias pero reportados — son trabajo, no ciencia
    n_recalculos: int = 0
    #: sujetos sintéticos del banco de pruebas (paciente SIM-*)
    n_banco: int = 0
    #: fiable === true / false / sin evaluar (previo a la feature de fiabilidad)
    n_fiable: int = 0
    n_no_fiable: int = 0
    n_sin_evaluar: int = 0
    #: % de fiables sobre EVALUADOS (los previos no cuentan en contra)
    fiables_pct: float = 0.0
    #: veredicto AICc (PRD 13): {'3-Comp-CS': n, '2-Comp-CS': n}
    por_recomendado: Dict[str, int] = {}
    n_sin_veredicto: int = 0
    #: análisis con al menos un pool podado por parsimonia (modo libre)
    n_pool_podado: int = 0


class DashboardStats(BaseModel):
    pacientes: PatientStats = PatientStats()
    estudios: StudyStats = StudyStats()
    t2star: T2Stats = T2Stats()
    generado_en: str = ""
