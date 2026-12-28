"""
Endpoints de análisis T2*.

POST   /api/v1/analysis
    → Lanza el pipeline ROI+T2* en background. Retorna 202 + analysis_id.

GET    /api/v1/analysis/{analysis_id}
    → Estado del job: PENDING | RUNNING | COMPLETED | FAILED
    → Si COMPLETED: results (T2StarResults) + plot_data (JSON para Plotly)

GET    /api/v1/analysis/{analysis_id}/preview-roi
    → Sirve el JPEG con preview de las ROIs superpuestas

DELETE /api/v1/analysis/{analysis_id}
    → Borra en cascada: AnalisisT2Star + DatosROI + directorio en disco.
"""

import asyncio
import logging
import threading
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status
from fastapi.responses import Response

from app.core.analysis_job_manager import analysis_job_manager
from app.core.batch_job_manager import aggregate_status, batch_job_manager
from app.core.config import ANALYSIS_DIR, API_PREFIX, RESULTS_DIR
from app.schemas.analysis import (
    AnalysisBatchJobResponse,
    AnalysisBatchLaunchResponse,
    AnalysisBatchRequest,
    AnalysisJobResponse,
    AnalysisLaunchResponse,
    AnalysisRequest,
    RecalcularRequest,
    RecalcularResponse,
    AnalysisStatus,
    BatchChildLaunchInfo,
    BatchChildStatus,
    BatchStatus,
    T2StarPlotData,
    T2StarResults,
)

logger = logging.getLogger(__name__)
from app.services.extraction_service import run_analysis, run_analysis_batch
from app.services.patient_service import available_algorithms, get_image_dimensions
from app.services.parse_service import parse_service
from app.services.roi_service import rois_within_bounds
from app.services.vista_previa_rois import tes_del_documento, vista_previa_legible

from app.services.bands import BandRequest

router = APIRouter()


from app.services.depth import DepthRequest


@router.post("/analysis/depth/preview")
def preview_depth(request: DepthRequest):
    try:
        return request.preview()
    except (ValueError, OSError, EOFError) as exc:
        raise HTTPException(status_code=422, detail="Invalid or missing cortical segmentation") from exc


@router.post("/analysis/bands/preview")
def preview_bands(request: BandRequest):
    try:
        return request.preview()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc



def _status_message(s: AnalysisStatus) -> str:
    return {
        AnalysisStatus.PENDING:   "Análisis en cola, esperando inicio.",
        AnalysisStatus.RUNNING:   "Pipeline ROI+T2* en ejecución (puede tardar 30-120 s).",
        AnalysisStatus.COMPLETED: "Análisis completado exitosamente.",
        AnalysisStatus.FAILED:    "El análisis falló. Revise el campo 'error'.",
    }[s]


def _parse_doc_to_job_response(analysis_id: str, doc: dict,
                               vista_de: Optional[str] = None) -> AnalysisJobResponse:
    """Reconstruye AnalysisJobResponse desde un documento de Parse (tras reinicio).

    `vista_de`: el análisis dueño de la vista previa que le sirve `preview-roi`
    (`_dueno_de_la_vista_previa`); None si no hay ninguna en su cadena.
    """
    results = T2StarResults(
        t2_bw_us=doc.get("t2_bw_us"),
        t2_pw_us=doc.get("t2_pw_us"),
        t2_bm_us=doc.get("t2_bm_us"),
        fraccion_bw=doc.get("fraccion_bw"),
        fraccion_pw=doc.get("fraccion_pw"),
        fraccion_bm=doc.get("fraccion_bm"),
        r2_tricomp=doc.get("r2_ajuste"),
        rmse_tricomp=doc.get("rmse"),
        t2_mono_us=doc.get("t2_medula_us"),
        r2_mono=doc.get("r2_medula"),
        datos_te_us=doc.get("datos_te_us") or [],
        datos_promedio_tejido=doc.get("datos_promedio_tejido") or [],
        datos_std_ruido=doc.get("datos_std_ruido"),
        datos_promedio_medula=doc.get("datos_promedio_medula"),
        modelo_principal=doc.get("modelo_principal", "Mono"),
        converged=bool(doc.get("converged", False)),
        n_imagenes=len(doc.get("datos_te_us") or []),
        # Fiabilidad, modo y comparación AICc: sin este mapeo, el reporte de
        # un análisis restaurado (el caso común al abrir desde el historial)
        # perdía el veredicto AICc y la poda que en vivo sí se veían. Todas
        # las claves son aditivas: los docs previos no las traen y los
        # campos quedan en None, como siempre.
        fiable=doc.get("fiable"),
        params_en_tope=list(doc.get("params_en_tope") or []),
        motivos_fiabilidad=list(doc.get("motivos_fiabilidad") or []),
        origen_t2_bm=doc.get("origen_t2_bm"),
        modelo_recomendado=doc.get("modelo_recomendado"),
        delta_aicc=doc.get("delta_aicc"),
        veredicto_modelos=doc.get("veredicto_modelos"),
        t2_w_us=doc.get("t2_w_us"),
        t2_bm_2comp_us=doc.get("t2_bm_2comp_us"),
        r2_bicomp=doc.get("r2_bicomp"),
        pool_podado=list(doc.get("pool_podado") or []),
        # Con qué supuestos se ajustó y cómo salió el ancla. Sin este mapeo, un
        # análisis restaurado perdía en el reporte los priors, el aviso del
        # prior de médula y el de «la serie no decae», que en vivo sí se veían.
        # `aviso_decaimiento` no viaja en el documento (sólo `serie_monotona`):
        # queda en None, y cada pantalla redacta su propio aviso con la bandera.
        datos_promedio_ruido=doc.get("datos_promedio_ruido"),
        t2_bm_ancla_us=doc.get("t2_bm_ancla_us"),
        t2_bm_congelado=(bool(doc["t2_bm_congelado"]) if doc.get("t2_bm_congelado") is not None else None),
        modelo_prior_medula=doc.get("modelo_prior_medula"),
        t2_medula_medido_us=doc.get("t2_medula_medido_us"),
        r2_prior_medula=doc.get("r2_prior_medula"),
        t2_w_medula_us=doc.get("t2_w_medula_us"),
        fraccion_grasa_medula=doc.get("fraccion_grasa_medula"),
        r2_bicomp_medula=doc.get("r2_bicomp_medula"),
        aviso_prior_medula=doc.get("aviso_prior_medula"),
        unified=doc.get("unified") if isinstance(doc.get("unified"),dict) else None,
        priors_usados=doc.get("priors_usados") if isinstance(doc.get("priors_usados"), dict) else None,
        serie_monotona=doc.get("serie_monotona"),
        aviso_decaimiento=doc.get("aviso_decaimiento"),
    )
    created_str = doc.get("createdAt", "")
    try:
        created_at = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
    except Exception:
        created_at = datetime.now()

    # La web enseña la tarjeta de la vista previa según este campo. Un recálculo
    # no guarda vista propia pero `preview-roi` le sirve la de su original: sin
    # mirar la cadena, el informe web de un recálculo se quedaba sin la tarjeta
    # aunque el endpoint —y el PDF— sí la llevaran.
    preview_roi_url = f"{API_PREFIX}/analysis/{analysis_id}/preview-roi" if vista_de else None

    # Restaurado desde Parse: deserializar plot_data_json si está disponible.
    # Así el historial puede re-renderizar el gráfico Plotly sin re-ejecutar el ajuste.
    plot_data: Optional[T2StarPlotData] = None
    raw_plot = doc.get("plot_data_json")
    if raw_plot:
        try:
            plot_data = T2StarPlotData.model_validate_json(raw_plot)
        except Exception as exc:
            logger.warning("plot_data_json inválido para %s: %s", analysis_id, exc)

    msg = "Análisis completado exitosamente"
    msg += " (restaurado desde Parse)." if plot_data is not None else " (restaurado desde Parse — sin datos Plotly)."

    return AnalysisJobResponse(
        analysis_id=analysis_id,
        status=AnalysisStatus.COMPLETED,
        poll_url=f"{API_PREFIX}/analysis/{analysis_id}",
        created_at=created_at,
        completed_at=created_at,
        results=results,
        plot_data=plot_data,
        preview_roi_url=preview_roi_url,
        parse_object_id=doc.get("objectId"),
        error=None,
        message=msg,
    )


