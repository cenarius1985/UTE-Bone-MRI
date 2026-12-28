"""
Export masivo de métricas de análisis T2* a Excel.

Construye el libro "Analisis" (una fila por análisis, métricas en formato
ancho) cruzado con el registro de pacientes, más la hoja "Diccionario" con
la descripción de cada columna.

El formato ancho de métricas es el PUERTO EXACTO de
`frontend/src/components/admin/tricomponent/metricasExport.ts`
(buildMetricasRow): mismo matching de modelos por patrón, misma
renormalización de fracciones al total de la señal y misma porosidad
S/(S+L). Si esa lógica cambia en el frontend, debe cambiar aquí también.
"""

from __future__ import annotations

import io
import json
import math
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

# ── Puerto de metricasExport.ts ───────────────────────────────────────────────

_METRICAS_ORDER = [
    ("LSQ", "Short"), ("LSQ", "Long"), ("LSQ", "BM"),
    ("MLE", "Short"), ("MLE", "Long"), ("MLE", "BM"),
]

# Los nombres de modelo llegan según la reconstrucción real ("3-Comp+SENSE
# LSQ — Short", "3-Comp+CS MLE — BM"…) o el formato viejo "3-Comp+CS". Por eso
# el matching es POR PATRÓN (prefijo + optimizador + sub-etiqueta), igual que
# en el frontend.
def _es_tricomp(nombre: str, opt: str, sub: str) -> bool:
    return bool(nombre) and nombre.startswith("3-Comp") and opt in nombre and nombre.endswith(f"— {sub}")


def _sanea(v: Any, dec: int) -> Optional[float]:
    """Port de sanea(): |v|<1e-6 → 0, redondeo a `dec`, NaN/Inf → None."""
    if v is None:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    if abs(v) < 1e-6:
        return 0.0
    return round(v, dec)


def _finite(v: Any) -> bool:
    """True si v es un número finito (para divisiones seguras)."""
    try:
        return math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def _frac_agua_sobre_total(agua: Optional[float], frac_bm: Optional[float]) -> Optional[float]:
    """Port exacto de fracAguaSobreTotal(): fracción de agua (% señal de agua)
    re-expresada sobre el TOTAL de la señal usando el frac_bm del MISMO ajuste."""
    if agua is None or not (agua == agua):  # None o NaN
        return None
    if frac_bm is None or not (frac_bm == frac_bm):
        return agua
    if frac_bm >= 100:
        return 0.0
    return agua * (100.0 - frac_bm) / 100.0


#: Umbral de pool vacío (%), mismo criterio que el front (metricasExport):
#: por debajo, S_short/(S_short+S_long) es un 100/0 disfrazado.
POOL_VACIO_PCT = 0.5


def _porosidad(m_short: Optional[Dict], m_long: Optional[Dict]) -> Optional[float]:
    """Port de porosidadPorGrupo(): S_short/(S_short+S_long)·100 por
    intensidades si hay amplitudes persistidas; si no, razón de fracciones.

    Con un pool de agua VACÍO devuelve None: el 100 % (o 0 %) que saldría no
    describe el hueso, describe el hueco del ajuste (pool podado o degenerado).
    """
    amp_s = (m_short or {}).get("amplitud")
    amp_l = (m_long or {}).get("amplitud")
    if amp_s is not None and amp_l is not None:
        den = amp_s + amp_l
        if den > 0 and math.isfinite(den):
            if amp_s < den * POOL_VACIO_PCT / 100.0 or amp_l < den * POOL_VACIO_PCT / 100.0:
                return None
            return amp_s / den * 100.0
    fr_s = (m_short or {}).get("fraccion_pct")
    fr_l = (m_long or {}).get("fraccion_pct")
    if fr_s is not None and fr_l is not None:
        if fr_s < POOL_VACIO_PCT or fr_l < POOL_VACIO_PCT:
            return None
        den = fr_s + fr_l
        if den > 0:
            return fr_s / den * 100.0
    return None


