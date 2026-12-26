"""
Encuadre de las imágenes de mapas-t2 en la máscara.

Hasta el 2026-12-10 las imágenes del módulo (mapa T2* sobre la anatomía, vista
previa, mapa PI, collage de la separación y vista previa de la segmentación)
mostraban el campo de visión completo: con la máscara ocupando ~35 px de los
256, el hueso quedaba del tamaño de una uña y no se veía nada del mapa. El
informe PDF ya recortaba todas sus láminas alrededor de la segmentación; este
módulo es esa misma caja, ahora para todas las imágenes.

Decisiones:
  * La caja sigue al hueso: cuadrada, 30 % de margen a cada lado —la regla del
    informe, salvo que SIN su piso de 32 px (ver `LADO_MINIMO_RECORTE`). Un
    hueso grande y uno pequeño ocupan lo mismo en la ventana; sólo cambia cuánto
    se agranda cada píxel.
  * La caja sale de la segmentación que el job registra, así el zoom es el
    MISMO para el total, el agua, la grasa y el PI de una sesión. Si esa
    segmentación ya no existe, de los píxeles del propio job.
  * Agrandar es NEAREST con un factor entero: cada píxel de la matriz queda
    como un bloque n×n contiguo. Nunca se interpolan valores que no existen.
"""

import json
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

# Los dos encuadres que aceptan las rutas de imagen (`overlay`, `pi-overlay`).
ENCUADRE_MASCARA = "mascara"
ENCUADRE_COMPLETA = "completa"

MARGEN_RECORTE = 0.30          # a cada lado, como en el informe
# Sin piso: la caja se ajusta al tamaño real del hueso. El informe no agranda
# cajas menores de 32 px (su regla de siempre, `reporte_service._recorte`), pero
# los huesos del proyecto miden 20–27 px en los 256×256 reconstruidos: con ese
# piso los tres quedaban con la MISMA caja de 51 px y el zoom no se adaptaba.
LADO_MINIMO_RECORTE = 1

# Lado aproximado (px) de la imagen guardada una vez recortada.
LADO_OBJETIVO_PX = 512         # overlays y vistas previas
LADO_OBJETIVO_FIGURA_PX = 1024  # figura de publicación del PI
LADO_OBJETIVO_PANEL_PX = 256   # cada panel del collage

Recorte = Tuple[int, int, int, int]   # (y0, y1, x0, x1)


def recorte_de_mascara(
    mascaras: Sequence[Optional[np.ndarray]], forma: Tuple[int, int],
    margen: float = MARGEN_RECORTE, min_lado: int = LADO_MINIMO_RECORTE,
) -> Recorte:
    """
    (y0, y1, x0, x1): caja CUADRADA que encierra los píxeles marcados, con un
    margen a cada lado. Es el zoom de todas las imágenes del módulo y de todos
    los mapas del informe (que pasa su propio `min_lado`).

    Manda el eje mayor del hueso: la ventana de las imágenes es cuadrada, así
    que un hueso alto y angosto se ve del mismo tamaño con una caja por eje, y
    la caja cuadrada conserva el contexto alrededor.
    """
    union = np.zeros(forma, bool)
    for m in mascaras:
        if m is not None and m.shape == forma:
            union |= m.astype(bool)
    ys, xs = np.where(union)
    if ys.size == 0:
        return 0, forma[0], 0, forma[1]
    lado = int(min(forma[0], round(max(ys.max() - ys.min() + 1, xs.max() - xs.min() + 1, min_lado) * (1 + 2 * margen))))
    cy, cx = (ys.min() + ys.max() + 1) / 2, (xs.min() + xs.max() + 1) / 2
    y0 = int(max(0, min(round(cy - lado / 2), forma[0] - lado)))
    x0 = int(max(0, min(round(cx - lado / 2), forma[1] - lado)))
    return y0, y0 + lado, x0, x0 + lado


def factor_de_ampliacion(lado: int, objetivo_px: int) -> int:
    """Entero que deja el lado recortado en ~`objetivo_px`; 1 si ya es mayor."""
    if lado <= 0:
        return 1
    return max(1, int(round(objetivo_px / lado)))


def recortar(arr: np.ndarray, recorte: Recorte) -> np.ndarray:
    """`arr[y0:y1, x0:x1]` — sirve para (Ny, Nx) y para (Ny, Nx, C)."""
    y0, y1, x0, x1 = recorte
    return arr[y0:y1, x0:x1]


def ampliar(arr: np.ndarray, factor: int) -> np.ndarray:
    """
    NEAREST con factor entero en los dos ejes espaciales. Sirve para (Ny, Nx)
    y para (Ny, Nx, C): el color viaja con el píxel.
    """
    if factor == 1:
        return arr
    return np.repeat(np.repeat(arr, factor, axis=0), factor, axis=1)


def recorte_con_encuadre(job: Path, encuadre: str) -> Optional[Recorte]:
    """La caja si el encuadre pedido es «mascara»; None (imagen completa) si no."""
    if encuadre != ENCUADRE_MASCARA:
        return None
    return recorte_del_job(job)


