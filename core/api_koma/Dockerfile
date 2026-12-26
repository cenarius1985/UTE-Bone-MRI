# ── API KomaMRI (Julia + Genie · simulación Bloch + reconstrucción) ───────────
# Imagen autocontenida: KomaMRI + CUDA.jl + Genie precompilados.
FROM julia:1.11-bookworm

ENV JULIA_PROJECT=/app \
    KOMA_RESULTS_DIR=/results \
    KOMA_SEQUENCES_DIR=/secuencias \
    KOMA_PHANTOMS_DIR=/phantoms \
    API_HOST=0.0.0.0 \
    API_PORT=8007 \
    TZ=America/Santiago

# Dependencias nativas: git (Pkg), HDF5 (ISMRMRD), libpng (PNGFiles vía jll)
RUN apt-get update && apt-get install -y --no-install-recommends \
    git ca-certificates libhdf5-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# ── Capa cacheable: dependencias Julia (KomaMRI, CUDA, Genie, …) ──────────────
# Se copia solo Project.toml para aprovechar la caché de Docker; Pkg resuelve
# el Manifest.toml e instala dentro de la imagen.
COPY Project.toml ./
RUN julia --project=/app -e 'using Pkg; Pkg.instantiate(); Pkg.precompile()'

# ── CUDA en contenedor ────────────────────────────────────────────────────────
# El build NO tiene GPU, así que CUDA.jl precompila sin saber qué runtime usar.
# Fijamos la versión del runtime CUDA (descarga el artefacto y lo deja en la
# imagen). En ejecución, con la GPU pasada por docker-compose, CUDA.functional()
# devolverá true. Si el contenedor corre sin GPU, KomaMRI cae a CPU igualmente.
RUN julia --project=/app -e 'using CUDA; CUDA.set_runtime_version!(v"12.6")' \
    && julia --project=/app -e 'using CUDA' || true

# ── Código fuente ─────────────────────────────────────────────────────────────
COPY src/ ./src/

# Warmup: carga el módulo (incluye KomaMRI/CUDA/Genie ya precompilados) para
# reducir la latencia de la primera petición (TTFX de Julia).
RUN julia --project=/app -e 'include("/app/src/KomaApi.jl")' || true

EXPOSE 8007

# Un proceso Julia (los jobs se serializan; ver runbook para concurrencia).
# include() define el módulo KomaApi en Main y luego arranca el servidor.
CMD ["julia", "--project=/app", "-e", "include(\"/app/src/KomaApi.jl\"); KomaApi.start()"]