def fila_metricas(plot_data_json: Optional[str]) -> Dict[str, Optional[float]]:
    """
    Fila ancha de métricas a partir del plot_data_json persistido en Parse.
    Las claves y su ORDEN replican buildMetricasRow() del frontend, para que
    un valor de aquí sea hallable en la misma posición que en el TSV copiado.
    """
    fila: Dict[str, Optional[float]] = {}

    metrics: List[Dict[str, Any]] = []
    if plot_data_json:
        try:
            metrics = json.loads(plot_data_json).get("metrics") or []
        except (json.JSONDecodeError, TypeError):
            metrics = []

    grupos: Dict[tuple, Optional[Dict]] = {}
    for opt, sub in _METRICAS_ORDER:
        grupos[(opt, sub)] = next(
            (m for m in metrics if _es_tricomp(m.get("name", ""), opt, sub)), None)

    for (opt, sub), m in grupos.items():
        t2_us = (m or {}).get("t2_us")
        fila[f"T2* {opt} {sub} (ms)"] = _sanea(t2_us / 1000.0, 3) if t2_us is not None else None

        frac = (m or {}).get("fraccion_pct")
        fbm = (grupos.get((opt, "BM")) or {}).get("fraccion_pct")
        f_total = frac if sub == "BM" else _frac_agua_sobre_total(frac, fbm)
        fila[f"Frac % {opt} {sub}"] = _sanea(f_total, 4) if f_total is not None else None

    marrow = next((m for m in metrics if m.get("name") == "Marrow Prior"), None)
    t2_marrow = (marrow or {}).get("t2_us")
    fila["T2* Marrow (ms)"] = _sanea(t2_marrow / 1000.0, 3) if t2_marrow is not None else None
    t2_marrow_std = (marrow or {}).get("t2_std_us")

    # Marrow bi-comp (ancla desde 2026-08-29): T2 de grasa medido por el
    # modelo que lleva la oscilación del shift químico. Mismas claves que
    # buildMetricasRow() del frontend.
    #
    # PRD 14: el T2 del pool de AGUA del bi-comp y su fracción de grasa YA
    # viajan antes como columnas del doc («T2 agua medula (ms)»,
    # «Frac grasa medula (%)») — exportarlas también aquí las duplicaba con
    # nombres casi iguales (16.772 en dos columnas). Se quitan de este
    # bloque; el doc manda.
    marrow_bc = next((m for m in metrics if m.get("name") == "Marrow Prior Bi-Comp"), None)
    t2_marrow_bc = (marrow_bc or {}).get("t2_us")
    fila["T2* Marrow bi-comp (ms)"] = (
        _sanea(t2_marrow_bc / 1000.0, 3) if t2_marrow_bc is not None else None)

    nll = None
    for m in metrics:
        extra = m.get("extra")
        if isinstance(extra, dict) and extra.get("NLL") is not None:
            nll = extra["NLL"]
            break
    fila["NLL"] = _sanea(nll, 4)

    for opt in ("LSQ", "MLE"):
        fila[f"Porosidad % {opt} (S/(S+L))"] = _sanea(
            _porosidad(grupos.get((opt, "Short")), grupos.get((opt, "Long"))), 4)

    # ── Incertidumbre ±1σ de cada T2* (2026-09-20) ──
    #
    # t2_std_us viaja en cada ModelMetric desde el ajuste (Hessiana de la NLL
    # en MLE, covarianza de curve_fit en LSQ, bootstrap de residuos cuando
    # ninguna de las dos es computable). Se exporta como VALOR ABSOLUTO en ms
    # en columna propia, para juzgar la medida mirando la fila: un T2* de
    # 23 ms con ± 24 ms NO es una medida, es ruido. El bi-comp de médula no
    # calcula std, por eso no tiene columna ±. Puerto exacto de
    # buildMetricasRow() (metricasExport.ts): mismas claves, mismo orden.
    # Columnas NUEVAS al FINAL del bloque, para no desplazar las de hojas ya
    # armadas — misma regla que el frontend.
    for (opt, sub), m in grupos.items():
        t2_std = (m or {}).get("t2_std_us")
        fila[f"T2* ± {opt} {sub} (ms)"] = (
            _sanea(abs(t2_std) / 1000.0, 3) if t2_std is not None else None)
    fila["T2* ± Marrow (ms)"] = (
        _sanea(abs(t2_marrow_std) / 1000.0, 3) if t2_marrow_std is not None else None)

    return fila


# ── Utilidades de fila ────────────────────────────────────────────────────────

def _parse_iso(created_at: Optional[str]) -> Optional[datetime]:
    if not created_at:
        return None
    try:
        return datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    except ValueError:
        return None


def _hora_de_carpeta(carpeta: Optional[str]) -> Optional[str]:
    """Port de extractHoraFromFolder: 'HHMMSS_Paciente-X' → 'HH:MM:SS'."""
    if not carpeta:
        return None
    seis = carpeta[:6]
    if not (len(seis) == 6 and seis.isdigit()):
        return None
    return f"{seis[0:2]}:{seis[2:4]}:{seis[4:6]}"


def _si_no_none(v: Optional[bool]) -> str:
    """True→'Si', False→'No', None→'' (no comprobado: análisis previo a la feature)."""
    if v is None:
        return ""
    return "Si" if v else "No"


# ── Columnas del registro del paciente que se cruzan (sin adjuntos) ───────────

_COLS_REGISTRO = [
    ("Sitio Anatomico", lambda p: p.sitio_anatomico or ""),
    ("Sexo", lambda p: p.sexo or ""),
    ("Edad (anos)", lambda p: p.edad),
    ("Peso (kg)", lambda p: p.peso_kg),
    ("Talla (cm)", lambda p: p.talla_cm),
    ("IMC (kg/m2)", lambda p: p.imc),
    ("Nivel Deporte", lambda p: p.nivel_deporte or ""),
    ("Dias Ejercicio/semana", lambda p: p.dias_ejercicio_semana),
    ("Horas Ejercicio/dia", lambda p: p.horas_ejercicio_dia),
    ("Condicion Riesgo", lambda p: ", ".join(p.condicion_riesgo or [])),
    ("Toma Farmaco", lambda p: _si_no_none(p.toma_farmaco)),
    ("FRAX Score (%)", lambda p: p.frax_score),
    ("PI (US) (adim)", lambda p: p.pi_us),
    ("PI (MRI) (adim)", lambda p: p.pi_mri),
    ("Ct.Th (US) (mm)", lambda p: p.ct_th_us),
    ("Ct.Th (MRI) (mm)", lambda p: p.ct_th_mri),
    ("T2 Corto* registro (ms)", lambda p: p.t2_corto),
    ("% Senal Corto registro", lambda p: p.pct_senal_corto),
    ("% Senal Largo registro", lambda p: p.pct_senal_largo),
    ("T2 Largo* registro (ms)", lambda p: p.t2_largo),
    ("Fecha Adquisicion", lambda p: p.fecha_adquisicion or ""),
    ("Enlace", lambda p: p.enlace or ""),
]


# ── Diccionario de columnas (hoja 2) ─────────────────────────────────────────

