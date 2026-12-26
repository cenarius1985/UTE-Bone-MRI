"""
Endpoints de Etapa 6 — Separación agua/grasa con hmrGC.

POST /api/v1/wf-separation              → lanza job en background
GET  /api/v1/wf-separation/{wf_id}      → polling
POST /api/v1/wf-separation/{wf_id}/collage  → regenera collage on-demand (6.b)
"""

import json
from pathlib import Path
from typing import Optional, Literal
from pydantic import BaseModel, Field

import numpy as np
from fastapi import APIRouter, BackgroundTasks, HTTPException, status

from app.core.config import MAPAS_T2_DIR
from app.core.wf_job_manager import wf_job_manager
from app.schemas.wf_separation import (
    CollageRegenerateRequest,
    WFJobResponse,
    WFLaunchResponse,
    WFSeparationRequest,
)
from app.services.collage_service import generate_wf_collage
from app.services.encuadre import ENCUADRE_COMPLETA, recorte_como_dict, recorte_del_job
from app.services.wf_separation_service import run_wf_separation


router = APIRouter()


def _status_message(s: str) -> str:
    return {
        "PENDING":   "Job en cola.",
        "RUNNING":   "hmrGC ejecutándose (30-180 s en producción).",
        "COMPLETED": "Separación agua/grasa completada.",
        "FAILED":    "El job falló. Revise el campo 'error'.",
    }.get(s, "")


def _job_to_response(job) -> WFJobResponse:
    return WFJobResponse(
        job_id=job.job_id,
        status=job.status,
        poll_url=job.poll_url,
        created_at=job.created_at,
        completed_at=job.completed_at,
        water_npy_url=job.water_npy_url,
        fat_npy_url=job.fat_npy_url,
        df_hz_npy_url=job.df_hz_npy_url,
        r2s_npy_url=job.r2s_npy_url,
        pdff_npy_url=job.pdff_npy_url,
        pdff_png_url=job.pdff_png_url,
        water_series_urls=job.water_series_urls,
        fat_series_urls=job.fat_series_urls,
        water_series_npy_urls=job.water_series_npy_urls,
        fat_series_npy_urls=job.fat_series_npy_urls,
        water_series_descriptor_url=job.water_series_descriptor_url,
        fat_series_descriptor_url=job.fat_series_descriptor_url,
        collage_url=job.collage_url,
        collage_resumen_url=job.collage_resumen_url,
        n_echoes=job.n_echoes,
        elapsed_s=job.elapsed_s,
        parse_object_id=job.parse_object_id,
        error=job.error,
        message=_status_message(job.status),
    )


@router.post(
    "/wf-separation",
    response_model=WFLaunchResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar separación agua/grasa con hmrGC",
    description=(
        "Inicia hmrGC restringido a la máscara cortical (Etapa 4). Produce 5 "
        "mapas paramétricos (water_complex, fat_complex, df_hz, R2*, PDFF), "
        "series por TE water-only/fat-only —un .npy float32 por eco (lo que "
        "consume el ajuste T2*), su copia compleja en `complejo/` y su PNG "
        "16-bit con normalización global—, el `series.json` de cada serie (TE y "
        "procedencia), el mapa `residuo_ajuste.npy` (energía medida que el "
        "modelo no explica, por píxel) y un collage 2×3 diagnóstico "
        "(Etapa 6.b).\n\n"
        "A hmrGC entran los ecos complejos de la reconstrucción "
        "(`numpy/complex_fase_alineadas/`, con fase); ningún PNG. Si esa carpeta "
        "falta, el job termina FAILED diciendo cómo generarla. Las series "
        "separadas se reconstruyen con un R2* compartido —un solo valor por "
        "píxel, común al agua y a la grasa—: quedan por escrito en la metadata "
        "(`modelo_serie`, `input.entrada_hmrgc`, `stats.residuo_por_eco`)."
    ),
    responses={
        202: {"description": "Job iniciado — usar poll_url"},
        400: {"description": "Parámetros inválidos"},
    },
)
async def launch_wf_separation(
    request: WFSeparationRequest,
    background_tasks: BackgroundTasks,
) -> WFLaunchResponse:
    job = wf_job_manager.create(
        date=request.date,
        folder=request.folder,
        algorithm=request.algorithm,
        image_type=request.image_type,
        segmentation_id=request.segmentation_id,
        field_strength_T=request.field_strength_T,
        center_freq_Hz=request.center_freq_Hz,
        r2s_correction=request.r2s_correction,
        include_marrow_in_mask=request.include_marrow_in_mask,
    )
    background_tasks.add_task(run_wf_separation, job.job_id, request)
    return WFLaunchResponse(
        job_id=job.job_id,
        poll_url=job.poll_url,
        message="Separación agua/grasa iniciada en background.",
    )


