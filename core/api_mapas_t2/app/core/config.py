"""
Configuración central de la API Mapas T2 (hueso cortical + separación agua/grasa hmrGC).
"""

import os
from typing import Literal, get_args
import pytz

# ── Rutas de volúmenes ─────────────────────────────────────────────────────────
# /results → resultados de reconstrucción (lectura libre desde la API;
#            la API escribe `magnitude_alineadas/` dentro del árbol — los originales no se tocan)
RESULTS_DIR: str = os.environ.get("RESULTS_DIR", "/results")

# /mapas_t2_analysis → salida de mapas T2, segmentaciones, WF separations, overlays
MAPAS_T2_DIR: str = os.environ.get("MAPAS_T2_DIR", "/mapas_t2_analysis")

# ── Zona horaria ───────────────────────────────────────────────────────────────
TIMEZONE = pytz.timezone("America/Santiago")

# ── API ────────────────────────────────────────────────────────────────────────
API_PREFIX: str = "/api/v1"
APP_TITLE: str = "MRI-US — API Mapas T2 (Hueso Cortical + hmrGC)"
APP_VERSION: str = "1.0.0"
APP_DESCRIPTION: str = (
    "API REST para cálculo de mapas T2* píxel a píxel sobre hueso cortical, "
    "con y sin separación agua/grasa mediante hmrGC. Replica el flujo de "
    "api_modelo_tricomponente como core independiente."
)

# ── Parse Server ───────────────────────────────────────────────────────────────
PARSE_SERVER_URL: str = os.environ.get("PARSE_SERVER_URL", "http://backend-server:1337/parse")
PARSE_APP_ID: str = os.environ.get("PARSE_APP_ID", "")
PARSE_MASTER_KEY: str = os.environ.get("PARSE_MASTER_KEY", "")

# Colecciones Parse de este core (ver Etapa 10)
PARSE_CLASS_T2MAP: str = "MapasT2"
PARSE_CLASS_WF: str = "SeparacionAguaGrasa"
PARSE_CLASS_SEGMENTATION: str = "SegmentacionCortical"
PARSE_CLASS_PACIENTE: str = "Paciente"

# ── Servidor ───────────────────────────────────────────────────────────────────
HOST: str = os.environ.get("API_HOST", "0.0.0.0")
PORT: int = int(os.environ.get("API_PORT", "8003"))
RELOAD: bool = os.environ.get("API_RELOAD", "false").lower() == "true"

# ── Algoritmos de reconstrucción disponibles ───────────────────────────────────
ReconstructionAlgorithm = Literal[
    "cs", "rss", "sense", "control", "m1", "m2", "m3", "m4", "w4d",
    "uniform", "weighted", "fisher", "fft", "mrireco",
]
VALID_ALGORITHMS = set(get_args(ReconstructionAlgorithm))
VALID_IMAGE_TYPES = {"magnitude", "phase", "real", "imaginary"}