_DICCIONARIO: List[tuple] = [
    ("Codigo Estudio", "Paciente (código anonimizado) al que pertenece el análisis. Un mismo sujeto puede tener varios análisis."),
    ("Fecha analisis", "Fecha (AAAA-MM-DD) en que el análisis fue guardado — hora del servidor Parse."),
    ("Hora analisis", "Hora (HH:MM:SS) en que el análisis fue guardado. Junto con la fecha, la marca temporal completa del análisis."),
    ("Fecha y hora analisis", "Marca temporal completa AAAA-MM-DD HH:MM:SS (una sola columna, ordena y filtra en Excel)."),
    ("Fecha reconstruccion", "Fecha de la reconstrucción/adquisición usada por el análisis (viene de la carpeta fuente)."),
    ("Hora carpeta", "Hora (HH:MM:SS) extraída del nombre de la carpeta de reconstrucción (formato HHMMSS_Paciente-X)."),
    ("Carpeta reconstruccion", "Carpeta fuente de imágenes del análisis."),
    ("analysis_id", "Identificador único del análisis. Clave para los links de la derecha."),
    ("Link Preview ROI", "URL de la imagen JPG con la posición de las ROIs (la que se ve como 'Preview ROIs'). Ábrela para verificar tibia/peroné y ubicación."),
    ("Link Reporte PDF", "URL del reporte imprimible del análisis (página /admin/reporte-t2)."),
    ("Link Excel individual", "URL del Excel completo de ese análisis (DatosROI + ResultadosT2 + Curvas + Métricas)."),
    ("Tipo tejido", "Modelo de tejido del ajuste (cortical / medula / tejido / grasa)."),
    ("Corrección de fase M2", "Sí o No según joint_phase de la reconstrucción. Vacío si no aplica o no se registró."),
    ("Algoritmo", "Algoritmo de reconstrucción usado."),
    ("Etiqueta ROI", "Etiqueta de la sección cortical cuando el análisis salió de un lote multi-ROI (p.ej. 'diafisis'). Vacío = análisis single o anterior a la feature."),
    ("ROI indice", "Índice (0-based) de la sección dentro del set del lote."),
    ("Lote", "batch_id del lote multi-recon: los análisis lanzados juntos comparten este valor SIN dejar de ser independientes. Vacío = single."),
    ("Lote total", "Nº total de hijos del lote (recons × secciones)."),
    ("Sitio anatomico analisis", "Hueso sobre el que cayó el análisis (tibia/peroné/…). Efectivo: declarado por el análisis o heredado del registro del paciente."),
    ("Sitio anatomico origen", "De dónde salió el sitio: 'analisis' (declarado al lanzar) o 'registro' (heredado del paciente)."),
    ("PI clasico TE corto→largo (%)", "Índice de porosidad clásico dual-eco S(TE_largo)/S(TE_corto)·100 sobre la señal ROI promedio del análisis (Rajapakse 2015 / Jerban 2023; ver docs/formulas_indice_porosidad.md). Magnitud cruda, campo-específico."),
    ("TE corto efectivo (µs)", "TE del eco realmente usado para el PI corto: el más cercano al pedido que existe en la rejilla DEL análisis."),
    ("TE largo efectivo (µs)", "TE del eco realmente usado para el PI largo (a 0,55 T el canónico es 12.200 µs = primer en-fase a 82 Hz)."),
    ("S TE corto", "Intensidad ROI promedio del eco corto (unidades de señal NPY de cuantificación)."),
    ("S TE largo", "Intensidad ROI promedio del eco largo."),
    ("Usar alineadas", "Si el análisis usó las imágenes alineadas (corrección ECC)."),
    ("Usar MLE Rician", "Si se ajustó además por MLE con ruido Rician."),
    ("Modo ROI", "Manual (ROIs dibujadas), Mapa T2 (selección por decaimiento rápido) o Líneas (líneas ROI dentro de la ROI del TEJIDO dibujada)."),
    ("Percentil seleccion (%)", "En modo Mapa T2: percentil de píxeles más rápidos del hueso cortical incluidos (p.ej. 50 = 50% más rápidos)."),
    ("Umbral T2 seleccion (µs)", "En modo Mapa T2: T2 del último píxel incluido."),
    ("N pixeles seleccion", "En modo Mapa T2: número de píxeles de la ROI TEJIDO."),
    ("Origen T2 BM", "De dónde salió el T2 de médula del ajuste: medido en ROI del sujeto ('roi_medula') o anclado a un valor fijo ('fijo')."),
    ("T2 BM ancla (ms)", "Valor del ancla de T2 de médula cuando origen = fijo."),
    ("Modelo prior medula", "QUÉ modelo midió el ancla en modo roi_medula: 'bi-comp' (agua+grasa con shift químico, 2026-08-29) o 'mono' (histórico, sesgado por la oscilación de la grasa). Vacío = análisis en modo fijo o anterior a la feature."),
    ("T2 medula medido (ms)", "T2* de la grasa medular MEDIDO en la ROI del sujeto, antes del recorte fisiológico [30-120 ms]."),
    ("R2 prior medula", "R² del ajuste que midió el ancla. Un ancla con R² bajo no describe la ROI."),
    ("T2 agua medula (ms)", "T2* del pool de AGUA de la médula (sólo bi-comp): composición de la ROI de referencia."),
    ("Frac grasa medula (%)", "Fracción de grasa de la ROI de médula, S_bm/(S_w+S_bm)·100 (sólo bi-comp)."),
    ("Aviso prior medula", "Compuertas que disparó la medición del ancla: recorte fisiológico, bi-comp descartado (tope/R²), ancla legado mono."),
    ("Modo bandas T2", "Modo de bandas de los T2* del ajuste (P7): 'contiguas' (ventanas heredadas) o 'libre' (todas en el rango único). Un análisis en libre NO es comparable con uno contiguo."),
    ("Rango libre T2* (ms)", "Rango único suelo–techo usado por las bandas T2 en modo libre (p. ej. 0.03–120 ms)."),
    ("Modelo principal", "Modelo reportado como principal (Mono / 3-Comp …)."),
    ("Modelo recomendado", "Modelo que recomienda el criterio de información (AICc): 3-Comp o 2-Comp."),
    ("Convergió", "Si el optimizador terminó bien (no implica fiabilidad)."),
    ("Fiable", "Criterio histórico del análisis de magnitud con los controles adicionales activados."),
    ("Fiable complejo", "Criterio complejo conjunto original. Vacío si no se evaluó."),
    ("Fiable BW", "Fiabilidad experimental del T2* de agua ligada."),
    ("Fiable PW", "Fiabilidad experimental del T2* de agua de poro."),
    ("Fiable grasa", "Fiabilidad experimental del T2* de grasa con soporte en cortical y médula."),
    ("Parametros en tope", "Parámetros que chocaron contra un límite de sus bandas (formato Param@tipo-límite)."),
    ("Fraccion agua % (BW+PW)", "Fracción de señal de agua total (bound + pore) del resultado principal."),
    ("Fraccion grasa % (BM)", "Fracción de señal de médula/grasa del resultado principal."),
    ("T2* LSQ Short (ms)", "T2* del pool corto (bound water) del ajuste tricomponente LSQ. Exportado en ms."),
    ("Frac % LSQ Short", "Fracción del pool corto, renormalizada al TOTAL de la señal (Short+Long+BM suma 100)."),
    ("T2* LSQ Long (ms)", "T2* del pool largo (pore water) del ajuste LSQ."),
    ("Frac % LSQ Long", "Fracción del pool largo renormalizada al total (complemento de Frac % LSQ Short hasta 100−BM)."),
    ("T2* LSQ BM (ms)", "T2* del pool médula (contaminación por volumen parcial) del ajuste LSQ."),
    ("Frac % LSQ BM", "% de la señal TOTAL aportado por médula en LSQ (indicador de contaminación de la ROI)."),
    ("T2* MLE Short (ms)", "T2* del pool corto (bound water) del ajuste MLE Rician. Análogo LSQ para el resto."),
    ("Frac % MLE Short", "Fracción del pool corto en MLE, renormalizada al total de la señal."),
    ("T2* MLE Long (ms)", "T2* del pool largo (pore water) en MLE."),
    ("Frac % MLE Long", "Fracción del pool largo en MLE, renormalizada al total."),
    ("T2* MLE BM (ms)", "T2* del pool médula en MLE."),
    ("Frac % MLE BM", "% de señal total de médula en MLE."),
    ("T2* Marrow (ms)", "T2* del ajuste mono-exponencial del prior de médula (Marrow Prior)."),
    ("T2* Marrow bi-comp (ms)", "T2* de la GRASA medular medida por el bi-componente agua+grasa con shift químico (el ancla desde 2026-08-29). Al lado de 'T2* Marrow (ms)', la diferencia ES el sesgo del mono. (Su pool de agua y su fracción de grasa están en 'T2 agua medula (ms)' y 'Frac grasa medula (%)', más arriba: mismas cifras, una sola columna cada una.)"),
    ("NLL", "Negative log-likelihood del ajuste MLE (menor = mejor ajuste; comparable entre ajustes de la misma serie)."),
    ("Porosidad % LSQ (S/(S+L))", "ÍNDICE DE POROSIDAD MRI (LSQ): S_short/(S_short+S_long)·100, por intensidades de señal si hay amplitudes, si no por fracciones."),
    ("Porosidad % MLE (S/(S+L))", "ÍNDICE DE POROSIDAD MRI (MLE): mismo cálculo sobre el ajuste MLE. Es la columna de referencia para porosidad."),
    ("T2* ± LSQ Short (ms)", "Desviación estándar (±1σ) del T2* LSQ Short, valor absoluto en ms. REGLA DE LECTURA: si el ± es del orden del propio T2* (p. ej. T2 23 ms con ± 24 ms), la medida es RUIDO y no debe confiarse en ella; el intervalo real del valor es T2* ± esta columna. Sale del ajuste (covarianza de curve_fit en LSQ, Hessiana de la NLL en MLE, bootstrap de residuos como respaldo). Vacío = análisis previo a la feature o incertidumbre no computable."),
    ("T2* ± LSQ Long (ms)", "±1σ del T2* LSQ Long (mismo criterio de lectura que T2* ± LSQ Short)."),
    ("T2* ± LSQ BM (ms)", "±1σ del T2* LSQ BM. Ojo: en el slot BM congelado en el ancla el T2* es una medida importada, no un parámetro libre del ajuste."),
    ("T2* ± MLE Short (ms)", "±1σ del T2* MLE Short (mismo criterio de lectura que T2* ± LSQ Short)."),
    ("T2* ± MLE Long (ms)", "±1σ del T2* MLE Long."),
    ("T2* ± MLE BM (ms)", "±1σ del T2* MLE BM."),
    ("T2* ± Marrow (ms)", "±1σ del T2* del prior mono-exponencial de médula (Marrow Prior)."),
    ("R2 ajuste", "R² del ajuste tricomponente principal."),
    ("RMSE (rel S/S₀)", "RMSE del ajuste principal NORMALIZADO por el primer eco del propio análisis: adimensional y comparable entre análisis. (Antes iba crudo en unidades de señal (~1e-5) y redondeaba a 0 en todas las filas.)"),
    ("Delta AICc (3-2)", "Diferencia de AICc entre el 3-comp y el 2-comp: la FUERZA del veredicto. Negativo = el tricomponente gana; ≥ ~10 muy a favor del 2-comp; |Δ|<2 indistinguibles (parsimonia → 2-comp)."),
    ("T2* 2-Comp agua (ms)", "T2* del pool de agua del 2-comp (referencia del AICc, misma ROI que el tricomp). Cuando 'Modelo recomendado' es 2-Comp, ESTE es el número a leer."),
    ("T2* 2-Comp BM (ms)", "T2* del pool de médula del 2-comp."),
    ("R2 2-Comp", "R² del 2-comp (siempre ≤ al del 3-comp por tener 2 parámetros menos; la elección entre ellos la hace el AICc, no el R²)."),
    ("Pool podado (AICc)", "Pools cuya fracción fue FIJADA en 0 por parsimonia en modo libre (BW/PW/BM): decisión estadística activa, distinta de un pool que el ajuste dejó ~0 % solo. Vacío = sin poda o análisis previo al PRD 13."),
    ("Serie monotona", "Si la serie de ecos decae monótonamente en los primeros ecos. 'No' = los datos no son un decaimiento (causa de no-fiable DISTINTA de los topes; los T2* no describen el hueso). Vacío = análisis previo a la feature."),
    ("T2 BM congelado", "Si el T2* BM es una medida IMPORTADA del ancla (modo híbrido/fijo) y no un parámetro libre del ajuste."),
    ("Recalculo de", "analysis_id del análisis ORIGINAL cuando esta fila es un recálculo (t2r_). Vacío = original."),
    ("Sitio Anatomico", "Registro del paciente: sitio declarado en el registro (Tibia/Radio/Tibia+Radio)."),
    ("Sexo", "Registro: M/F."),
    ("Edad (anos)", "Registro: edad."),
    ("Peso (kg)", "Registro: peso."),
    ("Talla (cm)", "Registro: talla."),
    ("IMC (kg/m2)", "Registro: IMC calculado peso/talla²."),
    ("Nivel Deporte", "Registro: Sedentario/Leve/Moderado/Intenso."),
    ("Dias Ejercicio/semana", "Registro: días de ejercicio por semana."),
    ("Horas Ejercicio/dia", "Registro: horas de ejercicio por día."),
    ("Condicion Riesgo", "Registro: condiciones declaradas (Diabetes, Hipertension, …)."),
    ("Toma Farmaco", "Registro: Si/No."),
    ("FRAX Score (%)", "Registro: FRAX si fue cargado."),
    ("PI (US) (adim)", "Registro: parámetro de imagen por ultrasonido."),
    ("PI (MRI) (adim)", "Registro: parámetro de imagen por MRI."),
    ("Ct.Th (US) (mm)", "Registro: espesor cortical por ultrasonido."),
    ("Ct.Th (MRI) (mm)", "Registro: espesor cortical por MRI."),
    ("T2 Corto* registro (ms)", "Registro: T2 corto* cargado manualmente."),
    ("% Senal Corto registro", "Registro: % señal corto cargado manualmente."),
    ("% Senal Largo registro", "Registro: % señal largo cargado manualmente."),
    ("T2 Largo* registro (ms)", "Registro: T2 largo* cargado manualmente."),
    ("Fecha Adquisicion", "Registro: fecha de adquisición del estudio."),
    ("Enlace", "Registro: código de referencia externa."),
]


