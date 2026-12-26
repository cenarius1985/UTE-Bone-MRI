"""
Endpoints de Etapa 5 — Cálculo de mapa T2* SIN separación agua/grasa.

POST /api/v1/t2-map/no-separation     → lanza job en background, 202 + job_id
GET  /api/v1/t2-map/{job_id}          → estado del job (polling)

El segmentation_id es OBLIGATORIO (Etapa 4 prerequisito). El pipeline pixel-wise
sólo recorre `mask_cortical & valid_mask` — no calcula sobre el FOV completo.
"""

from fastapi import APIRouter, BackgroundTasks, HTTPException, status

from app.core.t2_job_manager import t2_job_manager
from app.schemas.t2_map import (
    T2MapJobResponse,
    T2MapLaunchResponse,
    T2MapNoSeparationRequest,
)
from app.services.t2_pixel_service import run_t2_no_separation


router = APIRouter()


def _status_message(s: str) -> str:
    return {
        "PENDING":   "Job en cola, esperando inicio.",
        "RUNNING":   "Ajuste pixel-wise en curso (5-30 s para mask cortical típica).",
        "COMPLETED": "Mapa T2 calculado exitosamente.",
        "FAILED":    "El cálculo falló. Revise el campo 'error'.",
    }.get(s, "")


def _job_to_response(job) -> T2MapJobResponse:
    return T2MapJobResponse(
        job_id=job.job_id,
        status=job.status,
        poll_url=job.poll_url,
        created_at=job.created_at,
        completed_at=job.completed_at,
        t2_map_url=job.t2_map_url,
        motor_ajuste="Julia",
        fiable_url=job.fiable_url,
        fat_fraction_url=job.fat_fraction_url,
        t2_std_url=job.t2_std_url,
        r2_url=job.r2_url,
        mask_url=job.mask_url,
        preview_url=job.preview_url,
        overlay_url=job.overlay_url,
        n_pixels_fit=job.n_pixels_fit,
        n_pixels_failed=job.n_pixels_failed,
        elapsed_s=job.elapsed_s,
        modelo=job.modelo,
        parse_object_id=job.parse_object_id,
        error=job.error,
        message=_status_message(job.status),
    )


@router.post(
    "/t2-map/no-separation",
    response_model=T2MapLaunchResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar cálculo de mapa T2* sin separación agua/grasa",
    description=(
        "Inicia el ajuste pixel-wise sobre la región cortical (definida por "
        "`segmentation_id`). El cálculo se ejecuta en background; usar el "
        "`poll_url` para seguir el estado.\n\n"
        "Prerequisitos:\n"
        "  1. La carpeta `magnitude_alineadas/` debe existir (POST /align).\n"
        "  2. `segmentation_id` debe ser válido (POST /segmentation/cortical).\n\n"
        "Modelos disponibles sobre la magnitud total: mono y mono-fat."
    ),
    responses={
        202: {"description": "Job iniciado — usar poll_url"},
        400: {"description": "Parámetros inválidos"},
    },
)
async def launch_t2_no_separation(
    request: T2MapNoSeparationRequest,
    background_tasks: BackgroundTasks,
) -> T2MapLaunchResponse:
    job = t2_job_manager.create(
        prefix="t2",
        date=request.date,
        folder=request.folder,
        algorithm=request.algorithm,
        image_type=request.image_type,
        segmentation_id=request.segmentation_id,
        modelo=request.modelo,
        threshold_snr=request.threshold_snr,
    )
    background_tasks.add_task(run_t2_no_separation, job.job_id, request)

    return T2MapLaunchResponse(
        job_id=job.job_id,
        poll_url=job.poll_url,
        message="Cálculo de mapa T2 iniciado en background.",
    )


@router.get(
    "/t2-map/{job_id}",
    response_model=T2MapJobResponse,
    summary="Consultar estado de un cálculo T2*",
    responses={
        200: {"description": "Estado del job"},
        404: {"description": "Job no encontrado"},
    },
)
async def get_t2_job(job_id: str) -> T2MapJobResponse:
    job = t2_job_manager.get(job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job T2 '{job_id}' no encontrado.",
        )
    return _job_to_response(job)


@router.delete(
    "/t2-map/{job_id}",
    summary="Eliminar un mapa T2 con borrado en cascada (Etapa 10)",
    description=(
        "Borra el doc Parse (si configurado), la carpeta en disco "
        "`{MAPAS_T2_DIR}/{job_id}/` y la entrada en memoria del job manager. "
        "Acepta los 3 prefijos: `t2_`, `t2w_`, `t2f_`."
    ),
    responses={
        200: {"description": "Mapa T2 eliminado"},
        400: {"description": "job_id inválido"},
        404: {"description": "Mapa no encontrado"},
    },
)
async def delete_t2_map(job_id: str) -> dict:
    import re
    import shutil

    from app.core.storage import resolve_job_path
    from app.services import parse_service as _ps

    if not re.match(r"^t2[wf]?_\d{8}_\d{6}_[0-9a-f]{6}$", job_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"job_id inválido: '{job_id}'",
        )

    disk_path = resolve_job_path(job_id)
    disk_deleted = False
    disk_error = None
    if disk_path is not None and disk_path.exists():
        try:
            shutil.rmtree(disk_path)
            disk_deleted = True
        except Exception as exc:
            disk_error = str(exc)

    parse_deleted = _ps.delete_t2_map_doc(job_id) if _ps._is_configured() else 0

    # Limpiar memoria del job manager si existe
    job_removed = False
    if t2_job_manager.get(job_id):
        try:
            del t2_job_manager._store[job_id]
            job_removed = True
        except Exception:
            pass

    if not (disk_deleted or parse_deleted or job_removed):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mapa T2 '{job_id}' no encontrado en disco, Parse ni memoria.",
        )

    return {
        "job_id": job_id,
        "disk_deleted": disk_deleted,
        "disk_error": disk_error,
        "parse_deleted": parse_deleted,
        "job_removed_from_memory": job_removed,
    }

@router.get("/t2-map/{job_id}/repetitions/{artifact}")
def repetitions(job_id: str,artifact: str):
    import re
    from fastapi.responses import FileResponse
    from app.core.storage import resolve_job_path
    files={"summary":"T2_runs.json","runs":"T2_runs.npz",
           **{k:f"T2_runs_{k}.npy" for k in ("median","count","q25","q75")}}
    if artifact not in files or not re.fullmatch(r"t2[wf]?_\d{8}_\d{6}_[0-9a-f]{6}",job_id):
        raise HTTPException(404,detail="Recurso desconocido")
    folder=resolve_job_path(job_id)
    if folder is None or not (folder/files[artifact]).is_file():
        raise HTTPException(404,detail="El mapa no tiene repeticiones guardadas")
    return FileResponse(folder/files[artifact],filename=job_id+"_"+files[artifact])
