"""
M9 — Recálculo de análisis desde las series extraídas (sin re-dibujar ROIs).

POR QUÉ EXISTE
--------------
Cambiar el código del ajuste (P7/P7-bis) o los priors deja el historial viejo
con los números con los que salió. Re-correr un análisis exigía re-seleccionar
las ROIs imagen por imagen: lento y no reproducible — la ROI nueva nunca es
bit a bit la original.

Pero el documento del análisis YA guarda las series que el ajuste consume
(`datos_te_us`, `datos_promedio_tejido`, `datos_std_ruido`,
`datos_promedio_medula` — y desde M9-a, `datos_promedio_ruido`). Recalcular
es re-alimentar el MISMO `analizar_modelos` de producción con esas series y
escribir un documento NUEVO que copia la identidad del original.

QUÉ SE SACRIFICA Y QUÉ NO
-------------------------
- La desviación intra-ROI no viaja en el doc: se lee en
  `utils_relajacion.py:901` y no vuelve a usarse — ceros es EXACTO.
- La media del fondo tampoco (hasta M9-a): para cs/sense es inmaterial (el
  pipeline fuerza N=1 por física) pero para rss el original estimó chi-N del
  fondo. Esos recálculos caen a Rician N=1 y se AVISA — nunca silencioso.
- El origen del prior de médula (fijo / roi_medula) se conserva del original:
  el uso principal es cambiar los otros priors (o el modo de bandas). Cambiar
  el modo fijo↔ROI queda fuera del recálculo; para eso, análisis nuevo.
"""

from __future__ import annotations

import logging
import secrets
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from app.services import extraction_service, test_modelo_service

# extraction_service inserta src/ en sys.path al importarse (los módulos
# científicos viven fuera del paquete app); con eso ya se puede validar contra
# los MISMOS rangos que el análisis, antes de gastar un solo ciclo de ajuste.
from priors import priors_efectivos  # noqa: E402

logger = logging.getLogger(__name__)


