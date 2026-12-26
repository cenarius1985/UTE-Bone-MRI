"""
Endpoints de reconstrucción y conversión.

POST /reconstruct  → lanza un job de reconstrucción (respuesta inmediata)
POST /convert      → convierte un archivo .mat a .npz
"""

from fastapi import APIRouter, HTTPException, status

from app.core.config import DEFAULT_ALGORITHMS, JOINT_ALGORITHMS
from app.core import job_manager
from app.schemas.reconstruction import (
    ConvertRequest,
    ConvertResponse,
    ReconstructRequest,
    ReconstructResponse,
)
from app.services.conversion import convert_single

# El import del servicio prepara sys.path con radial-reconstruction/; después
# de eso, el núcleo científico (parametros.py) es importable.
from app.services import reconstruction as _recon  # noqa: F401  (setup sys.path)
from src.parametros import parametros_efectivos
from src.parametros_cartesiana import parametros_efectivos_cartesiana

router = APIRouter()


@router.post(
    "/reconstruct",
    response_model=ReconstructResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar una reconstrucción radial",
    description=(
        "Encola una reconstrucción radial en background. "
        "La respuesta es inmediata (202 Accepted). "
        "Usa GET /jobs/{job_id} para monitorear el progreso."
    ),
)
async def launch_reconstruction(body: ReconstructRequest) -> ReconstructResponse:
    # Validar los params EN EL BORDE: un valor fuera de rango muere aquí como
    # 422 con campo y motivo, no a mitad de un job que ya corrió un minuto.
    # El catálogo depende del tipo: radial (tv_scale, iteraciones…) o
    # cartesiana (ventana, zerofill, campo).
    if body.reconstruction_type == "libre":
        raise HTTPException(status_code=422, detail="Use el endpoint de reconstrucción libre")
    if body.reconstruction_type == "cartesiana":
        if not body.dat_file:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="El tipo cartesiana requiere dat_file: nombre del .dat "
                       "dentro de la carpeta input_path.",
            )
        # Algoritmos cartesianos: fft (baseline IFFT+RMS), sense (Walsh +
        # filtro adaptado + normalización de perfil, Julia/CUDA.jl) y
        # mrireco (core Julia MRIReco.jl en el contenedor koma-api).
        # None = fft+sense (mrireco se pide explícito: segundo motor).
        disponibles = ("fft", "sense", "mrireco")
        if body.algorithms is not None:
            algorithms = [a.lower() for a in body.algorithms]
            invalidos = set(algorithms) - set(disponibles)
            if invalidos:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Algoritmos cartesianos no válidos: {sorted(invalidos)}. "
                           f"Disponibles: {list(disponibles)}.",
                )
        else:
            algorithms = ["fft", "sense"]
        try:
            params_validos = parametros_efectivos_cartesiana(body.params)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            )
    else:
        try:
            params_validos = parametros_efectivos(body.params)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            )
        algorithms = list(dict.fromkeys(body.algorithms or DEFAULT_ALGORITHMS))
        if set(algorithms) - set(DEFAULT_ALGORITHMS + JOINT_ALGORITHMS):
            raise HTTPException(status_code=422, detail="Algoritmo no radial. MRIReco radial se elige en params.engine")

    job = job_manager.submit_job(
        job_name=body.job_name,
        input_path=body.input_path,
        algorithms=algorithms,
        params=params_validos,
        reconstruction_type=body.reconstruction_type,
        dat_file=body.dat_file,
    )
    return ReconstructResponse(
        job_id=job.job_id,
        status=job.status.value,
        output_path=job.output_path,
        message=(
            f"Job '{body.job_name}' ({body.reconstruction_type}) encolado. "
            f"Consulta el estado en /api/v1/jobs/{job.job_id}"
        ),
    )


@router.post(
    "/convert",
    response_model=ConvertResponse,
    summary="Convertir ktraj_data.mat → .npz",
    description=(
        "Convierte un archivo de trayectorias .mat a .npz. "
        "Este endpoint es SÍNCRONO (espera a que termine). "
        "Úsalo antes de lanzar una reconstrucción si tu carpeta "
        "solo tiene ktraj_data.mat."
    ),
)
async def convert_mat(body: ConvertRequest) -> ConvertResponse:
    result = convert_single(body.mat_path)
    if not result.success:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=result.message,
        )
    return ConvertResponse(
        npz_path=result.npz_path,
        success=True,
        keys_found=result.keys_found,
        message=result.message,
    )