def _job_to_response(job) -> AnalysisJobResponse:
    return AnalysisJobResponse(
        analysis_id=job.job_id,
        status=job.status,
        poll_url=job.poll_url,
        created_at=job.created_at,
        completed_at=job.completed_at,
        results=job.results,
        plot_data=job.plot_data,
        preview_roi_url=job.preview_roi_url,
        parse_object_id=job.parse_object_id,
        error=job.error,
        message=_status_message(job.status),
    )


@router.post(
    "/analysis",
    response_model=AnalysisLaunchResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar análisis T2* (extracción ROI + ajuste tri-componente)",
    description=(
        "Inicia el pipeline completo en background: "
        "(1) extrae estadísticas de señal por ROI de cada imagen PNG con `extraer_roi_rapido()`, "
        "(2) ajusta modelos T2* con `analizar_t2_rapido()` (Rician LS + MLE + 3-Comp-CS para cortical), "
        "(3) construye `plot_data` (JSON) con datos crudos, curvas de ajuste, métricas y std. "
        "El frontend renderiza el gráfico con Plotly. "
        "Las coordenadas de ROI deben estar en píxeles de la imagen original. "
        "Hacer polling a `poll_url` cada 3 s hasta que `status` sea COMPLETED o FAILED."
    ),
    responses={
        202: {"description": "Análisis iniciado"},
        400: {"description": "Parámetros inválidos"},
    },
)
async def launch_analysis(
    request: AnalysisRequest,
    background_tasks: BackgroundTasks,
) -> AnalysisLaunchResponse:
    job = analysis_job_manager.create(
        date=request.date,
        folder=request.folder,
        algorithm=request.algorithm,
        image_type=request.image_type,
        tipo_tejido=request.tipo_tejido,
    )
    background_tasks.add_task(run_analysis, job_id=job.job_id, request=request)

    return AnalysisLaunchResponse(
        analysis_id=job.job_id,
        poll_url=job.poll_url,
        message="Análisis iniciado. Haz polling a poll_url cada 3 s.",
    )


# ── Lote multi-recon (una ROI → varias reconstrucciones) ──────────────────────

