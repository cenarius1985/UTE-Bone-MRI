"""
Endpoints de Etapa 8 — Overlay regenerable + stats + comparación + export Excel
+ informe PDF + gráficas de distribución.

GET  /api/v1/t2-map/comparison?t2_id=...&t2w_id=...&t2f_id=...
GET  /api/v1/t2-map/export-excel-general?fecha_desde=...&fecha_hasta=...&id_sujeto=...
GET  /api/v1/t2-map/{t2_map_id}/stats
GET  /api/v1/t2-map/{t2_map_id}/distribucion
GET  /api/v1/t2-map/{t2_map_id}/export-excel
GET  /api/v1/t2-map/{t2_map_id}/report-pdf
POST /api/v1/t2-map/{t2_map_id}/overlay

IMPORTANTE: este router debe registrarse ANTES que `t2_map.router` para que
`comparison` y `export-excel-general` se resuelvan como rutas estáticas y no
como `{job_id}`. Ver app/main.py.
"""

import json
import logging
import re
from datetime import datetime
from typing import Optional

import numpy as np
from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.concurrency import run_in_threadpool

from app.core.config import TIMEZONE
from app.core.storage import public_file_url, resolve_job_path, update_metadata
from app.schemas.visualization import (
    ComparisonResponse,
    DistribucionResponse,
    OverlayRequest,
    OverlayResponse,
    PiOverlayRequest,
    PiOverlayResponse,
    PiStats,
    PiInfoResponse,
    RecorteMascara,
    T2HistogramData,
    T2StatsResponse,
)
from app.services.encuadre import (
    overlay_params_del_mapa,
    recorte_como_dict,
    recorte_con_encuadre,
    recorte_del_job,
)
from app.services.export_service import excel_analisis, excel_general
from app.services.distribucion_service import distribucion_de_la_sesion
from app.services.overlay_service import (
    AnatomiaNoDisponible,
    auto_vmin_vmax,
    cargar_anatomia,
    generate_colorbar_png,
    generate_overlay,
    generate_pi_figure_png,
    generate_preview_png,
)
from app.services.pi_service import (
    PI_ESCALA_AUTO,
    PI_RANGO_FIJO_PCT,
    PiError,
    PiNotFoundError,
    compute_pi_map,
    listar_tes,
    pi_previo,
    record_pi_in_metadata,
)
from app.services.reporte_service import reporte_de_analisis
from app.services.stats_service import (
    StatsInvalidIdError,
    StatsNotFoundError,
    build_comparison,
    compute_t2_stats,
)


router = APIRouter()
logger = logging.getLogger(__name__)


_T2_ID_RE = re.compile(r"^t2[wf]?_\d{8}_\d{6}_[0-9a-f]{6}$")

_FECHA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_MEDIA_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _validate_t2_id(t2_map_id: str) -> None:
    if not _T2_ID_RE.match(t2_map_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"t2_map_id inválido: '{t2_map_id}'",
        )


def _validar_fecha(valor: Optional[str], nombre: str) -> Optional[str]:
    """YYYY-MM-DD o nada: un formato que no calce daría un filtro que no
    coincide con nada y un 404 con mensaje engañoso."""
    if valor is None or valor == "":
        return None
    valor = valor.strip()
    if not _FECHA_RE.match(valor):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{nombre} debe tener formato YYYY-MM-DD, recibido '{valor}'",
        )
    try:
        datetime.strptime(valor, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{nombre} no es una fecha válida: '{valor}'",
        )
    return valor


def _download(data: bytes, filename: str, media_type: str, inline: bool = False) -> Response:
    disposition = "inline" if inline else "attachment"
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'{disposition}; filename="{filename}"'},
    )


# ── 1. Comparación (ruta estática, debe ir ANTES de {t2_map_id}/...) ─────────


@router.get(
    "/t2-map/comparison",
    response_model=ComparisonResponse,
    summary="Comparación lado-a-lado de hasta 3 mapas T2",
    description=(
        "Devuelve stats (mean/median/percentiles/r2) de los 3 mapas (total, water, fat) "
        "más URLs de overlays para visualizar lado-a-lado. Cualquiera de los 3 puede "
        "omitirse — al menos uno es obligatorio."
    ),
)
async def get_comparison(
    t2_id: Optional[str] = Query(None, description="ID del mapa T2 total (Etapa 5)"),
    t2w_id: Optional[str] = Query(None, description="ID del mapa T2 water (Etapa 7)"),
    t2f_id: Optional[str] = Query(None, description="ID del mapa T2 fat (Etapa 7)"),
) -> ComparisonResponse:
    if not (t2_id or t2w_id or t2f_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pasar al menos uno de t2_id, t2w_id, t2f_id.",
        )
    try:
        return ComparisonResponse(**build_comparison(t2_id, t2w_id, t2f_id))
    except StatsInvalidIdError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except StatsNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


