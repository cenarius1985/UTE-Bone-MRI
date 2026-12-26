FROM julia:1.11-bookworm AS julia
FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive
ENV LANG=C.UTF-8
ENV PYTHONUNBUFFERED=1

# Dependencias del sistema:
#  - OpenCV/matplotlib headless: libglib2.0-0 libsm6 libxext6 libxrender1 libgl1
#  - PyMaxflow (compila C++ desde fuente vía pip): build-essential
#  - hmrGC se instala desde git: git
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgl1 \
    build-essential \
    git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Instalar dependencias Python
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir --timeout=120 --retries=10 -r requirements.txt

# Verificar dependencias críticas en build (falla rápido si algo está roto)
RUN python -c "import fastapi, uvicorn, cv2, numpy, scipy, pandas, PIL; print('Deps base OK')"
RUN python -c "from hmrGC.dixon_imaging import MultiEcho; print('hmrGC OK')"

# Copiar código fuente
COPY --from=julia /usr/local/julia /usr/local/julia
ENV PATH="/usr/local/julia/bin:${PATH}" JULIA_NUM_THREADS=4 JULIA_WARMUP=1 JULIA_NUM_PRECOMPILE_TASKS=3 JULIA_CUDA_SOFT_MEMORY_LIMIT=25%
COPY julia/Project.toml julia/Manifest.toml julia/
# CUDA.jl detecta el driver al precompilar. Cargarlo solo con GPU en ejecución.
RUN julia --project=julia -e 'using Pkg; Pkg.instantiate(;allow_autoprecomp=false); using Bessels'
COPY . .
EXPOSE 8003

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8003", "--workers", "1"]