# ── Construcción del libro ────────────────────────────────────────────────────

def _fila_analisis(doc: Dict[str, Any], paciente: Any, base_url: str,
                   pi_clasico: Optional[Dict[str, Any]] = None,
                   s0_senal: Optional[float] = None) -> Dict[str, Any]:
    fila: Dict[str, Any] = {}

    analysis_id = doc.get("analysis_id", "")
    dt = _parse_iso(doc.get("createdAt"))

    # ── Identificación y marca temporal ──
    fila["Codigo Estudio"] = doc.get("paciente_id", "")
    fila["Fecha analisis"] = dt.date().isoformat() if dt else ""
    fila["Hora analisis"] = dt.strftime("%H:%M:%S") if dt else ""
    fila["Fecha y hora analisis"] = dt.strftime("%Y-%m-%d %H:%M:%S") if dt else ""
    fila["Fecha reconstruccion"] = doc.get("fecha_reconstruccion", "")
    fila["Hora carpeta"] = _hora_de_carpeta(doc.get("carpeta_reconstruccion")) or ""
    fila["Carpeta reconstruccion"] = doc.get("carpeta_reconstruccion", "")
    fila["analysis_id"] = analysis_id

    # ── Links (relativos si no se pasó base_url) ──
    ruta_preview = f"/api/tricomponent/api/v1/analysis/{analysis_id}/preview-roi"
    fila["Link Preview ROI"] = f"{base_url}{ruta_preview}" if base_url else ruta_preview
    ruta_reporte = f"/admin/reporte-t2/{analysis_id}"
    fila["Link Reporte PDF"] = f"{base_url}{ruta_reporte}" if base_url else ruta_reporte
    ruta_excel = f"/api/tricomponent/api/v1/roi-data/export?analysis_id={analysis_id}"
    fila["Link Excel individual"] = f"{base_url}{ruta_excel}" if base_url else ruta_excel

    # ── Configuración del análisis ──
    fila["Tipo tejido"] = doc.get("tipo_tejido", "")
    fila["Algoritmo"] = doc.get("algoritmo", "")
    fila["Corrección de fase M2"] = {True:"Sí",False:"No"}.get(doc.get("fase_m2"),"")
    # Trazabilidad del lote multi-recon × multi-sección (vacío en singles)
    fila["Etiqueta ROI"] = doc.get("etiqueta_roi") or ""
    fila["ROI indice"] = doc.get("roi_indice")
    fila["Lote"] = doc.get("batch_id") or ""
    fila["Lote total"] = doc.get("batch_total")
    # Sitio anatómico efectivo (M7-A): declarado por el análisis (tibia/peroné)
    # o heredado del registro del paciente — el origen lo dice.
    fila["Sitio anatomico analisis"] = doc.get("sitio_anatomico") or ""
    fila["Sitio anatomico origen"] = doc.get("sitio_anatomico_origen") or ""
    fila["Usar alineadas"] = _si_no_none(doc.get("usar_alineadas"))
    fila["Usar MLE Rician"] = _si_no_none(doc.get("usar_mle_rician"))
    modo = doc.get("modo_tejido") or ""
    # PRD 11: los análisis de LÍNEAS también viajan como modo 'pixeles' — el
    # origen los distingue del Mapa T2 (la columna no puede mentir el método).
    if modo == "pixeles":
        origen = doc.get("seleccion_origen") or (doc.get("roi_tejido") or {}).get("origen")
        fila["Modo ROI"] = {"lineas_segmentacion": "Líneas", "reloj_t2": "Reloj T2", "capas_t2": "Capas T2", "franjas_t2": "Franjas T2"}.get(origen, "Mapa T2")
    else:
        fila["Modo ROI"] = "Manual" if modo else ""
    fila["Percentil seleccion (%)"] = doc.get("seleccion_percentil")
    umbral = doc.get("seleccion_umbral_t2_us")
    fila["Umbral T2 seleccion (µs)"] = round(umbral, 1) if umbral is not None else None
    fila["N pixeles seleccion"] = doc.get("seleccion_n_pixeles")
    fila["Origen T2 BM"] = doc.get("origen_t2_bm") or ""
    ancla = doc.get("t2_bm_ancla_us")
    fila["T2 BM ancla (ms)"] = round(ancla / 1000.0, 3) if ancla is not None else None
    # ── Ancla de médula medida (roi_medula): qué modelo la midió y cómo ──
    # El bi-comp (2026-08-29) y el mono histórico anclan distinto: sin esta
    # columna, el Excel compararía anclas de dos estimadores sin rastro.
    fila["Modelo prior medula"] = doc.get("modelo_prior_medula") or ""
    _t2_medido = doc.get("t2_medula_medido_us")
    fila["T2 medula medido (ms)"] = round(_t2_medido / 1000.0, 3) if _t2_medido is not None else None
    _r2_prior = doc.get("r2_prior_medula")
    fila["R2 prior medula"] = round(_r2_prior, 4) if _r2_prior is not None else None
    _t2w_m = doc.get("t2_w_medula_us")
    fila["T2 agua medula (ms)"] = round(_t2w_m / 1000.0, 3) if _t2w_m is not None else None
    _fg_m = doc.get("fraccion_grasa_medula")
    fila["Frac grasa medula (%)"] = round(_fg_m, 4) if _fg_m is not None else None
    fila["Aviso prior medula"] = doc.get("aviso_prior_medula") or ""
    # ── P7: modo de bandas de T2*. Un análisis en libre NO es comparable con
    # uno contiguo — sin esta columna el Excel mezcla lecturas con reglas
    # distintas y sin rastro de cuál es cuál.
    _priors = doc.get("priors_usados") or {}
    fila["Modo bandas T2"] = _priors.get("modo_bandas_t2") or ""
    _suelo_l = _priors.get("t2_libre_suelo_us")
    _techo_l = _priors.get("t2_libre_techo_us")
    fila["Rango libre T2* (ms)"] = (
        f"{_suelo_l / 1000:g}–{_techo_l / 1000:g}"
        if _priors.get("modo_bandas_t2") == "libre"
        and _suelo_l is not None and _techo_l is not None else "")
    fila["Modelo principal"] = doc.get("modelo_principal", "")
    fila["Modelo recomendado"] = doc.get("modelo_recomendado") or ""
    fila["Convergió"] = _si_no_none(doc.get("converged"))
    from app.schemas.history import complex_verdict
    fila["Fiable"] = _si_no_none(doc.get("fiable"))
    fila["Fiable complejo"] = _si_no_none(complex_verdict(doc))
    for key, name in (("bw","BW"),("pw","PW"),("fat","grasa")):
        fila["Fiable "+name] = _si_no_none(complex_verdict(doc,key))
    fila["Parametros en tope"] = ", ".join(doc.get("params_en_tope") or [])
    fila["Fraccion agua % (BW+PW)"] = _sanea(doc.get("fraccion_agua"), 4)
    fila["Fraccion grasa % (BM)"] = _sanea(doc.get("fraccion_grasa"), 4)

    # ── Métricas en formato ancho (puerto de buildMetricasRow) ──
    fila.update(fila_metricas(doc.get("plot_data_json")))

    # ── Calidad del ajuste principal ──
    r2 = doc.get("r2_ajuste")
    fila["R2 ajuste"] = round(r2, 6) if r2 is not None else None
    # RMSE RELATIVO al primer eco (PRD 14): el crudo vive en la escala de
    # señal del análisis (~1e-5), así que round(...,4) daba 0 en TODAS las
    # filas — y encima escalas distintas entre análisis no se comparan.
    # S/S₀ es adimensional, igual que la card del panel.
    rmse = doc.get("rmse")
    if rmse is None:
        fila["RMSE (rel S/S₀)"] = None
    elif s0_senal is not None and s0_senal > 0 and _finite(rmse) and _finite(s0_senal):
        fila["RMSE (rel S/S₀)"] = round(rmse / s0_senal, 5)
    else:
        fila["RMSE (rel S/S₀)"] = None

    # ── Cruce con el registro del paciente ──
    for col, getter in _COLS_REGISTRO:
        fila[col] = getter(paciente) if paciente is not None else None

    # ── PI clásico dual-eco (M8): mismos headers que la hoja de métricas del
    #    análisis individual, para que ambas hojas se lean igual. ──
    if pi_clasico:
        fila["PI clasico TE corto→largo (%)"] = pi_clasico["pi"]
        fila["TE corto efectivo (µs)"] = pi_clasico["te_corto"]
        fila["TE largo efectivo (µs)"] = pi_clasico["te_largo"]
        fila["S TE corto"] = pi_clasico["s_corto"]
        fila["S TE largo"] = pi_clasico["s_largo"]

    # ── Bloque AICc / 2-Comp y trazabilidad (PRD 14, al FINAL de TODO) ──
    # El PRD 13 hizo viajar al doc el veredicto completo y la referencia del
    # modelo recomendado; sin estas columnas, «Modelo recomendado = 2-Comp»
    # era un veredicto sin fuerza (sin ΔAICc) y sin NI UN número del modelo
    # recomendado. Las banderas de calidad separan las DOS causas de
    # «Fiable: No» (topes vs serie que no decae) y «Recalculo de» distingue
    # los t2r_ de los originales. Vacías en análisis previos al PRD 13.
    delta = doc.get("delta_aicc")
    fila["Delta AICc (3-2)"] = _sanea(delta, 2)
    _t2w2 = doc.get("t2_w_us")
    fila["T2* 2-Comp agua (ms)"] = _sanea(_t2w2 / 1000.0, 3) if _t2w2 else None
    _t2bm2 = doc.get("t2_bm_2comp_us")
    fila["T2* 2-Comp BM (ms)"] = _sanea(_t2bm2 / 1000.0, 3) if _t2bm2 else None
    fila["R2 2-Comp"] = _sanea(doc.get("r2_bicomp"), 4)
    fila["Pool podado (AICc)"] = ", ".join(doc.get("pool_podado") or [])
    # serie_monotona: False = los DATOS no son un decaimiento (causa de no
    # fiable distinta de los topes). None = análisis previo a la feature.
    fila["Serie monotona"] = _si_no_none(doc.get("serie_monotona"))
    fila["T2 BM congelado"] = _si_no_none(doc.get("t2_bm_congelado"))
    fila["Recalculo de"] = doc.get("recalculo_de") or ""

    return fila