@router.post(
    "/analysis/batch",
    response_model=AnalysisBatchLaunchResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lanzar el MISMO análisis T2* sobre varias reconstrucciones",
    description=(
        "Replica la definición del análisis (ROI, priors, tipo de tejido, "
        "alineación) a cada reconstrucción marcada en `algorithms` (1-3), "
        "ejecutando UN análisis normal por recon, en secuencia y en el orden "
        "pedido (el primero es la recon de referencia). Cada hijo queda en el "
        "historial como análisis independiente, unidos sólo por `batch_id`. "
        "Un hijo que falla NO aborta a los demás. "
        "Polling individual por `jobs[].poll_url`; el agregado llega en M2."
    ),
    responses={
        202: {"description": "Lote iniciado"},
        404: {"description": "Carpeta sin reconstrucciones con imágenes"},
        422: {"description": "Algoritmos sin imágenes / ROIs fuera de límites / Mapa T2"},
    },
)
async def launch_analysis_batch(
    request: AnalysisBatchRequest,
    background_tasks: BackgroundTasks,
) -> AnalysisBatchLaunchResponse:
    # Misma regla de sanidad de ruta que el resto de los servicios
    # (_validate_path_parts), comprobada aquí para responder 400 y no dejar
    # pasar nada raro al filesystem.
    if (
        not re.match(r"^\d{4}-\d{2}-\d{2}$", request.date)
        or "/" in request.folder or "\\" in request.folder or ".." in request.folder
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"date/folder inválidos: {request.date}/{request.folder}",
        )

    # 1. Algoritmos con imágenes en ESTA carpeta. Las tres recons suelen existir
    #    juntas (el job radial siempre corre cs+rss+sense), pero un lote sobre
    #    lo que no hay es un 422 con nombres, no un misterio en la fase de ajuste.
    disponibles = {
        a.name.lower(): a.image_count for a in available_algorithms(request.date, request.folder)
    }
    if not disponibles:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"Sin reconstrucciones con imágenes en {request.date}/{request.folder}."
            ),
        )
    invalidos = [a for a in request.algorithms if a not in disponibles]
    if invalidos:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "msg": "Algoritmos sin imágenes en la carpeta indicada.",
                "algorithms_invalidos": invalidos,
                "disponibles": sorted(disponibles),
            },
        )

    # 2. La ROI se definió sobre la recon de referencia, pero se aplica igual a
    #    TODAS las marcadas (misma grilla por construcción): si no cabe en las
    #    dimensiones de alguna, el lote entero se rechaza. Nunca recortar en
    #    silencio una recon sí y otra no. Con multi-ROI se valida cada SECCIÓN,
    #    identificada por su etiqueta — un error que no dice cuál sección cayó
    #    no sirve para corregirla.
    modo_mapa = request.pixeles_por_recon is not None
    comunes = [r for r in request.rois if r.nombre != "TEJIDO"]
    secciones = (
        None if modo_mapa
        else (request.rois_tejido or [r for r in request.rois if r.nombre == "TEJIDO"])
    )
    etiquetas = (
        ["Mapa T2"] if modo_mapa
        else (request.etiquetas_tejido or [f"ROI {i + 1}" for i in range(len(secciones))])
    )
    if not modo_mapa and not secciones:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El lote necesita al menos una sección de tejido (TEJIDO en "
                   "rois o una lista en rois_tejido).",
        )
    errores_roi = []
    for algorithm in request.algorithms:
        dims = get_image_dimensions(
            request.date, request.folder, algorithm, request.image_type
        )
        if dims is None:
            errores_roi.append(
                f"{algorithm}: sin PNG de tipo '{request.image_type}' para validar dimensiones."
            )
            continue
        errores_roi.extend(
            f"{algorithm} (compartidas): {e}"
            for e in rois_within_bounds(comunes, dims.width, dims.height)
        )
        if modo_mapa:
            # Envolvente del set de ESA recon: con miles de puntos basta
            # min/max — un píxel suelto fuera ya cae en la envolvente.
            ps = request.pixeles_por_recon[algorithm]
            xs = [p[0] for p in ps.pixels]
            ys = [p[1] for p in ps.pixels]
            if (min(xs) < 0 or min(ys) < 0
                    or max(xs) >= dims.width or max(ys) >= dims.height):
                errores_roi.append(
                    f"{algorithm} [Mapa T2]: píxeles fuera de límites "
                    f"(envolvente x[{min(xs)}..{max(xs)}] y[{min(ys)}..{max(ys)}] "
                    f"vs imagen {dims.width}x{dims.height})"
                )
        else:
            for etiqueta, seccion in zip(etiquetas, secciones):
                errores_roi.extend(
                    f"{algorithm} [{etiqueta}]: {e}"
                    for e in rois_within_bounds([seccion], dims.width, dims.height)
                )
    if errores_roi:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "msg": "ROIs fuera de límites en al menos una reconstrucción.",
                "errores": errores_roi,
            },
        )

    # 3. Hijos primero (cada uno un job PENDING del manager de siempre), el
    #    lote encima, y UNA sola tarea de fondo que itera en secuencia. Modo
    #    clásico: un hijo por (recon × sección), ROI-externo. Modo Mapa T2:
    #    UN hijo por recon (roi_indice 0) con SU pixel set.
    especificaciones = (
        [(algorithm, 0) for algorithm in request.algorithms] if modo_mapa
        else [(algorithm, roi_indice)
              for roi_indice in range(len(secciones))
              for algorithm in request.algorithms]
    )
    jobs = [
        (algorithm, roi_indice, analysis_job_manager.create(
            date=request.date,
            folder=request.folder,
            algorithm=algorithm,
            image_type=request.image_type,
            tipo_tejido=request.tipo_tejido,
        ))
        for algorithm, roi_indice in especificaciones
    ]
    batch = batch_job_manager.create([
        (algorithm, job.job_id, roi_indice, etiquetas[roi_indice])
        for algorithm, roi_indice, job in jobs
    ])
    # Starlette executes background tasks sequentially. Keep one history and
    # global indices across chunks so polling and retries see every strip.
    for start in range(0, len(jobs), 20):
        background_tasks.add_task(
            run_analysis_batch,
            batch_id=batch.batch_id,
            base=request,
            children={(algorithm, index): job.job_id
                      for algorithm, index, job in jobs[start:start+20]},
            **({"total_children": len(jobs)} if len(jobs)>20 else {}),
        )

    return AnalysisBatchLaunchResponse(
        batch_id=batch.batch_id,
        poll_url=batch.poll_url,
        jobs=[
            BatchChildLaunchInfo(
                algorithm=algorithm,
                analysis_id=job.job_id,
                poll_url=job.poll_url,
                roi_indice=roi_indice,
                etiqueta=etiquetas[roi_indice],
            )
            for algorithm, roi_indice, job in jobs
        ],
    )


