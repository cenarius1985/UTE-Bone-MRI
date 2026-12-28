"""
Huella determinista de un k-space inyectable (numpy puro).

Todo lo que el asistente LLM "sabe" del dato sale de aquí — el LLM NO
inspecciona el array: recibe hechos medidos (formas, ceros por eje →
Partial Fourier, tamaños típicos de bobinas/frames) y sobre eso razona.
"""

import logging
from typing import Dict, Optional

import numpy as np

from .cargar_kspace import cargar_array
from . import trayectorias as tj

logger = logging.getLogger(__name__)


def _stats_eje(arr: np.ndarray) -> list:
    """Por eje: tamaño, % de filas/planos completamente en cero (hint PF o
    eje vacío) y % de energía."""
    stats = []
    total = float(np.sum(np.abs(arr) ** 2)) or 1.0
    for ax in range(arr.ndim):
        n = arr.shape[ax]
        # filas nulas a lo largo de este eje (muestra el patrón de ceros)
        planos = [np.all(np.take(arr, i, axis=ax) == 0) for i in range(min(n, 512))]
        muestreo = len(planos)
        frac_ceros = float(np.mean(planos)) if planos else 0.0
        # energía proyectada al eje
        e = np.sum(np.abs(arr) ** 2, axis=tuple(a for a in range(arr.ndim) if a != ax))
        stats.append({
            "eje": ax, "tamano": int(n),
            "frac_planos_cero": round(frac_ceros, 4),
            "frac_muestreados": muestreo,
            "energia_max_min": [round(float(e.max() / total), 4),
                                round(float(e.min() / total), 6)],
        })
    return stats


def analizar(ruta_kspace: str, ruta_trayectoria: Optional[str] = None) -> Dict:
    """Huella completa del dato subido (k-space + trayectoria opcional).

    Los .dat Siemens se extraen PRIMERO con el lector iterativo del módulo
    cartesiano (O9): la huella reporta el k-space extraído MÁS el protocolo
    Phoenix (nombre, TR/TE, matriz, is_3d) — el asistente pasa de inferir
    a SABER.
    """
    if ruta_kspace.lower().endswith(".dat"):
        from .desde_dat import extraer_de_dat
        matriz, info_twix = extraer_de_dat(ruta_kspace)
        h = _huella_de_array(matriz, {"fuente": "twix"})
        h["twix"] = info_twix
        h["sugerencias"]["dims_automaticas"] = info_twix["dims_automaticas"]
        h["sugerencias"]["trayectoria_sugerida"] = "cartesiana"
        if ruta_trayectoria:
            try:
                from . import trayectorias as tj
                traj = tj.cargar_trayectoria(ruta_trayectoria)
                h["trayectoria"] = tj.clasificar(traj)
                h["trayectoria"]["n_muestras_total"] = int(len(traj))
            except Exception as exc:
                h["trayectoria"] = {"error": str(exc)[:200]}
        return h
    arr, meta = cargar_array(ruta_kspace)
    h = _huella_de_array(arr, meta)
    if "epi" in meta:
        h["epi"] = meta["epi"]
    if ruta_trayectoria:
        try:
            traj = tj.cargar_trayectoria(ruta_trayectoria)
            h["trayectoria"] = tj.clasificar(traj)
            h["trayectoria"]["n_muestras_total"] = int(len(traj))
        except Exception as exc:  # trayectoria ilegible: se reporta, no aborta
            h["trayectoria"] = {"error": str(exc)[:200]}
    return h


def _huella_de_array(arr: np.ndarray, meta: Dict) -> Dict:
    huella = {
        "archivo": {
            "fuente": meta.get("fuente"),
            "dataset_variable": meta.get("dataset") or meta.get("variable"),
            "datasets_variables": meta.get("datasets") or meta.get("variables"),
        },
        "shape": list(arr.shape),
        "ndim": int(arr.ndim),
        "dtype": str(arr.dtype),
        "es_complejo": bool(np.iscomplexobj(arr)),
        "mb": round(float(arr.nbytes) / 1024 / 1024, 2),
        "stats_por_eje": _stats_eje(arr),
        "rango_abs": [float(np.abs(arr).min()), float(np.abs(arr).max())],
        "centro_energia": None,
    }
    # ¿El pico de energía está centrado (DC en el medio)? → IFFT directa;
    # si está en un borde → hay que roll (como CenterCol del twix).
    idx = np.unravel_index(np.argmax(np.abs(arr)), arr.shape)
    huella["argmax_abs"] = [int(i) for i in idx]
    huella["centrado"] = [
        abs(int(i) - arr.shape[a] // 2) <= max(1, arr.shape[a] // 10)
        for a, i in enumerate(idx)
    ]

    # Heurísticas para el asistente (sugerencias, no decisiones):
    s = arr.shape
    huella["sugerencias"] = {
        "eje_readout_probable": int(np.argmax(s)) if s else None,
        "ejes_candidatos_bobina": [
            int(a) for a, n in enumerate(s) if 2 <= n <= 64 and
            not huella["stats_por_eje"][a]["frac_planos_cero"] > 0.9
        ][:3],
        "ejes_candidatos_frame": [
            int(a) for a, n in enumerate(s) if 2 <= n <= 64
        ][:3],
        "pivotes_pf": [
            st["eje"] for st in huella["stats_por_eje"]
            if 0.05 < st["frac_planos_cero"] < 0.6
        ],
    }

    return huella
