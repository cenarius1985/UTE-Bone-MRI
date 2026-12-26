"""
Configuración central de la API Remote Sync (respaldo remoto Neon Postgres).
"""

import os

import pytz

# ── Parse Server (almacena la configuración remota cifrada) ─────────────────────
PARSE_SERVER_URL: str = os.environ.get("PARSE_SERVER_URL", "http://backend-server:1337/parse")
PARSE_APP_ID: str = os.environ.get("PARSE_APP_ID", "")
PARSE_MASTER_KEY: str = os.environ.get("PARSE_MASTER_KEY", "")
# Clase Parse donde se persiste la config remota (singleton por provider).
PARSE_CLASS_REMOTE_CONFIG: str = "RemoteStorageConfig"

# ── Cifrado del connection string en reposo ─────────────────────────────────────
# Secreto desde el que se deriva la clave Fernet. DEBE definirse en producción
# (solo necesario para la config guardada vía formulario en Mongo).
REMOTE_CONFIG_SECRET: str = os.environ.get("REMOTE_CONFIG_SECRET", "")

# ── Fallback por entorno (DESARROLLO / TESTING) ─────────────────────────────────
# La fuente de verdad de la config remota es Mongo (RemoteStorageConfig, editable
# por el admin). Si NO hay config en Mongo, se usa esta variable como defecto.
# Connection string completo de Neon (pooler) con la password embebida:
NEON_DATABASE_URL_DEFAULT: str = os.environ.get("NEON_DATABASE_URL", "")

# ── Neon Object Storage (S3-compatible) — binarios de adjuntos ─────────────────
NEON_S3_ENDPOINT: str = os.environ.get("AWS_ENDPOINT_URL_S3", "")
NEON_S3_ACCESS_KEY_ID: str = os.environ.get("AWS_ACCESS_KEY_ID", "")
NEON_S3_SECRET_ACCESS_KEY: str = os.environ.get("AWS_SECRET_ACCESS_KEY", "")
NEON_S3_REGION: str = os.environ.get("AWS_REGION", "us-east-2")
NEON_S3_BUCKET: str = os.environ.get("NEON_S3_BUCKET", "data")

# ── Zona horaria ───────────────────────────────────────────────────────────────
TIMEZONE = pytz.timezone("America/Santiago")

# ── API ────────────────────────────────────────────────────────────────────────
API_PREFIX: str = "/api/v1"
APP_TITLE: str = "MRI-US — API Remote Sync (Neon Postgres)"
APP_VERSION: str = "2.0.0"
APP_DESCRIPTION: str = (
    "Servicio paralelo de configuración y sincronización con Neon Postgres "
    "(base remota de MRI-US). Almacena (cifrada) la cadena de conexión y "
    "permite escribir/leer registros de pacientes como segunda salida, "
    "sin reemplazar los datos locales en MongoDB."
)

# ── Servidor ───────────────────────────────────────────────────────────────────
HOST: str = os.environ.get("API_HOST", "0.0.0.0")
PORT: int = int(os.environ.get("API_PORT", "8006"))
RELOAD: bool = os.environ.get("API_RELOAD", "false").lower() == "true"