# ── 1b. Excel general: todos los sujetos, cruzados por id_sujeto ──────────────
# Ruta estática: declarada aquí, antes de cualquier `/t2-map/{t2_map_id}/…`.


@router.get(
    "/t2-map/export-excel-general",
    summary="Excel con TODOS los análisis T2 de todos los sujetos, identificados por id_sujeto",
    description=(
        "Un libro con todas las hojas de datos: fichas de los sujetos (`Paciente`), "
        "mapas, distribución (los bins y conteos EXACTOS del gráfico «Distribución "
        "T2* — histogramas superpuestos», por serie), percentiles, píxeles, señal por "
        "eco, PI, unión por píxel con los mapas de hmrGC y separaciones. Toda hoja "
        "lleva `id_sujeto` (== `Paciente.codigo_estudio`). Los filtros de fecha son "
        "por el día en que se CREÓ el análisis."
    ),
    responses={
        200: {"content": {_MEDIA_XLSX: {}}},
        400: {"description": "Fechas inválidas o rango invertido"},
        404: {"description": "No hay análisis para los filtros pedidos"},
    },
)
async def export_excel_general(
    fecha_desde: Optional[str] = Query(None, description="Desde (YYYY-MM-DD, inclusivo), por fecha de creación del análisis"),
    fecha_hasta: Optional[str] = Query(None, description="Hasta (YYYY-MM-DD, inclusivo), por fecha de creación del análisis"),
    id_sujeto: Optional[str] = Query(None, max_length=100, description="Sólo este sujeto (== Paciente.codigo_estudio, p. ej. TIBIA-20000921234058)"),
) -> Response:
    desde = _validar_fecha(fecha_desde, "fecha_desde")
    hasta = _validar_fecha(fecha_hasta, "fecha_hasta")
    if desde and hasta and desde > hasta:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"fecha_desde ({desde}) es posterior a fecha_hasta ({hasta}).",
        )
    try:
        data, filename = await run_in_threadpool(excel_general, desde, hasta, id_sujeto)
    except StatsNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return _download(data, filename, _MEDIA_XLSX)


# ── 2. Stats de un mapa ─────────────────────────────────────────────────────


@router.get(
    "/t2-map/{t2_map_id}/stats",
    response_model=T2StatsResponse,
    summary="Stats globales + histograma de un mapa T2",
    responses={
        200: {"description": "Stats calculadas"},
        400: {"description": "t2_map_id inválido o hist_bins fuera de rango"},
        404: {"description": "Mapa no encontrado"},
    },
)
async def get_stats(
    t2_map_id: str,
    hist_bins: int = Query(50, ge=16, le=200),
) -> T2StatsResponse:
    _validate_t2_id(t2_map_id)
    try:
        stats = compute_t2_stats(t2_map_id, hist_bins=hist_bins)
    except StatsNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    # Encuadre de las imágenes del mapa: la caja de la máscara y con qué está
    # pintado el overlay guardado (la interfaz repinta solo si ese encuadre no
    # es el que el usuario quiere ver).
    job = resolve_job_path(t2_map_id)
    recorte = recorte_del_job(job) if job is not None else None
    recorte_dict = recorte_como_dict(recorte)
    return T2StatsResponse(
        t2_map_id=stats["t2_map_id"],
        n_pixels_cortical=stats["n_pixels_cortical"],
        n_pixels_fitted=stats["n_pixels_fitted"],
        n_pixels_diverged=stats.get("n_pixels_diverged", 0),
        t2_mean_us=stats["t2_mean_us"],
        t2_median_us=stats["t2_median_us"],
        t2_std_us=stats["t2_std_us"],
        t2_p05_us=stats["t2_p05_us"],
        t2_p25_us=stats["t2_p25_us"],
        t2_p75_us=stats["t2_p75_us"],
        t2_p95_us=stats["t2_p95_us"],
        r2_mean=stats["r2_mean"],
        histogram=T2HistogramData(**stats["histogram"]),
        recorte_mascara=RecorteMascara(**recorte_dict) if recorte_dict else None,
        overlay_params=overlay_params_del_mapa(job) if job is not None else None,
    )


