"""
Entry point de la API LLM (fachada Ollama).

Endpoints:
  GET  /health, /ready, /api/v1/health
  GET  /api/v1/models
  POST /api/v1/analyze            (sync)
  POST /api/v1/analyze/stream     (SSE token-a-token)
  POST /api/v1/analyze/async      (202 + poll_url)
  GET  /api/v1/analyze/{job_id}
  DELETE /api/v1/analyze/{job_id}
  GET  /api/v1/history
"""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    analyze, health, history, identity, models, providers, usage,
)
from app.core.config import API_PREFIX, APP_DESCRIPTION, APP_TITLE, APP_VERSION


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")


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
        expose_headers=["X-Source", "X-API-Key", "X-Internal-Service"],
    )

    # Health checks (raíz + bajo prefix)
    app.include_router(health.router)
    app.include_router(health.router, prefix=API_PREFIX)

    # Funcionalidad versionada
    app.include_router(identity.router, prefix=API_PREFIX)
    app.include_router(providers.router, prefix=API_PREFIX)
    app.include_router(models.router, prefix=API_PREFIX)
    app.include_router(analyze.router, prefix=API_PREFIX)
    app.include_router(history.router, prefix=API_PREFIX)
    app.include_router(usage.router, prefix=API_PREFIX)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    from app.core.config import HOST, PORT, RELOAD
    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=RELOAD)
