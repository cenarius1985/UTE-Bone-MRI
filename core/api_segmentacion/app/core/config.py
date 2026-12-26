"""
Configuración central de la API Segmentación Ósea (hueso cortical con algoritmos
metaheurísticos).

Core independiente — replica la estructura de `api_modelo_tricomponente` /
`api_mapas_t2` pero NO comparte código en runtime (ver runbook
docs/runbooks/contexto-segmentacion-osea-metaheuristica.md).
"""

import os
from typing import Literal, get_args
import pytz

# ── Rutas de volúmenes ─────────────────────────────────────────────────────────
# /results → resultados de reconstrucción (sólo lectura — este core nunca escribe
#            dentro del árbol de reconstrucción).
RESULTS_DIR: str = os.environ.get("RESULTS_DIR", "/results")

# /segmentacion_analysis → salida del core: máscaras, overlays, mediciones de grosor.
SEGMENTACION_DIR: str = os.environ.get("SEGMENTACION_DIR", "/segmentacion_analysis")

# /patient_files → archivos cargados desde registro-paciente (los escribe
# tricomponent-api). SÓLO LECTURA — la fuente DICOM (T1 3D / localizer 2D) lee de aquí
# los .dcm de la categoría "imagenes". Ver runbook
# docs/runbooks/contexto-segmentacion-fuente-dicom-t1-localizer.md.
PATIENT_FILES_DIR: str = os.environ.get("PATIENT_FILES_DIR", "/patient_files")

# Agrupador (nivel "date") de los jobs derivados de la fuente DICOM dentro de
# SEGMENTACION_DIR → SEGMENTACION_DIR/{DICOM_GROUP}/{src_id}/... (reusa build_job_path).
DICOM_GROUP: str = "dicom"

# ── Zona horaria ───────────────────────────────────────────────────────────────
TIMEZONE = pytz.timezone("America/Santiago")

# ── API ────────────────────────────────────────────────────────────────────────
API_PREFIX: str = "/api/v1"
APP_TITLE: str = "MRI-US — API Segmentación Ósea (Metaheurística)"
APP_VERSION: str = "1.0.0"
APP_DESCRIPTION: str = (
    "API REST para segmentación de hueso cortical mediante umbralización "
    "multinivel con algoritmos metaheurísticos (Mealpy: TSO, HBA, BES, GWO, HHO, "
    "CSA, WOA, SCSO) y funciones objetivo Kapur/Otsu/Tsallis. Incluye selección de "
    "máscara, relleno y suavizado morfológico (OpenCV) y medición de grosor "
    "cortical con cruz. Core independiente, replica el flujo de api_mapas_t2."
)

# ── Parse Server ───────────────────────────────────────────────────────────────
PARSE_SERVER_URL: str = os.environ.get("PARSE_SERVER_URL", "http://backend-server:1337/parse")
PARSE_APP_ID: str = os.environ.get("PARSE_APP_ID", "")
PARSE_MASTER_KEY: str = os.environ.get("PARSE_MASTER_KEY", "")

# Colecciones Parse de este core (ver Etapa 15)
PARSE_CLASS_SEGMENTACION: str = "SegmentacionOsea"
PARSE_CLASS_GROSOR: str = "GrosorCortical"
PARSE_CLASS_PACIENTE: str = "Paciente"
# Colección de archivos adjuntos del paciente (la escribe tricomponent-api desde
# registro-paciente). Se consulta en solo lectura para descubrir los .dcm por sujeto.
PARSE_CLASS_PACIENTE_ARCHIVO: str = "PacienteArchivo"

# ── Servidor ───────────────────────────────────────────────────────────────────
HOST: str = os.environ.get("API_HOST", "0.0.0.0")
PORT: int = int(os.environ.get("API_PORT", "8008"))
RELOAD: bool = os.environ.get("API_RELOAD", "false").lower() == "true"

# ── Algoritmos de reconstrucción disponibles ───────────────────────────────────
ReconstructionAlgorithm = Literal[
    "cs", "rss", "sense", "control", "m1", "m2", "m3", "m4", "w4d",
    "uniform", "weighted", "fisher",
]
VALID_ALGORITHMS = set(get_args(ReconstructionAlgorithm))
VALID_IMAGE_TYPES = {
    "magnitude", "phase", "real", "imaginary",
    # Series ALINEADAS (ECC). Necesarias para segmentar en el mismo espacio en el
    # que se calcula el mapa T2 pixel-wise (feature "decaimiento rápido" de análisis-t2).
    "magnitude_alineadas", "phase_alineadas", "real_alineadas", "imaginary_alineadas",
}