@router.get(
    "/wf-separation/{wf_id}",
    response_model=WFJobResponse,
    summary="Consultar estado de separación agua/grasa",
    responses={
        200: {"description": "Estado del job"},
        404: {"description": "Job no encontrado"},
    },
)
async def get_wf_job(wf_id: str) -> WFJobResponse:
    job = wf_job_manager.get(wf_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job WF '{wf_id}' no encontrado.",
        )
    return _job_to_response(job)


@router.delete(
    "/wf-separation/{wf_id}",
    summary="Eliminar una separación A/G con borrado en cascada (Etapa 10)",
    description=(
        "Borra el doc Parse + la carpeta en disco. Si hay T2 maps water/fat "
        "derivados (que tienen `wf_separation_ref=wf_id`), también los borra."
    ),
    responses={
        200: {"description": "Separación eliminada (incluye derivados)"},
        400: {"description": "wf_id inválido"},
        404: {"description": "Separación no encontrada"},
    },
)
async def delete_wf_separation(wf_id: str) -> dict:
    import re
    import shutil

    from app.core.storage import resolve_job_path
    from app.core.t2_job_manager import t2_job_manager
    from app.services import parse_service as _ps

    if not re.match(r"^wf_\d{8}_\d{6}_[0-9a-f]{6}$", wf_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"wf_id inválido: '{wf_id}'",
        )

    cascade_deleted: list[str] = []
    if _ps._is_configured():
        # Borrar T2 maps water/fat derivados
        derived = _ps.list_t2_maps_by_wf(wf_id)
        for d in derived:
            t2id = d.get("t2_map_id")
            if t2id:
                disk = resolve_job_path(t2id)
                if disk is not None and disk.exists():
                    try:
                        shutil.rmtree(disk)
                    except Exception:
                        pass
                _ps.delete_t2_map_doc(t2id)
                if t2_job_manager.get(t2id):
                    try:
                        del t2_job_manager._store[t2id]
                    except Exception:
                        pass
                cascade_deleted.append(t2id)

    # Borrar el WF mismo
    disk_path = resolve_job_path(wf_id)
    disk_deleted = False
    disk_error = None
    if disk_path is not None and disk_path.exists():
        try:
            shutil.rmtree(disk_path)
            disk_deleted = True
        except Exception as exc:
            disk_error = str(exc)
    parse_deleted = _ps.delete_wf_doc(wf_id) if _ps._is_configured() else 0
    job_removed = False
    if wf_job_manager.get(wf_id):
        try:
            del wf_job_manager._store[wf_id]
            job_removed = True
        except Exception:
            pass

    if not (disk_deleted or parse_deleted or job_removed):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"WF '{wf_id}' no encontrado en disco, Parse ni memoria.",
        )

    return {
        "wf_id": wf_id,
        "disk_deleted": disk_deleted,
        "disk_error": disk_error,
        "parse_deleted": parse_deleted,
        "job_removed_from_memory": job_removed,
        "cascade_deleted": cascade_deleted,
    }


