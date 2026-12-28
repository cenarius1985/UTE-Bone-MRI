"""
Endpoints de generación de secuencias UTE-2D.

POST /generate        → genera una secuencia única (job async)
POST /generate/batch  → genera N secuencias con barrido de TE (job async)
"""

import os
from datetime import datetime
from typing import List

from fastapi import APIRouter, BackgroundTasks, HTTPException, status

from app.core.config import API_PREFIX, SEQUENCES_DIR, TIMEZONE
from app.core.job_manager import job_manager
from app.schemas.job import FileInfo, GenerateResponse, JobStatus
from app.schemas.sequence import BatchSequenceRequest, SequenceRequest
from app.services.generation import run_sequence  # además prepara sys.path → src/

from parametros import parametros_efectivos

router = APIRouter()


def _validar_params_avanzados(raw: dict | None) -> dict:
    """Valida los params avanzados EN EL BORDE: un valor fuera de rango
    muere como 422 con campo y motivo, no a mitad de un job asíncrono."""
    try:
        return parametros_efectivos(raw)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )


# ── Helpers ───────────────────────────────────────────────────────────────────

def _build_output_dir(job_id: str) -> str:
    """
    Construye la ruta de salida:
      SEQUENCES_DIR / YYYY-MM-DD / HHMMSS_<job_id_short> /
    """
    now = datetime.now(tz=TIMEZONE)
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H%M%S")
    short_id = job_id.split("_")[-1]   # últimos 6 hex del job_id
    folder = f"{time_str}_{short_id}"
    return os.path.join(SEQUENCES_DIR, date_str, folder)


def _build_file_info(output_dir: str, seq_path: str, npz_path: str) -> List[FileInfo]:
    """Construye la lista de FileInfo para el JobResponse."""
    date_part = os.path.basename(os.path.dirname(output_dir))
    job_folder = os.path.basename(output_dir)

    files = []
    for path in (seq_path, npz_path):
        fname = os.path.basename(path)
        ext = os.path.splitext(fname)[1].lower()
        file_type = "seq" if ext == ".seq" else "npz"
        size = os.path.getsize(path) if os.path.isfile(path) else 0

        files.append(FileInfo(
            filename=fname,
            file_type=file_type,
            size_bytes=size,
            download_url=f"/secuencias/{date_part}/{job_folder}/{fname}",
            api_url=f"{API_PREFIX}/files/{date_part}/{job_folder}/{fname}",
        ))
    return files


def _execute_job(job_id: str, params: SequenceRequest, output_dir: str,
                 extra_params: dict | None = None) -> None:
    """Tarea de fondo: ejecuta el pipeline y actualiza el job_manager."""
    job_manager.mark_running(job_id)
    try:
        result = run_sequence(params, output_dir, extra_params=extra_params)
        files = _build_file_info(output_dir, result["seq_path"], result["npz_path"])
        validation = result.get("validation")
        # Añadir console_log capturado al objeto de validación
        if validation and result.get("console_log"):
            validation["console_log"] = result["console_log"]

        if validation and not validation.get("timing_ok"):
            job_manager.mark_completed_with_errors(job_id, files, validation)
        elif validation and validation.get("warnings"):
            job_manager.mark_completed_with_warnings(job_id, files, validation)
        else:
            job_manager.mark_completed(job_id, files, validation)
    except Exception as exc:
        job_manager.mark_failed(job_id, str(exc))


