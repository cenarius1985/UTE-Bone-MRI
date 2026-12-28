"""
Servicio de persistencia en Parse Server / MongoDB (Etapas 5 y 7).

Usa httpx.Client (sync) para ser compatible con BackgroundTasks síncronos.
Para llamadas desde route handlers (async), usar asyncio.to_thread().

Colecciones:
  AnalisisT2Star  → resumen del análisis (una entrada por análisis)
  DatosROI        → datos por TE/imagen (N entradas por análisis)
"""

import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import (
    PARSE_APP_ID,
    PARSE_CLASS_ANALYSIS,
    PARSE_CLASS_PACIENTE,
    PARSE_CLASS_RECALC_JOB,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
)
from app.schemas.analysis import AnalysisRequest, T2StarPlotData, T2StarResults
from app.schemas.history import AnalysisHistoryItem, HistoryResponse
from app.schemas.roi_data import DatosROIItem, ROIDataResponse

PARSE_CLASS_ROI_DATA = "DatosROI"


def _lookup_sitio_anatomico(paciente_id: str) -> Optional[str]:
    """Busca el sitio_anatomico de un paciente en Parse por su objectId o codigo_estudio."""
    if not _is_configured() or not paciente_id:
        return None
    try:
        # Try direct objectId lookup first
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_PACIENTE}/{paciente_id}"
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(url, headers=_headers())
            if resp.status_code == 200:
                return resp.json().get("sitio_anatomico")
            # Fallback: search by codigo_estudio
            url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_PACIENTE}"
            params = {"where": json.dumps({"codigo_estudio": paciente_id}), "limit": 1, "keys": "sitio_anatomico"}
            resp = client.get(url, headers=_headers(), params=params)
            if resp.status_code == 200:
                results = resp.json().get("results", [])
                if results:
                    return results[0].get("sitio_anatomico")
    except Exception as exc:
        logger.debug("Could not lookup sitio_anatomico for %s: %s", paciente_id, exc)
    return None

logger = logging.getLogger(__name__)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _headers() -> Dict[str, str]:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key": PARSE_MASTER_KEY,
        "Content-Type": "application/json",
    }


def _is_configured() -> bool:
    return bool(PARSE_APP_ID and PARSE_MASTER_KEY and PARSE_SERVER_URL)


def _phase_m2(date, folder, algorithm):
    """Read the actual export flag. Absence is distinct from disabled."""
    if algorithm.lower() != "m2":
        return None
    from pathlib import Path
    from app.core.config import RESULTS_DIR
    root = Path(RESULTS_DIR).resolve()
    path = (root / date / folder / "metadata.json").resolve()
    if not path.is_relative_to(root):
        return None
    try:
        flag = json.loads(path.read_text(encoding="utf8"))["parametros_usados"]["joint_phase"]
        return bool(flag) if flag in (0, 1) else None
    except (KeyError, TypeError, ValueError, OSError):
        return None


def _extract_patient_id(folder: str) -> str:
    """Extrae el ID del paciente desde el nombre de carpeta HHMMSS_Paciente-{id}."""
    if "_Paciente-" in folder:
        return folder.split("_Paciente-")[-1]
    return folder


def _centroid_r(pts) -> tuple:
    """Centroide + radio máximo de una lista de puntos [(x,y),...]."""
    if not pts:
        return (None, None, None)
    cx = int(sum(p[0] for p in pts) / len(pts))
    cy = int(sum(p[1] for p in pts) / len(pts))
    r  = max((int(((p[0]-cx)**2 + (p[1]-cy)**2) ** 0.5) for p in pts), default=5)
    return (cx, cy, max(r, 5))


def _roi_cx_cy_r(roi) -> tuple:
    """Devuelve (cx, cy, r) para círculos, polígonos y conjuntos de píxeles
    (para polígono/píxeles usa centroide + radio máx como círculo equivalente)."""
    if roi is None:
        return (None, None, None)
    tipo = getattr(roi, "tipo", None)
    if tipo == "libre":
        return _centroid_r(roi.points)
    if tipo == "pixeles":
        return _centroid_r(roi.pixels)
    return (roi.cx, roi.cy, roi.r)


def _roi_to_dict(roi) -> Optional[Dict[str, Any]]:
    """Serializa un ROI (círculo, polígono o conjunto de píxeles) para Parse."""
    if roi is None:
        return None
    tipo = getattr(roi, "tipo", None)
    if tipo == "libre":
        cx, cy, r = _roi_cx_cy_r(roi)
        return {"tipo": "libre", "nombre": getattr(roi, "nombre", None),
                "points": [list(p) for p in roi.points],
                "cx": cx, "cy": cy, "r": r}
    if tipo == "pixeles":
        # Selección por decaimiento rápido: no hay geometría; guardamos el
        # círculo equivalente + la trazabilidad (percentil, umbral, origen).
        cx, cy, r = _roi_cx_cy_r(roi)
        return {"tipo": "pixeles", "nombre": getattr(roi, "nombre", None),
                "n_pixeles": len(roi.pixels),
                "percentile": getattr(roi, "percentile", None),
                "threshold_t2_us": getattr(roi, "threshold_t2_us", None),
                "source_pixel_analysis_id": getattr(roi, "source_pixel_analysis_id", None),
                # PRD 11: trazabilidad de las líneas de segmentación
                "origen": getattr(roi, "origen", None),
                "mask_ref": getattr(roi, "mask_ref", None),
                **({"pixels": roi.pixels, "tramo_ref": roi.tramo_ref}
                   if roi.origen in ("franjas_t2", "reloj_t2", "capas_t2") else {}),
                "cx": cx, "cy": cy, "r": r}
    return {"tipo": roi.tipo, "cx": roi.cx, "cy": roi.cy, "r": roi.r}


# ── Construcción del documento Parse ─────────────────────────────────────────