@router.post(
    "/wf-separation/{wf_id}/collage",
    summary="Regenerar collage diagnóstico in-place (Etapa 6.b)",
    description=(
        "Re-lee los .npy del job y regenera `collage_wf.png` / `collage_wf_resumen.txt`. "
        "Útil tras ajustar `percentile_clip` o si el código del collage se actualiza "
        "(p. ej. una separación anterior al encuadre en la máscara). Cada panel sale "
        "encuadrado en la misma caja que los mapas T2* de la sesión —`encuadre=mascara`, "
        "por defecto— o con la imagen entera (`encuadre=completa`). "
        "No invalida el job ni borra otros archivos."
    ),
    responses={
        200: {"description": "Collage regenerado"},
        404: {"description": "Job no encontrado (no hay metadata.json)"},
    },
)
async def regenerate_collage(
    wf_id: str,
    request: Optional[CollageRegenerateRequest] = None,
) -> dict:
    from app.core.storage import public_file_url, resolve_job_path

    out_dir = resolve_job_path(wf_id)
    if out_dir is None or not (out_dir / "metadata.json").exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job WF '{wf_id}' no encontrado.",
        )
    encuadre = (request or CollageRegenerateRequest()).encuadre
    W = np.load(out_dir / "water_complex.npy")
    F = np.load(out_dir / "fat_complex.npy")
    df = np.load(out_dir / "df_hz.npy")
    R2s = np.load(out_dir / "R2s_s_inv.npy")
    PDFF = np.load(out_dir / "PDFF_percent.npy")
    meta = json.loads((out_dir / "metadata.json").read_text(encoding="utf-8"))
    te_us = np.array(meta["input"]["te_us_list"], dtype=float)
    TE_s = te_us * 1e-6

    # El mismo zoom en la máscara que lleva el collage recién calculado.
    recorte = None if encuadre == ENCUADRE_COMPLETA else recorte_del_job(out_dir)
    collage_path, resumen_path = generate_wf_collage(
        out_dir, W, F, df, R2s, PDFF, TE_s, recorte=recorte,
    )
    meta["collage"] = {"encuadre": encuadre, "recorte": recorte_como_dict(recorte)}
    (out_dir / "metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    return {
        "wf_id": wf_id,
        # Ruta real del job en disco (layout jerárquico o plano).
        "collage_url": public_file_url(out_dir, collage_path.name),
        "collage_resumen_url": public_file_url(out_dir, resumen_path.name),
        "encuadre": encuadre,
        "recorte": recorte_como_dict(recorte),
    }


class DixonTest(BaseModel):
    engine: Literal["julia_cpu", "julia_cuda"]
    regularization: float = Field(default=1., gt=0., le=10.)