def _hay_pixeles(mascara: Optional[np.ndarray]) -> bool:
    return mascara is not None and bool(mascara.any())


def recorte_de_segmentacion(
    segmentation_ref: Optional[str],
    forma: Tuple[int, int],
    mascara_propia: Optional[np.ndarray] = None,
) -> Optional[Recorte]:
    """
    Caja de la segmentación `segmentation_ref` (cortical + médula) si existe,
    su forma coincide y tiene píxeles; si no, la de `mascara_propia`. None si
    no hay ninguna máscara con píxeles: nada que encuadrar.
    """
    if segmentation_ref:
        # Import local: export_service importa pandas/openpyxl y no hace falta
        # cargarlos para encuadrar una imagen.
        from app.services.export_service import mascaras_segmentacion

        cortical, medula, _ = mascaras_segmentacion(segmentation_ref, forma)
        if _hay_pixeles(cortical) or _hay_pixeles(medula):
            return recorte_de_mascara([cortical, medula], forma)
    if not _hay_pixeles(mascara_propia):
        return None
    return recorte_de_mascara([mascara_propia], forma)


# Archivos pequeños (máscaras y mapas 2D) de los que se saca la forma del job
# sin cargar las series completas.
_ARCHIVOS_DE_FORMA = ("valid_mask.npy", "df_hz.npy", "PDFF_percent.npy", "T2_map.npy")


def _leer_meta(job: Path) -> Dict[str, Any]:
    try:
        meta = json.loads((job / "metadata.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
    return meta if isinstance(meta, dict) else {}


def _forma_del_job(job: Path) -> Optional[Tuple[int, int]]:
    for nombre in _ARCHIVOS_DE_FORMA:
        p = job / nombre
        if not p.is_file():
            continue
        try:
            arr = np.load(p)
        except Exception:
            continue
        if arr.ndim >= 2:
            return tuple(arr.shape[-2:])
    return None


def _mascara_propia(job: Path, forma: Tuple[int, int]) -> Optional[np.ndarray]:
    """Los píxeles del propio job: `valid_mask` de un mapa T2*; donde hmrGC
    dejó señal en una separación agua/grasa."""
    p = job / "valid_mask.npy"
    if p.is_file():
        try:
            arr = np.load(p).astype(bool)
        except Exception:
            return None
        return arr if arr.shape == forma else None
    p = job / "water_complex.npy"
    if p.is_file():
        try:
            w = np.load(p)
        except Exception:
            return None
        if w.ndim < 2 or tuple(w.shape[-2:]) != forma:
            return None
        return np.isfinite(w) & (np.abs(w) > 0)
    return None


def recorte_del_job(job: Path) -> Optional[Recorte]:
    """
    Caja de encuadre de las imágenes de un job terminado (mapa T2* o
    separación agua/grasa): la de la segmentación que registra en
    `refs.segmentation_ref` o, si ya no está, la de sus propios píxeles.
    None si no hay ninguna máscara con píxeles (la imagen sale completa).
    """
    forma = _forma_del_job(job)
    if forma is None:
        return None
    refs = _leer_meta(job).get("refs")
    ref = refs.get("segmentation_ref") if isinstance(refs, dict) else None
    return recorte_de_segmentacion(ref, forma, _mascara_propia(job, forma))


def recorte_como_dict(recorte: Optional[Recorte]) -> Optional[Dict[str, int]]:
    """El recorte en la forma en que viaja al frontend y al metadata."""
    if recorte is None:
        return None
    y0, y1, x0, x1 = (int(v) for v in recorte)
    return {"y0": y0, "y1": y1, "x0": x0, "x1": x1}


def _encuadre_valido(valor: Any) -> Optional[str]:
    return valor if valor in (ENCUADRE_MASCARA, ENCUADRE_COMPLETA) else None


def overlay_params_del_mapa(job: Path) -> Optional[Dict[str, Any]]:
    """
    Parámetros con los que está pintado el overlay T2* guardado de un mapa:
    los del último repintado (`overlay_params`) o, si nunca se repintó, los
    del cálculo. `encuadre` es None en los mapas anteriores al encuadre: su
    imagen está completa.
    """
    meta = _leer_meta(job)
    if not meta:
        return None
    ov = meta.get("overlay_params")
    if isinstance(ov, dict):
        return {**ov, "encuadre": _encuadre_valido(ov.get("encuadre"))}
    st = meta.get("stats") if isinstance(meta.get("stats"), dict) else {}
    imagenes = meta.get("imagenes") if isinstance(meta.get("imagenes"), dict) else {}
    return {
        "vmin_us": st.get("vmin_us"),
        "vmax_us": st.get("vmax_us"),
        "colormap": "viridis",
        "alpha": 0.65,
        "base_te_us": None,
        "encuadre": _encuadre_valido(imagenes.get("encuadre")),
    }
