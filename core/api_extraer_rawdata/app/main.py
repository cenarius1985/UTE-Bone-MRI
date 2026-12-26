"""
Entry point de la API FastAPI — Extracción de Raw Data MRI.
"""

import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import data, extract, files, jobs, results
from app.core.config import API_PREFIX, APP_DESCRIPTION, APP_TITLE, APP_VERSION


def create_app() -> FastAPI:
    app = FastAPI(
        title=APP_TITLE,
        version=APP_VERSION,
        description=APP_DESCRIPTION,
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=f"{API_PREFIX}/redoc",
        openapi_url=f"{API_PREFIX}/openapi.json",
    )

    # CORS — en producción reemplazar "*" por la URL real del frontend
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Health checks ──────────────────────────────────────────────────────────
    @app.get("/health", tags=["Sistema"], include_in_schema=False)
    async def health():
        return {"status": "ok", "lector": os.getenv("RAWDATA_BACKEND","cpu"), "service": APP_TITLE, "version": APP_VERSION}

    @app.get(f"{API_PREFIX}/health", tags=["Sistema"])
    async def health_v1():
        """Verificación de salud del servicio."""
        return {"status": "ok", "lector": os.getenv("RAWDATA_BACKEND","cpu"), "service": APP_TITLE, "version": APP_VERSION}

    # ── Routers ────────────────────────────────────────────────────────────────
    app.include_router(data.router, prefix=API_PREFIX, tags=["Datos"])
    app.include_router(extract.router, prefix=API_PREFIX, tags=["Extracción"])
    app.include_router(jobs.router, prefix=API_PREFIX, tags=["Jobs"])
    app.include_router(results.router, prefix=API_PREFIX, tags=["Resultados"])
    app.include_router(files.router, prefix=API_PREFIX, tags=["Archivos"])

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    from app.core.config import HOST, PORT, RELOAD

    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=RELOAD)