# ── 2b. Datos de las gráficas de distribución ───────────────────────────────


@router.get(
    "/t2-map/{t2_map_id}/distribucion",
    response_model=DistribucionResponse,
    summary="Datos de las gráficas de distribución de la sesión (histograma, escala log, acumulada, señal por eco)",
    description=(
        "Las mismas series que dibuja el informe PDF, en bruto: por cada mapa de la sesión "
        "(Total / Water / Fat) su histograma, la fracción de píxeles en escala logarítmica, "
        "la distribución acumulada y la señal media por eco de los píxeles ajustados."
    ),
    responses={
        200: {"description": "Datos de las gráficas"},
        400: {"description": "t2_map_id inválido"},
        404: {"description": "Mapa no encontrado"},
    },
)
async def get_distribucion(t2_map_id: str) -> DistribucionResponse:
    _validate_t2_id(t2_map_id)
    try:
        # Lee los arrays de todos los mapas y, para la señal por eco, las
        # series completas: fuera del bucle de eventos.
        data = await run_in_threadpool(distribucion_de_la_sesion, t2_map_id)
    except StatsInvalidIdError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except StatsNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return DistribucionResponse(**data)


# ── 3. Export Excel multi-hoja ───────────────────────────────────────────────


@router.get(
    "/t2-map/{t2_map_id}/export-excel",
    summary="Excel de un análisis y su sesión (Total / Water / Fat), identificado por id_sujeto",
    description=(
        "Libro multi-hoja: identificación (id_sujeto, parámetros, origen de la serie), "
        "comparación, distribución (bins y conteos EXACTOS del gráfico), percentiles, "
        "píxeles T2, señal por eco, PI, máscara y unión por píxel con los mapas de "
        "hmrGC. El archivo se llama `<id_análisis>_<id_sujeto>.xlsx`."
    ),
    responses={
        200: {"content": {_MEDIA_XLSX: {}}},
        400: {"description": "t2_map_id inválido"},
        404: {"description": "Mapa no encontrado"},
    },
)
async def export_excel(t2_map_id: str) -> Response:
    _validate_t2_id(t2_map_id)
    try:
        data, filename = await run_in_threadpool(excel_analisis, t2_map_id)
    except StatsNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return _download(data, filename, _MEDIA_XLSX)


# ── 3b. Informe PDF (tamaño oficio) ───────────────────────────────────────────


@router.get(
    "/t2-map/{t2_map_id}/report-pdf",
    summary="Informe PDF del análisis y su sesión (tamaño oficio)",
    description=(
        "Informe imprimible en tamaño oficio (legal, 8,5 × 14 in): identificación "
        "del sujeto y del análisis, imágenes (anatomía, segmentación, mapas T2* de "
        "Total / Water / Fat con su escala), gráfico de distribución T2* (el de la "
        "interfaz, más una versión con eje logarítmico), percentiles, PI y notas. "
        "El archivo se llama `<id_análisis>_<id_sujeto>.pdf`. Con `inline=1` se "
        "abre en el visor del navegador en vez de descargarse."
    ),
    responses={
        200: {"content": {"application/pdf": {}}},
        400: {"description": "t2_map_id inválido"},
        404: {"description": "Mapa no encontrado"},
    },
)
async def get_report_pdf(
    t2_map_id: str,
    inline: int = Query(0, ge=0, le=1, description="1: abrir en el navegador; 0: descargar"),
) -> Response:
    _validate_t2_id(t2_map_id)
    try:
        data, filename = await run_in_threadpool(reporte_de_analisis, t2_map_id)
    except StatsNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return _download(data, filename, "application/pdf", inline=bool(inline))


# ── 4. Regenerar overlay con parámetros personalizados ──────────────────────


def _find_anatomy_for_overlay(t2_map_id: str, base_te_us: Optional[int]) -> np.ndarray:
    """
    Resuelve la imagen anatómica a usar como base del overlay.
    Lee el `metadata.json` del job para encontrar `date/folder/algoritmo` y
    deja la lectura del eco alineado en `overlay_service.cargar_anatomia` —la
    misma que usa el informe PDF, así los dos muestran la misma imagen.
    """
    job = resolve_job_path(t2_map_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mapa T2 '{t2_map_id}' no encontrado",
        )
    meta_path = job / "metadata.json"
    if not meta_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"metadata.json no encontrada para '{t2_map_id}'",
        )
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    inp = meta.get("input", {})
    date = inp.get("date")
    folder = inp.get("folder")
    algorithm = inp.get("algoritmo")
    image_type = inp.get("image_type", "magnitude")
    if not (date and folder and algorithm):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="metadata.json incompleto (faltan date/folder/algoritmo).",
        )

    try:
        return cargar_anatomia(date, folder, algorithm, image_type, base_te_us)
    except AnatomiaNoDisponible as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


