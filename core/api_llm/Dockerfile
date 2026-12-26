FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive
ENV LANG=C.UTF-8
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Wrapper liviano — no necesita libs científicas. Sólo HTTP + JSON.
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir --timeout=120 --retries=10 -r requirements.txt

# Verificación rápida en build
RUN python -c "import fastapi, uvicorn, httpx, pydantic, aiofiles; print('Deps OK')"

COPY . .

EXPOSE 8004

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8004", "--workers", "1"]