# ── Cruce con el registro de pacientes ────────────────────────────────────────

# El análisis guarda el paciente como la CARPETA completa de la reconstrucción
# ('193540_TIBIA-20000519211328' = HHMMSS_ + código), mientras que el registro
# indexa por codigo_estudio SIN ese prefijo ('TIBIA-20000519211328'). Sin esta
# normalización el cruce no encontraba a nadie y todas las columnas del
# registro salían vacías.
_PREFIJO_HORA_RE = re.compile(r"^\d{6}_")


def _buscar_paciente(
    pacientes_por_codigo: Dict[str, Any], doc: Dict[str, Any]
) -> Any:
    """Paciente del registro para este análisis: prueba el identificador tal
    cual y sin el prefijo HHMMSS_, primero con paciente_id y luego con la
    carpeta de reconstrucción (por docs viejos sin paciente_id)."""
    for clave in (doc.get("paciente_id") or "", doc.get("carpeta_reconstruccion") or ""):
        if not clave:
            continue
        paciente = (
            pacientes_por_codigo.get(clave)
            or pacientes_por_codigo.get(_PREFIJO_HORA_RE.sub("", clave))
        )
        if paciente is not None:
            return paciente
    return None


# ── PI clásico dual-eco para el export masivo (M8) ────────────────────────────

