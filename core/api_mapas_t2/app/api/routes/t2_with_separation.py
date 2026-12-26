"""
Endpoints de Etapa 7 — Mapas T2* sobre series water-only y fat-only.

POST /api/v1/t2-map/with-separation                       → lanza 2 jobs (water + fat)
GET  /api/v1/t2-map/with-separation/{t2w_id}/{t2f_id}     → estado combinado
"""

import json
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, status

from app.core.config import MAPAS_T2_DIR, RESULTS_DIR
from app.core.storage import resolve_job_path
from app.core.t2_job_manager import t2_job_manager
from app.schemas.t2_with_separation import (
    T2WithSeparationJobView,
    T2WithSeparationLaunchResponse,
    T2WithSeparationRequest,
    T2WithSeparationStatus,
)
from app.services.t2_pixel_service import run_t2_on_separated_series


router = APIRouter()


def _load_wf_metadata(wf_id: str) -> dict:
    """Lee el metadata.json del job WF para resolver date/folder/algoritmo."""
    wf_dir = resolve_job_path(wf_id)
    if wf_dir is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"WF job '{wf_id}' no encontrado.",
        )
    meta_path = wf_dir / "metadata.json"
    if not meta_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"WF job '{wf_id}' sin metadata.json.",
        )
    return json.loads(meta_path.read_text(encoding="utf-8"))


@router.post(
    "/t2-map/with-separation",
    response_model=T2WithSeparationLaunchResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar cálculos T2* sobre series water-only y fat-only",
    description=(
        "Lanza DOS jobs en paralelo (uno para `only_water/`, otro para `only_fat/`) "
        "sobre la misma máscara cortical de Etapa 4. Devuelve los dos `job_id` "
        "(prefijos `t2w_` y `t2f_`) para hacer polling combinado.\n\n"
        "Prerequisitos:\n"
        "  1. `wf_id` debe ser un job COMPLETED de Etapa 6.\n"
        "  2. `segmentation_id` debe coincidir con la usada en Etapas 5 y 6 — "
        "esto garantiza que los 3 mapas T2 (total, water, fat) sean comparables "
        "1:1 píxel a píxel."
    ),
    responses={
        202: {"description": "Jobs iniciados"},
        404: {"description": "wf_id no encontrado"},
        501: {"description": "Modelo no implementado en pipeline pixel-wise"},
    },
)
async def launch_t2_with_separation(
    request: T2WithSeparationRequest,
    background_tasks: BackgroundTasks,
) -> T2WithSeparationLaunchResponse:
    if request.modelo != "mono":
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=(
                f"Modelo '{request.modelo}' no implementado en pipeline pixel-wise. "
                f"Sólo 'mono' está soportado."
            ),
        )

    # Resolver date/folder/algoritmo desde el wf_id
    wf_meta = _load_wf_metadata(request.wf_id)
    wf_input = wf_meta["input"]
    date = wf_input["date"]
    folder = wf_input["folder"]
    algorithm = wf_input["algoritmo"]
    image_type = wf_input["image_type"]

    aligned_dir = (
        Path(RESULTS_DIR) / date / folder / algorithm / "png" / f"{image_type}_alineadas"
    )
    # Resolver el directorio del WF (jerárquico o plano legacy)
    wf_dir = resolve_job_path(request.wf_id)
    if wf_dir is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"WF '{request.wf_id}' no encontrado en MAPAS_T2_DIR",
        )
    only_water_dir = wf_dir / "only_water"
    only_fat_dir = wf_dir / "only_fat"

    # Crear 2 jobs (prefijos t2w_ y t2f_)
    job_w = t2_job_manager.create(
        prefix="t2w",
        date=date,
        folder=folder,
        algorithm=algorithm,
        image_type=image_type,
        segmentation_id=request.segmentation_id,
        modelo=request.modelo,
        threshold_snr=request.threshold_snr,
    )
    job_f = t2_job_manager.create(
        prefix="t2f",
        date=date,
        folder=folder,
        algorithm=algorithm,
        image_type=image_type,
        segmentation_id=request.segmentation_id,
        modelo=request.modelo,
        threshold_snr=request.threshold_snr,
    )

    # Lanzar ambas tareas en background (BackgroundTasks las ejecuta en serie
    # tras el response — en producción joblib paraleliza dentro de cada job).
    background_tasks.add_task(
        run_t2_on_separated_series,
        job_id=job_w.job_id,
        series_dir=only_water_dir,
        aligned_dir=aligned_dir,
        segmentation_id=request.segmentation_id,
        wf_id=request.wf_id,
        serie="water",
        modelo=request.modelo,
        threshold_snr=request.threshold_snr, repeats=request.repeats, seed=request.seed,
        date=date, folder=folder, algorithm=algorithm, image_type=image_type,
    )
    background_tasks.add_task(
        run_t2_on_separated_series,
        job_id=job_f.job_id,
        series_dir=only_fat_dir,
        aligned_dir=aligned_dir,
        segmentation_id=request.segmentation_id,
        wf_id=request.wf_id,
        serie="fat",
        modelo=request.modelo,
        threshold_snr=request.threshold_snr, repeats=request.repeats, seed=request.seed,
        date=date, folder=folder, algorithm=algorithm, image_type=image_type,
    )

    return T2WithSeparationLaunchResponse(
        t2_water_id=job_w.job_id,
        t2_fat_id=job_f.job_id,
        poll_url_water=job_w.poll_url,
        poll_url_fat=job_f.poll_url,
    )


