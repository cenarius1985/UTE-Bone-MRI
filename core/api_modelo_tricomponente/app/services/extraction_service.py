"""
Servicio de extracción ROI + análisis T2*.

Pipeline (sin modificar módulos científicos):
  1. Resolver carpeta de imágenes (original o alineada).
  2. Crear directorio temporal para el job.
  3. Llamar extraer_roi_rapido() → genera Excel en /tmp/{job_id}/
  4. Llamar analizar_t2_rapido() → modelos T2* + figura PNG
  5. Mover figura a /analysis/{job_id}/plot.png
  6. Extraer resultados del analizador
  7. Persistir en Parse Server (Etapa 5)
  8. Limpiar /tmp/{job_id}/
"""

import logging
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# ── Módulos científicos ───────────────────────────────────────────────────────
SCIENTIFIC_SRC = Path(__file__).parent.parent.parent / "src"
if str(SCIENTIFIC_SRC) not in sys.path:
    sys.path.insert(0, str(SCIENTIFIC_SRC))

from extraerRoi import ConfiguracionROI, ExtractorROI, extraer_roi_rapido
from relajacionTransversalTri import analizar_t2_rapido, media_magnitud
from utils_relajacion import estimar_ruido_desde_fondo, modelo_sqrt_ruido, rician_mean

from app.core.analysis_job_manager import AnalysisJobManager, analysis_job_manager
from app.core.batch_job_manager import batch_job_manager
from app.core.config import ANALYSIS_DIR, API_PREFIX, RESULTS_DIR, VALID_ALGORITHMS, VALID_IMAGE_TYPES
from app.schemas.analysis import (
    AnalysisBatchRequest,
    AnalysisRequest,
    AnalysisStatus,
    FitCurve,
    ModelMetric,
    T2StarPlotData,
    T2StarResults,
)
import math
from app.schemas.roi import ROICircle, ROIPixelSet, ROIPolygon
from app.services.parse_service import parse_service