TE_CORTO_CANONICO_US = 30.0
TE_LARGO_CANONICO_US = 12_200.0   # primer en-fase agua-grasa a 0,55 T (82 Hz)


def pi_clasico_de_arrays(
    datos_te_us: Optional[List[Any]],
    datos_promedio_tejido: Optional[List[Any]],
    te_corto_us: float,
    te_largo_us: float,
) -> Optional[Dict[str, Any]]:
    """
    PI clásico S(TE_largo)/S(TE_corto)·100 — MISMA lógica que el helper del
    frontend (metricasExport.piClasicoDesdeSenal): agrupa por TE promediando
    cuando la rejilla repite eco, usa el eco MÁS CERCANO al pedido y devuelve
    los TEs efectivos con las intensidades usadas.
    """
    if not datos_te_us or not datos_promedio_tejido:
        return None
    acum: Dict[float, List[float]] = {}
    for t, s in zip(datos_te_us, datos_promedio_tejido):
        try:
            tf, sf = float(t), float(s)
        except (TypeError, ValueError):
            continue
        if tf != tf or sf != sf:      # NaN
            continue
        cur = acum.get(tf, [0.0, 0])
        acum[tf] = [cur[0] + sf, cur[1] + 1]
    pares = sorted((t, s / n) for t, (s, n) in acum.items())
    if len(pares) < 2:
        return None

    def eco_mas_cercano(objetivo: float):
        return min(pares, key=lambda p: abs(p[0] - objetivo))

    te_c, s_c = eco_mas_cercano(te_corto_us)
    te_l, s_l = eco_mas_cercano(te_largo_us)
    if te_c == te_l or s_c <= 0 or s_l != s_l:
        return None
    pi = (s_l / s_c) * 100.0
    return {
        "pi": round(pi, 2) if pi == pi else None,
        "te_corto": te_c,
        "te_largo": te_l,
        "s_corto": s_c,
        "s_largo": s_l,
    }


