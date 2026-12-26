# ── API Generación Secuencias UTE-2D ──────────────────────────────────────────
# Imagen ligera: pypulseq + FastAPI (sin TensorFlow)
FROM python:3.11-slim

# Variables de entorno base
ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1

# Dependencias del sistema (matplotlib requiere libGL en modo Agg sobre algunos slim)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Instalar dependencias Python (aprovecha caché de Docker)
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir --timeout=120 --retries=10 -r requirements.txt

# Verificar módulos críticos
RUN python -c "import pypulseq; print('PyPulseq OK')" && \
    python -c "import fastapi, uvicorn; print('FastAPI OK:', fastapi.__version__)" && \
    python -c "import matplotlib; matplotlib.use('Agg'); print('Matplotlib Agg OK')"

# Código científico (módulos en src/)
COPY src/ ./src/

# Capa FastAPI
COPY app/ ./app/
COPY tests-code/ ./tests-code/

# Ruta a los módulos científicos (usada por app/services/generation.py)
ENV SCIENCE_DIR=/app/src

# Directorio de salida para secuencias generadas
# Se sobreescribe con el volumen Docker: ./secuencias:/secuencias
ENV SEQUENCES_DIR=/secuencias

# Configuración de la API
ENV API_HOST=0.0.0.0
ENV API_PORT=8001

EXPOSE 8001

# Un worker: el pipeline de pypulseq usa threading.Lock internamente
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]