@router.get(
    "/analysis/{analysis_id}",
    response_model=AnalysisJobResponse,
    summary="Consultar estado del análisis T2*",
    description=(
        "Retorna el estado del análisis. "
        "Cuando `status` sea COMPLETED, el campo `results` contiene los "
        "valores T2* (BW, PW, BM, fracciones, R², RMSE) y `plot_url` apunta "
        "al gráfico generado."
    ),
    responses={
        200: {"description": "Estado del job"},
        404: {"description": "Job no encontrado"},
    },
)
async def get_analysis_job(analysis_id: str) -> AnalysisJobResponse:
    job = analysis_job_manager.get(analysis_id)
    if job is not None:
        return _job_to_response(job)

    # Job no esta en memoria (contenedor reiniciado) → recuperar desde Parse
    doc = await asyncio.to_thread(parse_service.get_analysis_by_analysis_id, analysis_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Análisis '{analysis_id}' no encontrado.",
        )
    # Seguir `recalculo_de` hasta la vista previa puede ser varias lecturas a la
    # base: fuera del bucle de eventos, como la lectura de arriba.
    vista_de, _ = await asyncio.to_thread(_dueno_de_la_vista_previa, analysis_id, doc)
    return _parse_doc_to_job_response(analysis_id, doc, vista_de)


@router.get(
    "/analysis/{analysis_id}/preview-roi",
    summary="Imagen JPEG con preview de las ROIs superpuestas",
    description=(
        "Sirve el JPEG generado por el extractor de ROI con las regiones "
        "marcadas. Para recálculos (t2r_), que no re-extraen imágenes y por "
        "tanto no generan preview propio, sirve el del ANÁLISIS ORIGINAL "
        "siguiendo la cadena recalculo_de — son las mismas ROIs, mismos "
        "píxeles; `preview_roi_url` en `GET /analysis/{id}` sigue la misma "
        "regla. Las vistas previas guardadas antes del 2026-12-10 (con el "
        "nombre de cada archivo en el título, solapado) salen sin esa franja y "
        "con el TE de cada panel encima, tomado del documento del análisis; "
        "el archivo guardado no se toca. Las actuales, tal cual."
    ),
    responses={
        200: {"content": {"image/jpeg": {}}},
        404: {"description": "Preview no disponible"},
    },
)
async def get_analysis_preview_roi(analysis_id: str):
    _validate_analysis_id(analysis_id)
    pedido = analysis_id

    # El dueño de la vista previa —el propio análisis o, siguiendo
    # `recalculo_de`, su original— y su documento: los TE de los rótulos son
    # los suyos. Sin él (base caída) la imagen sale igual, sólo sin rótulos.
    dueno, doc = await asyncio.to_thread(_dueno_de_la_vista_previa, analysis_id)
    if dueno is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preview de ROI no disponible para análisis '{pedido}'.",
        )
    # La de la forma anterior (títulos con el nombre del archivo, solapados)
    # sale arreglada al servirla —sin esa franja y con el TE encima de cada
    # panel—; el archivo guardado no se toca. La actual, tal cual.
    jpeg = await asyncio.to_thread(
        vista_previa_legible,
        Path(ANALYSIS_DIR) / dueno / "preview_rois.jpg",
        tes_del_documento(doc),
    )
    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "public, max-age=3600",
            "Content-Disposition": f'inline; filename="preview_rois_{pedido}.jpg"',
        },
    )


# ── Eliminación en cascada ────────────────────────────────────────────────────

def _validate_analysis_id(analysis_id: str) -> None:
    """Anti path-traversal: solo caracteres válidos de un job_id."""
    if not analysis_id or "/" in analysis_id or "\\" in analysis_id or ".." in analysis_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"analysis_id inválido: '{analysis_id}'",
        )


@router.get("/analysis/batch/{batch_id}/selection")
def batch_selection(batch_id: str):
    """Recover the submitted geometry, never a later library revision."""
    import json
    _validate_analysis_id(batch_id)
    docs = parse_service.get_analyses_by_batch_id(batch_id)
    if not docs or any(not d.get("roi_selection_json") for d in docs):
        raise HTTPException(404, "Este lote no conserva todas las coordenadas originales.")
    docs.sort(key=lambda d:d.get("roi_indice") or 0)
    ref = docs[0]
    fields = ("algoritmo","carpeta_reconstruccion","fecha_reconstruccion","usar_alineadas","tipo_tejido")
    if any(d.get(k)!=ref.get(k) for d in docs for k in fields):
        raise HTTPException(422, "Selecciona un lote de una sola reconstrucción.")
    if ref.get("batch_total")!=len(docs) or [d.get("roi_indice") for d in docs]!=list(range(len(docs))):
        raise HTTPException(422, "El lote está incompleto. No se omitirá ninguna ROI.")
    entries=[json.loads(d["roi_selection_json"]) for d in docs]
    shared=[[r for r in entry if r["nombre"]!="TEJIDO"] for entry in entries]
    tissue=[[r for r in entry if r["nombre"]=="TEJIDO"] for entry in entries]
    if any(v!=shared[0] for v in shared) or any(len(v)!=1 for v in tissue):
        raise HTTPException(422,"El lote no comparte las mismas referencias de médula y ruido.")
    detail=parse_service.get_analysis_by_analysis_id(ref["analysis_id"]) or {}
    settings=dict(detail.get("priors_usados") or {})
    if detail.get("unified"):
        settings["engine"]=detail["unified"]["engine"]
    return dict(date=ref["fecha_reconstruccion"],folder=ref["carpeta_reconstruccion"],
        algorithm=ref["algoritmo"],aligned=ref["usar_alineadas"],priors=settings,
        payload=dict(tipo_tejido=ref["tipo_tejido"],rois=shared[0],rois_tejido=[v[0] for v in tissue],
            etiquetas_tejido=[d.get("etiqueta_roi") or f"ROI {i+1}" for i,d in enumerate(docs)],
            sitios_tejido=[d.get("sitio_anatomico") or "" for d in docs],
            imagen_referencia="",escala_canvas=1))


