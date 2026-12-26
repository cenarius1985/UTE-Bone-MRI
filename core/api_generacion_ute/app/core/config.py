"""
Configuración central de la API de Generación de Secuencias UTE.
Las rutas de volúmenes y ajustes de entorno se leen desde aquí.
"""

import os

import pytz

# ── Rutas de volúmenes montados en Docker ──────────────────────────────────────
# /secuencias → carpeta de salida (montada read-write desde el host)
#               Estructura: /secuencias/YYYY-MM-DD/HHMMSS_<job_id>/
SEQUENCES_DIR: str = os.environ.get("SEQUENCES_DIR", "/secuencias")

# ── Zona horaria Chile ─────────────────────────────────────────────────────────
TIMEZONE = pytz.timezone("America/Santiago")

# ── API ────────────────────────────────────────────────────────────────────────
API_PREFIX: str = "/api/v1"
APP_TITLE: str = "MRI-US — API Generación Secuencias UTE"
APP_VERSION: str = "1.0.0"
APP_DESCRIPTION: str = (
    "API REST para generación de secuencias UTE-2D con muestreo radial "
    "y Compressed Sensing usando PyPulseq. Permite generar secuencias "
    "individuales o en lote (barrido de TE) y descargar los archivos "
    ".seq y .npz de trayectoria k-space resultantes."
)

# ── Restricciones de parámetros ────────────────────────────────────────────────
# NOTA (S1, runbook actualizacion-secuencia.md): FOV_MIN/FOV_MAX/TE_MAX_US
# fueron ELIMINADAS — no tenían ningún consumidor (los rangos reales viven en
# app/schemas/sequence.py, que además admitía 140–200 mm, no 160–180). Dos
# fuentes de rango para el mismo parámetro es el mismo vicio que las
# constantes duplicadas del servicio.
BATCH_MAX_SEQUENCES: int = 50   # guard: máximo de secuencias en un batch

# ── Servidor ───────────────────────────────────────────────────────────────────
HOST: str = os.environ.get("API_HOST", "0.0.0.0")
PORT: int = int(os.environ.get("API_PORT", "8001"))
RELOAD: bool = os.environ.get("API_RELOAD", "false").lower() == "true"
