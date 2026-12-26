"""
Entry point de la API FastAPI — Mapas T2 (hueso cortical + hmrGC).

Etapa 1: bootstrapping puro. Sólo health checks expuestos.
Los routers funcionales se montan en etapas siguientes (2-10).
"""

import asyncio
from contextlib import asynccontextmanager
import os

import matplotlib
matplotlib.use("Agg")  # headless — antes de cualquier import científico

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import alignment, history, images, patients, pixel_analysis, segmentation, series_t2, t2_map, t2_with_separation, visualization, wf_separation
from app.core.config import API_PREFIX, APP_DESCRIPTION, APP_TITLE, APP_VERSION


@asynccontextmanager
async def lifespan(app):
    if os.getenv("JULIA_WARMUP") == "1":
        from app.core.julia_worker import execute
        await asyncio.to_thread(execute, "qc-mono", [
            float(os.getenv("T2_QC_MAX_REL_STD", "0.5")), float(os.getenv("T2_QC_MIN_R2", "0.8")),
            float(os.getenv("T2_QC_MIN_SNR", "3")), 4, 1, 30, 100, 500, 1000, 97, 90, 60, 36], 6)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=APP_TITLE,
        lifespan=lifespan,
        version=APP_VERSION,
        description=APP_DESCRIPTION,
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=f"{API_PREFIX}/redoc",
        openapi_url=f"{API_PREFIX}/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Health checks ───────────────────────────────────────────────────────────
    @app.get("/health", tags=["Sistema"], include_in_schema=False)
    async def health():
        return {"status": "ok", "alineacion": os.getenv("ALIGN_BACKEND","cpu"), "motor_numerico": "Julia", "backend": os.getenv("JULIA_BACKEND", "cpu"), "service": APP_TITLE, "version": APP_VERSION}

    @app.get(f"{API_PREFIX}/health", tags=["Sistema"])
    async def health_v1():
        """Verificación de salud del servicio."""
        return {"status": "ok", "alineacion": os.getenv("ALIGN_BACKEND","cpu"), "motor_numerico": "Julia", "backend": os.getenv("JULIA_BACKEND", "cpu"), "service": APP_TITLE, "version": APP_VERSION}

    # ── Routers ─────────────────────────────────────────────────────────────────
    # Etapa 2 — Selección de reconstrucción
    app.include_router(patients.router,  prefix=API_PREFIX, tags=["Pacientes / Reconstrucciones"])
    app.include_router(images.router,    prefix=API_PREFIX, tags=["Imágenes"])
    app.include_router(series_t2.router, prefix=API_PREFIX, tags=["Elegibilidad T2"])
    # Etapa 3 — Alineación obligatoria
    app.include_router(alignment.router, prefix=API_PREFIX, tags=["Alineación"])
    # Etapa 4 — Segmentación cortical obligatoria
    app.include_router(segmentation.router, prefix=API_PREFIX, tags=["Segmentación"])
    # Etapa 8 — Visualización + stats + comparison + export Excel.
    # IMPORTANTE: visualization se registra ANTES de t2_map para que las rutas
    # estáticas como `/t2-map/comparison` no sean capturadas por `/t2-map/{job_id}`.
    app.include_router(visualization.router, prefix=API_PREFIX, tags=["Visualización"])
    # Etapa 5 — Mapa T2 sin separación agua/grasa (pixel-wise sobre máscara cortical)
    app.include_router(t2_map.router, prefix=API_PREFIX, tags=["Mapa T2"])
    # Etapa 6 — Separación agua/grasa con hmrGC (incluye collage 6.b)
    app.include_router(wf_separation.router, prefix=API_PREFIX, tags=["Separación A/G"])
    # Etapa 7 — Mapas T2 sobre series water-only / fat-only (sobre máscara cortical)
    app.include_router(t2_with_separation.router, prefix=API_PREFIX, tags=["Mapa T2 (Sep)"])
    # Feature "selección por decaimiento rápido" — análisis pixel-wise sobre máscara arbitraria
    app.include_router(pixel_analysis.router, prefix=API_PREFIX, tags=["Análisis pixel-wise"])
    # Etapa 10 — Historial + persistencia Parse
    app.include_router(history.router, prefix=API_PREFIX, tags=["Historial"])

    # Etapas siguientes (se irán activando en sus implementaciones):
    # Etapa 7:  t2-map/with-separation
    # Etapa 8:  overlay, stats
    # Etapa 10: history

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    from app.core.config import HOST, PORT, RELOAD
    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=RELOAD)