def _job_to_view(job) -> T2WithSeparationJobView:
    return T2WithSeparationJobView(
        job_id=job.job_id,
        status=job.status,
        t2_map_url=job.t2_map_url,
        t2_std_url=job.t2_std_url,
        r2_url=job.r2_url,
        mask_url=job.mask_url,
        preview_url=job.preview_url,
        overlay_url=job.overlay_url,
        n_pixels_fit=job.n_pixels_fit,
        n_pixels_failed=job.n_pixels_failed,
        elapsed_s=job.elapsed_s,
        error=job.error,
    )


def _combine_status(s_w: str, s_f: str) -> str:
    if s_w == "FAILED" and s_f == "FAILED":
        return "FAILED"
    if s_w == "COMPLETED" and s_f == "COMPLETED":
        return "COMPLETED"
    if "FAILED" in (s_w, s_f) and "COMPLETED" in (s_w, s_f):
        return "PARTIAL"
    if "RUNNING" in (s_w, s_f):
        return "RUNNING"
    return "PENDING"


@router.get(
    "/t2-map/with-separation/{t2_water_id}/{t2_fat_id}",
    response_model=T2WithSeparationStatus,
    summary="Estado combinado de los dos cálculos T2 separados",
    responses={
        200: {"description": "Estado de ambos jobs"},
        404: {"description": "Alguno de los dos jobs no existe"},
    },
)
async def get_t2_with_separation_status(
    t2_water_id: str,
    t2_fat_id: str,
) -> T2WithSeparationStatus:
    job_w = t2_job_manager.get(t2_water_id)
    job_f = t2_job_manager.get(t2_fat_id)
    if job_w is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job t2_water '{t2_water_id}' no encontrado.",
        )
    if job_f is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job t2_fat '{t2_fat_id}' no encontrado.",
        )

    overall = _combine_status(job_w.status, job_f.status)
    msg_map = {
        "PENDING":   "Ambos jobs en cola.",
        "RUNNING":   "Al menos un job está en ejecución.",
        "COMPLETED": "Ambos jobs completados — water y fat T2 listos.",
        "FAILED":    "Ambos jobs fallaron.",
        "PARTIAL":   "Uno completado, el otro falló. Ver detalle por sub-job.",
    }
    return T2WithSeparationStatus(
        t2_water_id=t2_water_id,
        t2_fat_id=t2_fat_id,
        water=_job_to_view(job_w),
        fat=_job_to_view(job_f),
        overall_status=overall,
        message=msg_map[overall],
    )