def build_parse_document(
    request: AnalysisRequest,
    results: T2StarResults,
    analysis_id: str,
    plot_url: Optional[str],
    plot_data: Optional[T2StarPlotData] = None,
    batch_id: Optional[str] = None,
    batch_total: Optional[int] = None,
    roi_indice: Optional[int] = None,
    etiqueta_roi: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Construye el dict que se enviará a Parse Server como AnalisisT2Star.
    Incluye todos los campos del esquema definido en el contexto.

    Si `plot_data` es provisto, se persiste como JSON string en el campo
    `plot_data_json` para poder re-renderizar el gráfico Plotly desde el
    historial sin re-ejecutar el ajuste.
    """
    rois_by_name = {r.nombre: r for r in request.rois}
    tejido = rois_by_name.get("TEJIDO")
    ruido  = rois_by_name.get("RUIDO")
    medula = rois_by_name.get("MEDULA")

    # Trazabilidad del modo "selección por decaimiento rápido" + fracciones
    # derivadas (agua = bound + pore water; grasa = bone marrow).
    tejido_dict = _roi_to_dict(tejido) or {}
    fbw, fpw, fbm = results.fraccion_bw, results.fraccion_pw, results.fraccion_bm
    fraccion_agua = None if (fbw is None and fpw is None) else (fbw or 0.0) + (fpw or 0.0)

    plot_data_json: Optional[str] = None
    if plot_data is not None:
        try:
            plot_data_json = plot_data.model_dump_json()
        except Exception as exc:
            logger.warning("No se pudo serializar plot_data para %s: %s", analysis_id, exc)

    doc = {
        "fase_m2": _phase_m2(request.date, request.folder, request.algorithm),
        # ── Metadatos del análisis ────────────────────────────────────────────
        "paciente_id":           _extract_patient_id(request.folder),
        "fecha_reconstruccion":  request.date,
        "carpeta_reconstruccion": request.folder,
        "algoritmo":             request.algorithm,
        "tipo_tejido":           request.tipo_tejido,
        "usar_alineadas":        request.usar_alineadas,
        "usar_mle_rician":       request.usar_mle_rician,

        # ── ROIs en coordenadas de imagen original ────────────────────────────
        "roi_tejido": tejido_dict,
        "roi_ruido":  _roi_to_dict(ruido),
        "roi_medula": _roi_to_dict(medula),

        # ── Trazabilidad del modo TEJIDO (feature "decaimiento rápido") ───────
        "modo_tejido":            tejido_dict.get("tipo") or "circulo",
        "seleccion_percentil":    tejido_dict.get("percentile"),
        "seleccion_umbral_t2_us": tejido_dict.get("threshold_t2_us"),
        "seleccion_n_pixeles":    tejido_dict.get("n_pixeles"),
        "seleccion_source_id":    tejido_dict.get("source_pixel_analysis_id"),
        # PRD 11: las líneas de segmentación también viajan como 'pixeles' —
        # el origen distingue Mapa T2 de líneas (badge honesto en el historial).
        "seleccion_origen":       tejido_dict.get("origen"),

        # ── Fracciones derivadas (para post-proceso en Excel) ─────────────────
        "fraccion_agua":  fraccion_agua,   # bound + pore water (short + long)
        "fraccion_grasa": fbm,             # bone marrow

        # ── Datos de señal extraídos ──────────────────────────────────────────
        "datos_te_us":             results.datos_te_us,
        "datos_promedio_tejido":   results.datos_promedio_tejido,
        "datos_std_ruido":         results.datos_std_ruido,
        "datos_promedio_medula":   results.datos_promedio_medula,
        # M9: media del fondo para el recálculo (None en análisis previos).
        "datos_promedio_ruido":    results.datos_promedio_ruido,

        # ── Con qué supuestos se ajustó ───────────────────────────────────────
        # Sin esto, dos análisis con el mismo t2_bm_us son indistinguibles: uno
        # puede haberlo MEDIDO en la ROI del sujeto y el otro haberlo ASUMIDO.
        # Y es justo aquí donde importa: el historial y el informe leen de Parse,
        # o sea que son el sitio donde los números se comparan entre sí y el
        # sitio desde el que salen publicados. Los documentos anteriores al
        # 2026-07-22 no llevan estos campos, y así debe quedarse: no se sabe con
        # qué se ajustaron y rellenarlo sería inventarlo.
        "origen_t2_bm":   results.origen_t2_bm,
        "motor_ajuste": results.motor_ajuste,
        "estimador_tricomp": results.estimador_tricomp,
        "sigma_ancla_us": results.sigma_ancla_us,
        "t2_bm_ancla_us": results.t2_bm_ancla_us,
        "priors_usados":  results.priors_usados,
        "roi_selection_json": json.dumps([r.model_dump() for r in request.rois],ensure_ascii=False),
        **({"unified": results.unified} if getattr(results,"unified",None) else {}),

        # ── Ancla de médula medida (roi_medula): QUÉ la midió y cómo salió ──
        # El ancla bi-comp (2026-08-29) es una medida distinta a la del mono
        # histórico; sin `modelo_prior_medula` los dos serían indistinguibles
        # en el historial y el Excel compararía peras con manzanas.
        "modelo_prior_medula":  results.modelo_prior_medula,
        "t2_medula_medido_us":  results.t2_medula_medido_us,
        "r2_prior_medula":      results.r2_prior_medula,
        "t2_w_medula_us":       results.t2_w_medula_us,
        "fraccion_grasa_medula": results.fraccion_grasa_medula,
        "r2_bicomp_medula":     results.r2_bicomp_medula,
        "aviso_prior_medula":   results.aviso_prior_medula,

        # ── Resultados del ajuste tri-componente ──────────────────────────────
        "t2_bw_us":    results.t2_bw_us,
        "t2_pw_us":    results.t2_pw_us,
        "t2_bm_us":    results.t2_bm_us,
        "fraccion_bw": results.fraccion_bw,
        "fraccion_pw": results.fraccion_pw,
        "fraccion_bm": results.fraccion_bm,
        "r2_ajuste":   results.r2_tricomp,
        "rmse":        results.rmse_tricomp,
        "converged":   results.converged,
        # Fiabilidad: converged solo dice que el optimizador termino. Si un
        # parametro quedo pegado a un limite, su valor es ese limite y no una
        # medida. Se persiste para que el historial pueda distinguirlos.
        "fiable":            results.fiable,
        "params_en_tope":    list(results.params_en_tope or []),
        "motivos_fiabilidad": list(getattr(results, "motivos_fiabilidad", []) or []),
        "modelo_recomendado": results.modelo_recomendado,
        "delta_aicc":        results.delta_aicc,
        # Poda por parsimonia (modo libre): distingue "pool eliminado por
        # AICc" del pool que el ajuste dejó ~0 % por sí solo. Los análisis
        # previos no llevan la clave y se lee como lista vacía.
        "pool_podado":       list(results.pool_podado or []),
        # Banderas de calidad (PRD 14): sin ellas, «Fiable: No» en el Excel
        # no distingue sus DOS causas (topes vs serie que no decae) y un
        # T2_bm congelado se lee como un pool ajustado. El GET en vivo las
        # servía desde el job en memoria, pero el doc — que es lo que leen
        # el Excel y el reporte restaurado — no las llevaba.
        "serie_monotona":    results.serie_monotona,
        "t2_bm_congelado":   results.t2_bm_congelado,
        # Veredicto y referencia 2-comp: sin éstos, el reporte de un análisis
        # RESTAURADO (el caso común al abrir desde el historial) reconstruye
        # results sin la comparación AICc — el informe perdía el veredicto
        # que en vivo sí mostraba. Campos aditivos; los docs previos no los
        # llevan y simplemente no muestran esa fila.
        "veredicto_modelos": results.veredicto_modelos,
        "t2_w_us":           results.t2_w_us,
        "t2_bm_2comp_us":    results.t2_bm_2comp_us,
        "r2_bicomp":         results.r2_bicomp,

        # ── Resultados mono-exponencial ───────────────────────────────────────
        "t2_medula_us": results.t2_mono_us if request.tipo_tejido != "cortical" else None,
        "r2_medula":    results.r2_mono    if request.tipo_tejido != "cortical" else None,

        # ── Referencia al gráfico ─────────────────────────────────────────────
        "plot_url":    plot_url,
        "analysis_id": analysis_id,
        "modelo_principal": results.modelo_principal,

        # ── Datos Plotly serializados para re-render desde historial ─────────
        "plot_data_json": plot_data_json,
    }

    # ── Trazabilidad del lote multi-recon (una ROI → varias recons) ──────────
    # El análisis sigue siendo individual e independiente en todo; batch_id
    # sólo dice que se lanzó junto a otros sobre la MISMA definición. Con N
    # secciones × M recons, roi_indice/etiqueta_roi dicen CUÁL sección del
    # set fue esta. Los análisis single no llevan estas claves: sus documentos
    # quedan byte a byte como los de siempre.
    if batch_id:
        doc["batch_id"] = batch_id
        doc["batch_total"] = batch_total
        if roi_indice is not None:
            doc["roi_indice"] = roi_indice
            doc["etiqueta_roi"] = etiqueta_roi
    return doc


def _aplicar_sitio_anatomico(doc: Dict[str, Any], sitio_request: Optional[str]) -> None:
    """
    Resuelve el sitio anatómico del documento con precedencia (M7-A):
    request (sección → análisis) > registro del paciente > ausente.

    El origen queda registrado en `sitio_anatomico_origen` porque un override
    silencioso sería indistinguible del dato del registro después — y son dos
    cosas distintas: una decisión del análisis vs. un dato del estudio.
    """
    sitio_req = (sitio_request or "").strip()
    if sitio_req:
        doc["sitio_anatomico"] = sitio_req
        doc["sitio_anatomico_origen"] = "analisis"
        return
    sitio_registro = _lookup_sitio_anatomico(doc.get("paciente_id", ""))
    if sitio_registro:
        doc["sitio_anatomico"] = sitio_registro
        doc["sitio_anatomico_origen"] = "registro"


# ── Servicio ParseService ─────────────────────────────────────────────────────

class ParseService:
    """
    Servicio CRUD para la colección AnalisisT2Star en Parse Server.

    Usa httpx.Client (sync) para compatibilidad con BackgroundTasks.
    Si Parse no está configurado (sin APP_ID/MASTER_KEY), todas las operaciones
    retornan valores neutros sin lanzar excepciones, para no interrumpir el análisis.
    """

    # ── Escritura ─────────────────────────────────────────────────────────────

    def save_analysis(
        self,
        request: AnalysisRequest,
        results: T2StarResults,
        analysis_id: str,
        plot_url: Optional[str],
        plot_data: Optional[T2StarPlotData] = None,
        batch_id: Optional[str] = None,
        batch_total: Optional[int] = None,
        roi_indice: Optional[int] = None,
        etiqueta_roi: Optional[str] = None,
    ) -> Optional[str]:
        """
        Guarda el resultado del análisis en Parse Server.
        Retorna el objectId si tiene éxito, None si Parse no está configurado o falla.

        Si `plot_data` es provisto, se persiste como JSON string en `plot_data_json`
        para permitir re-renderizar el gráfico Plotly desde el historial.

        `batch_id`/`batch_total`/`roi_indice`/`etiqueta_roi` (lote multi-recon)
        viajan al documento SÓLO si vienen: los análisis single quedan idénticos
        a los de siempre.
        """
        if not _is_configured():
            logger.info("Parse Server no configurado — resultado no persistido.")
            return None

        doc = build_parse_document(
            request, results, analysis_id, plot_url, plot_data,
            batch_id=batch_id, batch_total=batch_total,
            roi_indice=roi_indice, etiqueta_roi=etiqueta_roi,
        )

        # Sitio anatómico con precedencia análisis > registro (M7-A); el
        # registro sigue alimentando el campo cuando el análisis no declara.
        _aplicar_sitio_anatomico(doc, getattr(request, "sitio_anatomico", None))

        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}"

        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, headers=_headers(), json=doc)
                resp.raise_for_status()
                object_id: str = resp.json()["objectId"]
                logger.info("Análisis %s guardado en Parse (objectId=%s)", analysis_id, object_id)
                return object_id
        except httpx.HTTPStatusError as exc:
            logger.warning(
                "Parse Server retornó error %s al guardar análisis %s: %s",
                exc.response.status_code, analysis_id, exc.response.text,
            )
        except Exception as exc:
            logger.warning("Error guardando en Parse Server (%s): %s", type(exc).__name__, exc)
        return None

    def list_all_analysis_refs(
        self,
        excluir_recalculados: bool = True,
        fecha_desde: Optional[str] = None,
        fecha_hasta: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        TODOS los análisis de la colección (refs mínimas), paginando con skip —
        sin el tope de 200 de la lista del panel.

        `excluir_recalculados`: los docs con `recalculo_de` (los propios t2r_)
        no se recalculan otra vez — un «recalcular todo» repetido recalcula
        cada ORIGINAL una sola vez en vez de encadenar copias de copias.

        Filtro de fechas EXCLUSIVAMENTE sobre la fecha de CREACIÓN del análisis
        (`createdAt`, UTC, inclusivo) — la MISMA semántica que el export
        masivo: "los análisis de hoy" son los corridos hoy, aunque el sujeto
        se reconstruyera hace semanas. `fecha_reconstruccion` es de la carpeta
        y no participa.
        """
        refs: List[Dict[str, Any]] = []
        if not _is_configured():
            return refs
        where = {"recalculo_de": {"$exists": False}} if excluir_recalculados else {}
        skip = 0
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}"
        try:
            with httpx.Client(timeout=30.0) as client:
                while True:
                    resp = client.get(url, headers=_headers(), params={
                        "limit": 500, "skip": skip, "order": "-createdAt",
                        "keys": "objectId,analysis_id,createdAt",
                        "where": json.dumps(where) if where else None,
                    })
                    resp.raise_for_status()
                    page = resp.json().get("results") or []
                    for d in page:
                        fecha = (d.get("createdAt") or "")[:10]
                        if fecha_desde and fecha < fecha_desde:
                            continue
                        if fecha_hasta and fecha > fecha_hasta:
                            continue
                        refs.append({"object_id": d["objectId"],
                                     "analysis_id": d.get("analysis_id", "")})
                    if len(page) < 500:
                        return refs
                    skip += 500
        except Exception as exc:
            logger.warning("Error listando análisis para recálculo masivo (%s): %s",
                           type(exc).__name__, exc)
            return refs

    def save_raw_analysis(self, doc: Dict[str, Any]) -> Optional[str]:
        """
        Guarda un documento YA CONSTRUIDO en AnalisisT2Star (M9: recálculo).

        El flujo normal arma el doc con `build_parse_document` desde un
        request; el recálculo parte del doc ORIGINAL ya guardado y sólo
        reemplaza salidas — reusar ese builder exigiría fingir un request
        con ROIs que no se volvieron a dibujar. Devuelve el objectId.
        """
        if not _is_configured():
            logger.info("Parse Server no configurado — recálculo no persistido.")
            return None
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}"
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, headers=_headers(), json=doc)
                resp.raise_for_status()
                object_id: str = resp.json()["objectId"]
                logger.info("Recálculo %s guardado en Parse (objectId=%s)",
                            doc.get("analysis_id"), object_id)
                return object_id
        except httpx.HTTPStatusError as exc:
            logger.warning(
                "Parse Server retornó error %s al guardar recálculo %s: %s",
                exc.response.status_code, doc.get("analysis_id"), exc.response.text,
            )
        except Exception as exc:
            logger.warning("Error guardando recálculo en Parse (%s): %s",
                           type(exc).__name__, exc)
        return None

    # ── Consulta ──────────────────────────────────────────────────────────────

    def list_analyses(
        self,
        paciente_id: Optional[str] = None,
        limit: int = 20,
    ) -> HistoryResponse:
        """
        Consulta el historial de análisis desde Parse Server.
        Retorna HistoryResponse vacío si Parse no está configurado o falla.
        """
        if not _is_configured():
            return HistoryResponse(total=0, items=[])

        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}"
        params: Dict[str, Any] = {
            "limit": limit,
            "order": "-createdAt",
            "count": 1,  # incluir total en respuesta
        }
        if paciente_id:
            params["where"] = json.dumps({"paciente_id": paciente_id})

        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(url, headers=_headers(), params=params)
                resp.raise_for_status()
                data = resp.json()
                results = data.get("results", [])
                total: int = data.get("count", len(results))
                items = [_parse_doc_to_history_item(r) for r in results]
                return HistoryResponse(total=total, items=items)
        except Exception as exc:
            logger.warning("Error consultando historial en Parse Server: %s", exc)
            return HistoryResponse(total=0, items=[])

    def list_raw_analyses(self, limit: int = 500) -> List[Dict[str, Any]]:
        """
        Documentos CRUDOS de AnalisisT2Star (orden -createdAt), sin pasar por
        AnalysisHistoryItem: el export masivo de métricas necesita campos que el
        item de historial no lleva (plot_data_json, seleccion_*), y no necesita
        los arrays de señal (cientos de KB por documento), que se excluyen de la
        consulta para que el endpoint no duplique por 10 su tiempo y memoria.
        """
        if not _is_configured():
            return []

        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}"
        params: Dict[str, Any] = {
            "limit": limit,
            "order": "-createdAt",
            "count": 1,
            "excludeKeys": ",".join([
                "datos_te_us", "datos_promedio_tejido", "datos_std_ruido",
                "datos_promedio_medula", "roi_tejido", "roi_ruido", "roi_medula",
                "plot_url",
            ]),
        }
        try:
            with httpx.Client(timeout=120.0) as client:
                resp = client.get(url, headers=_headers(), params=params)
                resp.raise_for_status()
                return resp.json().get("results", [])
        except Exception as exc:
            logger.warning("Error consultando análisis crudos en Parse Server: %s", exc)
            return []

    def get_analysis(self, object_id: str) -> Optional[Dict[str, Any]]:
        """Retorna el documento completo de un análisis por objectId."""
        if not _is_configured():
            return None

        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}/{object_id}"
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(url, headers=_headers())
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            logger.warning("Error obteniendo análisis %s de Parse Server: %s", object_id, exc)
            return None

    # ── Jobs persistentes del recálculo masivo (M9-bis: cola que sobrevive al
    #    contenedor). CRUD mínimo sobre RecalcJobT2, mismo idioma que el resto:
    #    master key, httpx, y None/[] silenciosos si Parse no está configurado.

    def save_recalc_job(self, doc: Dict[str, Any]) -> Optional[str]:
        """Crea el documento del job. Devuelve el objectId."""
        if not _is_configured():
            return None
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_RECALC_JOB}"
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, headers=_headers(), json=doc)
                resp.raise_for_status()
                return resp.json().get("objectId")
        except Exception as exc:
            logger.warning("Error creando job de recálculo: %s", exc)
            return None

    def get_recalc_job(self, object_id: str) -> Optional[Dict[str, Any]]:
        """Documento completo del job por objectId."""
        if not _is_configured():
            return None
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_RECALC_JOB}/{object_id}"
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(url, headers=_headers())
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            logger.warning("Error leyendo job de recálculo %s: %s", object_id, exc)
            return None

    def find_recalc_jobs(self, where: Optional[Dict[str, Any]] = None,
                         limit: int = 100) -> List[Dict[str, Any]]:
        """Jobs que matchean `where` (p.ej. {'estado': 'EJECUTANDO'})."""
        if not _is_configured():
            return []
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_RECALC_JOB}"
        params: Dict[str, Any] = {"limit": limit, "order": "-createdAt"}
        if where:
            params["where"] = json.dumps(where)
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(url, headers=_headers(), params=params)
                resp.raise_for_status()
                return resp.json().get("results") or []
        except Exception as exc:
            logger.warning("Error buscando jobs de recálculo: %s", exc)
            return []

    def update_recalc_job(self, object_id: str, fields: Dict[str, Any]) -> bool:
        """Parchea campos del job (progreso, heartbeat, estado)."""
        if not _is_configured():
            return False
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_RECALC_JOB}/{object_id}"
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.put(url, headers=_headers(), json=fields)
                return resp.status_code in (200, 201)
        except Exception as exc:
            logger.warning("Error actualizando job de recálculo %s: %s", object_id, exc)
            return False

    def get_recalc_job_by_job_id(self, job_id: str) -> Optional[Dict[str, Any]]:
        """El job por su job_id público (lo que usa la UI para preguntar)."""
        docs = self.find_recalc_jobs({"job_id": job_id}, limit=1)
        return docs[0] if docs else None

    def existe_recalculo_en_batch(self, analysis_id: str, batch_id: str) -> bool:
        """
        ¿Ya existe un t2r_ de ESTE batch para ese original?

        Es la idempotencia por ítem de la cola: si el proceso murió justo
        DESPUÉS de guardar el resultado y ANTES de actualizar el job, el
        reintento salta el ítem en vez de duplicar su recálculo.
        """
        if not _is_configured():
            return False
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}"
        where = {"recalculo_de": analysis_id, "batch_id": batch_id}
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(url, headers=_headers(),
                                  params={"limit": 1, "count": 1,
                                          "where": json.dumps(where)})
                resp.raise_for_status()
                return int(resp.json().get("count") or 0) > 0
        except Exception as exc:
            logger.warning("Error comprobando recalculo de %s: %s", analysis_id, exc)
            return False

    def get_tes_por_object_ids(self, object_ids: List[str]) -> Dict[str, Any]:
        """
        datos_te_us por objectId, en lotes de 100 — aún más liviano que
        get_senales_por_object_ids (solo la rejilla de TEs, sin señales).

        Para el selector de TEs del export masivo (M8): la lista de ecos
        DISPONIBLES en el historial, con cuántos análisis usan cada uno.
        """
        out: Dict[str, Any] = {}
        if not _is_configured() or not object_ids:
            return out
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}"
        for i in range(0, len(object_ids), 100):
            lote = object_ids[i:i + 100]
            params: Dict[str, Any] = {
                "limit": len(lote),
                "keys": "datos_te_us",
                "where": json.dumps({"objectId": {"$in": lote}}),
            }
            try:
                with httpx.Client(timeout=60.0) as client:
                    resp = client.get(url, headers=_headers(), params=params)
                    resp.raise_for_status()
                    for d in resp.json().get("results", []):
                        out[d.get("objectId", "")] = d.get("datos_te_us") or []
            except Exception as exc:
                logger.warning("Error trayendo TEs por objectId (lote %d): %s", i, exc)
        return out

    def get_senales_por_object_ids(self, object_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """
        datos_te_us + datos_promedio_tejido por objectId, en lotes de 100.

        Para el PI clásico del export masivo (M8): los arrays NO viajan en la
        consulta principal del export (cientos de KB por documento); se traen
        aparte con `keys=` para que sólo estos dos campos crucen la red.
        """
        out: Dict[str, Dict[str, Any]] = {}
        if not _is_configured() or not object_ids:
            return out
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}"
        for i in range(0, len(object_ids), 100):
            lote = object_ids[i:i + 100]
            params: Dict[str, Any] = {
                "limit": len(lote),
                "keys": "datos_te_us,datos_promedio_tejido",
                "where": json.dumps({"objectId": {"$in": lote}}),
            }
            try:
                with httpx.Client(timeout=60.0) as client:
                    resp = client.get(url, headers=_headers(), params=params)
                    resp.raise_for_status()
                    for d in resp.json().get("results", []):
                        out[d.get("objectId", "")] = d
            except Exception as exc:
                logger.warning("Error trayendo señales por objectId (lote %d): %s", i, exc)
        return out

    def get_analysis_by_analysis_id(self, analysis_id: str) -> Optional[Dict[str, Any]]:
        """
        Busca en Parse el documento AnalisisT2Star por el campo analysis_id.
        Usado para restaurar jobs perdidos en memoria tras reinicio del contenedor.
        """
        if not _is_configured():
            return None
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}"
        params = {"where": json.dumps({"analysis_id": analysis_id}), "limit": 1}
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.get(url, headers=_headers(), params=params)
                resp.raise_for_status()
                results = resp.json().get("results", [])
                return results[0] if results else None
        except Exception as exc:
            logger.warning("Error buscando analysis_id %s en Parse: %s", analysis_id, exc)
            return None

    def get_analyses_by_batch_id(self, batch_id: str) -> List[Dict[str, Any]]:
        """
        Documentos AnalisisT2Star de un lote multi-recon, en orden de creación.

        Recuperación del lote tras reinicio del contenedor (GET/DELETE
        /analysis/batch/{id} en modo fallback): sólo los hijos que llegaron a
        GUARDARSE existen aquí — los FAILED nunca persisten. Los arrays de
        señal y plot_data se excluyen: para reconstruir el lote basta la
        identidad (analysis_id, algoritmo, batch_total) y el createdAt.
        """
        if not _is_configured():
            return []
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}"
        params: Dict[str, Any] = {
            "where": json.dumps({"batch_id": batch_id}),
            "limit": 500,
            "order": "createdAt",
            "excludeKeys": ",".join([
                "datos_te_us", "datos_promedio_tejido", "datos_std_ruido",
                "datos_promedio_medula", "plot_data_json", "roi_tejido",
                "roi_ruido", "roi_medula", "priors_usados", "unified", "plot_url",
            ]),
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(url, headers=_headers(), params=params)
                resp.raise_for_status()
                return resp.json().get("results", [])
        except Exception as exc:
            logger.warning("Error consultando lote %s en Parse: %s", batch_id, exc)
            return []

    # ── Borrado en cascada ─────────────────────────────────────────────

    def delete_analysis_cascade(self, analysis_id: str) -> Dict[str, Any]:
        """
        Elimina en cascada todo lo relacionado a un análisis:
          1. Filas DatosROI con ese analysis_id (batch).
          2. Documento AnalisisT2Star (si existe).

        No toca archivos en disco — eso lo hace el endpoint (capa HTTP).
        Retorna métricas de lo borrado: {analysis_deleted, roi_deleted, not_found}.
        """
        metrics = {
            "analysis_id": analysis_id,
            "analysis_deleted": False,
            "roi_deleted": 0,
            "not_found": False,
            "errors": [],  # type: ignore[list-item]
        }
        if not _is_configured():
            metrics["not_found"] = True
            return metrics

        try:
            with httpx.Client(timeout=60.0) as client:
                # 1. Listar y borrar filas DatosROI en lotes
                list_url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ROI_DATA}"
                offset = 0
                while True:
                    resp = client.get(
                        list_url,
                        headers=_headers(),
                        params={
                            "where": json.dumps({"analysis_id": analysis_id}),
                            "keys":  "objectId",
                            "limit": 1000,
                            "skip":  offset,
                        },
                    )
                    resp.raise_for_status()
                    results = resp.json().get("results", [])
                    if not results:
                        break
                    for row in results:
                        oid = row.get("objectId")
                        if not oid:
                            continue
                        del_resp = client.delete(
                            f"{list_url}/{oid}", headers=_headers()
                        )
                        if del_resp.status_code in (200, 204, 404):
                            metrics["roi_deleted"] += 1
                        else:
                            metrics["errors"].append(  # type: ignore[attr-defined]
                                f"DatosROI {oid}: HTTP {del_resp.status_code}"
                            )
                    # Si trajo menos que el límite, terminamos; si no, seguimos
                    if len(results) < 1000:
                        break
                    # No incrementamos offset: los borrados eliminan filas
                    # y el siguiente fetch (desde offset=0) trae las restantes.

                # 2. Borrar documento AnalisisT2Star (buscar por analysis_id)
                analysis_url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ANALYSIS}"
                resp = client.get(
                    analysis_url,
                    headers=_headers(),
                    params={
                        "where": json.dumps({"analysis_id": analysis_id}),
                        "keys":  "objectId",
                        "limit": 1,
                    },
                )
                resp.raise_for_status()
                results = resp.json().get("results", [])
                if results:
                    oid = results[0].get("objectId")
                    if oid:
                        del_resp = client.delete(
                            f"{analysis_url}/{oid}", headers=_headers()
                        )
                        if del_resp.status_code in (200, 204, 404):
                            metrics["analysis_deleted"] = True
                        else:
                            metrics["errors"].append(  # type: ignore[attr-defined]
                                f"AnalisisT2Star {oid}: HTTP {del_resp.status_code}"
                            )
                else:
                    # No había doc principal; lo marcamos pero no es error
                    metrics["not_found"] = metrics["roi_deleted"] == 0
        except Exception as exc:
            logger.warning("Error borrando análisis %s en cascada: %s", analysis_id, exc)
            metrics["errors"].append(str(exc))  # type: ignore[attr-defined]
            raise

        logger.info(
            "Borrado cascada para %s: analysis=%s, datos_roi=%d, errores=%d",
            analysis_id, metrics["analysis_deleted"], metrics["roi_deleted"], len(metrics["errors"]),
        )
        return metrics

    # ── DatosROI: guardado bulk ────────────────────────────────────────

    def save_roi_data_bulk(
        self,
        analysis_id: str,
        paciente_id: str,
        timestamp: str,
        request: AnalysisRequest,
        raw_rows: List[Dict[str, Any]],
    ) -> int:
        """
        Guarda todas las filas del Excel en la colección DatosROI.
        Usa el endpoint batch de Parse para insertar N docs en 1 request.
        Retorna el número de documentos insertados.
        """
        if not _is_configured() or not raw_rows:
            return 0

        # Extraer coordenadas de ROI desde el request para desnormalizar
        rois_by_name = {r.nombre: r for r in request.rois}
        tejido = rois_by_name.get("TEJIDO")
        ruido  = rois_by_name.get("RUIDO")
        medula = rois_by_name.get("MEDULA")
        # Polígonos o círculos → coords equivalentes (cx, cy, r)
        t_cx, t_cy, t_r = _roi_cx_cy_r(tejido)
        n_cx, n_cy, n_r = _roi_cx_cy_r(ruido)
        m_cx, m_cy, m_r = _roi_cx_cy_r(medula)

        ts_dt = datetime.fromisoformat(timestamp) if "T" in timestamp else datetime.now()
        fecha = ts_dt.strftime("%Y-%m-%d")
        hora  = ts_dt.strftime("%H:%M:%S")

        # Inserción individual — mismo patrón que save_analysis, evita problemas con batch path
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ROI_DATA}"
        inserted = 0
        try:
            with httpx.Client(timeout=60.0) as client:
                for row in raw_rows:
                    doc = {
                        # Identificadores
                        "analysis_id":  analysis_id,
                        "paciente_id":  paciente_id,
                        "timestamp":    timestamp,
                        "fecha":        fecha,
                        "hora":         hora,
                        # Metadatos análisis
                        "carpeta_reconstruccion": request.folder,
                        "algoritmo":   request.algorithm,
                        "tipo_tejido": request.tipo_tejido,
                        "usar_alineadas": request.usar_alineadas,
                        # Datos por imagen / TE
                        "archivo":              str(row.get("archivo", "")),
                        "te_us":                float(row.get("TE", 0.0)),
                        "promedio_tejido":      float(row.get("Promedio", 0.0)),
                        "std_tejido":           float(row.get("STD Tejido", row.get("Desviacion_Std", 0.0))),
                        "mediana_tejido":       float(row.get("Mediana", 0.0)),
                        "min_tejido":           float(row.get("Min", 0.0)),
                        "max_tejido":           float(row.get("Max", 0.0)),
                        "num_pixeles_tejido":   int(row.get("Num Pixeles Tejido", 0)),
                        "std_ruido":            float(row.get("STD Ruido", 0.0)),
                        "promedio_ruido":       float(row.get("Promedio Ruido", 0.0)),
                        # None, no 0.0, cuando no se dibujó ROI de médula — que
                        # es el caso normal desde que el prior puede fijarse.
                        # Un 0.0 se lee como "se midió y salió cero"; None dice
                        # lo que pasó de verdad: no se midió. Las columnas de
                        # posición de esa ROI ya distinguían así (abajo).
                        "promedio_medula":      (float(row["Promedio Medula"])
                                                 if _is_finite(row.get("Promedio Medula")) else None),
                        "std_medula":           (float(row["STD Medula"])
                                                 if _is_finite(row.get("STD Medula")) else None),
                        "snr_db":               float(row.get("SNR", 0.0)) if _is_finite(row.get("SNR")) else 0.0,
                        "snr_ratio":            float(row.get("SNR_Ratio", 0.0)) if _is_finite(row.get("SNR_Ratio")) else 0.0,
                        # Configuración ROI
                        "roi_tejido_cx":  t_cx if tejido else int(row.get("Posicion Tejido X", 0)),
                        "roi_tejido_cy":  t_cy if tejido else int(row.get("Posicion Tejido Y", 0)),
                        "radio_tejido":   t_r  if tejido else int(row.get("Radio Tejido", 0)),
                        "roi_ruido_cx":   n_cx if ruido  else int(row.get("Posicion Ruido X", 0)),
                        "roi_ruido_cy":   n_cy if ruido  else int(row.get("Posicion Ruido Y", 0)),
                        "radio_ruido":    n_r  if ruido  else int(row.get("Radio Ruido", 0)),
                        "roi_medula_cx":  m_cx if medula else None,
                        "roi_medula_cy":  m_cy if medula else None,
                        "radio_medula":   m_r  if medula else None,
                    }
                    resp = client.post(url, headers=_headers(), json=doc)
                    if resp.status_code == 201:
                        inserted += 1
                    else:
                        logger.warning("DatosROI fila no guardada: %s %s", resp.status_code, resp.text[:200])
            logger.info("DatosROI: %d/%d filas guardadas para %s", inserted, len(raw_rows), analysis_id)
        except Exception as exc:
            logger.warning("Error guardando DatosROI para %s: %s", analysis_id, exc)
        return inserted

    # ── DatosROI: consulta paginada ────────────────────────────────────

    def list_roi_data(
        self,
        analysis_id: Optional[str] = None,
        paciente_id: Optional[str] = None,
        skip: int = 0,
        limit: int = 20,
    ) -> ROIDataResponse:
        """Consulta datos ROI paginados, filtrados por analysis_id y/o paciente_id."""
        if not _is_configured():
            return ROIDataResponse(total=0, skip=skip, limit=limit, items=[])

        where: Dict[str, Any] = {}
        if analysis_id:
            where["analysis_id"] = analysis_id
        if paciente_id:
            where["paciente_id"] = paciente_id

        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ROI_DATA}"
        params: Dict[str, Any] = {
            "limit": limit,
            "skip":  skip,
            "order": "te_us",
            "count": 1,
        }
        if where:
            params["where"] = json.dumps(where)

        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(url, headers=_headers(), params=params)
                resp.raise_for_status()
                data = resp.json()
                total = data.get("count", 0)
                items = [_parse_roi_doc(r) for r in data.get("results", [])]
                return ROIDataResponse(total=total, skip=skip, limit=limit, items=items)
        except Exception as exc:
            logger.warning("Error consultando DatosROI: %s", exc)
            return ROIDataResponse(total=0, skip=skip, limit=limit, items=[])

    def get_all_roi_data_for_export(self, analysis_id: str) -> List[DatosROIItem]:
        """Devuelve todas las filas de un análisis para exportar a Excel."""
        if not _is_configured():
            return []

        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ROI_DATA}"
        params = {
            "where": json.dumps({"analysis_id": analysis_id}),
            "limit": 1000,
            "order": "te_us",
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(url, headers=_headers(), params=params)
                resp.raise_for_status()
                return [_parse_roi_doc(r) for r in resp.json().get("results", [])]
        except Exception as exc:
            logger.warning("Error exportando DatosROI para %s: %s", analysis_id, exc)
            return []

    def get_roi_data_for_bulk_export(
        self,
        paciente_id: Optional[str] = None,
        fecha_desde: Optional[str] = None,
        fecha_hasta: Optional[str] = None,
    ) -> List[DatosROIItem]:
        """
        Devuelve TODAS las filas DatosROI que cumplen los filtros, paginando sobre
        Parse (sin tope de 1000). Sirve para:
          - Export por sujeto: pasar `paciente_id`.
          - Export de toda la base: sin `paciente_id`.
        `fecha_desde` / `fecha_hasta` (YYYY-MM-DD) acotan por el campo `fecha`.
        """
        if not _is_configured():
            return []

        where: Dict[str, Any] = {}
        if paciente_id:
            where["paciente_id"] = paciente_id
        fecha_filter: Dict[str, str] = {}
        if fecha_desde:
            fecha_filter["$gte"] = fecha_desde
        if fecha_hasta:
            fecha_filter["$lte"] = fecha_hasta
        if fecha_filter:
            where["fecha"] = fecha_filter

        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_ROI_DATA}"
        page = 1000
        skip = 0
        out: List[DatosROIItem] = []
        try:
            with httpx.Client(timeout=120.0) as client:
                while True:
                    params: Dict[str, Any] = {
                        "limit": page,
                        "skip": skip,
                        # Agrupar por sujeto y análisis para un Excel legible.
                        "order": "paciente_id,analysis_id,te_us",
                    }
                    if where:
                        params["where"] = json.dumps(where)
                    resp = client.get(url, headers=_headers(), params=params)
                    resp.raise_for_status()
                    results = resp.json().get("results", [])
                    if not results:
                        break
                    out.extend(_parse_roi_doc(r) for r in results)
                    if len(results) < page:
                        break
                    skip += page
        except Exception as exc:
            logger.warning("Error en export masivo DatosROI: %s", exc)
        return out