@router.post(
    "/t2-map/{t2_map_id}/overlay",
    response_model=OverlayResponse,
    summary="Regenerar overlay con vmin/vmax/colormap/alpha personalizados",
    description=(
        "Re-lee el T2_map.npy y la imagen anatómica del primer TE alineado, "
        "y produce un nuevo `T2_overlay.png` in-place + un `T2_colorbar.png` con "
        "la leyenda. NO recalcula el ajuste pixel-wise — solo re-renderiza. El "
        "overlay sale encuadrado en la máscara (la caja cuadrada de la "
        "segmentación con 30 % de margen, igual que el informe PDF); "
        "`encuadre='completa'` deja la imagen entera."
    ),
    responses={
        200: {"description": "Overlay regenerado"},
        400: {"description": "Parámetros inválidos"},
        404: {"description": "Mapa o anatomía no encontrados"},
    },
)
async def regenerate_overlay(t2_map_id: str, request: OverlayRequest) -> OverlayResponse:
    _validate_t2_id(t2_map_id)
    job = resolve_job_path(t2_map_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mapa T2 '{t2_map_id}' no encontrado.",
        )
    t2_path = job / "T2_map.npy"
    mask_path = job / "valid_mask.npy"
    if not (t2_path.exists() and mask_path.exists()):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mapa T2 '{t2_map_id}' no encontrado (faltan .npy).",
        )

    T2 = np.load(t2_path)
    valid_mask = np.load(mask_path).astype(bool)

    vmin, vmax = request.vmin_us, request.vmax_us
    if vmin is None or vmax is None:
        auto_vmin, auto_vmax = auto_vmin_vmax(T2, valid_mask)
        if vmin is None:
            vmin = auto_vmin
        if vmax is None:
            vmax = auto_vmax
    if vmax <= vmin:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"vmax ({vmax}) debe ser > vmin ({vmin}).",
        )

    anatomy = _find_anatomy_for_overlay(t2_map_id, request.base_te_us)
    if anatomy.shape != T2.shape:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Anatomía shape {anatomy.shape} != T2 map {T2.shape}.",
        )

    overlay_path = job / "T2_overlay.png"
    colorbar_path = job / "T2_colorbar.png"
    # «mascara»: la caja cuadrada de la segmentación (el zoom); «completa»:
    # la imagen entera.
    recorte = recorte_con_encuadre(job, request.encuadre)
    generate_overlay(
        T2, anatomy, valid_mask, overlay_path,
        vmin_us=float(vmin), vmax_us=float(vmax),
        colormap=request.colormap, alpha=request.alpha,
        recorte=recorte,
    )
    generate_colorbar_png(
        vmin_us=float(vmin), vmax_us=float(vmax),
        colormap=request.colormap, output_path=colorbar_path,
    )
    # La vista previa del mapa (T2_map.png) cuenta lo mismo que el overlay:
    # sigue al mismo encuadre, con su colormap y su escala de siempre.
    try:
        generate_preview_png(T2, valid_mask, job / "T2_map.png", recorte=recorte)
    except Exception as exc:  # noqa: BLE001 — el overlay ya está; la previa es aparte
        logger.warning("Vista previa T2_map.png de %s no rehecha: %s", t2_map_id, exc)
    update_metadata(job, "imagenes", {
        "encuadre": request.encuadre, "recorte": recorte_como_dict(recorte),
    })

    # URLs públicas — construidas via helper que respeta layout jerárquico
    # ({date}/{folder}/{job_id}) y plano ({job_id}) según donde viva el job.
    # Bug fix sesión 2026-05-19: antes esto era f"/mapas-t2-files/{t2_map_id}/..."
    # hardcodeado para layout plano → daba 404 en jobs con layout jerárquico.
    params = {
        "vmin_us": float(vmin),
        "vmax_us": float(vmax),
        "colormap": request.colormap,
        "alpha": request.alpha,
        "base_te_us": request.base_te_us,
        "encuadre": request.encuadre,
        "generated_at": datetime.now(tz=TIMEZONE).isoformat(),
    }
    # La escala con la que el usuario dejó el overlay viaja al metadata: sin
    # esto, el Excel y el informe PDF sólo podrían adivinarla.
    update_metadata(job, "overlay_params", params)

    return OverlayResponse(
        overlay_url=public_file_url(job, "T2_overlay.png"),
        colorbar_url=public_file_url(job, "T2_colorbar.png"),
        params=params,
    )


