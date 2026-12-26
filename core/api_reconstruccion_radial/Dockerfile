FROM julia:1.11-bookworm
ENV LANG=C.UTF-8 PYTHONUNBUFFERED=1 JULIA_CUDA_SOFT_MEMORY_LIMIT=50% JULIA_NUM_PRECOMPILE_TASKS=3
WORKDIR /workspace
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv libglib2.0-0 ca-certificates && rm -rf /var/lib/apt/lists/*
ENV PATH="/opt/venv/bin:${PATH}"
COPY requirements.txt .
RUN python3 -m venv /opt/venv && pip install --no-cache-dir -r requirements.txt
COPY julia/*.toml julia/
RUN julia --project=julia -e 'using Pkg; Pkg.instantiate(;allow_autoprecomp=false)'
COPY . .
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--workers","1"]
