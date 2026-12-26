"""
Datos de las gráficas de distribución de una sesión de mapas T2*.

Son LAS MISMAS series que dibuja el informe PDF (`reporte_service`): el
histograma propio de cada serie, la fracción de píxeles en escala logarítmica,
la distribución acumulada y la señal media por eco —aquí en bruto, para que la
interfaz las trace en el navegador. El informe toma de este módulo los bordes
del histograma logarítmico y la señal media, de modo que la web y el PDF no
pueden divergir.
"""

from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

from app.services.export_service import MapaT2, mapas_de_la_sesion, serie_del_mapa

#: Bins del histograma logarítmico, como en el informe.
LOG_BINS = 50

#: Máximo de puntos de la distribución acumulada que viaja a la interfaz: por
#: encima se guardan uno de cada tantos, siempre el primero y el último.
MAX_PUNTOS_ACUMULADA = 2000

LOG_NO_DISPONIBLE = "No disponible (sin píxeles ajustados, valores ≤ 0 o rango degenerado)"


# ── Señal por eco ────────────────────────────────────────────────────────────


def senal_media(
    m: MapaT2, cache: Optional[Dict[Any, Any]] = None,
) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """
    (te_us, media, desviación) de la señal de los píxeles AJUSTADOS del mapa en
    cada eco —la entrada real del ajuste, en cuentas. None si la serie con la
    que se calculó ya no está en disco.

    `cache`, si se pasa, guarda la serie leída de disco por mapa (el informe
    reutiliza la suya).
    """
    clave = ("serie", m.t2_map_id)
    if cache is not None and clave in cache:
        serie = cache[clave]
    else:
        serie = serie_del_mapa(m)
        if cache is not None:
            cache[clave] = serie
    fitted = m.arrays()["clasif"]["fitted_mask"]
    if serie is None or not fitted.any():
        return None
    signal, te_us = serie
    s = signal[fitted].astype(float)            # (n píxeles, n ecos)
    return np.asarray(te_us, dtype=float), s.mean(axis=0), s.std(axis=0)


def nota_senal() -> str:
    """Qué corrección por saturación T1 aplica el ajuste sobre esta señal."""
    try:
        from saturacion_tr import descripcion
        desc = descripcion()
    except Exception:
        return "La señal graficada es la cruda de la serie, antes de la corrección del ajuste."
    if "sin corregir" in desc:
        return ("La señal graficada es exactamente la que entra al ajuste. Corrección por saturación T1: "
                "ninguna (protocolo de TR fijo).")
    return "La señal graficada es la cruda de la serie. El ajuste aplica además: " + desc


# ── Histograma logarítmico ───────────────────────────────────────────────────


def bordes_log(mapas: Sequence[MapaT2]) -> Optional[np.ndarray]:
    """
    Bordes comunes (LOG_BINS + 1) del histograma logarítmico: van del mínimo al
    máximo REALES de los T2* de las series —`logspace` no devuelve los extremos
    exactos, así que se fuerzan. None si no se puede construir (sin píxeles
    ajustados, valores ≤ 0 o rango degenerado).
    """
    vivos = [m for m in mapas if m.pixels().size]
    lo = min((float(m.pixels().min()) for m in vivos), default=0.0)
    hi = max((float(m.pixels().max()) for m in vivos), default=0.0)
    if not (vivos and lo > 0 and hi > lo):
        return None
    edges = np.logspace(np.log10(lo), np.log10(hi), LOG_BINS + 1)
    edges[0], edges[-1] = lo, hi
    if not bool((np.diff(edges) > 0).all()):
        return None
    return edges


# ── La sesión completa ───────────────────────────────────────────────────────


def distribucion_de_la_sesion(t2_map_id: str) -> Dict[str, Any]:
    """
    Los datos de las gráficas de la sesión del mapa pedido (misma reconstrucción
    y misma segmentación: Total, Water y Fat comparables píxel a píxel).

    Levanta StatsInvalidIdError / StatsNotFoundError si el id no es válido o el
    mapa no existe (los mismos errores que el resto de `/t2-map`).
    """
    mapas = mapas_de_la_sesion(t2_map_id)
    edges = bordes_log(mapas)
    centros = np.sqrt(edges[:-1] * edges[1:]) if edges is not None else None
    cache: Dict[Any, Any] = {}
    series = []
    for m in mapas:
        st = m.stats()
        hist = st.get("histogram") or {}
        px = m.pixels()

        acumulada = None
        log = None
        if px.size:
            # Acumulada: los T2* ordenados. Si son muchos, uno de cada tantos
            # (la curva es una escalera: entre dos puntos guardados sólo
            # sube, y como mucho 1/MAX_PUNTOS del total).
            xs = np.sort(px)
            n = xs.size
            if n > MAX_PUNTOS_ACUMULADA:
                idx = np.unique(np.linspace(0, n - 1, MAX_PUNTOS_ACUMULADA).astype(int))
            else:
                idx = np.arange(n)
            acumulada = {
                "t2_us": np.round(xs[idx], 3).tolist(),
                "porcentaje": np.round((idx + 1) / n * 100.0, 3).tolist(),
            }
            if centros is not None:
                frac = np.histogram(px, bins=edges)[0] / n
                log = {
                    "centros_us": np.round(centros, 3).tolist(),
                    "fraccion": np.round(frac, 6).tolist(),
                }

        senal = senal_media(m, cache)
        series.append({
            "t2_map_id": m.t2_map_id,
            "serie": m.serie,
            "label": m.label(),
            "n_pixels": int(st.get("n_pixels_fitted") or 0),
            "t2_median_us": st.get("t2_median_us"),
            "histograma": (
                {"bins_us": [float(v) for v in hist["bins_us"]],
                 "counts": [int(v) for v in hist["counts"]]}
                if hist.get("counts") else None
            ),
            "log": log,
            "acumulada": acumulada,
            "senal_por_eco": None if senal is None else {
                "te_us": np.round(senal[0], 2).tolist(),
                "media": np.round(senal[1], 2).tolist(),
                "std": np.round(senal[2], 2).tolist(),
            },
        })
    return {
        "t2_map_id": t2_map_id,
        "series": series,
        "log_no_disponible": None if edges is not None else LOG_NO_DISPONIBLE,
        "nota_senal": nota_senal(),
    }