# ── 5. Índice de porosidad dual-eco por píxel (PRD 12) ───────────────────────


@router.post(
    "/t2-map/{t2_map_id}/pi-overlay",
    response_model=PiOverlayResponse,
    summary="Mapa de índice de porosidad (PI dual-eco) sobre la anatomía",
    description=(
        "PI(x,y) = 100 · S(TE_largo)/S(TE_corto) con señal CRUDA por eco, sobre "
        "la `valid_mask` del mapa — la misma definición del PI clásico del export "
        "de analisis-t2. Los TEs se anclan a los ecos disponibles más cercanos "
        "(los efectivos vienen en la respuesta). Lee sólo 2 ecos + la máscara "
        "guardada: **recalcula mapas ya existentes sin re-ajustar**. Genera "
        "`PI_map.npy`, `PI_overlay.png` y `PI_colorbar.png` en la carpeta del job. "
        "El mapa se pinta en la escala natural del PI, 0–100 %, la misma en todos "
        "los mapas (`escala='auto'` cambia a p5–p95 del propio mapa; `vmin_pi` y "
        "`vmax_pi` imponen un rango manual). El overlay y la figura salen "
        "encuadrados en la máscara —la caja cuadrada de la segmentación con 30 % "
        "de margen, igual que el informe PDF—; `encuadre='completa'` deja la "
        "imagen entera."
    ),
    responses={
        200: {"description": "Mapa PI generado"},
        400: {"description": "TEs inválidos (largo ≤ corto, o anclan al mismo eco)"},
        404: {"description": "Mapa, serie o anatomía no encontrados"},
    },
)
async def generate_pi_overlay(
    t2_map_id: str, request: PiOverlayRequest,
) -> PiOverlayResponse:
    _validate_t2_id(t2_map_id)
    job = resolve_job_path(t2_map_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mapa T2 '{t2_map_id}' no encontrado.",
        )
    try:
        pi = compute_pi_map(t2_map_id, request.te_corto_us, request.te_largo_us)
    except PiError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except PiNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    pi_map = pi["pi_map"]

    vmin, vmax = request.vmin_pi, request.vmax_pi
    if vmin is not None and vmax is not None:
        escala = "manual"
    else:
        # El lado que no vino sale del rango elegido. El PI es un porcentaje: su
        # escala natural es 0–100 % y es la MISMA en todos los mapas, así un color
        # significa el mismo PI en cualquier mapa o sujeto. `auto` estira el rango
        # a p5–p95 del propio mapa: más contraste, pero los colores dejan de ser
        # comparables entre mapas.
        escala = request.escala
        if escala == PI_ESCALA_AUTO:
            base_vmin, base_vmax = auto_vmin_vmax(pi_map, np.ones(pi_map.shape, bool))
        else:
            base_vmin, base_vmax = PI_RANGO_FIJO_PCT
        vmin = float(base_vmin) if vmin is None else float(vmin)
        vmax = float(base_vmax) if vmax is None else float(vmax)
        if vmax <= vmin:
            # Caso degenerado: PI (casi) constante en la máscara ⇒ p5 == p95.
            # Se abre el rango ±0.5 % para que el overlay siga teniendo escala.
            vmin, vmax = float(vmin) - 0.5, float(vmax) + 0.5
    if vmax <= vmin:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"vmax_pi ({vmax}) debe ser > vmin_pi ({vmin}).",
        )

    anatomy = _find_anatomy_for_overlay(t2_map_id, request.base_te_us)
    if anatomy.shape != pi_map.shape:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Anatomía shape {anatomy.shape} != mapa PI {pi_map.shape}.",
        )

    np.save(job / "PI_map.npy", pi_map)
    overlay_path = job / "PI_overlay.png"
    colorbar_path = job / "PI_colorbar.png"
    # El overlay y la figura comparten encuadre: la caja de la máscara (zoom)
    # o la imagen completa.
    recorte = recorte_con_encuadre(job, request.encuadre)
    generate_overlay(
        pi_map, anatomy, np.isfinite(pi_map), overlay_path,
        vmin_us=float(vmin), vmax_us=float(vmax),
        colormap=request.colormap, alpha=request.alpha,
        recorte=recorte,
    )
    generate_colorbar_png(
        vmin_us=float(vmin), vmax_us=float(vmax),
        colormap=request.colormap, output_path=colorbar_path,
        label="PI (%)",
        title=f"PI  [{vmin:.1f}, {vmax:.1f}] %  ·  TE {pi['te_corto_efectivo_us']:.0f}→{pi['te_largo_efectivo_us']:.0f} µs",
    )

    # Figura de publicación: composición única con colorbar vertical a la
    # derecha, etiquetas en inglés (artículo). Imagen completa: matriz 4×
    # (256→1024); encuadrada en la máscara: el mapa queda en ~1024 px de lado.
    figura_path = job / "PI_figura.png"
    generate_pi_figure_png(
        pi_map, anatomy, np.isfinite(pi_map), figura_path,
        vmin=float(vmin), vmax=float(vmax),
        colormap=request.colormap, alpha=request.alpha,
        te_corto_us=pi["te_corto_efectivo_us"],
        te_largo_us=pi["te_largo_efectivo_us"],
        recorte=recorte,
    )

    generated_at = datetime.now(tz=TIMEZONE).isoformat()
    record_pi_in_metadata(job, {
        "te_corto_us": request.te_corto_us,
        "te_largo_us": request.te_largo_us,
        "te_corto_efectivo_us": pi["te_corto_efectivo_us"],
        "te_largo_efectivo_us": pi["te_largo_efectivo_us"],
        "vmin": float(vmin),
        "vmax": float(vmax),
        "escala": escala,
        "encuadre": request.encuadre,
        "colormap": request.colormap,
        "alpha": request.alpha,
        "base_te_us": request.base_te_us,
        "fuente": pi["fuente"],
        "stats": pi["stats"],
        "generated_at": generated_at,
    })

    return PiOverlayResponse(
        t2_map_id=t2_map_id,
        overlay_url=public_file_url(job, "PI_overlay.png"),
        colorbar_url=public_file_url(job, "PI_colorbar.png"),
        pi_map_url=public_file_url(job, "PI_map.npy"),
        figura_url=public_file_url(job, "PI_figura.png"),
        te_corto_efectivo_us=pi["te_corto_efectivo_us"],
        te_largo_efectivo_us=pi["te_largo_efectivo_us"],
        fuente=pi["fuente"],
        stats=PiStats(**pi["stats"]),
        params={
            "te_corto_us": request.te_corto_us,
            "te_largo_us": request.te_largo_us,
            "vmin_pi": float(vmin),
            "vmax_pi": float(vmax),
            "escala": escala,
            "encuadre": request.encuadre,
            "colormap": request.colormap,
            "alpha": request.alpha,
            "base_te_us": request.base_te_us,
            # Marca de generación — el frontend la usa como cache-bust del overlay
            "generated_at": generated_at,
        },
    )


