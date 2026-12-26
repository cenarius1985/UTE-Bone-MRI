"""
Trayectorias para reconstrucción libre: generadores paramétricos, carga de
archivos y DETECTOR automático (cartesiana vs radial vs espiral) con
evidencia numérica — la base para que el asistente LLM no alucine.

Las trayectorias salen en radianes. El coordinador las convierte a ciclos por píxel.
"""

import logging
import os
from typing import Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)


# ── Generadores ──────────────────────────────────────────────────────────────

def generar_radial(
    spokes: int,
    puntos: int,
    angulo_inicio_grados: float = 0.0,
    golden: bool = True,
) -> np.ndarray:
    """Radial 2D: `spokes` radios × `puntos` muestras → (muestras, 2).

    golden=True usa el ángulo dorado (111.25°) para distribuir los spokes
    (patrón golden-angle, típico en cine/CT); si no, ángulos equidistantes.
    Cada radio recorre r ∈ [-1, 1] (el DC al centro) y luego se normaliza a
    [-π, π].
    """
    if golden:
        deltas = np.arange(spokes) * 111.246117975  # ángulo dorado, grados
    else:
        deltas = np.arange(spokes) * (180.0 / max(spokes, 1))
    angulos = np.deg2rad(angulo_inicio_grados + deltas)
    r = np.linspace(-1.0, 1.0, puntos)
    kx = (r[None, :] * np.cos(angulos)[:, None]).ravel()
    ky = (r[None, :] * np.sin(angulos)[:, None]).ravel()
    traj = np.stack([kx, ky], axis=1).astype(np.float32)
    return normalizar(traj)


def generar_espiral(
    vueltas: float,
    puntos: int,
    interleaves: int = 1,
) -> np.ndarray:
    """Espiral arquímedes 2D: r = a·θ con `vueltas` rotaciones.

    interleaves>1 genera espirales entrelazadas (rotadas 2π/interleaves),
    el patrón clásico de espiral multi-shot.
    """
    thetas = np.linspace(0.0, 2 * np.pi * vueltas, puntos)
    r = np.linspace(0.0, 1.0, puntos)  # arquímedes: r ∝ θ (muestreo uniforme)
    kxs, kys = [], []
    for i in range(interleaves):
        off = 2 * np.pi * i / interleaves
        kxs.append(r * np.cos(thetas + off))
        kys.append(r * np.sin(thetas + off))
    traj = np.stack([np.concatenate(kxs), np.concatenate(kys)],
                    axis=1).astype(np.float32)
    return normalizar(traj)


def normalizar(traj: np.ndarray) -> np.ndarray:
    """Escala a [-π, π] por el máximo |k| (misma convención del radial)."""
    m = float(np.max(np.abs(traj))) or 1.0
    return (traj / m * np.pi).astype(np.float32)


# ── Carga desde archivo ──────────────────────────────────────────────────────

def cargar_trayectoria(ruta: str, claves: Optional[List[str]] = None) -> np.ndarray:
    """Carga (muestras, 2|3) desde .npy/.h5/.mat y normaliza a [-π, π].

    En .mat/.h5 busca claves kx/ky(/kz) (o las dadas); si el array es una
    sola matriz (n, 2|3), se usa tal cual.
    """
    ext = os.path.splitext(ruta)[1].lower()
    if ext == ".npy":
        arr = np.load(ruta, allow_pickle=False)
    elif ext in (".h5", ".hdf5"):
        import h5py
        with h5py.File(ruta, "r") as f:
            if claves and all(c in f for c in claves):
                arr = np.stack([np.asarray(f[c][...]).ravel() for c in claves], axis=1)
            else:
                nombre = max(f.keys(), key=lambda k: np.prod(getattr(f[k], "shape", (0,))))
                arr = np.asarray(f[nombre][...])
    elif ext == ".mat":
        from scipy.io import loadmat
        datos = loadmat(ruta)
        if claves and all(c in datos for c in claves):
            arr = np.stack([np.asarray(datos[c]).ravel() for c in claves], axis=1)
        else:
            cand = [v for k, v in datos.items()
                    if not k.startswith("__") and isinstance(v, np.ndarray)]
            arr = max(cand, key=lambda v: int(np.prod(v.shape)))
    else:
        raise ValueError(f"formato de trayectoria no soportado: {ext}")

    arr = np.asarray(arr, dtype=np.float64)
    if arr.ndim == 1:
        arr = arr[:, None]
    if arr.shape[-1] not in (2, 3):
        if arr.shape[0] in (2, 3):  # venía (2|3, n) transpuesta
            arr = arr.T
        else:
            raise ValueError(
                f"trayectoria con forma {arr.shape}: se espera (n, 2) o (n, 3)")
    return normalizar(arr.astype(np.float32))