def build_export_workbook(
    docs: List[Dict[str, Any]],
    pacientes_por_codigo: Dict[str, Any],
    fecha_desde: Optional[str],
    fecha_hasta: Optional[str],
    base_url: str,
    pi_te_corto_us: Optional[float] = None,
    pi_te_largo_us: Optional[float] = None,
) -> io.BytesIO:
    """
    Arma el .xlsx con dos hojas: 'Analisis' (una fila por análisis) y
    'Diccionario' (descripción de cada columna).

    El filtro de fecha se aplica EXCLUSIVAMENTE sobre la fecha de CREACIÓN del
    análisis (`createdAt`): "los análisis de hoy" son los corridos hoy, aunque
    el sujeto se reconstruyera hace semanas — fecha_reconstruccion es de la
    carpeta, no del análisis, y no participa en el filtro.
    """
    filas: List[Dict[str, Any]] = []
    en_rango: List[Dict[str, Any]] = []
    for doc in docs:
        dt = _parse_iso(doc.get("createdAt"))
        fecha = dt.date().isoformat() if dt else ""
        if fecha_desde and fecha < fecha_desde:
            continue
        if fecha_hasta and fecha > fecha_hasta:
            continue
        en_rango.append(doc)

    # PI clásico (M8): los arrays de señal NO vienen en la consulta principal
    # (cientos de KB por documento la harían 10× más lenta); se traen en lotes
    # con keys= SOLO para los análisis del rango, y cada uno usa su eco más
    # cercano a los TEs pedidos (targets), con canonico 30 µs → 12.200 µs.
    te_corto = float(pi_te_corto_us) if pi_te_corto_us else TE_CORTO_CANONICO_US
    te_largo = float(pi_te_largo_us) if pi_te_largo_us else TE_LARGO_CANONICO_US
    senales: Dict[str, Dict[str, Any]] = {}
    object_ids = [d.get("objectId") for d in en_rango if d.get("objectId")]
    if object_ids:
        from app.services.parse_service import parse_service  # lazy: sin ciclo
        senales = parse_service.get_senales_por_object_ids(object_ids)

    for doc in en_rango:
        paciente = _buscar_paciente(pacientes_por_codigo, doc)
        sen = senales.get(doc.get("objectId") or "", {})
        pi = pi_clasico_de_arrays(
            sen.get("datos_te_us"), sen.get("datos_promedio_tejido"),
            te_corto, te_largo,
        )
        # S₀ del propio análisis (primer eco) para el RMSE relativo — misma
        # normalización que la UI. Sin señal persistida, la columna queda
        # vacía antes que mentir con el crudo (que redondeaba a 0).
        _prom = sen.get("datos_promedio_tejido") or []
        s0_senal = float(_prom[0]) if _prom and _finite(_prom[0]) else None
        filas.append(_fila_analisis(doc, paciente, base_url, pi_clasico=pi,
                                    s0_senal=s0_senal))

    if not filas:
        raise ValueError("Sin análisis en el rango indicado.")

    import pandas as pd

    df = pd.DataFrame(filas)
    # Columnas con su orden canónico: las que no estén en el dict (p.ej. por
    # un análisis sin paciente) las crea pandas al final; el orden de inserción
    # de la primera fila manda, así que ya viene bien ordenado.
    df_dic = pd.DataFrame(_DICCIONARIO, columns=["Columna", "Descripción"])

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Analisis")
        repeats = []
        for doc in en_rango:
            for sector in (doc.get("unified") or {}).get("sectors", []):
                for sample in sector.get("samples", []):
                    repeats.append(dict(analysis_id=doc.get("analysis_id"),roi=doc.get("etiqueta_roi"),
                        algoritmo=doc.get("algoritmo"),fase=doc.get("fase_m2"),sector=sector["name"],
                        **{k:v for k,v in sample.items() if k!="reasons"},
                        reasons=" | ".join(sample["reasons"])))
        if repeats:
            pd.DataFrame(repeats).to_excel(writer,index=False,sheet_name="Repeticiones")
        df_dic.to_excel(writer, index=False, sheet_name="Diccionario")

        wb = writer.book
        for ws in (wb["Analisis"], wb["Diccionario"]):
            ws.freeze_panes = "A2"
            from openpyxl.styles import Font, PatternFill
            for c in ws[1]:
                c.font = Font(bold=True)
                c.fill = PatternFill("solid", fgColor="DDEBF7")
        # Anchos legibles: descripciones anchas, resto ajustado al título
        ws_a = wb["Analisis"]
        for idx, col in enumerate(df.columns, start=1):
            ws_a.column_dimensions[ws_a.cell(row=1, column=idx).column_letter].width = (
                max(12, min(28, len(str(col)) + 2)))
        wb["Diccionario"].column_dimensions["A"].width = 30
        wb["Diccionario"].column_dimensions["B"].width = 110
        # Links clicables en Excel
        col_link = [c for c in df.columns if c.startswith("Link")]
        if col_link and len(df) > 0:
            from openpyxl.utils import get_column_letter
            for c in col_link:
                j = list(df.columns).index(c) + 1
                letra = get_column_letter(j)
                for i in range(2, len(df) + 2):
                    cell = ws_a[f"{letra}{i}"]
                    if cell.value:
                        cell.hyperlink = cell.value
                        cell.style = "Hyperlink"

    buffer.seek(0)
    return buffer