# ── 6. Rejilla de TEs + PI previo del mapa (PRD 12 — selector) ───────────────


@router.get(
    "/t2-map/{t2_map_id}/pi-info",
    response_model=PiInfoResponse,
    summary="TEs disponibles del mapa + último PI generado",
    description=(
        "La rejilla de TEs con la que se calculó el mapa (metadata.te_us_list, "
        "con fallback a escaneo de la serie) alimenta los SELECTS de TE del "
        "panel PI — el usuario elige entre ecos definidos, no tipea números. "
        "`pi_previo` devuelve el último PI generado (si existe y sus archivos "
        "siguen en disco) para mostrarlo sin recalcular al abrir el mapa."
    ),
    responses={
        200: {"description": "Rejilla de TEs (y PI previo si existe)"},
        400: {"description": "t2_map_id inválido"},
        404: {"description": "Mapa no encontrado"},
    },
)
async def get_pi_info(t2_map_id: str) -> PiInfoResponse:
    _validate_t2_id(t2_map_id)
    try:
        tes = listar_tes(t2_map_id)
    except PiError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except PiNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    previo = pi_previo(t2_map_id)
    return PiInfoResponse(
        t2_map_id=t2_map_id,
        tes_us=tes,
        pi_previo=PiOverlayResponse(**previo) if previo else None,
    )