# ── Helpers internos ──────────────────────────────────────────────────────────

def _is_finite(v) -> bool:
    """True si el valor es un número finito."""
    import math
    try:
        return v is not None and math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def _parse_roi_doc(doc: Dict[str, Any]) -> DatosROIItem:
    return DatosROIItem(
        object_id=doc.get("objectId"),
        analysis_id=doc.get("analysis_id", ""),
        paciente_id=doc.get("paciente_id", ""),
        timestamp=doc.get("timestamp", ""),
        fecha=doc.get("fecha", ""),
        hora=doc.get("hora", ""),
        carpeta_reconstruccion=doc.get("carpeta_reconstruccion", ""),
        algoritmo=doc.get("algoritmo", ""),
        tipo_tejido=doc.get("tipo_tejido", ""),
        usar_alineadas=bool(doc.get("usar_alineadas", False)),
        archivo=doc.get("archivo", ""),
        te_us=float(doc.get("te_us", 0.0)),
        promedio_tejido=float(doc.get("promedio_tejido", 0.0)),
        std_tejido=float(doc.get("std_tejido", 0.0)),
        mediana_tejido=float(doc.get("mediana_tejido", 0.0)),
        min_tejido=float(doc.get("min_tejido", 0.0)),
        max_tejido=float(doc.get("max_tejido", 0.0)),
        num_pixeles_tejido=int(doc.get("num_pixeles_tejido", 0)),
        std_ruido=float(doc.get("std_ruido", 0.0)),
        promedio_ruido=float(doc.get("promedio_ruido", 0.0)),
        # Se conserva el None: un análisis sin ROI de médula no tiene una media
        # de médula, y convertirla a 0.0 al leerla desharía la distinción que se
        # guardó al escribirla.
        promedio_medula=(None if doc.get("promedio_medula") is None
                         else float(doc["promedio_medula"])),
        std_medula=(None if doc.get("std_medula") is None
                    else float(doc["std_medula"])),
        snr_db=float(doc.get("snr_db", 0.0)),
        snr_ratio=float(doc.get("snr_ratio", 0.0)),
        roi_tejido_cx=int(doc.get("roi_tejido_cx", 0)),
        roi_tejido_cy=int(doc.get("roi_tejido_cy", 0)),
        radio_tejido=int(doc.get("radio_tejido", 0)),
        roi_ruido_cx=int(doc.get("roi_ruido_cx", 0)),
        roi_ruido_cy=int(doc.get("roi_ruido_cy", 0)),
        radio_ruido=int(doc.get("radio_ruido", 0)),
        roi_medula_cx=doc.get("roi_medula_cx"),
        roi_medula_cy=doc.get("roi_medula_cy"),
        radio_medula=doc.get("radio_medula"),
    )


