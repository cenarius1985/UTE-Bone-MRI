"""
Entry point de la API FastAPI — Generación de Secuencias UTE-2D.
"""

# Fijar backend no-interactivo ANTES de cualquier import que use matplotlib.
# Esto convierte plt.show() en un no-op, necesario para entorno headless/Docker.
import matplotlib
matplotlib.use("Agg")

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import generate, jobs, files, sequence_params
from app.core.config import API_PREFIX, APP_DESCRIPTION, APP_TITLE, APP_VERSION
from app.core.job_manager import job_manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Carga el historial de jobs desde disco al arrancar."""
    n = job_manager.load_from_disk()
    print(f"[startup] {n} jobs cargados desde disco.")
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=APP_TITLE,
        version=APP_VERSION,
        description=APP_DESCRIPTION,
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=f"{API_PREFIX}/redoc",
        openapi_url=f"{API_PREFIX}/openapi.json",
        lifespan=lifespan,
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
        return {"status": "ok", "service": APP_TITLE, "version": APP_VERSION}

    @app.get(f"{API_PREFIX}/health", tags=["Sistema"])
    async def health_v1():
        """Verificación de salud del servicio."""
        return {"status": "ok", "service": APP_TITLE, "version": APP_VERSION}

    # ── Routers ────────────────────────────────────────────────────────────────
    app.include_router(
        generate.router,
        prefix=API_PREFIX,
        tags=["Generación"],
    )
    app.include_router(
        sequence_params.router,
        prefix=API_PREFIX,
        tags=["Parámetros Secuencia"],
    )
    app.include_router(
        jobs.router,
        prefix=API_PREFIX,
        tags=["Jobs"],
    )
    app.include_router(
        files.router,
        prefix=API_PREFIX,
        tags=["Archivos"],
    )

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    from app.core.config import HOST, PORT, RELOAD

    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=RELOAD)
