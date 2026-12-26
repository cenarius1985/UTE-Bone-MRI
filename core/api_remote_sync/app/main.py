"""
Entry point de la API FastAPI — Remote Sync (respaldo remoto Neon Postgres).
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import archivos as archivos_routes
from app.api.routes import campos as campos_routes
from app.api.routes import config as config_routes
from app.api.routes import pacientes as pacientes_routes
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

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["Sistema"], include_in_schema=False)
    async def health():
        return {"status": "ok", "service": APP_TITLE, "version": APP_VERSION}

    @app.get(f"{API_PREFIX}/health", tags=["Sistema"])
    async def health_v1():
        """Verificación de salud del servicio."""
        return {"status": "ok", "service": APP_TITLE, "version": APP_VERSION}

    app.include_router(config_routes.router, prefix=API_PREFIX, tags=["Configuración remota"])
    app.include_router(pacientes_routes.router, prefix=API_PREFIX, tags=["Pacientes remotos"])
    app.include_router(archivos_routes.router, prefix=API_PREFIX, tags=["Archivos remotos"])
    app.include_router(campos_routes.router, prefix=API_PREFIX, tags=["Campos remotos"])

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    from app.core.config import HOST, PORT, RELOAD

    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=RELOAD)