# Singleton compartido
parse_service = ParseService()


# ── Conversión de documentos Parse → schemas ──────────────────────────────────

def _parse_doc_to_history_item(doc: Dict[str, Any]) -> AnalysisHistoryItem:
    from app.schemas.history import complex_verdict
    return AnalysisHistoryItem(
        object_id=doc.get("objectId", ""),
        analysis_id=doc.get("analysis_id", ""),
        paciente_id=doc.get("paciente_id", ""),
        fase_m2=doc.get("fase_m2"),
        fecha_reconstruccion=doc.get("fecha_reconstruccion", ""),
        carpeta_reconstruccion=doc.get("carpeta_reconstruccion", ""),
        algoritmo=doc.get("algoritmo", ""),
        tipo_tejido=doc.get("tipo_tejido", ""),
        usar_alineadas=bool(doc.get("usar_alineadas", False)),
        usar_mle_rician=bool(doc.get("usar_mle_rician", True)),
        t2_bw_us=doc.get("t2_bw_us"),
        t2_pw_us=doc.get("t2_pw_us"),
        t2_bm_us=doc.get("t2_bm_us"),
        t2_mono_us=doc.get("t2_medula_us"),
        r2_ajuste=doc.get("r2_ajuste"),
        rmse=doc.get("rmse"),
        converged=bool(doc.get("converged", False)),
        # None (no False) si el documento es anterior a esta version: no se
        # comprobo, y afirmar "fiable" sin comprobarlo seria peor que callar.
        fiable=doc.get("fiable"),
        fiable_complejo=complex_verdict(doc),
        fiable_bw=complex_verdict(doc,"bw"),
        fiable_pw=complex_verdict(doc,"pw"),
        fiable_fat=complex_verdict(doc,"fat"),
        params_en_tope=list(doc.get("params_en_tope") or []),
        motivos_fiabilidad=list(doc.get("motivos_fiabilidad") or []),
        origen_t2_bm=doc.get("origen_t2_bm"),
        motor_ajuste=doc.get("motor_ajuste"),
        estimador_tricomp=doc.get("estimador_tricomp"),
        sigma_ancla_us=doc.get("sigma_ancla_us"),
        t2_bm_ancla_us=doc.get("t2_bm_ancla_us"),
        priors_usados=doc.get("priors_usados"),
        modelo_recomendado=doc.get("modelo_recomendado"),
        modelo_principal=doc.get("modelo_principal", "Mono"),
        plot_url=doc.get("plot_url"),
        created_at=doc.get("createdAt"),
        # Trazabilidad del modo TEJIDO (fallback al roi_tejido anidado en docs viejos)
        modo_tejido=doc.get("modo_tejido") or (doc.get("roi_tejido") or {}).get("tipo"),
        seleccion_percentil=doc.get("seleccion_percentil") or (doc.get("roi_tejido") or {}).get("percentile"),
        seleccion_umbral_t2_us=doc.get("seleccion_umbral_t2_us") or (doc.get("roi_tejido") or {}).get("threshold_t2_us"),
        seleccion_n_pixeles=doc.get("seleccion_n_pixeles") or (doc.get("roi_tejido") or {}).get("n_pixeles"),
        seleccion_origen=doc.get("seleccion_origen") or (doc.get("roi_tejido") or {}).get("origen"),
        fraccion_agua=doc.get("fraccion_agua"),
        fraccion_grasa=doc.get("fraccion_grasa") if doc.get("fraccion_grasa") is not None else doc.get("fraccion_bm"),
        # Trazabilidad del lote multi-recon (M2): no estaba en la proyección y
        # el campo SÍ viaja en el doc desde M1 — ver smoke M1 del runbook.
        batch_id=doc.get("batch_id"),
        batch_total=doc.get("batch_total"),
        # M3: qué sección del set fue este análisis (multi-ROI cortical).
        roi_indice=doc.get("roi_indice"),
        etiqueta_roi=doc.get("etiqueta_roi"),
        # M7-A: sitio anatómico efectivo y su origen (analisis/registro).
        sitio_anatomico=doc.get("sitio_anatomico"),
        sitio_anatomico_origen=doc.get("sitio_anatomico_origen"),
        # M9: si es un recálculo, de qué análisis original salió.
        recalculo_de=doc.get("recalculo_de"),
    )


