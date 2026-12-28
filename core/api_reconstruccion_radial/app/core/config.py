"""
Configuración central de la API de Reconstrucción Radial.
Todas las rutas de volúmenes y ajustes de entorno se leen desde aquí.
"""

import os
from typing import List

import pytz  # Python 3.8 compatible (zoneinfo es 3.9+)

# ── Rutas de volúmenes montados en Docker ──────────────────────────────────────
# /data   → carpeta de entrada (montada read-only desde el host, puede ser >1 GB)
# /results → carpeta de salida (montada read-write desde el host)
DATA_DIR: str = os.environ.get("DATA_DIR", "/data")
RESULTS_DIR: str = os.environ.get("RESULTS_DIR", "/results")
# Raw data ya extraído por rawdata-api (montado read-only). Si existe una
# extracción previa para la carpeta de entrada, se reutiliza y se omite el PASO 1.
EXTRACTED_DIR: str = os.environ.get("EXTRACTED_DIR", "/extracted")
# Subidas del módulo LIBRE (k-spaces/trayectorias inyectables, PRD 09)
UPLOADS_DIR: str = os.environ.get("UPLOADS_DIR", "/uploads_libre")

# Rutas en el host (pasadas desde docker-compose para mostrar al usuario)
HOST_DATA_DIR: str = os.environ.get("HOST_DATA_DIR", "")
HOST_RESULTS_DIR: str = os.environ.get("HOST_RESULTS_DIR", "")

# ── Zona horaria Chile ─────────────────────────────────────────────────────────
TIMEZONE = pytz.timezone("America/Santiago")

# ── API ────────────────────────────────────────────────────────────────────────
API_PREFIX: str = "/api/v1"
APP_TITLE: str = "MRI-US — API Reconstrucción Radial"
APP_VERSION: str = "1.0.0"
APP_DESCRIPTION: str = (
    "API REST para reconstrucción radial de imágenes MRI usando "
    "Julia/CUDA.jl. Permite lanzar reconstrucciones, monitorear jobs "
    "y servir los resultados al frontend Next.js."
)

# ── Reconstrucción ─────────────────────────────────────────────────────────────
# Algoritmos disponibles. Radial (deben coincidir con src/reconstruccion.py):
# cs, sense, rss — se puede elegir un subconjunto.
# "fft" es el baseline del tipo cartesiana (IFFT+RMS; su avanzado es "sense").
JOINT_ALGORITHMS = ["control","m1","m2","m3","m4","w4d","uniform","weighted","fisher"]
AVAILABLE_ALGORITHMS: List[str] = ["cs", "sense", "rss", "fft", "mrireco", *JOINT_ALGORITHMS]
RESULT_ALGORITHMS = [*AVAILABLE_ALGORITHMS, "epi_full", "epi_pocs"]
DEFAULT_ALGORITHMS: List[str] = ["cs", "sense", "rss"]

# ── Tipos de reconstrucción ────────────────────────────────────────────────────
# "radial"    → pipeline UTE radial multi-eco con CUDA.jl (cs/sense/rss), el
#               histórico: input = CARPETA con .dat por eco + ktraj_data.
# "cartesiana"→ puerto de SIEMENSFile (CUDA.jl): localizer
#               2D multi-stack y 3D tipo MPRAGE. Input = UN archivo .dat.
TIPOS_RECONSTRUCCION: List[str] = ["radial", "cartesiana", "libre"]
TIPO_DEFECTO: str = "radial"
#: Carpeta de salida del tipo cartesiana dentro del job (análoga a cs/sense/rss).
ALGORITMO_CARTESIANA: str = "fft"

# Nombre esperado del archivo de trayectorias
KTRAJ_NPZ_NAME: str = "ktraj_data.npz"
KTRAJ_MAT_NAME: str = "ktraj_data.mat"

# ── Servidor ───────────────────────────────────────────────────────────────────
HOST: str = os.environ.get("API_HOST", "0.0.0.0")
PORT: int = int(os.environ.get("API_PORT", "8000"))
RELOAD: bool = os.environ.get("API_RELOAD", "false").lower() == "true"