@router.post("/wf-separation/{wf_id}/compare", summary="Comparar Dixon con hmrGC sin publicar mapas")
def compare_dixon(wf_id: str, request: DixonTest):
    import re
    import time
    from app.services import wf_separation_service as wf
    if not re.fullmatch(r"wf_\d{8}_\d{6}_[0-9a-f]{6}", wf_id):
        raise HTTPException(400, "Identificador de separacion invalido")
    folder = wf.resolve_job_path(wf_id)
    if not folder or not (folder/"metadata.json").is_file():
        raise HTTPException(404, "Separacion no encontrada")
    meta = json.loads((folder/"metadata.json").read_text(encoding="utf8"))
    a, p = meta["input"], meta["params"]
    keys = [a[k] for k in ("date", "folder", "algoritmo", "image_type")]
    try:
        wf._validate_path_components(*keys)
        signal, te, _, _ = wf._load_signal_stack(*keys)
        if not np.array_equal(np.rint(te*1e6), a["te_us_list"]):
            raise HTTPException(409, "Los TE cambiaron desde el calculo de referencia")
        seg = meta["refs"]["segmentation_ref"]
        mask = wf._load_hmrgc_mask(seg, signal.shape[1:], p["include_marrow_in_mask"])
        cortical = np.load(wf.resolve_job_path(seg)/"mask_cortical.npy").astype(bool)
        start = time.perf_counter()
        result = wf._run_julia(signal, mask, te, **request.model_dump(),
                               **{k:p[k] for k in ("field_strength_T","center_freq_Hz","r2s_correction")})
        seconds = time.perf_counter()-start
        fields = ["water_complex","fat_complex","df_hz","R2s_s_inv","PDFF_percent"]
        ref = [np.load(folder/(key+".npy")) for key in fields]
    except (ValueError, OSError, RuntimeError, wf.WFError) as exc:
        raise HTTPException(422, "No se pudo comparar la serie con este motor") from exc
    long = int(np.argmin(abs(te-0.0122)))
    dt = te[long]-te[0]
    regions = {}
    for name, sel in (("cortical", mask & cortical), ("medula", mask & ~cortical)):
        if not sel.any():
            continue
        u, v = ref[3][sel], result[3][sel]
        valid = (u>0) & (v>0)
        regions[name] = dict(pixels=int(sel.sum()), paired=int(valid.sum()),
            mae={k:float(np.mean(abs(x[sel]-y[sel]))) for k,x,y in zip(fields,ref,result)},
            t2_mae_ms=float(np.mean(abs(1000/u[valid]-1000/v[valid]))) if valid.any() else None,
            water_pi_mae_pp=float(100*np.mean(abs(np.exp(-u*dt)-np.exp(-v*dt)))))
    return dict(engine=request.engine, seconds=seconds, regions=regions,
                reference=p.get("graph_engine", "hmrgc_python"),
                layers=result[5]["graph_layers"],
                exact=all(np.array_equal(u[mask],v[mask]) for u,v in zip(ref,result)),
                phase_max_rad={name:float(np.max(np.abs(np.angle(
                    x[mask].astype(complex)*y[mask].astype(complex).conj()))))
                    for name,x,y in zip(fields[:2],ref,result)},
                te_us=[round(te[0]*1e6),round(te[long]*1e6)], experimental=True)


class ROIFieldRequest(BaseModel):
    """Aligned complex echoes restricted to the submitted mask, in row-major order."""
    height: int = Field(ge=2, le=2048)
    width: int = Field(ge=2, le=2048)
    tesla: float = Field(ge=.1,le=7)
    te: list[float] = Field(min_length=8,max_length=128)
    indices: list[int] = Field(min_length=2,max_length=100000)
    samples: str = Field(max_length=48000000)


@router.post("/wf-roi-field",include_in_schema=False)
def roi_field(req: ROIFieldRequest):
    import base64
    from app.services.wf_separation_service import _run_julia
    idx=np.asarray(req.indices)
    te=np.asarray(req.te)
    if (idx[0]<0 or idx[-1]>=req.width*req.height or not np.all(np.diff(idx)>0)
            or not np.isfinite(te).all() or te[0]<=0 or not np.all(np.diff(te)>0)
            or len(te)*req.width*req.height>33554432):
        raise HTTPException(422,"Geometría o ecos no válidos para B₀")
    try:
        raw=base64.b64decode(req.samples,validate=True)
        z=np.frombuffer(raw,dtype="<c8").reshape(len(te),len(idx))
    except ValueError as exc:
        raise HTTPException(422,"Datos B₀ incompletos") from exc
    if not np.isfinite(z).all() or np.any(np.max(np.abs(z),axis=0)==0):
        raise HTTPException(422,"La máscara B₀ incluye píxeles sin señal compleja")
    mask=np.zeros((req.height,req.width),bool)
    mask.flat[idx]=True
    stack=np.zeros((len(te),*mask.shape),np.complex64)
    stack[:,mask]=z
    df=_run_julia(stack,mask,te*1e-6,field_strength_T=req.tesla,
                  center_freq_Hz=None,r2s_correction=False,engine="julia_cpu")[2]
    if df.shape!=mask.shape or not np.isfinite(df[mask]).all():
        raise HTTPException(422,"hmrGC no devolvió un B₀ válido")
    return {"hz":df[mask].tolist()}
