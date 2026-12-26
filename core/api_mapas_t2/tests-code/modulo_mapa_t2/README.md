# Tests — módulo Mapas T2 (Etapa 1)

Smoke tests que verifican el bootstrapping del nuevo core `api_mapas_t2`.

## Qué verifican

1. **`test_estructura.py`** — los archivos y carpetas creados en Etapa 1 existen
   en las rutas correctas y los archivos científicos copiados desde
   `api_modelo_tricomponente/src/` son **byte a byte idénticos** al original.
2. **`test_health.py`** — la app FastAPI levanta y `/health` + `/api/v1/health`
   responden 200 con el JSON esperado.
3. **`test_config.py`** — las constantes de `app.core.config` están definidas
   con los valores documentados (`MAPAS_T2_DIR`, `API_PREFIX`, puerto 8003, etc.).

## Cómo correrlos

Desde la raíz del core:

```bash
cd core/api_mapas_t2
pip install -r requirements.txt pytest httpx
PYTHONPATH=. pytest tests-code/modulo_mapa_t2/ -v
```

O dentro del contenedor (más fiel al entorno de producción):

```bash
docker compose run --rm --entrypoint "" mapas-t2-api \
  bash -c "pip install pytest && PYTHONPATH=/app pytest /app/tests-code/modulo_mapa_t2/ -v"
```

## Smoke test manual (post-deploy)

Tras `docker compose up -d mapas-t2-api`:

```bash
curl http://localhost:5770/api/mapas-t2/health
# → {"status":"ok","service":"MRI-US — API Mapas T2 (Hueso Cortical + hmrGC)","version":"1.0.0"}

curl http://localhost:5770/api/mapas-t2/api/v1/health
# → mismo payload (versión bajo API_PREFIX)

curl -I http://localhost:5770/mapas-t2-files/
# → 200 (alias nginx montado, aunque la carpeta esté vacía)
```
