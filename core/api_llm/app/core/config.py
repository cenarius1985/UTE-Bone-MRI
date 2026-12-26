"""
Configuración central de la API LLM (fachada Ollama).

Todas las constantes leen de env vars con defaults sensatos para desarrollo local.
"""

import os
import pytz


# ── Backend Ollama ─────────────────────────────────────────────────────────────
OLLAMA_URL: str = os.environ.get("OLLAMA_URL", "")
LLM_MODEL: str = os.environ.get("LLM_MODEL", "")

# Timeouts del cliente HTTP a Ollama (segundos)
DEFAULT_TIMEOUT_S: float = float(os.environ.get("DEFAULT_TIMEOUT_S", "600"))
CONNECT_TIMEOUT_S: float = float(os.environ.get("CONNECT_TIMEOUT_S", "10"))

# Límite de tokens estimados en el prompt (caps de seguridad)
MAX_INPUT_TOKENS: int = int(os.environ.get("MAX_INPUT_TOKENS", "8192"))
MAX_OUTPUT_TOKENS: int = int(os.environ.get("MAX_OUTPUT_TOKENS", "2048"))
MAX_PAYLOAD_BYTES: int = int(os.environ.get("MAX_PAYLOAD_BYTES", str(1 * 1024 * 1024)))

# Defaults de generación (overridables por request.params)
DEFAULT_TEMPERATURE: float = float(os.environ.get("DEFAULT_TEMPERATURE", "0.2"))
DEFAULT_TOP_P: float = float(os.environ.get("DEFAULT_TOP_P", "0.9"))


# ── Persistencia en disco ──────────────────────────────────────────────────────
LLM_ANALYSIS_DIR: str = os.environ.get("LLM_ANALYSIS_DIR", "/llm_analysis")


# ── Zona horaria ───────────────────────────────────────────────────────────────
TIMEZONE = pytz.timezone("America/Santiago")


# ── API ────────────────────────────────────────────────────────────────────────
API_PREFIX: str = "/api/v1"
APP_TITLE: str = "MRI-US — API LLM (Pre-análisis multiproveedor)"
APP_VERSION: str = "0.1.0"
APP_DESCRIPTION: str = (
    "Fachada FastAPI multiproveedor para pre-análisis de resultados MRI. "
    "Corre contra el modelo LOCAL (Ollama) o contra un proveedor remoto "
    "—Gemini, Moonshot/Kimi, DeepSeek o Claude— según lo que cada usuario "
    "tenga activo en Ajustes. Las API keys son POR USUARIO y se guardan "
    "cifradas; nunca se devuelven en claro. Si el proveedor remoto falla se "
    "responde con el local y se avisa explícitamente en la respuesta. "
    "Endpoints síncronos, streaming SSE y job asíncrono. Consumible desde el "
    "frontend y otros cores backend."
)


# ── Parse Server ───────────────────────────────────────────────────────────────
PARSE_SERVER_URL: str = os.environ.get("PARSE_SERVER_URL", "http://backend-server:1337/parse")
PARSE_APP_ID: str = os.environ.get("PARSE_APP_ID", "")
PARSE_MASTER_KEY: str = os.environ.get("PARSE_MASTER_KEY", "")
PARSE_CLASS_LLM_ANALYSIS: str = "AnalisisLLM"

# Segundos que se cachea la validación de un session token (ver core/identity.py).
# Sin caché, cada análisis haría dos llamadas a Parse. El precio es que revocar
# una sesión tarda hasta este TTL en notarse aquí.
IDENTITY_CACHE_TTL_S: int = int(os.environ.get("IDENTITY_CACHE_TTL_S", "300"))

# Clases Parse donde viven las credenciales de proveedores y la selección activa,
# ambas por usuario (ver services/provider_config_service.py).
PARSE_CLASS_PROVIDER_CONFIG: str = "LLMProviderConfig"
PARSE_CLASS_ACTIVE_CONFIG: str = "LLMActiveConfig"

# Secreto del que se deriva la clave de cifrado de las API keys (core/crypto.py).
# ⚠️ Debe ser estable: si cambia, las claves guardadas dejan de descifrarse.
LLM_CONFIG_SECRET: str = os.environ.get("LLM_CONFIG_SECRET", "")

# Proveedores soportados. `ollama` es el local y NO lleva API key; `custom`
# es cualquier endpoint OpenAI-compatible (nube o backend local) que el
# usuario configura con base_url + modelo, y su clave es opcional.
PROVIDERS_SOPORTADOS: tuple[str, ...] = (
    "ollama",
    "gemini",
    "moonshot",
    "deepseek",
    "claude",
    "custom",
)
PROVIDER_LOCAL: str = "ollama"
PROVIDER_CUSTOM: str = "custom"


# ── Servidor ───────────────────────────────────────────────────────────────────
HOST: str = os.environ.get("API_HOST", "0.0.0.0")
PORT: int = int(os.environ.get("API_PORT", "8004"))
RELOAD: bool = os.environ.get("API_RELOAD", "false").lower() == "true"


# ── Auth ──────────────────────────────────────────────────────────────────────
# Si está vacío → API abierta (asume red Docker interna confiable).
# Si está seteado → se exige header X-API-Key salvo que venga X-Internal-Service.
INTERNAL_API_KEY: str = os.environ.get("LLM_INTERNAL_API_KEY", "")


# ── Sources válidos ───────────────────────────────────────────────────────────
# El header X-Source es obligatorio; estos son los valores aceptados.
# Patrón: "frontend" | "core:<nombre>" | "script"
VALID_SOURCE_PREFIXES = ("frontend", "core:", "script")


# ── System prompt por defecto ─────────────────────────────────────────────────
# Se prependa siempre — recuerda al modelo su rol y los disclaimers obligatorios.
DEFAULT_SYSTEM_PROMPT: str = (
    "Eres un asistente científico que ayuda a investigadores de MRI "
    "(resonancia magnética) a interpretar resultados cuantitativos. "
    "Respondes SIEMPRE en español, en tono técnico-conciso, evitando "
    "diagnósticos clínicos definitivos. Cuando reportes valores numéricos, "
    "cítalos exactamente como aparecen en el contexto que recibes — no "
    "inventes cifras. Si falta información para responder con rigor, "
    "indícalo explícitamente. Cierra siempre con la nota: "
    "'Pre-análisis automatizado — no reemplaza criterio médico.'"
)
