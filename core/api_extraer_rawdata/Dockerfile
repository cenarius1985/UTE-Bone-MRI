FROM julia:1.11-bookworm AS julia
# Imagen base liviana: la extracción de raw data NO usa TensorFlow.
# Solo necesita twixtools + numpy + FastAPI → python:3.10-slim es suficiente.
FROM python:3.10-slim

# Evitar interacciones de terminal y configurar UTF-8 / logs sin buffer
ENV DEBIAN_FRONTEND=noninteractive
ENV LANG=C.UTF-8
ENV PYTHONUNBUFFERED=1

# Dependencias del sistema mínimas para compilar wheels (numpy/twixtools)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace

# Instalar dependencias Python primero (aprovecha la caché de Docker)
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir --upgrade --timeout=120 --retries=10 -r requirements.txt

# Verificar que los módulos críticos están disponibles
RUN python -c "import twixtools; print('twixtools OK')"
RUN python -c "import fastapi, uvicorn; print('FastAPI OK:', fastapi.__version__)"

# Copiar el código fuente completo
COPY --from=julia /usr/local/julia /usr/local/julia
ENV PATH="/usr/local/julia/bin:${PATH}" JULIA_NUM_THREADS=4
COPY numerics/*.toml numerics/
RUN julia --project=numerics -e 'using Pkg; Pkg.instantiate(;allow_autoprecomp=false)'
COPY . .

# Puerto de la API FastAPI
EXPOSE 8005

# Comando por defecto: levantar la API con uvicorn
# - host 0.0.0.0 para ser accesible desde nginx y otros contenedores
# - sin TensorFlow → arranque rápido
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8005", "--workers", "1"]
