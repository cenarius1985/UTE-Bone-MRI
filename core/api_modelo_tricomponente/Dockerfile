FROM julia:1.11-bookworm AS julia
FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive
ENV LANG=C.UTF-8
ENV PYTHONUNBUFFERED=1

# Dependencias del sistema para OpenCV y matplotlib headless
# Nota: libgl1-mesa-glx fue eliminado en Debian Bookworm; usar libgl1
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Instalar dependencias Python
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir --timeout=120 --retries=10 -r requirements.txt

# Verificar dependencias críticas
RUN python -c "import fastapi, uvicorn, cv2, numpy; print('Dependencias OK')"

COPY --from=julia /usr/local/julia /usr/local/julia
ENV PATH="/usr/local/julia/bin:${PATH}" JULIA_NUM_THREADS=1 T2_WARMUP=1
COPY julia/*.toml julia/
RUN julia --project=julia -e 'using Pkg; Pkg.instantiate(); using JSON3, LBFGSB, SpecialFunctions, Bessels'

# Copiar código fuente
COPY numerics/*.toml numerics/
RUN julia --project=numerics -e 'using Pkg; Pkg.instantiate(;allow_autoprecomp=false)'
COPY . .

EXPOSE 8002

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002", "--workers", "1"]