def _documento_o_nada(analysis_id: str):
    """El documento del análisis, o None si la base no respondió: quien lo
    llama (`_dueno_de_la_vista_previa`) sigue igual sin él."""
    try:
        return parse_service.get_analysis_by_analysis_id(analysis_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Sin documento del análisis %s (%s)", analysis_id, exc)
        return None


#: Saltos que se siguen por `recalculo_de` hasta dar con el original. La cadena
#: es corta por diseño (un recálculo se hace sobre un original); el tope es
#: para que un ciclo en la base no cuelgue la petición.
_MAX_SALTOS_RECALCULO = 5


def _dueno_de_la_vista_previa(
    analysis_id: str, doc: Optional[dict] = None,
) -> Tuple[Optional[str], Optional[dict]]:
    """
    El análisis dueño de la vista previa que `preview-roi` le sirve a
    `analysis_id`, con su documento: él mismo si guardó una; si no, el de su
    original, siguiendo `recalculo_de`. Un recálculo se re-ajusta con las
    series ya extraídas: no vuelve a leer las imágenes ni guarda vista propia,
    y las ROIs son las de su original.

    (None, None) si en toda la cadena no hay vista previa. El documento puede
    ser None si la base no respondió: la imagen se sirve igual, sin rótulos.

    `doc` es el documento de `analysis_id` si quien llama ya lo tiene; cada
    documento se lee de la base una sola vez.

    Lo usan el endpoint y el campo `preview_roi_url` de `GET /analysis/{id}`
    —que decide si la web enseña la tarjeta—: así la tarjeta no aparece de un
    análisis para el que el endpoint no tiene nada que servir, ni al revés.
    """
    actual, d = analysis_id, doc
    for _ in range(_MAX_SALTOS_RECALCULO + 1):
        if (Path(ANALYSIS_DIR) / actual / "preview_rois.jpg").is_file():
            return actual, d if d is not None else _documento_o_nada(actual)
        if d is None:
            d = _documento_o_nada(actual)
        origen = (d or {}).get("recalculo_de")
        # Sale de la base y va al sistema de archivos: se valida como el id pedido.
        if not origen or any(c in str(origen) for c in ("/", "\\", "..")):
            break
        actual, d = str(origen), None
    return None, None


@router.delete(
    "/analysis/{analysis_id}",
    summary="Eliminar análisis completo (Parse + disco, en cascada)",
    description=(
        "Borra en cascada el análisis T2* indicado:\n"
        "- Documento `AnalisisT2Star` en Parse Server.\n"
        "- Todas las filas `DatosROI` asociadas al analysis_id.\n"
        "- Directorio `ANALYSIS_DIR/{analysis_id}/` (preview JPG, Excel, etc.).\n"
        "- Limpia también el job en memoria (analysis_job_manager) si existe.\n\n"
        "No deja residuos. Retorna las métricas de lo eliminado."
    ),
    responses={
        200: {"description": "Eliminado exitosamente"},
        404: {"description": "analysis_id no encontrado en Parse ni en disco"},
    },
)
async def _delete_analysis_cascada(analysis_id: str) -> Dict[str, object]:
    """
    Núcleo del borrado en cascada de UN análisis (Parse + disco + memoria).

    Factorizado (M2) para que el single y cada hijo de un lote usen EXACTAMENTE
    el mismo camino. Devuelve las métricas de lo borrado; la decisión de 404
    ("no se encontró nada") es de quien llama, porque en el lote se toma sobre
    el conjunto.
    """
    # 1. Leer el doc Parse ANTES de borrarlo para conocer la carpeta de origen
    #    (necesaria para limpiar preview_rois_*.jpg residuales en RESULTS_DIR).
    doc_antes = await asyncio.to_thread(
        parse_service.get_analysis_by_analysis_id, analysis_id,
    )

    # 2. Borrado en cascada en Parse (AnalisisT2Star + DatosROI)
    try:
        parse_metrics = await asyncio.to_thread(
            parse_service.delete_analysis_cascade, analysis_id,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error eliminando en Parse Server: {exc}",
        )

    # 3. Borrar directorio /analysis/{analysis_id}/ — best-effort
    disk_deleted = False
    disk_error: Optional[str] = None
    analysis_dir = Path(ANALYSIS_DIR) / analysis_id
    if analysis_dir.exists() and analysis_dir.is_dir():
        try:
            shutil.rmtree(str(analysis_dir), ignore_errors=False)
            disk_deleted = True
        except Exception as exc:
            disk_error = str(exc)
            logger.warning("No se pudo borrar %s: %s", analysis_dir, exc)

    # 4. Borrar preview_rois_*.jpg residuales en la carpeta de reconstrucción
    #    origen. Cada corrida del análisis deja un JPG con timestamp ahí (no
    #    identificable por analysis_id); si no hay otros análisis activos sobre
    #    esa carpeta, mejor limpiar para no acumular basura. El preview del
    #    análisis borrado ya se fue con (3) si tenía copia en out_dir.
    residual_previews_deleted = 0
    residual_preview_error: Optional[str] = None
    if doc_antes:
        try:
            fecha  = str(doc_antes.get("fecha_reconstruccion") or "")
            folder = str(doc_antes.get("carpeta_reconstruccion") or "")
            algo   = str(doc_antes.get("algoritmo") or "")
            # El pipeline no persiste image_type → probamos 'magnitude' y variantes alineadas
            for image_type in ("magnitude", "magnitude_alineadas"):
                origen = Path(RESULTS_DIR) / fecha / folder / algo / "png" / image_type
                if not origen.exists() or not origen.is_dir():
                    continue
                for jpg in origen.glob("preview_rois_*.jpg"):
                    try:
                        jpg.unlink()
                        residual_previews_deleted += 1
                    except Exception as exc:
                        logger.debug("No se pudo borrar %s: %s", jpg, exc)
        except Exception as exc:
            residual_preview_error = str(exc)
            logger.warning("Error limpiando previews residuales: %s", exc)

    # 5. Limpiar del job manager en memoria (si existe). El atributo interno
    #    se llama `_store` (el código viejo buscaba `_jobs` y jamás limpiaba:
    #    los jobs borrados quedaban colgados en memoria hasta reiniciar).
    job_removed = False
    try:
        store = getattr(analysis_job_manager, "_store", None)
        if isinstance(store, dict) and analysis_id in store:
            del store[analysis_id]
            job_removed = analysis_job_manager.get(analysis_id) is None
    except Exception as exc:
        logger.debug("No se pudo limpiar job en memoria %s: %s", analysis_id, exc)

    return {
        "analysis_id": analysis_id,
        "parse": parse_metrics,
        "disk_deleted": disk_deleted,
        "disk_error": disk_error,
        "job_removed": job_removed,
        "residual_previews_deleted": residual_previews_deleted,
        "residual_preview_error": residual_preview_error,
    }


async def delete_analysis(analysis_id: str) -> Dict[str, object]:
    _validate_analysis_id(analysis_id)

    metrics = await _delete_analysis_cascada(analysis_id)

    nothing_found = (
        not metrics["parse"].get("analysis_deleted")
        and metrics["parse"].get("roi_deleted", 0) == 0
        and not metrics["disk_deleted"]
        and not metrics["job_removed"]
    )
    if nothing_found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Análisis '{analysis_id}' no encontrado (sin Parse ni disco).",
        )

    return metrics


