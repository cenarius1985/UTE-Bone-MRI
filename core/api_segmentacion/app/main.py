"""
Entry point de la API FastAPI — Segmentación Ósea (hueso cortical con algoritmos
metaheurísticos).

Etapa 1: bootstrapping puro. Sólo health checks expuestos.
Los routers funcionales se montan en etapas siguientes (3-15).
"""

import asyncio
from contextlib import asynccontextmanager
import os

import matplotlib
matplotlib.use("Agg")  # headless — antes de cualquier import científico

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    analysis,
    dicom_source,
    history,
    images,
    manual,
    mask,
    patients,
    segmentation,
    thickness,
)
from app.core.config import API_PREFIX, APP_DESCRIPTION, APP_TITLE, APP_VERSION


@asynccontextmanager
async def lifespan(app):
    if os.getenv("JULIA_WARMUP") == "1":
        from app.core.julia_worker import execute
        await asyncio.to_thread(execute, "GWO", [1, 10, 5, 2, 42, 1] + [1, 1, 3, 1]*8, 58)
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
        return {"status": "ok", "motor_numerico": "Julia", "backend": os.getenv("JULIA_BACKEND", "cpu"), "service": APP_TITLE, "version": APP_VERSION}

    @app.get(f"{API_PREFIX}/health", tags=["Sistema"])
    async def health_v1():
        """Verificación de salud del servicio."""
        return {"status": "ok", "motor_numerico": "Julia", "backend": os.getenv("JULIA_BACKEND", "cpu"), "service": APP_TITLE, "version": APP_VERSION}

    # ── Routers ─────────────────────────────────────────────────────────────────
    # Etapa 3 — Selección de reconstrucción / imagen de entrada
    app.include_router(patients.router, prefix=API_PREFIX, tags=["Pacientes / Reconstrucciones"])
    app.include_router(images.router,   prefix=API_PREFIX, tags=["Imágenes"])
    # Fuente DICOM (T1 3D + localizer 2D) — descubrimiento, preview y materialización (src_)
    app.include_router(dicom_source.router, prefix=API_PREFIX, tags=["Fuente DICOM"])
    # Etapas 4-5 — Segmentación metaheurística (options/validate + run/{seg_id})
    app.include_router(segmentation.router, prefix=API_PREFIX, tags=["Segmentación"])
    # Modo manual — 2 polígonos (externo+interno) → máscara confirmada (área/manual E4-5)
    app.include_router(manual.router, prefix=API_PREFIX, tags=["Segmentación manual"])
    # Etapas 6-10 — Máscara (selección + relleno + suavizado + consolidación)
    app.include_router(mask.router, prefix=API_PREFIX, tags=["Máscara"])
    # Etapa 11 — Medición de grosor cortical con la cruz
    app.include_router(thickness.router, prefix=API_PREFIX, tags=["Grosor"])
    # Etapa 12 — Asociación al análisis (analysis_id + sujeto)
    app.include_router(analysis.router, prefix=API_PREFIX, tags=["Análisis"])
    # Etapa 15 — Historial + persistencia Parse
    app.include_router(history.router, prefix=API_PREFIX, tags=["Historial"])

    # ── Invalidación de cachés de disco ────────────────────────────────────────
    # Los escaneos de jobs/análisis están cacheados (ver analysis_service:
    # ~5 s por request sobre el volumen Docker sin caché). ESTA api es la única
    # escritora de SEGMENTACION_DIR, y toda escritura llega por un request no-GET
    # (POST /mask, /thickness, manual, DELETE /history…) — el único write que NO
    # es respuesta a un request es la COMPLECIÓN del job de segmentación
    # (background), que invalida por su cuenta en segmentation_meta_service.
    from fastapi import Request

    from app.services.analysis_service import invalidate_jobs_cache

    @app.middleware("http")
    async def _invalidate_jobs_cache_on_write(request: Request, call_next):
        response = await call_next(request)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            invalidate_jobs_cache()
        return response

    # ── Pre-calentado de cachés al arrancar ────────────────────────────────────
    # El primer escaneo tras el arranque cuesta ~5 s (jobs) + ~1.5 s (recons)
    # sobre el volumen; calentarlo en un thread daemon hace que la PRIMERA
    # visita del usuario ya encuentre todo en caché.
    import threading

    def _warm_disk_caches() -> None:
        try:
            from app.services.analysis_service import list_analyses
            from app.services.patient_service import list_reconstructions

            list_reconstructions()
            list_analyses()
        except Exception:  # noqa: BLE001 — calentado best-effort
            pass

    threading.Thread(target=_warm_disk_caches, daemon=True, name="warm-disk-caches").start()

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    from app.core.config import HOST, PORT, RELOAD
    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=RELOAD)