# Estilos visuales por modelo (Plotly se encarga de renderizar)
_ESTILOS_MODELOS = {
    "Mono":           {"color": "#2ecc71", "dash": "solid",   "name": "Mono-exp LS"},
    "MLE-Mono":       {"color": "#1abc9c", "dash": "dashdot", "name": "Mono-exp MLE"},
    "3-Comp-CS":      {"color": "#e67e22", "dash": "solid",   "name": "3-Comp+CS LSQ"},
    "MLE-3-Comp-CS":  {"color": "#d35400", "dash": "dashdot", "name": "3-Comp+CS MLE"},
    # El 2-comp es la REFERENCIA del AICc: hasta ahora el modelo que el
    # criterio recomienda no existía en el gráfico — el veredicto era solo
    # texto. Azul para no confundirlo con la familia naranja del tricomp.
    "2-Comp-CS":      {"color": "#2980b9", "dash": "solid",   "name": "2-Comp+CS LSQ"},
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _extract_patient_id_from_folder(folder: str) -> str:
    if "_Paciente-" in folder:
        return folder.split("_Paciente-")[-1]
    return folder


# ── Validación de ruta ────────────────────────────────────────────────────────

def _validate_path_parts(
    date: str, folder: str, algorithm: str, image_type: str
) -> None:
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise ValueError(f"Formato de fecha inválido: {date}")
    if "/" in folder or "\\" in folder or ".." in folder:
        raise ValueError(f"Nombre de carpeta inválido: {folder}")
    if algorithm.lower() not in VALID_ALGORITHMS:
        raise ValueError(f"Algoritmo inválido: {algorithm}")
    if image_type.lower() not in VALID_IMAGE_TYPES:
        raise ValueError(f"Tipo de imagen inválido: {image_type}")


# ── Resolución de carpeta de imágenes ─────────────────────────────────────────

def resolve_image_folder(
    date: str,
    folder: str,
    algorithm: str,
    image_type: str,
    usar_alineadas: bool,
) -> Path:
    """
    Retorna la carpeta de imágenes a usar para el análisis.

    ⚠️ PRIORIZA NPY SOBRE PNG. Los PNG llevan aplicado el `echo_scale_factor`
    de la reconstrucción, que amplifica cada eco por `primer_eco_max/eco_max`
    para preservar contraste visual. Eso **aplana el decaimiento**, que es
    justo lo que mide la relaxometría: sobre sujeto real la ROI cortical decae
    3.9x en el PNG frente a 13.4x en el NPY crudo, y T2_pw sale 16.3 ms en vez
    de 6.4 ms.

    Orden de preferencia:
      1. numpy/complex_alineadas   ← crudo + alineado (lo mejor)
      2. numpy/complex             ← crudo sin alinear
      3. png/{tipo}_alineadas      ← alineado pero con el decaimiento aplanado
      4. png/{tipo}                ← ni alineado ni crudo

    Se prefiere `complex` a `magnitude` porque en reconstrucciones anteriores
    a la corrección el `magnitude` guardado LLEVA el factor por eco; el
    `complex` nunca lo llevó (se guarda con normalize_16bit=False).
    """
    raiz = Path(RESULTS_DIR) / date / folder / algorithm.lower()
    base_png = raiz / "png"
    base_npy = raiz / "numpy"

    def _con_ficheros(p: Path, patron: str) -> bool:
        return p.exists() and any(p.glob(patron))

    candidatos: List[Tuple[Path, str, str]] = []
    if usar_alineadas:
        candidatos.append((base_npy / "complex_alineadas", "*.npy", "NPY crudo alineado"))
    candidatos.append((base_npy / "complex", "*.npy", "NPY crudo SIN alinear"))
    if usar_alineadas:
        candidatos.append((base_png / f"{image_type.lower()}_alineadas", "*.png",
                           "PNG alineado (decaimiento aplanado)"))
    candidatos.append((base_png / image_type.lower(), "*.png",
                       "PNG (decaimiento aplanado)"))

    for ruta, patron, etiqueta in candidatos:
        if _con_ficheros(ruta, patron):
            if patron == "*.png":
                print(f"   ⚠️ Analizando sobre {etiqueta}: {ruta}")
                print(f"      El decaimiento está aplanado por echo_scale_factor. "
                      f"Reconstruir para generar numpy/ y volver a analizar.")
            else:
                print(f"   ✅ Analizando sobre {etiqueta}: {ruta}")
            return ruta

    # Nada encontrado: se devuelve la ruta PNG histórica para que el error
    # posterior sea el de siempre y no uno nuevo y confuso.
    return base_png / image_type.lower()


# ── Conversión de ROIs al formato de extraer_roi_rapido ───────────────────────

def _roi_to_cx_cy_r(roi) -> Tuple[Tuple[int, int], int, Optional[List[Tuple[int, int]]]]:
    """
    Devuelve (centro, radio, polígono).

    Para círculos: polígono=None.
    Para polígonos: (centro, radio) = círculo equivalente (centroide + radio máx)
    usado solo como fallback visual; los vértices completos se devuelven para
    que el pipeline pueda construir la máscara poligonal real.
    """
    if isinstance(roi, ROICircle):
        return (roi.cx, roi.cy), roi.r, None
    # ROIPolygon → además de círculo equivalente, conservar vértices
    pts = [(int(p[0]), int(p[1])) for p in roi.points]
    cx = int(sum(p[0] for p in pts) / len(pts))
    cy = int(sum(p[1] for p in pts) / len(pts))
    r  = max((int(math.hypot(p[0] - cx, p[1] - cy)) for p in pts), default=5)
    r  = max(r, 5)
    return (cx, cy), r, pts


def _parse_rois(rois) -> Tuple[
    Tuple[int, int],                           # pos_tejido
    int,                                       # radio_tejido
    Tuple[int, int],                           # pos_ruido
    int,                                       # radio_ruido
    Optional[Tuple[int, int]],                 # pos_medula
    int,                                       # radio_medula
    Optional[List[Tuple[int, int]]],           # poligono_tejido
    Optional[List[Tuple[int, int]]],           # poligono_ruido
    Optional[List[Tuple[int, int]]],           # poligono_medula
    Optional[List[Tuple[int, int]]],           # pixeles_tejido (modo decaimiento rápido)
]:
    by_name = {r.nombre: r for r in rois}
    tejido = by_name.get("TEJIDO")
    ruido  = by_name.get("RUIDO")
    medula = by_name.get("MEDULA")

    # TEJIDO: modo "píxeles dispersos" (selección por decaimiento rápido) tiene
    # prioridad; si no, círculo/polígono clásico.
    pixeles_tejido: Optional[List[Tuple[int, int]]] = None
    if isinstance(tejido, ROIPixelSet):
        pixeles_tejido = [(int(p[0]), int(p[1])) for p in tejido.pixels]
        pos_tejido, radio_tejido, poligono_tejido = (256, 256), 50, None  # no usados
    elif tejido:
        pos_tejido, radio_tejido, poligono_tejido = _roi_to_cx_cy_r(tejido)
    else:
        pos_tejido, radio_tejido, poligono_tejido = (256, 256), 50, None

    if ruido:
        pos_ruido, radio_ruido, poligono_ruido = _roi_to_cx_cy_r(ruido)
    else:
        pos_ruido, radio_ruido, poligono_ruido = (50, 50), 30, None

    if medula:
        pos_medula, radio_medula, poligono_medula = _roi_to_cx_cy_r(medula)
    else:
        pos_medula, radio_medula, poligono_medula = None, 30, None

    return (
        pos_tejido, radio_tejido,
        pos_ruido,  radio_ruido,
        pos_medula, radio_medula,
        poligono_tejido, poligono_ruido, poligono_medula,
        pixeles_tejido,
    )


# ── Extracción de resultados del analizador ──────────────────────────────────

def _safe_float(v: Any) -> Optional[float]:
    try:
        f = float(v)
        return f if np.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _safe_list(series) -> List[float]:
    try:
        return [_safe_float(x) or 0.0 for x in series.tolist()]
    except Exception:
        return []


def _extract_results(analizador: Any, n_imagenes: int) -> T2StarResults:
    """Extrae T2StarResults del objeto RelajacionTransversal retornado."""
    modelos = getattr(analizador, "resultados_modelos", {})
    df: Optional[pd.DataFrame] = getattr(analizador, "datos_originales", None)
    tipo: str = getattr(analizador, "tipo_tejido", "tejido") or "tejido"

    # ── Datos de señal del Excel ──────────────────────────────────────────────
    datos_te:       List[float] = _safe_list(df["TE"]) if df is not None and "TE" in df.columns else []
    datos_promedio: List[float] = _safe_list(df["Promedio"]) if df is not None and "Promedio" in df.columns else []
    datos_std_ruido: Optional[List[float]] = (
        _safe_list(df["STD Ruido"]) if df is not None and "STD Ruido" in df.columns else None
    )
    datos_medula: Optional[List[float]] = (
        _safe_list(df["Promedio Medula"]) if df is not None and "Promedio Medula" in df.columns else None
    )
    # M9: la media del fondo persiste para que el recálculo (rss) reproduzca
    # la estimación de N en vez de caer a Rician 1.
    datos_promedio_ruido: Optional[List[float]] = (
        _safe_list(df["Promedio Ruido"]) if df is not None and "Promedio Ruido" in df.columns else None
    )

    # ── Modelo mono-exponencial ───────────────────────────────────────────────
    mono = modelos.get("MLE-Mono") or modelos.get("Mono")
    t2_mono   = _safe_float(mono.get("T2"))   if mono else None
    r2_mono   = _safe_float(mono.get("R2"))   if mono else None
    rmse_mono = _safe_float(mono.get("RMSE")) if mono else None

    # ── Modelo tri-componente (sólo cortical) ─────────────────────────────────
    tc = None
    if tipo == "cortical":
        tc = modelos.get("MLE-3-Comp-CS") or modelos.get("3-Comp-CS")

    modelo_principal = "3-Comp-CS" if tc else "Mono"
    converged = bool((tc or mono or {}).get("converged", bool(tc or mono)))

    # ── Fiabilidad ────────────────────────────────────────────────────────────
    # Un ajuste puede "converger" con parámetros pegados a los límites; en ese
    # caso el valor devuelto es el límite, no una medida. Se propaga para que el
    # frontend pueda avisar en vez de mostrar un número con falsa autoridad.
    #
    # Las marcas se UNEN del LSQ y del MLE (en tejido cortical): el LSQ es
    # quien poda pools nulos por AICc y deja la fracción pegada al límite, y
    # el MLE —al que prefiere `tc`— puede no repetir esa marca al refinar.
    # Quedarse sólo con la del MLE era el resquicio por el que un pool
    # fantasma volvía a entrar sin aviso. Es la misma lección que
    # serie_monotona más abajo: una marca emitida por un estimador no se
    # deshace porque el otro no la repita.
    fuente_fiab = tc if tc else mono
    metodo = (fuente_fiab or {}).get("estimador") or (
        "MLE" if (tc and modelos.get("MLE-3-Comp-CS")) or (not tc and modelos.get("MLE-Mono")) else "LSQ")
    motivos = [f"{metodo} · {reason}" for reason in
               (fuente_fiab or {}).get("motivos_fiabilidad") or []]
    fiable_mle = fuente_fiab.get("fiable") if fuente_fiab else None
    params_en_tope = list(fuente_fiab.get("params_en_tope", [])) if fuente_fiab else []
    if tipo == "cortical":
        tc_lsq = modelos.get("3-Comp-CS")
        for reason in (tc_lsq or {}).get("motivos_fiabilidad") or []:
            if f"LSQ · {reason}" not in motivos:
                motivos.append(f"LSQ · {reason}")
        fiable_lsq = tc_lsq.get("fiable") if tc_lsq else None
        fiable = False if fiable_lsq is False else fiable_mle
        for t in (tc_lsq.get("params_en_tope", []) if tc_lsq else []):
            if t not in params_en_tope:
                params_en_tope.append(t)
    else:
        fiable = fiable_mle

    # ── ¿La serie es siquiera un decaimiento? ─────────────────────────────────
    # Distinto de los topes, y por eso hay que propagarlo aparte: un parámetro
    # en tope dice "el ajuste chocó con un límite"; esto dice "los DATOS no son
    # un decaimiento". Sin distinguirlos, la UI señala S_bw@min(0) —el síntoma—
    # cuando la causa es que la señal sube en los primeros ecos, y el usuario
    # no tiene forma de llegar a eso. Se calculaba desde b1c58ef y se quedaba
    # dentro del módulo científico.
    # Se lee del LSQ, NO de fuente_fiab. La monotonía es una propiedad de los
    # DATOS, no del ajuste que haya corrido, y sólo el LSQ la calcula: el MLE no
    # la lleva en su retorno. Como `tc` prefiere el MLE cuando existe, leerla de
    # ahí devolvía None y el aviso no llegaba nunca a la UI.
    fuente_decay = modelos.get("3-Comp-CS") or fuente_fiab
    serie_monotona = fuente_decay.get("serie_monotona") if fuente_decay else None
    aviso_decaimiento = (fuente_decay.get("aviso_decaimiento") or "") if fuente_decay else ""

    # ── Comparación 3-comp vs 2-comp por AICc ─────────────────────────────────
    bc = modelos.get("2-Comp-CS")
    cmp_ic = modelos.get("comparacion_ic") or {}
    delta_aicc = None
    if cmp_ic.get("delta"):
        # Positivo = el tricomponente sale peor que el de dos componentes
        d3 = cmp_ic["delta"].get("3-Comp-CS")
        d2 = cmp_ic["delta"].get("2-Comp-CS")
        if d3 is not None and d2 is not None:
            delta_aicc = float(d3 - d2)

    results = T2StarResults(
        motor_ajuste="Julia",
        # Tri-component
        estimador_tricomp=tc.get("estimador", "LS") if tc else None,
        sigma_ancla_us=tc.get("sigma_ancla_us") if tc else None,
        t2_bw_us=_safe_float(tc["T2_bw"]) if tc else None,
        t2_pw_us=_safe_float(tc["T2_pw"]) if tc else None,
        t2_bm_us=_safe_float(tc["T2_bm"]) if tc else None,
        fraccion_bw=_safe_float(tc["frac_bw"]) if tc else None,
        fraccion_pw=_safe_float(tc["frac_pw"]) if tc else None,
        fraccion_bm=_safe_float(tc["frac_bm"]) if tc else None,
        r2_tricomp=_safe_float(tc["R2"])   if tc else None,
        rmse_tricomp=_safe_float(tc["RMSE"]) if tc else None,
        # Mono
        t2_mono_us=t2_mono,
        r2_mono=r2_mono,
        rmse_mono=rmse_mono,
        # Signal data
        datos_te_us=datos_te,
        datos_promedio_tejido=datos_promedio,
        datos_std_ruido=datos_std_ruido,
        datos_promedio_medula=datos_medula,
        datos_promedio_ruido=datos_promedio_ruido,
        # 2-componentes (referencia)
        t2_w_us=_safe_float(bc["T2_w"]) if bc else None,
        t2_bm_2comp_us=_safe_float(bc["T2_bm"]) if bc else None,
        r2_bicomp=_safe_float(bc["R2"]) if bc else None,
        # Meta
        modelo_principal=modelo_principal,
        converged=converged,
        n_imagenes=n_imagenes,
        # Fiabilidad y comparación de modelos
        fiable=fiable,
        params_en_tope=params_en_tope,
        motivos_fiabilidad=motivos,
        # Poda por parsimonia en modo libre: el MLE hereda la lista del LSQ
        # (refina el modelo ADOPTADO), así que `tc` —que prefiere el MLE— ya
        # la trae cuando hubo poda.
        pool_podado=list(tc.get("pool_podado") or []) if tc else [],
        serie_monotona=serie_monotona,
        aviso_decaimiento=aviso_decaimiento,
        modelo_recomendado=cmp_ic.get("recomendado"),
        delta_aicc=delta_aicc,
        veredicto_modelos=cmp_ic.get("veredicto"),
        # Origen de T2_bm. Se lee del ajuste, no de la petición: lo que hay que
        # registrar es el supuesto con el que se ajustó DE VERDAD.
        origen_t2_bm=(tc.get("origen_t2_bm") if tc else None),
        t2_bm_ancla_us=_safe_float(tc.get("t2_bm_ancla_us")) if tc else None,
        t2_bm_congelado=(bool(tc.get("t2_bm_congelado"))
                         if tc and tc.get("t2_bm_congelado") is not None else None),
        # Los priors salen de `configuracion`, no del ajuste: se registran
        # aunque el tricomponente no llegue a correr (tejido no cortical, o
        # ajuste fallido). Saber con qué se INTENTÓ también es información.
        conjunto=getattr(analizador, "conjunto", None),
        priors_usados=getattr(analizador, "configuracion", {}).get("priors_usados"),
    )

    # ── Ancla de médula medida en la ROI del sujeto (modo roi_medula) ─────────
    # La transparencia del prior en una sola pasada: QUÉ modelo midió el ancla
    # (bi-comp con CS desde 2026-08-29, mono histórico como respaldo), el valor
    # MEDIDO antes del recorte fisiológico, y las compuertas que dispararon.
    # Sin esto, dos análisis con la misma ventana de T2_bm son indistinguibles:
    # uno la midió en el sujeto y el otro la heredó de un recorte.
    cfg_ancla = getattr(analizador, "configuracion", {}) or {}
    _res_bc = cfg_ancla.get("resultado_bicomp_medula") or {}
    avisos_ancla: List[str] = []
    if cfg_ancla.get("aviso_asignacion"):
        avisos_ancla.append(cfg_ancla["aviso_asignacion"])
    if cfg_ancla.get("t2_prior_recortado"):
        avisos_ancla.append("medido fuera del rango fisiológico — recortado")
    if cfg_ancla.get("t2_prior_bicomp_descartado_por_tope"):
        avisos_ancla.append("bi-comp descartado (parámetro en tope)")
    if cfg_ancla.get("t2_prior_bicomp_descartado_por_r2"):
        avisos_ancla.append("bi-comp descartado (R² insuficiente)")
    if cfg_ancla.get("modelo_prior_medula") == "mono":
        avisos_ancla.append("ancla legado: mono (sesgo por oscilación de grasa)")
    if cfg_ancla.get("congelar_ancla_fallback"):
        avisos_ancla.append("congelar solicitado NO disponible (bi-comp no "
                            "calificó) — corrió con ventana ±50 %")
    results.modelo_prior_medula = cfg_ancla.get("modelo_prior_medula")
    results.t2_medula_medido_us = _safe_float(cfg_ancla.get("t2_medula_medido"))
    results.r2_prior_medula = _safe_float(
        (_res_bc or {}).get("R2")
        if cfg_ancla.get("modelo_prior_medula") == "bi-comp"
        else (cfg_ancla.get("resultado_mle_medula") or {}).get("R2"))
    results.t2_w_medula_us = _safe_float(cfg_ancla.get("t2_w_medula_us"))
    results.fraccion_grasa_medula = _safe_float(cfg_ancla.get("fraccion_grasa_medula"))
    results.r2_bicomp_medula = _safe_float(_res_bc.get("R2"))
    results.aviso_prior_medula = "; ".join(avisos_ancla) or None
    return results


# ── Construcción de datos para gráfico Plotly (frontend) ─────────────────────

def _build_plot_data(analizador: Any, algoritmo: str = "") -> T2StarPlotData:
    """
    Extrae los datos del analizador y los serializa a T2StarPlotData listo para
    renderizar en Plotly desde el frontend. Esto reemplaza la generación de PNG
    matplotlib — todo lo que estaba en el gráfico ahora viaja como JSON.
    """
    df: Optional[pd.DataFrame] = getattr(analizador, "datos_originales", None)
    if df is None or df.empty:
        return T2StarPlotData()

    df = df.sort_values("TE")
    te_arr = df["TE"].astype(float).to_numpy()
    m_arr  = df["Promedio"].astype(float).to_numpy()

    # STD intra-ROI para barras de error
    if "Desviación Estándar" in df.columns:
        std_arr = df["Desviación Estándar"].astype(float).to_numpy()
    elif "STD Tejido" in df.columns:
        std_arr = df["STD Tejido"].astype(float).to_numpy()
    else:
        std_arr = np.zeros_like(m_arr)

    snr_arr = df["SNR"].astype(float).to_numpy() if "SNR" in df.columns else np.array([])

    # Marrow (eje Y derecho)
    marrow_signal: Optional[List[float]] = None
    if "Promedio Medula" in df.columns:
        marrow_arr = df["Promedio Medula"].astype(float).to_numpy()
        if float(np.mean(marrow_arr)) > 0:
            marrow_signal = [float(v) for v in marrow_arr]

    # σ del ruido: la MISMA estimación que usa el ajuste. Antes acá se ponía el
    # STD crudo del fondo — ×1.53 más chico que la σ gaussiana en Rician puro,
    # y encima aplastado por la interpolación de la alineación — mientras el
    # ajuste usaba la corregida de estimar_ruido_desde_fondo(): lo mostrado y
    # lo usado no coincidían (runbook §E, 2026-08-14).
    sigma: Optional[float] = None
    n_coils_ef: Optional[float] = None
    if "STD Ruido" in df.columns:
        std_fondo = float(df["STD Ruido"].mean())
        med_fondo = (
            float(df["Promedio Ruido"].mean()) if "Promedio Ruido" in df.columns else None
        )
        if med_fondo is not None and std_fondo > 0:
            # Política de N idéntica a la del ajuste (utils_relajacion): cs/sense
            # combinan canales linealmente → N=1 por física; el TV del CS aplana
            # el fondo y el estimador confundiría eso con grados de libertad
            # extra. Sólo rss deja que el fondo determine N.
            n_fijo = 1.0 if (algoritmo or "").strip().lower() in ("cs", "sense", "control", "m1", "m2", "m3", "m4", "w4d", "uniform", "weighted", "fisher") else None
            try:
                sigma, n_coils_ef = estimar_ruido_desde_fondo(med_fondo, std_fondo, n_forzado=n_fijo)
            except Exception:
                sigma = std_fondo / math.sqrt(2.0 - math.pi / 2.0)
                n_coils_ef = 1.0
        elif std_fondo > 0:
            # Sin media del fondo no se puede despejar N: Rician N=1 con la
            # corrección de Rayleigh — el mismo respaldo que usa el ajuste.
            sigma = std_fondo / math.sqrt(2.0 - math.pi / 2.0)
            n_coils_ef = 1.0

    # Piso de ruido: E[magnitud] con señal nula de una chi con 2N gdl,
    # σ·√2·g(N) con g(N)=Γ(N+½)/Γ(N). Para N=1 (Rician) da σ√(π/2); para N>1
    # (combinación tipo RSS) queda más alto — antes el piso dibujado asumía
    # N=1 siempre.
    noise_floor: Optional[float] = None
    if sigma is not None and n_coils_ef is not None:
        g_n = math.exp(math.lgamma(n_coils_ef + 0.5) - math.lgamma(n_coils_ef))
        noise_floor = float(sigma * math.sqrt(2.0) * g_n)

    # TE denso para curvas de ajuste suaves
    te_fit_arr = np.linspace(te_arr.min() * 0.95, te_arr.max() * 1.10, 400)

    fits: List[FitCurve] = []
    metrics: List[ModelMetric] = []

    modelos = getattr(analizador, "resultados_modelos", {}) or {}
    mostrar_mle = bool(getattr(analizador, "mostrar_mle", True))
    es_cortical = getattr(analizador, "tipo_tejido", None) == "cortical"

    for nombre, res in modelos.items():
        if not res or not res.get("converged"):
            continue
        if es_cortical and nombre in ("Mono", "MLE-Mono"):
            continue
        if not mostrar_mle and "MLE" in nombre:
            continue

        estilo = _ESTILOS_MODELOS.get(nombre)
        if not estilo:
            continue

        if nombre in ("Mono", "MLE-Mono"):
            y = modelo_sqrt_ruido(te_fit_arr, res["S0"], res["T2"], res["sigma"])
            fits.append(FitCurve(
                name=estilo["name"],
                color=estilo["color"],
                dash=estilo["dash"],
                axis="main",
                y=[float(v) for v in y],
            ))
            metrics.append(ModelMetric(
                name=estilo["name"],
                t2_us=_safe_float(res.get("T2")),
                t2_std_us=_safe_float(res.get("T2_std")),
                r2=_safe_float(res.get("R2")),
                rmse=_safe_float(res.get("RMSE")),
                color=estilo["color"],
            ))

        elif nombre in ("3-Comp-CS", "MLE-3-Comp-CS"):
            # Etiqueta con la RECONSTRUCCIÓN real de los datos. El nombre viejo
            # "3-Comp+CS" decía chemical shift (el modelo), pero se leía como
            # compressed sensing aunque el análisis fuera SENSE — dos cosas
            # distintas. El ajuste sigue siendo el mismo (3 pools + chemical
            # shift); lo que nombra la etiqueta es de dónde vienen los datos.
            # El frontend matchea estas métricas por patrón (optimizador +
            # sub-etiqueta), no por nombre exacto, para tolerar ambos formatos.
            recon = (algoritmo or "").strip().upper()
            nombre_modelo = estilo["name"].replace("+CS", f"+{recon}") if recon else estilo["name"]
            if res.get("estimador") == "MAP":
                nombre_modelo = nombre_modelo.replace("MLE", "MAP")
            delta_f = ((getattr(analizador, "configuracion", None) or {}).get("priors_usados") or {}).get("delta_f_hz", 82.0)
            water = (res["S_bw"] * np.exp(-te_fit_arr / res["T2_bw"])
                     + res["S_pw"] * np.exp(-te_fit_arr / res["T2_pw"]))
            bm_mag = res["S_bm"] * np.exp(-te_fit_arr / res["T2_bm"])
            phase = 2.0 * np.pi * delta_f * (te_fit_arr / 1e6)
            real_part = water + bm_mag * np.cos(phase)
            imag_part = bm_mag * np.sin(phase)
            signal_ideal = np.sqrt(real_part**2 + imag_part**2)

            # La MISMA media de magnitud que usó el ajuste, para LOS DOS
            # optimizadores: Rician con N=1, chi no central si el fondo delata
            # combinación tipo RSS. Antes sólo la curva del MLE llevaba la
            # corrección y la del LSQ se dibujaba como esqueleto determinista
            # (→ 0 en la cola): mismas señales ajustadas, dibujos no
            # comparables — la del LSQ cruzaba por DEBAJO del piso de ruido
            # ya dibujado, como si ignorara el ruido que su propio costo
            # corrige. Aterrizar SOBRE el piso significa «sin señal», no
            # «el ruido es señal».
            if sigma is not None:
                y = (
                    media_magnitud(signal_ideal, sigma, n_coils_ef or 1.0)
                    if (n_coils_ef or 1.0) >= 1.5
                    else rician_mean(signal_ideal, sigma)
                )
            else:
                y = signal_ideal

            fits.append(FitCurve(
                name=nombre_modelo,
                color=estilo["color"],
                dash=estilo["dash"],
                axis="main",
                y=[float(v) for v in y],
            ))

            # Tres métricas: short / long / BM. `amplitud` (S_i en TE=0) viaja
            # para que el índice de porosidad se calcule DIRECTO desde las
            # intensidades del ajuste — ver el comentario en ModelMetric.
            for sub_label, t2_key, std_key, frac_key, s_key in (
                ("Short", "T2_bw", "T2_bw_std", "frac_bw", "S_bw"),
                ("Long",  "T2_pw", "T2_pw_std", "frac_pw", "S_pw"),
                ("BM",    "T2_bm", "T2_bm_std", "frac_bm", "S_bm"),
            ):
                metrics.append(ModelMetric(
                    name=f"{nombre_modelo} — {sub_label}",
                    t2_us=_safe_float(res.get(t2_key)),
                    t2_std_us=_safe_float(res.get(std_key)),
                    fraccion_pct=_safe_float(res.get(frac_key)),
                    amplitud=_safe_float(res.get(s_key)),
                    r2=_safe_float(res.get("R2")),
                    rmse=_safe_float(res.get("RMSE")),
                    color=estilo["color"],
                    # Slot BM congelado en el ancla: su T2* es la medida del
                    # bi-comp aunque aquí no lleve señal (fracción 0).
                    t2_congelado=bool(res.get("t2_bm_congelado")) if sub_label == "BM" else None,
                    extra={"NLL": float(res["nll"])} if "nll" in res and res.get("nll") is not None else {},
                ))

        elif nombre == "2-Comp-CS":
            # La referencia del AICc sobre la ROI cortical — no confundir con
            # el bi-comp de la ROI de médula (eje derecho, abajo): éste ajusta
            # los MISMOS datos que el 3-comp. Hasta ahora el modelo que el
            # criterio de información recomienda no existía en el gráfico: el
            # veredicto era sólo texto. Misma media de magnitud que el resto
            # para que las curvas sean comparables entre sí.
            recon = (algoritmo or "").strip().upper()
            nombre_modelo = estilo["name"].replace("+CS", f"+{recon}") if recon else estilo["name"]
            delta_f = ((getattr(analizador, "configuracion", None) or {}).get("priors_usados") or {}).get("delta_f_hz", 82.0)
            agua = res["S_w"] * np.exp(-te_fit_arr / res["T2_w"])
            bm_mag = res["S_bm"] * np.exp(-te_fit_arr / res["T2_bm"])
            phase = 2.0 * np.pi * delta_f * (te_fit_arr / 1e6)
            real_part = agua + bm_mag * np.cos(phase)
            imag_part = bm_mag * np.sin(phase)
            signal_ideal = np.sqrt(real_part**2 + imag_part**2)
            if sigma is not None:
                y = (media_magnitud(signal_ideal, sigma, n_coils_ef or 1.0)
                     if (n_coils_ef or 1.0) >= 1.5
                     else rician_mean(signal_ideal, sigma))
            else:
                y = signal_ideal
            fits.append(FitCurve(
                name=nombre_modelo,
                color=estilo["color"],
                dash=estilo["dash"],
                axis="main",
                y=[float(v) for v in y],
            ))

            # Fracciones sobre el TOTAL del 2-comp (S_i/(S_w+S_bm)·100): los
            # dos pools comparten denominador — a diferencia del tricomp, donde
            # Short/Long son % de la señal de agua y BM del total.
            _tot2 = float(res["S_w"]) + float(res["S_bm"])
            frac_w = 100.0 * float(res["S_w"]) / _tot2 if _tot2 > 0 else None
            frac_bm_2c = (100.0 - frac_w) if frac_w is not None else None
            for sub_label, t2_key, s_key, frac in (
                ("Water", "T2_w", "S_w", frac_w),
                ("BM",    "T2_bm", "S_bm", frac_bm_2c),
            ):
                metrics.append(ModelMetric(
                    name=f"{nombre_modelo} — {sub_label}",
                    t2_us=_safe_float(res.get(t2_key)),
                    fraccion_pct=_safe_float(frac),
                    amplitud=_safe_float(res.get(s_key)),
                    r2=_safe_float(res.get("R2")),
                    rmse=_safe_float(res.get("RMSE")),
                    color=estilo["color"],
                ))

    # Curva MLE Mono Rician del marrow (eje Y derecho)
    res_mle_medula = getattr(analizador, "configuracion", {}).get("resultado_mle_medula") if hasattr(analizador, "configuracion") else None
    if res_mle_medula and res_mle_medula.get("converged") and marrow_signal is not None:
        y_marrow = rician_mean(
            res_mle_medula["S0"] * np.exp(-te_fit_arr / res_mle_medula["T2"]),
            res_mle_medula["sigma"],
        )
        fits.append(FitCurve(
            name="Marrow MONO Fit",
            color="#ff8f00",
            dash="solid",
            axis="twin",
            y=[float(v) for v in y_marrow],
        ))
        metrics.append(ModelMetric(
            name="Marrow Prior",
            t2_us=_safe_float(res_mle_medula.get("T2")),
            t2_std_us=_safe_float(res_mle_medula.get("T2_std")),
            r2=_safe_float(res_mle_medula.get("R2")),
            rmse=_safe_float(res_mle_medula.get("RMSE")),
            color="#ff8f00",
        ))

    # Curva bi-componente de la médula (ancla desde 2026-08-29): |agua +
    # grasa·e^(j2πΔfTE)| evaluada con la MISMA media de magnitud que usó el
    # ajuste. Al lado del mono, el sesgo del ancla viejo queda a la vista:
    # el mono no puede seguir las ondulaciones, el bi-comp sí.
    res_bc = getattr(analizador, "configuracion", {}).get("resultado_bicomp_medula") if hasattr(analizador, "configuracion") else None
    if (res_bc and res_bc.get("converged") and res_bc.get("fiable")
            and marrow_signal is not None):
        delta_f_bc = ((getattr(analizador, "configuracion", None) or {}).get("priors_usados") or {}).get("delta_f_hz", 82.0)
        agua_bc = res_bc["S_w"] * np.exp(-te_fit_arr / res_bc["T2_w"])
        bm_bc = res_bc["S_bm"] * np.exp(-te_fit_arr / res_bc["T2_bm"])
        fase_bc = 2.0 * np.pi * delta_f_bc * (te_fit_arr / 1e6)
        nu_bc = np.sqrt((agua_bc + bm_bc * np.cos(fase_bc))**2
                        + (bm_bc * np.sin(fase_bc))**2)
        if sigma is not None:
            y_bc = (media_magnitud(nu_bc, sigma, n_coils_ef or 1.0)
                    if (n_coils_ef or 1.0) >= 1.5
                    else rician_mean(nu_bc, sigma))
        else:
            y_bc = nu_bc
        fits.append(FitCurve(
            name="Marrow BI-Comp Fit",
            color="#9c27b0",
            dash="solid",
            axis="twin",
            y=[float(v) for v in y_bc],
        ))
        _s_w_bc = float(res_bc.get("S_w") or 0.0)
        _s_bm_bc = float(res_bc.get("S_bm") or 0.0)
        _frac_grasa = (100.0 * _s_bm_bc / (_s_w_bc + _s_bm_bc)) \
            if (_s_w_bc + _s_bm_bc) > 0 else None
        metrics.append(ModelMetric(
            name="Marrow Prior Bi-Comp",
            t2_us=_safe_float(res_bc.get("T2_bm")),
            fraccion_pct=_safe_float(_frac_grasa),
            amplitud=_safe_float(res_bc.get("S_bm")),
            r2=_safe_float(res_bc.get("R2")),
            rmse=_safe_float(res_bc.get("RMSE")),
            color="#9c27b0",
            extra={"T2_w_us": _safe_float(res_bc.get("T2_w")) or 0.0,
                   "S_w": _safe_float(_s_w_bc)},
        ))

    # Veredicto AICc y poda, espejo de T2StarResults: con esto el GRÁFICO
    # puede marcar la curva recomendada (★) y las cards distinguir la poda por
    # parsimonia del pool vacío genérico, sin que el componente tenga que
    # recibir además el objeto `results`.
    cmp_ic_plot = modelos.get("comparacion_ic") or {}
    tc_plot = modelos.get("MLE-3-Comp-CS") or modelos.get("3-Comp-CS") or {}
    return T2StarPlotData(
        te_us=[float(v) for v in te_arr],
        te_fit_us=[float(v) for v in te_fit_arr],
        signal_tejido=[float(v) for v in m_arr],
        signal_std=[float(v) for v in std_arr],
        snr_db=[float(v) for v in snr_arr],
        marrow_signal=marrow_signal,
        sigma_ruido=sigma,
        noise_floor=noise_floor,
        n_coils_efectivo=n_coils_ef,
        fits=fits,
        metrics=metrics,
        tipo_tejido=getattr(analizador, "tipo_tejido", "") or "",
        modelo_recomendado=cmp_ic_plot.get("recomendado"),
        pool_podado=list(tc_plot.get("pool_podado") or []),
    )


# ── Tarea de fondo: pipeline completo ─────────────────────────────────────────

def run_analysis(
    job_id: str,
    request: AnalysisRequest,
    manager: AnalysisJobManager = analysis_job_manager,
    batch_id: Optional[str] = None,
    batch_total: Optional[int] = None,
    roi_indice: Optional[int] = None,
    etiqueta_roi: Optional[str] = None,
    field_rois=None,
) -> None:
    """
    Ejecuta el pipeline completo ROI+T2* como BackgroundTask de FastAPI.

    El análisis corre en el proceso uvicorn. Para producción con alta concurrencia
    se recomienda mover a un worker separado (Celery / proceso). Para uso clínico
    single-user es suficiente.

    `batch_id`/`batch_total`/`roi_indice`/`etiqueta_roi` son SOLO de trazabilidad
    al persistir (lote multi-recon × multi-sección): no cambian nada del ajuste.
    Sin ellos, el documento Parse queda idéntico al de un análisis single.
    """
    manager.mark_running(job_id)

    # Directorio temporal exclusivo para este job
    tmp_dir = Path(tempfile.gettempdir()) / job_id
    tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        _validate_path_parts(
            request.date, request.folder, request.algorithm, request.image_type
        )

        # 0. Parsear ROIs primero. El modo "píxeles" del TEJIDO NO fuerza la
        #    alineación: comparte con la ROI clásica la misma regla de espacio
        #    (alineadas sólo si se pidieron Y existen; si no, crudas). La
        #    alineación no es obligatoria — si el paciente no se movió, evitarla
        #    no manipula la imagen (menos sesgo en el ajuste de relajación).
        #    pixel-analysis (mapas-t2) resolvió el espacio con idéntico criterio y
        #    el mismo flag, así que la máscara y la señal salen del MISMO espacio.
        (pos_tejido, radio_tejido,
         pos_ruido, radio_ruido,
         pos_medula, radio_medula,
         poligono_tejido, poligono_ruido, poligono_medula,
         pixeles_tejido) = _parse_rois(request.rois)

        usar_alineadas = request.usar_alineadas

        if usar_alineadas:
            from app.services.alignment_service import ensure_alignment, get_original_folder
            key=(request.date,request.folder,request.algorithm,request.image_type)
            if get_original_folder(*key).is_dir():
                ensure_alignment(*key)
        # 1. Resolver carpeta de imágenes
        carpeta = resolve_image_folder(
            request.date, request.folder, request.algorithm,
            request.image_type, usar_alineadas,
        )
        if not carpeta.exists():
            raise FileNotFoundError(f"Carpeta de imágenes no encontrada: {carpeta}")
        # resolve_image_folder prioriza NPY sobre PNG, así que la carpeta puede
        # ser numpy/complex[_alineadas] (*.npy) o png/{tipo}[_alineadas] (*.png).
        # ExtractorROI.cargar_imagenes() admite ambos: aquí sólo se cuenta.
        imagenes = list(carpeta.glob("*.npy")) or list(carpeta.glob("*.png"))
        if not imagenes:
            raise ValueError(f"No hay imágenes (.npy ni .png) en: {carpeta}")

        # Reflejar el espacio EFECTIVO: resolve_image_folder cae a crudas si se
        # pidieron alineadas pero no existen. Persistir el valor real hace que el
        # historial y la advertencia de la UI sean veraces (no "alineado" cuando
        # en realidad se usaron crudas).
        request.usar_alineadas = carpeta.name.endswith("_alineadas")

        # Contraparte SIN alinear para la ROI de RUIDO. La interpolación de la
        # alineación aplasta el STD del fondo (×0.5 medido, runbook §E) y con él
        # la σ del ajuste; el fondo no se mueve con el registro, así que el
        # ruido se mide sobre las imágenes crudas mientras el tejido sigue en
        # las alineadas. Si la contraparte no existe, se sigue como antes.
        carpeta_ruido: Optional[str] = None
        if carpeta.name.endswith("_alineadas"):
            candidata = carpeta.parent / carpeta.name[: -len("_alineadas")]
            if candidata.exists():
                carpeta_ruido = str(candidata)
                logger.info("ROI de ruido sobre imágenes sin alinear: %s", candidata)

        # 2. Directorio de salida persistente para este análisis
        out_dir = Path(ANALYSIS_DIR) / job_id
        out_dir.mkdir(parents=True, exist_ok=True)

        # Ruta Excel temporal (se copiará a out_dir al final)
        tmp_excel = tmp_dir / "datos_roi.xlsx"

        # 4. Extraer ROI usando ExtractorROI directamente
        #    (para capturar raw_rows sin modificar el módulo científico)
        config_roi = ConfiguracionROI(
            radio_tejido=radio_tejido,
            radio_ruido=radio_ruido,
            radio_medula=radio_medula,
            posicion_tejido=pos_tejido,
            posicion_ruido=pos_ruido,
            posicion_medula=pos_medula,
            tipo_tejido=request.tipo_tejido,
            poligono_tejido=poligono_tejido,
            poligono_ruido=poligono_ruido,
            poligono_medula=poligono_medula,
            pixeles_tejido=pixeles_tejido,
        )
        extractor = ExtractorROI(str(carpeta), config_roi, carpeta_ruido=carpeta_ruido)
        extractor.reference_rois = [r for r in request.rois if r.nombre in ("MEDULA","RUIDO")]
        archivo_excel = extractor.ejecutar_pipeline_completo(
            str(tmp_excel), mostrar_preview=True
        )
        if field_rois and request.engine and request.engine.use_fieldmap:
            tissue,med=extractor.analysis_masks
            support=tissue.copy()
            for roi in field_rois:
                if roi.tipo=="pixeles":
                    support |= extractor.crear_mascara_pixeles(tissue.shape,roi.pixels)
                elif roi.tipo=="circulo":
                    support |= extractor.crear_mascara_circular(tissue.shape,(roi.cx,roi.cy),roi.r)
                else:
                    support |= extractor.crear_mascara_poligonal(tissue.shape,roi.points)
            extractor.field_support=support
        raw_rows: list = list(extractor.resultados)  # una entrada por imagen/TE

        # Copiar preview de ROIs a /analysis/{job_id}/preview_rois.jpg
        preview_jpegs = sorted(carpeta.glob("preview_rois_*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
        preview_roi_url: Optional[str] = None
        if preview_jpegs:
            shutil.copy2(str(preview_jpegs[0]), str(out_dir / "preview_rois.jpg"))
            preview_roi_url = f"{API_PREFIX}/analysis/{job_id}/preview-roi"
            logger.info("Preview ROIs copiado a %s/preview_rois.jpg", job_id)

        # 5. Análisis T2* (sin generar PNG matplotlib — frontend renderiza Plotly)
        # El origen de T2_bm viaja por `configuracion_personalizada`, que es el
        # canal que el módulo científico ya tenía para los supuestos del ajuste.
        # En modo `fijo` T2_bm se congela y la ROI de médula no interviene en el
        # prior, aunque se haya dibujado.
        from app.services.unified import anchor_signal
        analizador = analizar_t2_rapido(
            archivo_datos=str(archivo_excel),
            tipo_tejido=request.tipo_tejido,
            configuracion_personalizada={
                "fase_ancla": anchor_signal(request, carpeta, extractor),
                "origen_t2_bm": request.origen_t2_bm,
                "congelar_ancla_medida": request.congelar_ancla_medida,
                "t2_bm_fijo_us": request.t2_bm_fijo_us,
                "t2_bw_pw_split_us": request.t2_bw_pw_split_us,
                "delta_f_hz": request.delta_f_hz,
                # ── Priors extendidos (2026-08-15): ex-bounds hardcodeados ──
                "t2_bw_suelo_us": request.t2_bw_suelo_us,
                "t2_pw_techo_factor": request.t2_pw_techo_factor,
                "ajuste_conjunto": request.ajuste_conjunto,
                "media_roi": request.media_roi,
                "sigma_prior_bm_relativa": request.sigma_prior_bm_relativa,
                "ventana_prior_relativa": request.ventana_prior_relativa,
                "t2_bm_rango_fisiologico_us": request.t2_bm_rango_fisiologico_us,
                "t2_mono_factor_techo": request.t2_mono_factor_techo,
                "t2_mono_factor_suelo": request.t2_mono_factor_suelo,
                "t2_mono_techo_absoluto_us": request.t2_mono_techo_absoluto_us,
                # ── P6: tope explícito del pool largo + rango de edición ──
                "t2_pw_techo_us": request.t2_pw_techo_us,
                "t2_bw_pw_split_rango_edicion_us": request.t2_bw_pw_split_rango_edicion_us,
                # ── P7: modo de bandas libres + rango único ──
                "modo_bandas_t2": request.modo_bandas_t2,
                "t2_libre_suelo_us": request.t2_libre_suelo_us,
                "t2_libre_techo_us": request.t2_libre_techo_us,
                # Para la política de N del ruido: cs/sense combinan canales
                # LINEALMENTE → N=1 por física; sólo rss deja que el fondo
                # determine N. Ver estimar_ruido_desde_fondo(n_forzado=...).
                "algoritmo": request.algorithm,
            },
            guardar_figura=False,
            mostrar_mle=request.usar_mle_rician,
        )

        # 6. Copiar Excel a /analysis/{job_id}/datos_roi.xlsx (persistente)
        excel_dst = out_dir / "datos_roi.xlsx"
        if Path(archivo_excel).exists():
            shutil.copy2(str(archivo_excel), str(excel_dst))

        # 7. Extraer resultados del analizador
        results = _extract_results(analizador, n_imagenes=len(imagenes))

        if getattr(request, "engine", None):
            from app.services.unified import fit_analysis
            results.unified = fit_analysis(request, carpeta, extractor)
            sector = results.unified["sectors"][0]
            if not sector["frequency_ok"] or not sector["stable"]:
                results.fiable = False
                results.motivos_fiabilidad.append(
                    "T2* de poro sensible a la frecuencia de grasa o control sin convergencia/interior."
                    if not sector["frequency_ok"] else
                    "El ajuste complejo no supera los controles de estabilidad e incertidumbre."
                )

        # 8. Construir datos JSON para Plotly (frontend). El algoritmo viaja para
        #    que las etiquetas de los modelos nombren la reconstrucción real
        #    (3-Comp+SENSE / 3-Comp+CS / 3-Comp+RSS), no un "CS" ambiguo.
        plot_data = _build_plot_data(analizador, algoritmo=request.algorithm)

        # 9. Persistir resumen en Parse AnalisisT2Star
        #    plot_data se incluye como JSON string (plot_data_json) para que el
        #    historial pueda re-renderizar el gráfico Plotly sin re-ejecutar el ajuste.
        parse_object_id = parse_service.save_analysis(
            request=request,
            results=results,
            analysis_id=job_id,
            plot_url=None,  # Sin PNG ya — el gráfico vive en plot_data (JSON)
            plot_data=plot_data,
            batch_id=batch_id,
            batch_total=batch_total,
            roi_indice=roi_indice,
            etiqueta_roi=etiqueta_roi,
        )

        # 10. Persistir datos ROI completos en Parse DatosROI (una fila por TE)
        from datetime import datetime as _dt
        from app.core.config import TIMEZONE
        ts = _dt.now(tz=TIMEZONE).isoformat()
        parse_service.save_roi_data_bulk(
            analysis_id=job_id,
            paciente_id=_extract_patient_id_from_folder(request.folder),
            timestamp=ts,
            request=request,
            raw_rows=raw_rows,
        )

        manager.mark_completed(
            job_id,
            results=results,
            plot_data=plot_data,
            parse_object_id=parse_object_id,
            preview_roi_url=preview_roi_url,
        )

    except Exception as exc:
        manager.mark_failed(job_id, error=str(exc))

    finally:
        # 8. Limpiar directorio temporal
        shutil.rmtree(str(tmp_dir), ignore_errors=True)


def run_analysis_batch(
    batch_id: str,
    base: AnalysisBatchRequest,
    children: Dict[Tuple[str, int], str],
    manager: AnalysisJobManager = analysis_job_manager,
    total_children: Optional[int] = None,
) -> None:
    """
    Ejecuta SECUENCIALMENTE un análisis por (recon × sección cortical) — Etapa
    M3 del runbook automatizacion-analisis-t2.md.

    `children` mapea (algorithm, roi_indice) → analysis_id en el orden pedido
    (ROI-externo: la sección 1 en todas las recons, luego la 2…). Cada hijo es
    un `run_analysis` tal cual el single — mismo pipeline, mismo Parse, mismo
    job del analysis_job_manager — con un request clonado de la base donde las
    ROIs son las compartidas (RUIDO[, MEDULA]) + SU sección como único TEJIDO:
    `_parse_rois` resuelve por nombre y varios TEJIDO en un mismo request
    dejarían ver sólo el último. `run_analysis` traga sus propias excepciones
    (marca el hijo FAILED y no raisea), así que un hijo caído NO corta el lote;
    el try de abajo cubre un fallo tan temprano que ni eso alcanzó.

    Secuencial a propósito: differential_evolution es costoso y el contenedor
    es un solo proceso uvicorn — N hijos en paralelo competirían por la CPU sin
    ganar nada verificable.
    """
    modo_mapa = base.pixeles_por_recon is not None
    comunes = [r for r in base.rois if r.nombre != "TEJIDO"]
    secciones = (
        None if modo_mapa
        else (base.rois_tejido or [r for r in base.rois if r.nombre == "TEJIDO"])
    )
    etiquetas = (
        ["Mapa T2"] if modo_mapa
        else (base.etiquetas_tejido or [
            f"ROI {i + 1}" for i in range(len(secciones or []))
        ])
    )
    dump = base.model_dump(
        exclude={"algorithms", "rois", "rois_tejido", "etiquetas_tejido",
                 "sitios_tejido", "sitio_anatomico", "pixeles_por_recon"}
    )

    batch_total = total_children or len(children)
    for (algorithm, roi_indice), child_id in children.items():
        if modo_mapa:
            # Mapa T2 multi-recon: cada hijo mide SU set (píxeles del mapa de
            # ESA recon — nunca compartidos).
            rois_hijo = comunes + [base.pixeles_por_recon[algorithm]]
        else:
            rois_hijo = comunes + [secciones[roi_indice]]
        # Sitio del análisis (M7-A): sección → análisis → registro (en Parse).
        sitio_seccion = (
            base.sitios_tejido[roi_indice]
            if not modo_mapa and base.sitios_tejido and base.sitios_tejido[roi_indice]
            else base.sitio_anatomico
        )
        request = AnalysisRequest(
            **dump,
            algorithm=algorithm,
            rois=[r.model_dump() for r in rois_hijo],
            sitio_anatomico=sitio_seccion,
        )
        try:
            batch_job_manager.mark_child_running(batch_id, algorithm, roi_indice)
            run_analysis(
                job_id=child_id,
                request=request,
                manager=manager,
                batch_id=batch_id,
                batch_total=batch_total,
                roi_indice=roi_indice,
                etiqueta_roi=etiquetas[roi_indice],
                **({"field_rois":secciones} if base.engine and base.engine.use_fieldmap and secciones else {}),
            )
        except Exception as exc:            # defensivo: run_analysis ya no raisea
            manager.mark_failed(child_id, error=str(exc))
        finally:
            job = manager.get(child_id)
            status = job.status if job is not None else AnalysisStatus.FAILED
            error = job.error if job is not None else "job hijo desapareció del manager"
            batch_job_manager.update_child(
                batch_id, algorithm, roi_indice, status, error
            )