# ── Detector (evidencia para el asistente) ───────────────────────────────────

def clasificar(traj: np.ndarray, max_muestras: int = 20000) -> Dict[str, object]:
    """Clasifica una trayectoria en {cartesiana, radial, espiral, otra}.

    Determinista, con evidencia numérica (lo que el LLM recibe como hecho):
      - cartesiana: los puntos caen en una grilla regular (pocos valores
        únicos por eje y n ≈ nx·ny).
      - radial: pocos ángulos únicos (spokes) con radios que atraviesan el
        centro (r pasa por valores negativos y positivos).
      - espiral: muchos ángulos únicos y radio correlacionado con el ángulo.
    """
    sub = traj
    if len(traj) > max_muestras:
        idx = np.linspace(0, len(traj) - 1, max_muestras).astype(int)
        sub = traj[idx]
    kx, ky = sub[:, 0], sub[:, 1]
    r = np.hypot(kx, ky)
    ang = np.arctan2(ky, kx)

    def _unicos(v, tol=np.pi / 1800):  # ~0.1° de tolerancia
        v = np.sort(v)
        if len(v) < 2:
            return len(v)
        return int(1 + np.sum(np.diff(v) > tol))

    ux, uy = _unicos(kx), _unicos(ky)
    n_ux_uy = ux * uy
    frac_grilla = n_ux_uy / max(len(sub), 1)

    u_ang = _unicos(ang)
    cruza_centro = float(np.mean(r < 0.15 * r.max()))

    evid = {
        "n_muestras": int(len(sub)),
        "valores_unicos_kx": ux,
        "valores_unicos_ky": uy,
        "fraccion_en_grilla": round(frac_grilla, 4),
        "angulos_unicos": u_ang,
        "fraccion_cerca_centro": round(cruza_centro, 4),
    }

    if frac_grilla > 0.85 and 0.8 <= frac_grilla <= 1.25 and min(ux, uy) > 1:
        return {"tipo": "cartesiana", "evidencia": evid,
                "estimado": {"n_kx": ux, "n_ky": uy}}
    if u_ang <= max(2 * np.sqrt(len(sub)), 512) and cruza_centro > 0.05:
        return {"tipo": "radial", "evidencia": evid,
                "estimado": {"spokes": max(1, u_ang // 2)}}
    # espiral: r crece con θ dentro de cada interleave — proxy global:
    corr = float(abs(np.corrcoef(np.linspace(0, 1, len(sub)), r)[0, 1]))
    evid["corr_posicion_radio"] = round(corr, 4)
    if corr > 0.85 and u_ang > 256:
        return {"tipo": "espiral", "evidencia": evid, "estimado": {}}
    return {"tipo": "otra", "evidencia": evid, "estimado": {}}


def desde_config(cfg: Dict, ruta_archivo: Optional[str] = None) -> Tuple[np.ndarray, Dict]:
    """Resuelve la trayectoria desde la config del job.

    cfg: {"tipo": "cartesiana|radial|espiral|archivo|auto", "params": {...}}
    Devuelve (traj (n,2) o None si cartesiana, info con clasificación).
    """
    tipo = cfg.get("tipo", "auto")
    params = cfg.get("params") or {}
    if tipo == "cartesiana":
        return None, {"tipo": "cartesiana", "origen": "config"}
    if tipo == "radial":
        traj = generar_radial(
            spokes=int(params.get("spokes", 64)),
            puntos=int(params.get("puntos", 256)),
            angulo_inicio_grados=float(params.get("angulo_inicio_grados", 0)),
            golden=bool(params.get("golden", True)),
        )
        return traj, {"tipo": "radial", "origen": "generador", "params": params}
    if tipo == "espiral":
        traj = generar_espiral(
            vueltas=float(params.get("vueltas", 8)),
            puntos=int(params.get("puntos", 1024)),
            interleaves=int(params.get("interleaves", 1)),
        )
        return traj, {"tipo": "espiral", "origen": "generador", "params": params}
    if tipo == "archivo":
        if not ruta_archivo:
            raise ValueError("trayectoria tipo 'archivo' sin archivo subido")
        traj = cargar_trayectoria(ruta_archivo, params.get("claves"))
        info = clasificar(traj)
        info["origen"] = "archivo"
        info["ruta"] = ruta_archivo
        return traj, info
    if tipo == "auto":
        if not ruta_archivo:
            raise ValueError(
                "trayectoria 'auto' requiere archivo de trayectoria o "
                "declarar el tipo explícito")
        traj = cargar_trayectoria(ruta_archivo)
        info = clasificar(traj)
        info["origen"] = "archivo+auto"
        return traj, info
    raise ValueError(f"tipo de trayectoria desconocido: {tipo}")