# ── Perfil de priors persistente (Etapa P2, 2026-08-15) ──────────────────────

PARSE_CLASS_PRIORS_CONFIG = "PriorsConfig"


def get_priors_profile() -> Optional[Dict[str, Any]]:
    """
    Último perfil de priors guardado, o None si nunca se guardó uno.

    Singleton implícito: cada PUT crea un documento NUEVO y el GET toma el más
    reciente por createdAt — así el historial de cambios queda gratis y el
    perfil activo es siempre el último guardado.
    """
    if not _is_configured():
        return None
    try:
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_PRIORS_CONFIG}"
        params = {"limit": 1, "order": "-createdAt", "keys": "valores"}
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(url, headers=_headers(), params=params)
            resp.raise_for_status()
            results = resp.json().get("results", [])
            if results:
                return results[0].get("valores") or None
            return None
    except Exception as exc:
        logger.warning("Error leyendo perfil de priors: %s", exc)
        return None


def save_priors_profile(valores: Dict[str, Any]) -> Optional[str]:
    """Guarda un nuevo perfil (nuevo doc; el GET siempre toma el último)."""
    if not _is_configured():
        return None
    try:
        url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_PRIORS_CONFIG}"
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(url, headers=_headers(), json={"valores": valores})
            resp.raise_for_status()
            return resp.json().get("objectId")
    except Exception as exc:
        logger.warning("Error guardando perfil de priors: %s", exc)
        return None
