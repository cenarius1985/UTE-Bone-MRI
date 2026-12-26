"""
Configuración central de la API de Extracción de Raw Data.
Todas las rutas de volúmenes y ajustes de entorno se leen desde aquí.
"""

import os

import pytz  # Python 3.8+ compatible (zoneinfo es 3.9+)

# ── Rutas de volúmenes montados en Docker ──────────────────────────────────────
# /data      → carpeta de entrada (montada read-only desde el host) — archivos .dat
# /extracted → carpeta de salida (montada read-write desde el host) — archivos .npy
DATA_DIR: str = os.environ.get("DATA_DIR", "/data")
EXTRACTED_DIR: str = os.environ.get("EXTRACTED_DIR", "/extracted")

# Rutas en el host (pasadas desde docker-compose para mostrar al usuario)
HOST_DATA_DIR: str = os.environ.get("HOST_DATA_DIR", "")
HOST_EXTRACTED_DIR: str = os.environ.get("HOST_EXTRACTED_DIR", "")

# ── Zona horaria Chile ─────────────────────────────────────────────────────────
TIMEZONE = pytz.timezone("America/Santiago")

# ── API ────────────────────────────────────────────────────────────────────────
API_PREFIX: str = "/api/v1"
APP_TITLE: str = "MRI-US — API Extracción de Raw Data"
APP_VERSION: str = "1.0.0"
APP_DESCRIPTION: str = (
    "API REST para extraer raw data (k-space) de archivos .dat Siemens a "
    ".npy mediante Julia VD/VE y CUDA.jl opcional. Centraliza la extracción para que el resto de "
    "las APIs del sistema (reconstrucción, tricomponente, mapas T2) la "
    "reutilicen sin re-extraer."
)

# ── Extracción ───────────────────────────────────────────────────────────────────
# Número de extracciones concurrentes. La extracción NO usa TensorFlow, por lo que
# puede paralelizarse; arrancar conservador (archivos .dat pueden ser >1 GB).
MAX_WORKERS: int = int(os.environ.get("EXTRACTION_MAX_WORKERS", "2"))

# Sufijo del archivo .npy generado (debe coincidir con el del código científico)
NPY_SUFFIX: str = "_kspace_data_Python.npy"

# ── Servidor ───────────────────────────────────────────────────────────────────
HOST: str = os.environ.get("API_HOST", "0.0.0.0")
PORT: int = int(os.environ.get("API_PORT", "8005"))
RELOAD: bool = os.environ.get("API_RELOAD", "false").lower() == "true"