# ── Lote multi-recon: polling agregado + borrado en cascada (Etapa M2) ────────

def _batch_to_response(batch) -> AnalysisBatchJobResponse:
    """Respuesta del lote leyendo el manager en memoria.

    El estado de cada hijo se lee EN VIVO del analysis_job_manager cuando el
    job existe (fuente de verdad, mismo estado que GET /analysis/{id}); la
    copia del batch manager es respaldo para terminales/sincronización.
    """
    jobs = []
    for c in batch.children:
        live = analysis_job_manager.get(c.analysis_id)
        jobs.append(BatchChildStatus(
            algorithm=c.algorithm,
            analysis_id=c.analysis_id,
            status=live.status if live is not None else c.status,
            poll_url=c.poll_url,
            error=(live.error if live is not None else None) or c.error,
            roi_indice=c.roi_indice,
            etiqueta=c.etiqueta,
        ))
    agregado = aggregate_status([j.status for j in jobs])
    completed_at: Optional[datetime] = None
    if agregado not in (BatchStatus.PENDING, BatchStatus.RUNNING):
        completions = [
            (analysis_job_manager.get(c.analysis_id).completed_at
             if analysis_job_manager.get(c.analysis_id) else None)
            for c in batch.children
        ]
        completions = [d for d in completions if d is not None]
        if completions:
            completed_at = max(completions)

    mensajes = {
        BatchStatus.PENDING:   "Lote en cola.",
        BatchStatus.RUNNING:   "Lote en ejecución (hijos secuenciales).",
        BatchStatus.PARTIAL:   "Lote terminó PARTIAL: unas recons sí, otras no (ver jobs).",
        BatchStatus.COMPLETED: "Lote completado: todas las recons terminaron bien.",
        BatchStatus.FAILED:    "Lote fallido: todas las recons fallaron (ver jobs).",
    }
    return AnalysisBatchJobResponse(
        batch_id=batch.batch_id,
        status=agregado,
        poll_url=batch.poll_url,
        created_at=batch.created_at,
        completed_at=completed_at,
        jobs=jobs,
        message=mensajes[agregado],
    )


def _parse_iso(sin_tz: Optional[str]) -> Optional[datetime]:
    if not sin_tz:
        return None
    try:
        return datetime.fromisoformat(str(sin_tz).replace("Z", "+00:00"))
    except Exception:
        return None


def _batch_docs_to_response(batch_id: str, docs: List[dict]) -> AnalysisBatchJobResponse:
    """
    Reconstruye el lote desde Parse tras reinicio del contenedor (fallback).

    En Parse sólo existen los hijos que llegaron a GUARDARSE — existir ahí es
    haber completado (los FAILED nunca persisten). La identidad de los NO
    corridos sólo se deriva en el caso 1-sección-por-recon (el complemento
    dentro de {cs,rss,sense} es único); en multi-ROI hay varios hijos por
    algoritmo y el complemento ya no identifica nada: se listan los guardados
    y el message dice cuántos faltan — sin inventar identidades. Los faltantes
    derivados se reportan FAILED con motivo explícito (nada los va a ejecutar:
    se relanzan con POST /analysis single).
    """
    jobs = [
        BatchChildStatus(
            algorithm=d.get("algoritmo", ""),
            analysis_id=d.get("analysis_id", ""),
            status=AnalysisStatus.COMPLETED,
            poll_url=f"{API_PREFIX}/analysis/{d.get('analysis_id', '')}",
            error=None,
            roi_indice=d.get("roi_indice", 0) or 0,
            etiqueta=d.get("etiqueta_roi"),
        )
        for d in docs if d.get("analysis_id")
    ]
    total = docs[0].get("batch_total") or len(jobs)
    por_algoritmo: Dict[str, int] = {}
    for j in jobs:
        por_algoritmo[j.algorithm] = por_algoritmo.get(j.algorithm, 0) + 1
    faltan_identificables = (
        all(n <= 1 for n in por_algoritmo.values()) and len(jobs) < total
    )
    if faltan_identificables:
        guardados = {j.algorithm for j in jobs}
        faltan = [a for a in ("cs", "rss", "sense") if a not in guardados]
        if guardados <= {"cs", "rss", "sense"} and len(jobs) + len(faltan) == total:
            for algo in faltan:
                jobs.append(BatchChildStatus(
                    algorithm=algo,
                    analysis_id="",
                    status=AnalysisStatus.FAILED,
                    poll_url="",
                    error=("No llegó a correr (lote interrumpido, p.ej. reinicio "
                           "del contenedor). Relanzable con POST /analysis single."),
                ))

    mensaje = "Lote restaurado desde Parse (contenedor reiniciado)."
    if len(jobs) < total and not faltan_identificables:
        mensaje += (f" Guardados {len(jobs)} de {total} hijos; el resto no corrió "
                    "(identidad no derivable: revisa el historial por etiqueta).")

    return AnalysisBatchJobResponse(
        batch_id=batch_id,
        status=aggregate_status([j.status for j in jobs]),
        poll_url=f"{API_PREFIX}/analysis/batch/{batch_id}",
        created_at=_parse_iso(docs[0].get("createdAt")) or datetime.now(),
        completed_at=_parse_iso(docs[-1].get("createdAt")),
        jobs=jobs,
        message=mensaje,
    )