def validar_priors(priors: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Valida los priors del recálculo con los rangos del análisis (422 corto)."""
    try:
        return priors_efectivos(priors or {})
    except ValueError as exc:
        raise ValueError(f"Priors del recálculo inválidos: {exc}") from exc


#: Campos que definen QUIÉN es el análisis: se copian tal cual del original.
#: El recálculo es el mismo hueso, la misma ROI, la misma recon — sólo cambian
#: los supuestos del ajuste y sus salidas.
CAMPOS_IDENTIDAD = (
    "paciente_id",
    "fecha_reconstruccion",
    "carpeta_reconstruccion",
    "algoritmo",
    "fase_m2",
    "tipo_tejido",
    "usar_alineadas",
    "usar_mle_rician",
    "roi_tejido",
    "roi_ruido",
    "roi_medula",
    "modo_tejido",
    "seleccion_percentil",
    "seleccion_umbral_t2_us",
    "seleccion_n_pixeles",
    "seleccion_source_id",
    "seleccion_origen",
    "sitio_anatomico",
    "sitio_anatomico_origen",
    "plot_url",
    "roi_indice",
    "etiqueta_roi",
)


def _nuevo_analysis_id() -> str:
    """ID distinguible del flujo normal (t2_…): mismo orden lexicográfico por
    fecha, prefijo t2r_ = T2 recalculado."""
    return datetime.now().strftime("t2r_%Y%m%d_%H%M%S_") + secrets.token_hex(3)


def df_desde_doc(doc: Dict[str, Any]) -> pd.DataFrame:
    """
    Reconstruye la tabla que el ajuste consume desde las series persistidas.

    Raises:
        ValueError — si faltan las series base (análisis previo a la
        persistencia): no hay nada que recalcular sin re-extraer.
    """
    te = doc.get("datos_te_us")
    prom = doc.get("datos_promedio_tejido")
    if not te or not prom:
        raise ValueError(
            "El análisis no tiene series extraídas persistidas "
            "(datos_te_us / datos_promedio_tejido): es anterior a esa "
            "persistencia y sólo puede re-correrse re-extrayendo las ROIs."
        )
    if len(te) != len(prom):
        raise ValueError(
            f"Series inconsistentes: {len(te)} TEs contra {len(prom)} puntos "
            "de señal."
        )

    df = pd.DataFrame({
        "TE": [float(v) for v in te],
        "Promedio": [float(v) for v in prom],
        # Lectura vestigial del pipeline (utils_relajacion:901): no alimenta
        # el ajuste. Ceros es exacto y evita fingir una dispersión inventada.
        "Desviación Estándar": [0.0] * len(te),
    })

    def _col(clave_doc: str, clave_df: str) -> None:
        serie = doc.get(clave_doc)
        if serie and len(serie) == len(te):
            df[clave_df] = [float(v) for v in serie]

    _col("datos_std_ruido", "STD Ruido")
    _col("datos_promedio_ruido", "Promedio Ruido")
    _col("datos_promedio_medula", "Promedio Medula")

    # SNR por eco (dB) para el gráfico: la columna no viaja en el doc — la
    # escribe el extractor de imágenes en el flujo normal — pero sus dos
    # ingredientes sí. MISMA fórmula que el fallback del banco
    # (test_modelo_service.serie_a_df): sin esto, el recálculo sale sin
    # curva de SNR (sólo las bandas POOR/GOOD).
    if "STD Ruido" in df.columns:
        import numpy as np
        piso = np.maximum(df["STD Ruido"].to_numpy(), 1e-12)
        with np.errstate(divide="ignore", invalid="ignore"):
            df["SNR"] = 20.0 * np.log10(
                np.maximum(df["Promedio"].to_numpy(), 1e-12) / piso)
    return df


def recalcular_analisis(
    doc: Dict[str, Any],
    priors: Optional[Dict[str, Any]] = None,
    batch_id: Optional[str] = None,
    batch_total: Optional[int] = None,
) -> Tuple[Dict[str, Any], Optional[str]]:
    """
    Re-ajusta las series del doc y construye el documento NUEVO.

    Nunca sobrescribe: devuelve un dict listo para `save_raw_analysis`, con la
    identidad copiada del original, las salidas del nuevo ajuste y
    `recalculo_de` apuntando al analysis_id original.

    Returns:
        (nuevo_doc, aviso_ruido) — el aviso sólo para rss sin media del fondo.
    """
    algoritmo = (doc.get("algoritmo") or "").strip().lower()
    df = df_desde_doc(doc)

    # Sin priors explícitos: los del propio análisis (recalcular = reproducir
    # con el código de hoy, p.ej. para recuperar el etiquetado canónico).
    config: Dict[str, Any] = dict(priors or doc.get("priors_usados") or {})
    # La política de N del ruido (n_fijo=1 para cs/sense) lee el algoritmo de
    # la configuración: mismo criterio que producción.
    config["algoritmo"] = algoritmo

    an = test_modelo_service.ajustar_tabla(
        df, tipo_tejido=doc.get("tipo_tejido") or "cortical",
        priors=config, silencioso=True)

    results = extraction_service._extract_results(an, n_imagenes=1)
    plot_data = extraction_service._build_plot_data(an, algoritmo=algoritmo)

    try:
        plot_data_json: Optional[str] = plot_data.model_dump_json()
    except Exception as exc:  # pragma: no cover — serialización defensiva
        logger.warning("No se pudo serializar plot_data del recálculo: %s", exc)
        plot_data_json = None

    fbw, fpw, fbm = results.fraccion_bw, results.fraccion_pw, results.fraccion_bm

    nuevo: Dict[str, Any] = {k: doc[k] for k in CAMPOS_IDENTIDAD if k in doc}
    nuevo.update({
        "analysis_id": _nuevo_analysis_id(),
        "recalculo_de": doc.get("analysis_id"),

        # ── Series (las mismas del original; datos_promedio_ruido ya viaja si
        #    el original la tenía) ──
        "datos_te_us": results.datos_te_us,
        "datos_promedio_tejido": results.datos_promedio_tejido,
        "datos_std_ruido": results.datos_std_ruido,
        "datos_promedio_medula": results.datos_promedio_medula,
        "datos_promedio_ruido": results.datos_promedio_ruido,

        # ── Supuestos y salidas del nuevo ajuste ──
        "origen_t2_bm": results.origen_t2_bm,
        "motor_ajuste": results.motor_ajuste,
        "estimador_tricomp": results.estimador_tricomp,
        "sigma_ancla_us": results.sigma_ancla_us,
        "t2_bm_ancla_us": results.t2_bm_ancla_us,
        # Transparencia del ANCLA medido en la ROI de médula (M9-bis del
        # ancla bi-comp): si el recálculo no los copiara, el doc del t2r_
        # mostraría las curvas en plot_data pero el informe y el Excel
        # quedarían sin saber QUÉ midió el ancla ni sus compuertas.
        "modelo_prior_medula": results.modelo_prior_medula,
        "t2_medula_medido_us": results.t2_medula_medido_us,
        "r2_prior_medula": results.r2_prior_medula,
        "t2_w_medula_us": results.t2_w_medula_us,
        "fraccion_grasa_medula": results.fraccion_grasa_medula,
        "r2_bicomp_medula": results.r2_bicomp_medula,
        "aviso_prior_medula": results.aviso_prior_medula,
        "priors_usados": results.priors_usados,
        "t2_bw_us": results.t2_bw_us,
        "t2_pw_us": results.t2_pw_us,
        "t2_bm_us": results.t2_bm_us,
        "fraccion_bw": results.fraccion_bw,
        "fraccion_pw": results.fraccion_pw,
        "fraccion_bm": results.fraccion_bm,
        "fraccion_agua": None if (fbw is None and fpw is None) else (fbw or 0.0) + (fpw or 0.0),
        "fraccion_grasa": fbm,
        "r2_ajuste": results.r2_tricomp,
        "rmse": results.rmse_tricomp,
        "converged": results.converged,
        "fiable": results.fiable,
        "params_en_tope": list(results.params_en_tope or []),
        "motivos_fiabilidad": list(getattr(results, "motivos_fiabilidad", None) or []),
        "modelo_recomendado": results.modelo_recomendado,
        "modelo_principal": results.modelo_principal,
        "delta_aicc": results.delta_aicc,
        # Comparación AICc completa + poda (PRD 13): el doc del t2r_ debe
        # mostrar lo mismo que un análisis nuevo — veredicto, referencia
        # 2-comp y pools podados, no sólo el nombre del recomendado.
        "veredicto_modelos": results.veredicto_modelos,
        "t2_w_us": results.t2_w_us,
        "t2_bm_2comp_us": results.t2_bm_2comp_us,
        "r2_bicomp": results.r2_bicomp,
        "pool_podado": list(results.pool_podado or []),
        # Banderas de calidad (PRD 14): el t2r_ debe mostrar lo mismo que
        # un análisis nuevo — incluida la CAUSA de una fila no fiable.
        "serie_monotona": results.serie_monotona,
        "t2_bm_congelado": results.t2_bm_congelado,
        "t2_medula_us": results.t2_mono_us if (doc.get("tipo_tejido") != "cortical") else None,
        "r2_medula": results.r2_mono if (doc.get("tipo_tejido") != "cortical") else None,
        "plot_data_json": plot_data_json,
    })

    if batch_id:
        nuevo["batch_id"] = batch_id
        nuevo["batch_total"] = batch_total

    # Aviso de ruido: el único caso en que el recálculo NO es numéricamente
    # equivalente al original con los mismos priors.
    aviso: Optional[str] = None
    if algoritmo == "rss" and not doc.get("datos_promedio_ruido"):
        aviso = ("Recálculo con ruido Rician (N=1): el análisis original estimó "
                 "chi-N desde el fondo, y su media no estaba persistida. Para "
                 "cs/sense esto no aplica (N=1 por física). Los análisis nuevos "
                 "ya guardan la media del fondo y recalculan exacto.")

    return nuevo, aviso
