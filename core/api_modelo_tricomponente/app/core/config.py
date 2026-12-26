"""
Configuración central de la API Modelo Tricomponente T2*.
"""

import os
from typing import Literal, get_args
import pytz

# ── Rutas de volúmenes ─────────────────────────────────────────────────────────
# /results → resultados de reconstrucción (read-only)
RESULTS_DIR: str = os.environ.get("RESULTS_DIR", "/results")

# /analysis → salida de análisis T2* (gráficos, temporales)
ANALYSIS_DIR: str = os.environ.get("ANALYSIS_DIR", "/analysis")

# ── Zona horaria ───────────────────────────────────────────────────────────────
TIMEZONE = pytz.timezone("America/Santiago")

# ── API ────────────────────────────────────────────────────────────────────────
API_PREFIX: str = "/api/v1"
APP_TITLE: str = "MRI-US — API Análisis T2* Tricomponente"
APP_VERSION: str = "1.0.0"
APP_DESCRIPTION: str = (
    "API REST para análisis T2* de hueso cortical mediante modelo tricomponente "
    "Rician sobre imágenes MRI-UTE reconstruidas. Permite selección de ROI, "
    "alineación de imágenes y almacenamiento de resultados en Parse Server."
)

# ── Parse Server ───────────────────────────────────────────────────────────────
PARSE_SERVER_URL: str = os.environ.get("PARSE_SERVER_URL", "http://backend-server:1337/parse")
PARSE_APP_ID: str = os.environ.get("PARSE_APP_ID", "")
PARSE_MASTER_KEY: str = os.environ.get("PARSE_MASTER_KEY", "")
PARSE_CLASS_ANALYSIS: str = "AnalisisT2Star"
PARSE_CLASS_PACIENTE: str = "Paciente"
PARSE_CLASS_CAMPO_PACIENTE: str = "CampoPaciente"

# Los resultados del banco de pruebas viven en una colección APARTE, nunca en
# `AnalisisT2Star`. No es una preferencia de organización: un fantasma guardado
# entre los análisis reales es un dato inventado indistinguible de una medida.
#
# El aislamiento es ESTRUCTURAL, no un filtro. El historial clínico consulta
# `AnalisisT2Star` y por tanto no puede devolver sintéticos ni por error —
# mientras que un filtro `where: {es_sintetico: {$ne: true}}` se puede quitar,
# olvidar en un endpoint nuevo, o fallar en un documento sin el campo.
PARSE_CLASS_SINTETICO: str = "AnalisisSintetico"
#: Jobs del recálculo masivo (M9-bis: cola persistente). El job vivía en un
#: dict del proceso y moría con el contenedor; ahora vive aquí como los
#: análisis — Kubernetes revive el POD, esta clase mantiene la ejecución.
PARSE_CLASS_RECALC_JOB: str = "RecalcJobT2"

# Prefijo reservado para el paciente de un caso sintético. No puede existir de
# verdad, así que un `paciente_id` que empiece así jamás se confunde con alguien.
PREFIJO_PACIENTE_SINTETICO: str = "SIM-"

# ── Servidor ───────────────────────────────────────────────────────────────────
HOST: str = os.environ.get("API_HOST", "0.0.0.0")
PORT: int = int(os.environ.get("API_PORT", "8002"))
RELOAD: bool = os.environ.get("API_RELOAD", "false").lower() == "true"

# ── Algoritmos de reconstrucción disponibles ───────────────────────────────────
ReconstructionAlgorithm = Literal[
    "cs", "rss", "sense", "control", "m1", "m2", "m3", "m4", "w4d",
    "uniform", "weighted", "fisher", "fft", "mrireco",
]
VALID_ALGORITHMS = set(get_args(ReconstructionAlgorithm))
VALID_IMAGE_TYPES = {"magnitude", "phase", "real", "imaginary"}

# ── Carga masiva ───────────────────────────────────────────────────────────────
# Directorio donde se depositan los archivos organizados (vol: reconstruccion_radial/data)
# El reconstruction-api lo lee como /data:ro
RECONSTRUCTION_DATA_PATH: str = os.environ.get("RECONSTRUCTION_DATA_PATH", "/data_upload")

# Directorio temporal para chunks de upload
UPLOAD_TEMP_DIR: str = os.environ.get("UPLOAD_TEMP_DIR", "/tmp/carga")

# URL interna de reconstruction-api (misma red Docker)
RECONSTRUCTION_API_URL: str = os.environ.get("RECONSTRUCTION_API_URL", "http://reconstruction-api:8000")