async def _hijos_del_lote(batch_id: str) -> Optional[List[Tuple[str, str, int, Optional[str]]]]:
    """(algorithm, analysis_id, roi_indice, etiqueta) de los hijos: memoria
    primero, Parse después."""
    batch = batch_job_manager.get(batch_id)
    if batch is not None:
        return [(c.algorithm, c.analysis_id, c.roi_indice, c.etiqueta)
                for c in batch.children]
    docs = await asyncio.to_thread(parse_service.get_analyses_by_batch_id, batch_id)
    pares = [(d.get("algoritmo", ""), d.get("analysis_id", ""),
              d.get("roi_indice", 0) or 0, d.get("etiqueta_roi"))
             for d in docs if d.get("analysis_id")]
    return pares or None


@router.get(
    "/analysis/batch/{batch_id}",
    response_model=AnalysisBatchJobResponse,
    summary="Consultar estado AGREGADO del lote multi-recon",
    description=(
        "Estado del lote y de cada hijo. Si el contenedor se reinició y el "
        "lote ya no está en memoria, se reconstruye desde Parse: los hijos "
        "guardados aparecen COMPLETED y los que no alcanzaron a correr, "
        "FAILED con motivo (relanzables con POST /analysis single)."
    ),
    responses={
        200: {"description": "Estado del lote"},
        404: {"description": "Lote no encontrado (ni en memoria ni en Parse)"},
    },
)
async def get_analysis_batch(batch_id: str) -> AnalysisBatchJobResponse:
    _validate_analysis_id(batch_id)

    batch = batch_job_manager.get(batch_id)
    if batch is not None:
        return _batch_to_response(batch)

    docs = await asyncio.to_thread(parse_service.get_analyses_by_batch_id, batch_id)
    if not docs:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lote '{batch_id}' no encontrado (ni en memoria ni en Parse).",
        )
    return _batch_docs_to_response(batch_id, docs)


@router.delete(
    "/analysis/batch/{batch_id}",
    summary="Eliminar lote completo (cada hijo por la MISMA cascada que el single)",
    description=(
        "Borra el lote y todos sus hijos. Cada hijo se elimina con el mismo "
        "camino que DELETE /analysis/{analysis_id} (AnalisisT2Star + DatosROI "
        "+ disco + job en memoria), más el lote del batch manager. Best-effort "
        "por hijo: si uno ya no existía, se reporta y se sigue con el resto."
    ),
    responses={
        200: {"description": "Lote eliminado (con detalle por hijo)"},
        404: {"description": "Lote sin hijos resolubles (ni memoria ni Parse)"},
    },
)
async def delete_analysis_batch(batch_id: str) -> Dict[str, object]:
    _validate_analysis_id(batch_id)

    hijos = await _hijos_del_lote(batch_id)
    if not hijos:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lote '{batch_id}' sin hijos resolubles (ni memoria ni Parse).",
        )

    resultados = []
    for algorithm, child_id, roi_indice, etiqueta in hijos:
        if not child_id:
            continue
        metrics = await _delete_analysis_cascada(child_id)
        metrics["algorithm"] = algorithm
        metrics["roi_indice"] = roi_indice
        metrics["etiqueta"] = etiqueta
        resultados.append(metrics)

    batch_job_manager.remove(batch_id)

    deleted = sum(
        1 for r in resultados
        if (r.get("parse") or {}).get("analysis_deleted")
        or r.get("disk_deleted") or r.get("job_removed")
    )
    return {
        "batch_id": batch_id,
        "deleted_count": deleted,
        "children": resultados,
    }


# ── M9: recálculo desde series extraídas ─────────────────────────────────────

@router.post(
    "/analysis/{object_id}/recalcular",
    response_model=RecalcularResponse,
    summary="Recalcular un análisis con sus propias series (sin re-extraer ROIs)",
    description=(
        "Re-ajusta el análisis usando las series ya extraídas y persistidas "
        "(señal de ROI, fondo y médula) con los priors del cuerpo — sin "
        "priors, los del propio análisis. Escribe un documento NUEVO que "
        "copia la identidad del original (paciente, carpeta, recon, etiqueta "
        "ROI, sitio) y añade `recalculo_de`; el original nunca se toca. "
        "Sincrónico: es un ajuste, no un pipeline de imágenes."
    ),
    responses={
        200: {"description": "Recálculo guardado (o calculado, si Parse no está configurado)"},
        404: {"description": "Análisis original no encontrado"},
        422: {"description": "Priors inválidos o sin series persistidas"},
    },
)
async def recalcular_analisis(object_id: str, req: Optional[RecalcularRequest] = None):
    from app.services import recalc_service

    req = req or RecalcularRequest()
    doc = await asyncio.to_thread(parse_service.get_analysis, object_id)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No hay análisis con objectId {object_id}.",
        )

    # M9 (decisión del usuario, 25-08): sin priors explícitos se usa el
    # PERFIL ACTIVO al momento de recalcular — lo que esté encendido en el
    # panel (p.ej. bandas libres) manda sobre los priors con los que salió el
    # original. Si nunca se guardó perfil, recalcular_analisis cae a los del
    # propio análisis.
    priors = req.priors
    if priors is None:
        # get_priors_profile es función de MÓDULO (aquí `parse_service` es la
        # instancia) — mismo detalle que resuelve routes/priors.py.
        from app.services.parse_service import get_priors_profile
        perfil = await asyncio.to_thread(get_priors_profile)
        if perfil:
            priors = dict(perfil)

    try:
        recalc_service.validar_priors(priors)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    def _correr():
        return recalc_service.recalcular_analisis(
            doc, priors=priors,
            batch_id=req.batch_id, batch_total=req.batch_total)

    try:
        nuevo, aviso = await asyncio.to_thread(_correr)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    object_id_nuevo = await asyncio.to_thread(
        parse_service.save_raw_analysis, nuevo)

    return RecalcularResponse(
        analysis_id=nuevo["analysis_id"],
        recalculo_de=nuevo.get("recalculo_de"),
        object_id=object_id_nuevo,
        aviso_ruido=aviso,
        t2_bw_us=nuevo.get("t2_bw_us"),
        t2_pw_us=nuevo.get("t2_pw_us"),
        t2_bm_us=nuevo.get("t2_bm_us"),
        fraccion_bw=nuevo.get("fraccion_bw"),
        fraccion_pw=nuevo.get("fraccion_pw"),
        fraccion_bm=nuevo.get("fraccion_bm"),
        fiable=nuevo.get("fiable"),
        params_en_tope=list(nuevo.get("params_en_tope") or []),
        motivos_fiabilidad=list(nuevo.get("motivos_fiabilidad") or []),
        r2_ajuste=nuevo.get("r2_ajuste"),
    )


