"""
Configuración central de la API KomaMRI.
Todas las rutas y ajustes se leen desde variables de entorno (definidas en
docker-compose) con valores por defecto razonables para desarrollo local.
"""
module Config

# Volúmenes montados en Docker
const RESULTS_DIR   = get(ENV, "KOMA_RESULTS_DIR", "/results")        # salida (rw)
const SEQUENCES_DIR = get(ENV, "KOMA_SEQUENCES_DIR", "/secuencias")   # entrada .seq (ro)
const PHANTOMS_DIR  = get(ENV, "KOMA_PHANTOMS_DIR", "/phantoms")      # fantomas .h5 predefinidos (ro)
# PRD 16 — staging COMPARTIDO con sequence-api (el .seq+ktraj del motor Julia
# se intercambia por archivo: ~decenas de MB que no van por JSON). Mismo
# patrón que mrireco_staging con reconstruction-api.
const SEQ_STAGING_DIR = get(ENV, "KOMA_SEQ_STAGING_DIR", "/seq_staging")  # salida (rw)

# Servidor Genie
const API_HOST = get(ENV, "API_HOST", "0.0.0.0")
const API_PORT = parse(Int, get(ENV, "API_PORT", "8007"))

# Metadatos
const KOMA_VERSION = "0.15"
const SERVICE_NAME = "koma-api"

end