def _execute_batch_job(
    job_id: str,
    base_params: BatchSequenceRequest,
    te_values: List[float],
    output_dir: str,
    extra_params: dict | None = None,
) -> None:
    """
    Tarea de fondo para batch: genera una secuencia por cada TE y agrupa
    todos los archivos en un único job.
    """
    job_manager.mark_running(job_id)
    all_files: List[FileInfo] = []
    batch_results = []
    try:
        for te_us in te_values:
            single = SequenceRequest(
                motor=getattr(base_params, "motor", "pypulseq"),
                fov=base_params.fov,
                Nx0=base_params.Nx0,
                oversamplingRadial=base_params.oversamplingRadial,
                cs_undersampling_factor=base_params.cs_undersampling_factor,
                alpha=base_params.alpha,
                sliceThickness=base_params.sliceThickness,
                TR=base_params.TR,
                minRF_to_ADC_time_us=te_us,
            )
            te_dir = os.path.join(output_dir, f"TE{int(round(te_us))}us")
            result = run_sequence(single, te_dir, extra_params=extra_params)
            te_files = _build_file_info(te_dir, result["seq_path"], result["npz_path"])
            all_files.extend(te_files)

            # Validación por TE
            validation = result.get("validation") or {}
            if result.get("console_log"):
                validation["console_log"] = result["console_log"]
            batch_results.append({
                "te_us": te_us,
                "validation": validation,
                "files": [f.model_dump() for f in te_files],
            })

        # Determinar status global según el peor resultado
        any_errors   = any(not r["validation"].get("timing_ok", True) for r in batch_results if r["validation"])
        any_warnings = any(r["validation"].get("warnings") for r in batch_results if r["validation"])

        if any_errors:
            job_manager.mark_completed_with_errors(job_id, all_files, batch_results=batch_results)
        elif any_warnings:
            job_manager.mark_completed_with_warnings(job_id, all_files, batch_results=batch_results)
        else:
            job_manager.mark_completed(job_id, all_files, batch_results=batch_results)
    except Exception as exc:
        job_manager.mark_failed(job_id, str(exc))


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/generate/epi-blipped")
def generate_epi(params: dict):
    from app.services.koma_client import publish_epi
    job = job_manager.create(params=params, output_dir="")
    job.output_dir = _build_output_dir(job.job_id)
    job_manager.mark_running(job.job_id)
    try:
        seq, npz, meta = publish_epi(params, job.output_dir)
        files = _build_file_info(job.output_dir, seq, npz)
        job.params = meta["params"]
        job_manager.mark_completed(job.job_id, files, meta["validation"])
        return {"job_id": job.job_id, "seq_url": files[0].download_url,
                "trajectory_url": files[1].download_url,
                "metadata_url": files[0].download_url.rsplit("/", 1)[0] + "/metadata.json"}
    except Exception as exc:
        job_manager.mark_failed(job.job_id, str(exc))
        raise HTTPException(422 if isinstance(exc, ValueError) else 502, "epi_generation_failed") from exc


@router.post(
    "/generate",
    response_model=GenerateResponse,
    status_code=202,
    summary="Generar secuencia UTE-2D única",
    description=(
        "Lanza la generación de una secuencia UTE-2D con los parámetros dados. "
        "Responde inmediatamente con un `job_id`. "
        "Hacer polling a `GET /api/v1/jobs/{job_id}` hasta que `status` sea `COMPLETED`. "
        "Los archivos `.seq` y `.npz` quedan disponibles en los campos `files` del job."
    ),
)
async def generate_sequence(
    params: SequenceRequest,
    background_tasks: BackgroundTasks,
) -> GenerateResponse:
    avanzados = _validar_params_avanzados(params.params)
    output_dir = _build_output_dir("tmp")   # job_id se crea justo después
    job = job_manager.create(
        params=params.model_dump(),
        output_dir=output_dir,
    )
    # Reconstruir output_dir con el job_id real
    output_dir = _build_output_dir(job.job_id)
    # Actualizar la referencia en el job
    job.output_dir = output_dir

    background_tasks.add_task(_execute_job, job.job_id, params, output_dir, avanzados)

    return GenerateResponse(
        job_id=job.job_id,
        status=JobStatus.PENDING,
        message="Secuencia encolada para generación.",
        poll_url=f"{API_PREFIX}/jobs/{job.job_id}",
    )


@router.post(
    "/generate/batch",
    response_model=GenerateResponse,
    status_code=202,
    summary="Generar lote de secuencias UTE-2D (barrido TE)",
    description=(
        "Genera N secuencias UTE-2D variando el TE en un rango lineal. "
        "El único parámetro que cambia entre secuencias es `minRF_to_ADC_time`. "
        "Todos los TEs deben ser ≤ 25 000 µs. "
        "El job agrupa todos los archivos generados en su campo `files`."
    ),
)
async def generate_batch(
    params: BatchSequenceRequest,
    background_tasks: BackgroundTasks,
) -> GenerateResponse:
    avanzados = _validar_params_avanzados(params.params)
    te_values = params.te_values()
    job = job_manager.create(
        params={**params.model_dump(), "te_values_us": te_values},
        output_dir="",   # se actualiza a continuación
    )
    output_dir = _build_output_dir(job.job_id)
    job.output_dir = output_dir

    background_tasks.add_task(
        _execute_batch_job, job.job_id, params, te_values, output_dir, avanzados
    )

    return GenerateResponse(
        job_id=job.job_id,
        status=JobStatus.PENDING,
        message=(
            f"Batch de {len(te_values)} secuencias encolado "
            f"(TE: {te_values[0]:.0f}–{te_values[-1]:.0f} µs, "
            f"paso {params.te_step_us:.0f} µs)."
        ),
        poll_url=f"{API_PREFIX}/jobs/{job.job_id}",
    )