# ── M9-bis: recálculo MASIVO con COLA PERSISTENTE ────────────────────────────
#
#: El job ya no vive en un dict del proceso: es un documento RecalcJobT2 en
#: Parse/MongoDB con la cola de ítems, progreso y heartbeat. Si el contenedor
#: cae a mitad (deploy, OOM, reinicio), el siguiente arranque RECUPERA el job
#: y sigue donde quedó — sin duplicar los t2r_ ya escritos (idempotencia por
#: recalculo_de + batch_id). Kubernetes revive el pod; esta cola mantiene la
#: ejecución. Toda la lógica vive en app/services/recalc_queue.py.

@router.post(
    "/analysis/recalcular-masivo",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Recalcular TODO el histórico (o un rango por fecha de análisis) en background",
    description=(
        "Recalcula todos los AnalisisT2Star — sin el tope de 200 de la lista "
        "del panel — con las series ya extraídas y los priors del cuerpo (sin "
        "priors: el perfil activo). Rango EXCLUSIVAMENTE por fecha de CREACIÓN "
        "del análisis (createdAt, inclusivo), igual que el export masivo. Los "
        "recálculos previos (t2r_) se excluyen: repetir el masivo recalcula "
        "cada original una vez. El job es PERSISTENTE: si el contenedor cae a "
        "mitad, el siguiente arranque lo reanuda donde quedó sin duplicar "
        "resultados. Seguir con GET /analysis/recalcular-masivo/{job_id}; "
        "cancelar con DELETE /analysis/recalcular-masivo/{job_id}."
    ),
    responses={
        202: {"description": "Job lanzado"},
        409: {"description": "Ya hay un masivo corriendo"},
        422: {"description": "Priors inválidos"},
        503: {"description": "Parse no configurado / nada que recalcular / job no persistible"},
    },
)
async def recalcular_masivo(
    req: Optional[RecalcularRequest] = None,
    background_tasks: BackgroundTasks = None,
):
    from app.services import recalc_service, recalc_queue

    req = req or RecalcularRequest()

    # Rango invertido (mismo criterio que el export de Excel): con desde >
    # hasta ninguna fecha cumple ambas condiciones y el job saldría vacío
    # con un 503 que diría otra cosa.
    if (req.fecha_desde and req.fecha_hasta
            and req.fecha_desde > req.fecha_hasta):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(f"Rango de fechas invertido: 'desde' ({req.fecha_desde}) "
                    f"es posterior a 'hasta' ({req.fecha_hasta})."),
        )

    activo = await asyncio.to_thread(recalc_queue.hay_job_activo)
    if activo:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(f"Ya hay un recálculo masivo corriendo "
                    f"({activo.get('done', 0)}/{activo.get('total', 0)}, "
                    f"job {activo.get('job_id')}). Esperá a que termine o "
                    f"cancelalo con DELETE."),
        )

    priors = req.priors
    if priors is None:
        from app.services.parse_service import get_priors_profile
        perfil = await asyncio.to_thread(get_priors_profile)
        if perfil:
            priors = dict(perfil)
    try:
        recalc_service.validar_priors(priors)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    refs = await asyncio.to_thread(
        parse_service.list_all_analysis_refs,
        True, req.fecha_desde, req.fecha_hasta,
    )
    if req.max_docs:
        refs = refs[:req.max_docs]
    if not refs:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No hay análisis que recalcular en ese rango (o Parse no está configurado).",
        )

    doc = await asyncio.to_thread(
        recalc_queue.crear_job, refs, priors,
        (priors or {}).get("modo_bandas_t2"))
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudo crear el job persistente (Parse no configurado).",
        )
    background_tasks.add_task(recalc_queue.lanzar_en_hilo, doc["objectId"])
    return {"job_id": doc["job_id"], "total": doc["total"],
            "batch_id": doc["batch_id"], "persistente": True}


@router.get(
    "/analysis/recalcular-masivo/{job_id}",
    summary="Progreso del recálculo masivo (lee del job persistente)",
    description=(
        "El estado sale del documento del job en Parse, no de la memoria: "
        "SIGUE respondiendo después de un reinicio del contenedor (con "
        "`estado` interno, `recuperaciones` y heartbeat)."
    ),
)
async def estado_recalc_masivo(job_id: str):
    from app.services import recalc_queue
    job = await asyncio.to_thread(recalc_queue.estado_job, job_id)
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No hay job de recálculo masivo {job_id}.",
        )
    return job


@router.delete(
    "/analysis/recalcular-masivo/{job_id}",
    summary="Cancelar el recálculo masivo",
    description=(
        "Marca el job CANCELADO: el runner deja de tomar ítems en su próxima "
        "verificación y guarda la cola restante. Lo YA recalculado queda "
        "guardado (cada t2r_ es atómico)."
    ),
)
async def cancelar_recalc_masivo(job_id: str):
    from app.services import recalc_queue
    resultado = await asyncio.to_thread(recalc_queue.cancelar_job, job_id)
    if resultado is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No hay job de recálculo masivo {job_id}.",
        )
    return {"job_id": job_id, "status": resultado}
