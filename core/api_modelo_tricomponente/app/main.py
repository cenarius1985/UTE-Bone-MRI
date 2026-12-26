"""
Entry point de la API FastAPI — Análisis T2* Tricomponente.
"""

import os
import asyncio
from contextlib import asynccontextmanager

import matplotlib
matplotlib.use("Agg")  # headless — antes de cualquier import científico

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import alignment, analysis, campos_paciente, dashboard, history, images, patient_files, patients, priors, registro_paciente, reporte, roi, roi_data, scan, studies, test_modelo, upload
from app.core.config import API_PREFIX, APP_DESCRIPTION, APP_TITLE, APP_VERSION


@asynccontextmanager
async def lifespan(app):
    if os.getenv("T2_WARMUP") == "1":
        from t2_julia import warmup
        await asyncio.to_thread(warmup)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        lifespan=lifespan,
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

    # ── Health checks ───────────────────────────────────────────────────────────
    @app.get("/health", tags=["Sistema"], include_in_schema=False)
    async def health():
        return {"status": "ok", "alineacion": os.getenv("ALIGN_BACKEND","cpu"), "service": APP_TITLE, "motor_ajuste": "Julia", "version": APP_VERSION}

    @app.get(f"{API_PREFIX}/health", tags=["Sistema"])
    async def health_v1():
        """Verificación de salud del servicio."""
        return {"status": "ok", "alineacion": os.getenv("ALIGN_BACKEND","cpu"), "service": APP_TITLE, "motor_ajuste": "Julia", "version": APP_VERSION}

    # ── Routers ─────────────────────────────────────────────────────────────────
    app.include_router(patients.router,           prefix=API_PREFIX, tags=["Pacientes / Reconstrucciones"])
    app.include_router(registro_paciente.router,  prefix=API_PREFIX, tags=["Registro Pacientes"])
    app.include_router(campos_paciente.router,    prefix=API_PREFIX, tags=["Campos Paciente"])
    app.include_router(patient_files.router,      prefix=API_PREFIX, tags=["Archivos Paciente"])
    app.include_router(scan.router,               prefix=API_PREFIX, tags=["Carga Masiva"])
    app.include_router(upload.router,             prefix=API_PREFIX, tags=["Carga Masiva"])
    app.include_router(images.router,             prefix=API_PREFIX, tags=["Imágenes"])
    from app.api.routes import field_preparation, paired_history, roi_library
    app.include_router(paired_history.router, prefix=API_PREFIX, tags=["Historial"])
    app.include_router(roi_library.router, prefix=API_PREFIX, tags=["ROI"])
    app.include_router(roi.router,                prefix=API_PREFIX, tags=["ROI"])
    app.include_router(field_preparation.router,  prefix=API_PREFIX, tags=["Alineación"])
    app.include_router(alignment.router,          prefix=API_PREFIX, tags=["Alineación"])
    app.include_router(analysis.router,           prefix=API_PREFIX, tags=["Análisis T2*"])
    # Informe PDF en tamaño oficio: mismo formato que el del módulo de mapas-t2.
    app.include_router(reporte.router,            prefix=API_PREFIX, tags=["Análisis T2*"])
    app.include_router(priors.router,             prefix=API_PREFIX, tags=["Priors"])
    app.include_router(history.router,            prefix=API_PREFIX, tags=["Historial"])
    app.include_router(roi_data.router,           prefix=API_PREFIX, tags=["Datos ROI"])
    app.include_router(studies.router,            prefix=API_PREFIX, tags=["Estudios"])
    app.include_router(dashboard.router,          prefix=API_PREFIX, tags=["Dashboard"])
    # Banco de pruebas: corre los modelos sobre datos sinteticos con la verdad
    # conocida. No lee ni escribe datos de pacientes.
    app.include_router(test_modelo.router,        prefix=API_PREFIX, tags=["Banco de pruebas"])

    # ── Recuperación de la cola persistente ────────────────────────────────────
    # Los jobs del recálculo masivo viven en Parse, no en RAM: si el proceso
    # anterior murió a mitad de uno, ESTE lo reanuda donde quedó (heartbeat
    # viejo = proceso muerto; idempotencia por batch = sin duplicar).
    #
    # WATCHDOG PERIÓDICO, no un solo tiro: tras una caída, el heartbeat puede
    # seguir "fresco" durante STALE_SEG — si la recuperación corriera una sola
    # vez al arrancar, ese job quedaría huérfano para siempre. El bucle es
    # idempotente: el claim por transición de estado impide doble ejecución.
    @app.on_event("startup")
    async def _recuperar_cola_persistente() -> None:
        import threading
        import time

        def _vigilar() -> None:
            time.sleep(15)  # margen para que Parse esté disponible
            from app.services import recalc_queue
            while True:
                try:
                    recalc_queue.recuperar_al_arrancar()
                except Exception:  # noqa: BLE001 — el watchdog nunca muere
                    pass
                time.sleep(30)

        threading.Thread(target=_vigilar, daemon=True,
                         name="recalc-queue-watchdog").start()

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    from app.core.config import HOST, PORT, RELOAD
    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=RELOAD)
