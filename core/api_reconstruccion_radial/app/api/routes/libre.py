"""
Rutas del módulo LIBRE (Otras Reconstrucciones, PRD 09).

POST /libre/upload      → sube k-space y/o trayectoria (multipart)
GET  /libre/uploads/:id → lista archivos de un upload
POST /libre/analyze     → huella determinista del k-space (+trayectoria)
POST /libre/suggest     → propuesta del asistente LLM (llm-api)
POST /libre/reconstruct → lanza el job (202, mismo job manager)
GET  /libre/recipes     → recetas (semillas + guardadas)
PUT  /libre/recipes     → guarda/actualiza receta
DELETE /libre/recipes/:id → borra receta
GET  /libre/jobs        → historial de jobs libres (metadata.json)
"""

from __future__ import annotations

import os
from typing import List, Optional

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.services import reconstruccion_libre as libre

router = APIRouter()

EXTENSIONES_KSPACE = {".npy", ".h5", ".hdf5", ".mat", ".dat"}
EXTENSIONES_TRAJ = {".npy", ".h5", ".hdf5", ".mat", ".npz", ".txt"}


@router.post(
    "/libre/upload",
    status_code=status.HTTP_201_CREATED,
    summary="Subir k-space y/o trayectoria",
)
async def upload(files: List[UploadFile] = File(...)) -> dict:
    if not files:
        raise HTTPException(422, "sin archivos")
    subidos = []
    for f in files:
        nombre = f.filename or "archivo"
        ext = os.path.splitext(nombre)[1].lower()
        if ext not in (EXTENSIONES_KSPACE | EXTENSIONES_TRAJ):
            raise HTTPException(422, f"extensión no soportada: {nombre}")
        contenido = await f.read()
        if len(contenido) > 4 * 1024 * 1024 * 1024:
            raise HTTPException(422, f"{nombre}: máximo 4 GB")
        subidos.append(libre.guardar_upload(nombre, contenido))
    # un upload_id por lote (misma carpeta → análisis conjunto)
    return {"archivos": subidos}


class AnalyzeRequest(BaseModel):
    upload_id: str
    kspace: str                      # nombre del archivo k-space
    trayectoria: Optional[str] = None


@router.post("/libre/analyze", summary="Huella determinista del dato")
async def analyze(body: AnalyzeRequest) -> dict:
    try:
        ruta_ks = libre.ruta_upload(body.upload_id, body.kspace)
        ruta_tr = (libre.ruta_upload(body.upload_id, body.trayectoria)
                   if body.trayectoria else None)
    except ValueError as exc:
        raise HTTPException(404, str(exc))
    from src.libre.fingerprint import analizar
    try:
        return analizar(ruta_ks, ruta_tr)
    except Exception as exc:
        raise HTTPException(422, f"no se pudo analizar: {exc}")


class SuggestRequest(BaseModel):
    huella: dict
    prompt: str = Field(min_length=1, max_length=4000)
    con_recetas: bool = True


@router.post("/libre/suggest", summary="Propuesta del asistente LLM")
async def suggest(body: SuggestRequest) -> dict:
    recetas = libre.listar_recetas() if body.con_recetas else None
    from src.libre.asistente import sugerir
    resultado = sugerir(body.huella, body.prompt, recetas)
    if not resultado["ok"]:
        # El flujo NUNCA se bloquea: 200 con ok=false → UI cae a manual.
        return resultado
    return resultado


class LibreReconstructRequest(BaseModel):
    job_name: str = Field(min_length=1, max_length=80)
    upload_id: str
    kspace: str
    trayectoria: Optional[str] = None
    config: dict                     # PropuestaRecon (validada en el borde)
    receta_id: Optional[str] = None
    prompt: Optional[str] = None


@router.post(
    "/libre/reconstruct",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar reconstrucción libre",
)
async def reconstruct(body: LibreReconstructRequest) -> dict:
    # Validar config contra el MISMO esquema del asistente (el borde).
    from src.libre.asistente import PropuestaRecon
    try:
        PropuestaRecon(**{**body.config,
                          "dims": {k: v for k, v in
                                   (body.config.get("dims") or {}).items()}})
    except Exception as exc:
        raise HTTPException(422, f"config inválida: {str(exc)[:400]}")
    try:
        libre.ruta_upload(body.upload_id, body.kspace)
        if body.trayectoria:
            libre.ruta_upload(body.upload_id, body.trayectoria)
    except ValueError as exc:
        raise HTTPException(404, str(exc))

    from app.core import job_manager
    job = job_manager.submit_libre(
        job_name=body.job_name, upload_id=body.upload_id,
        kspace_filename=body.kspace, config=body.config,
        trayectoria_filename=body.trayectoria,
        receta_id=body.receta_id, prompt=body.prompt)
    return {"job_id": job.job_id, "status": job.status.value,
            "output_path": job.output_path,
            "message": f"Job libre '{body.job_name}' encolado"}


class RecipeRequest(BaseModel):
    nombre: str = Field(min_length=1, max_length=120)
    config: dict
    fuente: str = "manual"
    veredicto: Optional[str] = None


@router.get("/libre/recipes", summary="Recetas (semillas + guardadas)")
async def recipes() -> dict:
    return {"recetas": libre.listar_recetas()}


@router.put("/libre/recipes", summary="Guardar/actualizar receta")
async def save_recipe(body: RecipeRequest) -> dict:
    receta = libre.guardar_receta(body.nombre, body.config, body.fuente,
                                  body.veredicto)
    return {"receta": receta}


@router.delete("/libre/recipes/{receta_id}", summary="Borrar receta")
async def delete_recipe(receta_id: str) -> dict:
    if not libre.borrar_receta(receta_id):
        raise HTTPException(404, f"receta '{receta_id}' no encontrada")
    return {"borrada": receta_id}


@router.get("/libre/jobs", summary="Historial de jobs libres")
async def jobs_libres() -> dict:
    return {"jobs": libre.listar_jobs_libres()}
