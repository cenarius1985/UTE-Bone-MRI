"""
Exportación de datos tabulados: Excel por análisis y Excel general.

POR QUÉ
-------
El Excel anterior traía una fracción de lo que el módulo calcula, y nada
llevaba el id del sujeto: salía como `t2_2026…_e40349.xlsx` y las hojas sólo
tenían x, y, T2. Con 22 sujetos × 3 mapas no hay forma de saber de quién es un
archivo sin abrirlo, ni de juntar los datos de todos sin ir pegando a mano.

Aquí vive todo lo que se exporta, en dos presentaciones:

  `excel_analisis(t2_map_id)`   — un libro por análisis, con su sesión completa
                                   (Total / Water / Fat de la misma segmentación).
  `excel_general(...)`          — un libro con TODOS los análisis de TODOS los
                                   sujetos, cruzados por `id_sujeto`.

REGLAS
------
- Toda hoja de datos lleva `id_sujeto` (== `Paciente.codigo_estudio`) y los ids
  de los análisis de los que salió: cualquier fila, separada de su archivo,
  sigue diciendo de quién es.
- Los números son los mismos que la interfaz: el histograma de la hoja
  `Distribucion` es exactamente el del gráfico «Distribución T2* (µs) —
  histogramas superpuestos» (50 bins por serie).
- Los píxeles con ajuste divergido (T2 ~1e18 µs) no van a la hoja de píxeles
  ajustados —una celda con 1e18 es basura con formato de dato— pero sí se
  exportan aparte, rotulados, en `Pixeles_no_ajustados`.
- Nada de esto recalcula un ajuste: sólo lee lo que ya está en disco.
"""

from __future__ import annotations

import io
import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from app.core.config import MAPAS_T2_DIR, TIMEZONE
from app.core.identidad import id_sujeto_de, nombre_archivo
from app.core.storage import iter_job_dirs, resolve_job_path
from app.services.fuente_datos import (
    ORIGEN_SERIE_SINTETICA,
    SERIES_DESCRIPTOR,
    leer_descriptor_serie,
)
from app.services.stats_service import (
    StatsNotFoundError,
    _job_dir,
    _load_meta,
    classify_pixels,
    stats_de_job,
)


# ── Constantes ────────────────────────────────────────────────────────────────

#: Bins por serie del histograma «Distribución T2*» (mismo default que la
#: interfaz: `getStats(id)` sin `hist_bins`).
HIST_BINS = 50

#: Bins de la tabla con ejes comunes para las tres series.
N_BINS_COMUNES = 50

#: Percentiles que se tabulan (p1 … p99).
PERCENTILES = list(range(1, 100))

SERIES_ORDEN = ("total", "water", "fat")
SERIE_LABEL = {"total": "Total", "water": "Water", "fat": "Fat"}

#: Excel no acepta hojas de más de 31 caracteres.
_MAX_HOJA = 31

_COL_ID = ["id_sujeto", "carpeta_reconstruccion", "t2_map_id", "serie"]

_COLS_DISTRIBUCION = _COL_ID + [
    "bin_idx", "bin_left_us", "bin_right_us", "bin_center_us", "bin_width_us",
    "count", "fraccion", "densidad_por_us",
]


def serie_de(job_id: str) -> str:
    """`t2w_` → water, `t2f_` → fat, cualquier otro `t2*` → total."""
    if job_id.startswith("t2w_"):
        return "water"
    if job_id.startswith("t2f_"):
        return "fat"
    return "total"


def hora_de(carpeta: Optional[str]) -> Optional[str]:
    """`221657_TIBIA-…` → `22:16:57` (hora de adquisición del nombre)."""
    if not carpeta or len(carpeta) < 6 or not carpeta[:6].isdigit():
        return None
    h = carpeta[:6]
    return f"{h[0:2]}:{h[2:4]}:{h[4:6]}"


def _json(v: Any) -> Any:
    """Listas y diccionarios viajan como texto JSON; el resto, tal cual."""
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False, default=str)
    return v


def _jobs() -> List[Tuple[str, Path]]:
    """
    (job_id, carpeta) de todos los jobs de disco.

    Se pide UNA vez por libro y se pasa a las funciones que lo necesitan: en un
    volumen de Docker sobre Windows cada recorrido del árbol cuesta, y
    resolverlo por mapa serían decenas de recorridos.
    """
    return list(iter_job_dirs())


# ── Un mapa T2 y lo que de él se puede leer ───────────────────────────────────


@dataclass
class MapaT2:
    """Un job `t2*` de disco: su metadata y acceso perezoso a sus arrays."""

    t2_map_id: str
    serie: str
    job_dir: Path
    meta: dict
    id_sujeto: str
    carpeta: str
    fecha_recon: Optional[str]
    created_at: Optional[str]
    segmentation_ref: Optional[str]
    wf_ref: Optional[str]
    stats_cache: Optional[dict] = field(default=None, repr=False)
    arrays_cache: Optional[dict] = field(default=None, repr=False)

    def stats(self) -> dict:
        """Los mismos stats que `/t2-map/{id}/stats` (cacheados)."""
        if self.stats_cache is None:
            self.stats_cache = stats_de_job(self.job_dir, self.t2_map_id, hist_bins=HIST_BINS)
        return self.stats_cache

    def arrays(self) -> dict:
        """T2_map, valid_mask, R2_map, T2_std_map y la clasificación píxel a
        píxel (cacheados: se leen una sola vez)."""
        if self.arrays_cache is None:
            T2 = np.load(self.job_dir / "T2_map.npy")
            valid_mask = np.load(self.job_dir / "valid_mask.npy").astype(bool)
            self.arrays_cache = {
                "T2": T2,
                "valid_mask": valid_mask,
                "clasif": classify_pixels(T2, valid_mask),
                "R2": self.imagen("R2_map.npy"),
                "T2_std": self.imagen("T2_std_map.npy"),
            }
        return self.arrays_cache

    def pixels(self) -> np.ndarray:
        """T2* (µs) de los píxeles ajustados y no divergidos."""
        return self.arrays()["clasif"]["pixels"]

    def imagen(self, nombre: str) -> Optional[np.ndarray]:
        p = self.job_dir / nombre
        return np.load(p) if p.is_file() else None

    def label(self) -> str:
        return SERIE_LABEL[self.serie]


def cargar_mapa(t2_map_id: str, job_dir: Path) -> Optional[MapaT2]:
    """None si la carpeta no es un mapa T2 con datos (sin T2_map.npy o sin
    metadata legible)."""
    if not (job_dir / "T2_map.npy").is_file():
        return None
    try:
        meta = _load_meta(job_dir)
    except Exception:
        return None
    inp = meta.get("input") or {}
    refs = meta.get("refs") or {}
    carpeta = inp.get("folder") or ""
    return MapaT2(
        t2_map_id=t2_map_id,
        serie=serie_de(t2_map_id),
        job_dir=job_dir,
        meta=meta,
        id_sujeto=id_sujeto_de(carpeta),
        carpeta=carpeta,
        fecha_recon=inp.get("date"),
        created_at=meta.get("created_at"),
        segmentation_ref=refs.get("segmentation_ref"),
        wf_ref=refs.get("wf_ref"),
    )


def _clave_sesion(m: MapaT2) -> tuple:
    return (m.fecha_recon, m.carpeta, m.segmentation_ref)


def _gana(m: MapaT2, actual: MapaT2, pedido: Optional[MapaT2]) -> bool:
    """Si `m` reemplaza a `actual` como el representante de su serie."""
    if pedido is not None:
        if m is pedido:
            return True
        if actual is pedido:
            return False
    return (m.created_at or "") > (actual.created_at or "")


def _uno_por_serie(mapas: Iterable[MapaT2], pedido: Optional[MapaT2] = None) -> List[MapaT2]:
    """De cada serie deja UN mapa: el pedido si es de esa serie, si no el más
    reciente. Total / Water / Fat superpuestos exigen un mapa por serie."""
    elegidos: Dict[str, MapaT2] = {}
    for m in mapas:
        actual = elegidos.get(m.serie)
        if actual is None or _gana(m, actual, pedido):
            elegidos[m.serie] = m
    return [elegidos[s] for s in SERIES_ORDEN if s in elegidos]


def _separacion_mas_reciente(mapas: Iterable[MapaT2]) -> Optional[str]:
    """El `wf_ref` del mapa separado más reciente, o None si no hay ninguno."""
    separados = [m for m in mapas if m.wf_ref]
    if not separados:
        return None
    return max(separados, key=lambda m: m.created_at or "").wf_ref


def _no_mixtas(candidatos: Sequence[MapaT2], ancla: MapaT2) -> List[MapaT2]:
    """
    Deja los mapas comparables con `ancla`, sin mezclar separaciones.

    Water y Fat nacen de UN job hmrGC (`wf_ref`): el water de uno y el fat de
    otro no son la misma medida, y ponerlos en una misma tabla los hace pasar
    por una sesión. Manda la separación del ancla; si el ancla es el Total
    (serie medida, que no nace de separación), la más reciente. Sin ninguna
    separación conocida se devuelven todos.
    """
    sep = ancla.wf_ref
    if sep is None:
        if ancla.serie != "total":
            return list(candidatos)
        sep = _separacion_mas_reciente(candidatos)
        if sep is None:
            return list(candidatos)
    return [m for m in candidatos if m.serie == "total" or m.wf_ref == sep]


def _sesiones_por_separacion(grupo: List[MapaT2]) -> List[List[MapaT2]]:
    """
    Las sesiones de una misma reconstrucción + segmentación: una por separación
    agua/grasa, la más reciente primero. Los mapas Total (serie medida) van con
    todas; los Water / Fat sólo con los de su misma separación.
    """
    seps: List[str] = []
    for m in sorted(grupo, key=lambda x: x.created_at or "", reverse=True):
        if m.wf_ref and m.wf_ref not in seps:
            seps.append(m.wf_ref)
    if not seps:
        return [_uno_por_serie(grupo)]
    medidos = [m for m in grupo if m.serie == "total"]
    sin_separacion = [m for m in grupo if m.serie != "total" and not m.wf_ref]
    sesiones = [
        _uno_por_serie(medidos + [m for m in grupo if m.wf_ref == s]) for s in seps
    ]
    if sin_separacion:
        sesiones.append(_uno_por_serie(medidos + sin_separacion))
    return sesiones


def mapas_de_la_sesion(
    t2_map_id: str, jobs: Optional[Sequence[Tuple[str, Path]]] = None,
) -> List[MapaT2]:
    """
    Los mapas T2 de la sesión del mapa pedido: misma reconstrucción (fecha y
    carpeta) y misma segmentación —que es lo que los hace comparables píxel a
    píxel— y la misma separación agua/grasa. El pedido siempre va; a lo sumo uno
    por serie, ordenado Total, Water, Fat.

    Levanta StatsInvalidIdError / StatsNotFoundError si el id no es válido o el
    mapa no existe.
    """
    principal = cargar_mapa(t2_map_id, _job_dir(t2_map_id))
    assert principal is not None  # _job_dir ya exigió T2_map.npy
    if principal.segmentation_ref is None:
        return [principal]

    clave = _clave_sesion(principal)
    candidatos = [principal]
    for jid, d in (jobs if jobs is not None else _jobs()):
        if jid == t2_map_id or not jid.startswith("t2"):
            continue
        m = cargar_mapa(jid, d)
        if m is not None and _clave_sesion(m) == clave:
            candidatos.append(m)
    return _uno_por_serie(_no_mixtas(candidatos, principal), principal)


def listar_mapas(
    fecha_desde: Optional[str] = None,
    fecha_hasta: Optional[str] = None,
    id_sujeto: Optional[str] = None,
    jobs: Optional[Sequence[Tuple[str, Path]]] = None,
) -> List[MapaT2]:
    """
    Todos los mapas T2 de disco, ordenados por sujeto → reconstrucción → serie.

    `fecha_desde` / `fecha_hasta` (YYYY-MM-DD, inclusivos) filtran por la fecha
    en que se CREÓ el análisis —no la de la reconstrucción—: sirve para llevarse
    sólo lo calculado a partir de cierto día.
    """
    out: List[MapaT2] = []
    for jid, d in (jobs if jobs is not None else _jobs()):
        if not jid.startswith("t2"):
            continue
        m = cargar_mapa(jid, d)
        if m is None:
            continue
        if id_sujeto and m.id_sujeto != id_sujeto:
            continue
        dia = (m.created_at or "")[:10]
        if fecha_desde and (not dia or dia < fecha_desde):
            continue
        if fecha_hasta and (not dia or dia > fecha_hasta):
            continue
        out.append(m)
    out.sort(key=lambda m: (
        m.id_sujeto, m.carpeta, m.created_at or "", SERIES_ORDEN.index(m.serie),
    ))
    return out


def sesiones_de(mapas: Sequence[MapaT2]) -> List[List[MapaT2]]:
    """Agrupa mapas por sesión (reconstrucción + segmentación) y deja uno por
    serie en cada una. Ordenado por sujeto y reconstrucción.

    Si la sesión tiene más de una separación agua/grasa, sale una sesión POR
    separación (ver `_sesiones_por_separacion`): ninguna fila mezcla el water de
    un job hmrGC con el fat de otro."""
    grupos: Dict[tuple, List[MapaT2]] = {}
    for m in mapas:
        clave = (
            _clave_sesion(m) if m.segmentation_ref
            else (m.fecha_recon, m.carpeta, f"huerfano_{m.t2_map_id}")
        )
        grupos.setdefault(clave, []).append(m)
    ordenadas = sorted(
        grupos.values(),
        key=lambda g: (g[0].id_sujeto, g[0].fecha_recon or "", g[0].carpeta),
    )
    sesiones: List[List[MapaT2]] = []
    for g in ordenadas:
        sesiones.extend(_sesiones_por_separacion(g))
    return sesiones


# ── Separación agua/grasa de una sesión ───────────────────────────────────────


def separacion_de_la_sesion(
    mapas: Sequence[MapaT2], jobs: Optional[Sequence[Tuple[str, Path]]] = None,
) -> Optional[Dict[str, Any]]:
    """
    El job hmrGC (Etapa 6) de la sesión. Manda el que los mapas Water / Fat
    referencian: es el del que nacen sus series. Si no está en disco —o los
    mapas no lo referencian—, el que apunta a la misma segmentación y
    reconstrucción, el más reciente. None si la sesión se calculó sin
    separación.

    El referenciado se devuelve tal cual, sin mirar si hay otro más reciente en
    la sesión: los mapas de hmrGC que acompañan a un Water / Fat tienen que ser
    los de SU separación.
    """
    if not any(m.segmentation_ref or m.wf_ref for m in mapas):
        return None
    wf_ref = next((m.wf_ref for m in mapas if m.wf_ref), None)
    todos = list(jobs if jobs is not None else _jobs())

    if wf_ref:
        for jid, d in todos:
            if jid == wf_ref:
                meta = _load_meta(d)
                if meta:
                    return {"wf_id": jid, "job_dir": d, "meta": meta}

    claves = {_clave_sesion(m) for m in mapas}
    encontrados = []
    for jid, d in todos:
        if not jid.startswith("wf"):
            continue
        meta = _load_meta(d)
        inp = meta.get("input") or {}
        clave = (
            inp.get("date"), inp.get("folder"),
            (meta.get("refs") or {}).get("segmentation_ref"),
        )
        if clave not in claves:
            continue
        encontrados.append((jid, d, meta))
    if not encontrados:
        return None
    jid, d, meta = max(encontrados, key=lambda t: t[2].get("created_at") or "")
    return {"wf_id": jid, "job_dir": d, "meta": meta}


def mascaras_segmentacion(
    segmentation_ref: Optional[str],
    shape: Tuple[int, int],
    cache: Optional[Dict[Any, Any]] = None,
) -> Tuple[Optional[np.ndarray], Optional[np.ndarray], Optional[Path]]:
    """
    (cortical, médula, carpeta) de la segmentación, o (None, None, None) si no
    existe o su forma no coincide con la imagen.

    `cache` (diccionario del llamador) evita releer la misma máscara por cada
    mapa de la sesión.
    """
    if not segmentation_ref:
        return None, None, None
    clave = (segmentation_ref, shape)
    if cache is not None and clave in cache:
        return cache[clave]

    seg_dir = resolve_job_path(segmentation_ref)
    if seg_dir is None:
        resultado = (None, None, None)
    else:
        def _leer(nombre):
            p = seg_dir / nombre
            if not p.is_file():
                return None
            arr = np.load(p).astype(bool)
            return arr if arr.shape == shape else None

        resultado = (_leer("mask_cortical.npy"), _leer("mask_marrow.npy"), seg_dir)
    if cache is not None:
        cache[clave] = resultado
    return resultado


# ── Serie de señal por eco (entrada del ajuste) ───────────────────────────────


def serie_del_mapa(m: MapaT2) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """
    La serie multi-eco con la que se calculó el mapa, (Ny, Nx, Ne) en cuentas
    (mismo escalado que usó el ajuste) y sus TEs (µs).

    Water/fat leen su carpeta `only_*` de la separación; el total se resuelve
    con la misma preferencia que usó su propio ajuste (`resolver_serie`).

    None si la serie ya no está en disco o sus TEs no coinciden con los que
    registró el metadata: se exporta la señal REAL, no una parecida.
    """
    from app.services.t2_pixel_service import _escalar_a_cuentas, _load_series, resolver_serie

    inp = m.meta.get("input") or {}
    series_rel = inp.get("series_dir")
    if series_rel:
        series_dir = Path(MAPAS_T2_DIR) / series_rel
        if not series_dir.exists():
            return None
    else:
        date, folder = inp.get("date"), inp.get("folder")
        algorithm = inp.get("algoritmo")
        image_type = inp.get("image_type", "magnitude")
        if not (date and folder and algorithm):
            return None
        series_dir = resolver_serie(date, folder, algorithm, image_type, exigir_alineadas=True)
        if not series_dir.exists():
            return None

    try:
        signal, te_us = _load_series(series_dir)
        signal, _factor = _escalar_a_cuentas(signal)
    except Exception:
        return None
    if signal.shape[:2] != m.arrays()["T2"].shape:
        return None
    te_meta = np.asarray(inp.get("te_us_list") or te_us, dtype=float)
    if len(te_meta) != len(te_us) or not np.allclose(np.sort(te_meta), te_us, atol=1.0):
        return None
    return signal, te_us


def _nota_correccion_tr() -> str:
    """Qué corrección del TR variable aplica el ajuste (texto del módulo
    científico). La señal exportada es la cruda, ANTES de esta corrección."""
    from app.services import t2_pixel_service  # noqa: F401  — pone src/ en sys.path
    from saturacion_tr import descripcion as descripcion_saturacion

    return "Señal exportada cruda. El ajuste aplica además: " + descripcion_saturacion()


# ── Hojas: sesión ─────────────────────────────────────────────────────────────


_METRICAS_COMPARACION: List[Tuple[str, str]] = [
    ("n_pixels_cortical", "Píxeles en la máscara cortical"),
    ("n_pixels_fitted",   "Píxeles ajustados"),
    ("n_pixels_diverged", "Píxeles con ajuste divergido (excluidos de las stats)"),
    ("t2_mean_us",        "T2* medio (µs)"),
    ("t2_median_us",      "T2* mediana (µs)"),
    ("t2_std_us",         "T2* desviación estándar (µs)"),
    ("t2_p05_us",         "T2* percentil 5 (µs)"),
    ("t2_p25_us",         "T2* percentil 25 (µs)"),
    ("t2_p75_us",         "T2* percentil 75 (µs)"),
    ("t2_p95_us",         "T2* percentil 95 (µs)"),
    ("r2_mean",           "R² medio del ajuste"),
]


def _ids_de_sesion(mapas: Sequence[MapaT2]) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "id_sujeto": mapas[0].id_sujeto,
        "carpeta_reconstruccion": mapas[0].carpeta,
        # La separación de la que nacen el Water y el Fat de esta fila (vacío si
        # la sesión es sólo Total): es lo que hay que mirar antes de poner dos
        # filas una al lado de la otra.
        "wf_separation_ref": _separacion_mas_reciente(mapas),
    }
    for m in mapas:
        data[f"t2_map_id_{m.serie}"] = m.t2_map_id
    return data


def tabla_comparacion(mapas: Sequence[MapaT2]) -> pd.DataFrame:
    """La tabla de stats Total / Water / Fat de la interfaz, con sus ids."""
    labels = [m.label() for m in mapas]
    filas: List[List[Any]] = []

    def _fila(metrica: str, descripcion: str, valor) -> None:
        filas.append([metrica, descripcion] + [valor(m) for m in mapas])

    _fila("id_sujeto", "Id del sujeto de prueba", lambda m: m.id_sujeto)
    _fila("t2_map_id", "Id del análisis", lambda m: m.t2_map_id)
    _fila("fuente", "De dónde se leyó la serie (png cuantizado / npy flotante)",
          lambda m: ((m.meta.get("input") or {}).get("fuente") or {}).get("formato"))
    for clave, descripcion in _METRICAS_COMPARACION:
        _fila(clave, descripcion, lambda m, k=clave: m.stats()[k])
    return pd.DataFrame(filas, columns=["metrica", "descripcion"] + labels)


def _filas_distribucion(m: MapaT2) -> pd.DataFrame:
    h = m.stats()["histogram"]
    if not h["counts"]:
        return pd.DataFrame(columns=_COLS_DISTRIBUCION)
    edges = np.asarray(h["bins_us"], dtype=float)
    counts = np.asarray(h["counts"], dtype=int)
    n = max(int(m.stats()["n_pixels_fitted"]), 1)
    izq, der = edges[:-1], edges[1:]
    ancho = np.maximum(der - izq, 1e-12)
    return pd.DataFrame({
        "id_sujeto": m.id_sujeto,
        "carpeta_reconstruccion": m.carpeta,
        "t2_map_id": m.t2_map_id,
        "serie": m.label(),
        "bin_idx": np.arange(len(counts)),
        "bin_left_us": izq,
        "bin_right_us": der,
        "bin_center_us": (izq + der) / 2,
        "bin_width_us": der - izq,
        "count": counts,
        # Fracción de píxeles del mapa en el bin, y densidad (integra 1): con
        # ellas tres series con distinto n y distinto rango se superponen.
        "fraccion": counts / n,
        "densidad_por_us": counts / (n * ancho),
    })


def tabla_distribucion(mapas: Iterable[MapaT2]) -> pd.DataFrame:
    """
    Los datos EXACTOS del gráfico «Distribución T2* (µs) — histogramas
    superpuestos»: por serie, los bins y conteos con los que se dibujan las
    barras (`stats.histogram`, 50 bins entre el mínimo y el máximo propios).
    """
    trozos = [_filas_distribucion(m) for m in mapas]
    trozos = [t for t in trozos if len(t)]
    return (
        pd.concat(trozos, ignore_index=True) if trozos
        else pd.DataFrame(columns=_COLS_DISTRIBUCION)
    )


def _vacio(ids: Dict[str, Any], escala: str, nota: str) -> pd.DataFrame:
    """Una fila sin datos y la nota del motivo, con la identidad de la sesión:
    en el libro de todos los sujetos tiene que saberse de quién es la fila."""
    return pd.DataFrame([{**ids, "escala": escala, "nota": nota}])


def tabla_distribucion_comun(
    mapas: Sequence[MapaT2], escala: str = "lineal", n_bins: int = N_BINS_COMUNES,
) -> pd.DataFrame:
    """
    Las series sobre LOS MISMOS bins, una columna por serie, para superponerlas
    en Excel sin rehacer el histograma.

    Cada serie tiene su propio rango, así que sus bins no coinciden (en
    `Distribucion` difieren de una serie a otra). Aquí se re-binnean todas con
    un eje común: lineal sobre la unión de rangos, o logarítmico —los T2* cruzan
    dos décadas (≈4 ms a ≈500 ms) y en eje lineal todo se apila en los primeros
    bins.

    Se tabula la FRACCIÓN de píxeles y el conteo: el conteo no es comparable
    entre series cuando difieren en n.
    """
    ids = _ids_de_sesion(mapas)
    vivos = [m for m in mapas if m.stats()["n_pixels_fitted"] > 0]
    if not vivos:
        return _vacio(ids, escala, "Sin píxeles ajustados")
    # Rango común: la unión de los rangos REALES de las series —no los bordes
    # de su histograma, que faltan cuando el rango propio era degenerado.
    con_pixels = [m for m in mapas if m.pixels().size]
    lo = min(float(m.pixels().min()) for m in con_pixels)
    hi = max(float(m.pixels().max()) for m in con_pixels)
    if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo:
        return _vacio(ids, escala, "Rango degenerado")
    if escala == "log":
        if lo <= 0:
            return _vacio(ids, escala, "Hay valores ≤ 0: no hay eje logarítmico")
        edges = np.logspace(np.log10(lo), np.log10(hi), n_bins + 1)
    else:
        edges = np.linspace(lo, hi, n_bins + 1)
    # `logspace` no devuelve exactamente los extremos (ida y vuelta por el
    # logaritmo): sin esto el mínimo y el máximo de cada serie quedaban fuera
    # del histograma y el conteo no sumaba los píxeles ajustados.
    edges[0], edges[-1] = lo, hi
    if not (np.diff(edges) > 0).all():
        return _vacio(ids, escala, "Rango degenerado")

    data: Dict[str, Any] = {
        **ids,
        "escala": escala,
        "bin_idx": np.arange(n_bins),
        "bin_left_us": edges[:-1],
        "bin_right_us": edges[1:],
        "bin_center_us": (edges[:-1] + edges[1:]) / 2,
    }
    for m in mapas:
        label = m.label()
        pixels = m.pixels()
        counts = _distribution("histogram", pixels, edges) if pixels.size else np.zeros(n_bins, int)
        data[f"{label}_count"] = counts.astype(int)
        data[f"{label}_fraccion"] = counts / pixels.size if pixels.size else np.full(n_bins, np.nan)
    return pd.DataFrame(data)


def _distribution(op, pixels, levels):
    if not os.getenv("MRI_SHARED_SRC"):
        if op == "histogram":
            return np.histogram(pixels, bins=levels)[0]
        return np.percentile(pixels, levels)
    from app.core.julia_worker import execute
    return execute(op, np.r_[len(levels), levels, pixels],
                   len(levels) - int(op == "histogram"))


def tabla_percentiles(mapas: Sequence[MapaT2]) -> pd.DataFrame:
    """
    La distribución sin bins: el T2* de cada percentil (p1 … p99) por serie.
    Dos series se comparan percentil a percentil, sin que el ancho del bin o el
    rango de cada una decida cómo se ven.
    """
    data: Dict[str, Any] = {**_ids_de_sesion(mapas), "percentil": PERCENTILES}
    for m in mapas:
        pixels = m.pixels()
        data[m.label()] = (
            _distribution("percentiles", pixels, PERCENTILES) if pixels.size
            else np.full(len(PERCENTILES), np.nan)
        )
    return pd.DataFrame(data)


def tabla_percentiles_largo(mapas: Iterable[MapaT2]) -> pd.DataFrame:
    """Lo mismo que `tabla_percentiles`, una fila por (mapa, percentil)."""
    trozos = []
    for m in mapas:
        pixels = m.pixels()
        trozos.append(pd.DataFrame({
            "id_sujeto": m.id_sujeto,
            "carpeta_reconstruccion": m.carpeta,
            "t2_map_id": m.t2_map_id,
            "serie": m.label(),
            # La separación de la que nació el mapa (vacía en Total): misma
            # columna que en Distribucion_comun / Distribucion_log.
            "wf_separation_ref": m.wf_ref,
            "percentil": PERCENTILES,
            "T2_us": _distribution("percentiles", pixels, PERCENTILES) if pixels.size else np.nan,
        }))
    return pd.concat(trozos, ignore_index=True)


# ── Hojas: píxeles ────────────────────────────────────────────────────────────


def _r2s_origen_de(m: MapaT2, cache: Optional[Dict[Any, Any]]) -> Optional[np.ndarray]:
    """
    Mapa R2* de hmrGC del que nació la serie de un mapa water/fat. None en el
    mapa total (serie medida) o si el job de separación ya no está en disco.
    """
    wf = m.wf_ref
    if m.serie == "total" or not wf:
        return None
    clave = ("r2s_origen", wf)
    if cache is not None and clave in cache:
        return cache[clave]
    d = resolve_job_path(wf)
    r2s = cargar_mapa_np(d, "R2s_s_inv.npy") if d is not None else None
    if cache is not None and r2s is not None:
        cache[clave] = r2s
    return r2s


def tabla_pixeles(
    mapas: Iterable[MapaT2], cache: Optional[Dict[Any, Any]] = None,
) -> pd.DataFrame:
    """
    Un píxel ajustado por fila: posición, T2*, su incertidumbre y el R².

    En los mapas water/fat, cada fila lleva además el R2* de hmrGC del que nació
    su serie, su inverso y la diferencia con el T2* ajustado: es la trazabilidad
    píxel a píxel hasta el origen. Sobre agua la diferencia es ~0 (el ajuste
    re-deriva 1/R2*); sobre grasa no.
    """
    trozos = []
    for m in mapas:
        arr = m.arrays()
        ys, xs = np.where(arr["clasif"]["fitted_mask"])
        t2 = arr["T2"][ys, xs].astype(float)
        data: Dict[str, Any] = {
            "id_sujeto": m.id_sujeto,
            "carpeta_reconstruccion": m.carpeta,
            "t2_map_id": m.t2_map_id,
            "serie": m.label(),
            "x": xs,
            "y": ys,
            "T2_us": t2,
        }
        for nombre, clave in (("T2_std_us", "T2_std"), ("R2", "R2")):
            a = arr[clave]
            data[nombre] = (
                np.where(np.isfinite(a[ys, xs]), a[ys, xs], np.nan).astype(float)
                if a is not None else np.full(ys.size, np.nan)
            )
        r2s = _r2s_origen_de(m, cache)
        if r2s is not None and r2s.shape == arr["T2"].shape:
            r = valores_en(ys, xs, r2s)
            data["R2s_origen_s_inv"] = r
            # R2* = 0 (sin decaimiento) no tiene T2* de origen: queda vacío.
            with np.errstate(divide="ignore"):
                t2o = np.where(r > 0, 1e6 / r, np.nan)
            data["T2_origen_us"] = t2o
            with np.errstate(divide="ignore", invalid="ignore"):
                data["dif_T2_vs_origen_pct"] = np.where(
                    np.isfinite(t2) & np.isfinite(t2o), (t2 - t2o) / t2o * 100.0, np.nan,
                )
        trozos.append(pd.DataFrame(data))
    # Las tres columnas de origen van siempre, aunque el mapa sea total o no se
    # pueda trazar: una hoja con columnas que van y vienen no se puede filtrar.
    columnas = _COL_ID + ["x", "y", "T2_us", "T2_std_us", "R2",
                          "R2s_origen_s_inv", "T2_origen_us", "dif_T2_vs_origen_pct"]
    trozos = [t.reindex(columns=columnas) for t in trozos]
    return (
        pd.concat(trozos, ignore_index=True) if trozos
        else pd.DataFrame(columns=columnas)
    )


def tabla_no_ajustados(mapas: Iterable[MapaT2]) -> pd.DataFrame:
    """
    Píxeles dentro de la máscara válida que NO aparecen en la hoja de píxeles
    ajustados: ajuste divergido (T2 > 1e9 µs, finito) o sin ajuste convergido
    (NaN). Se exportan aparte y rotulados para no envenenar promedios.
    """
    trozos = []
    for m in mapas:
        arr = m.arrays()
        resto = arr["valid_mask"] & ~arr["clasif"]["fitted_mask"]
        ys, xs = np.where(resto)
        if ys.size == 0:
            continue
        valores = arr["T2"][ys, xs].astype(float)
        trozos.append(pd.DataFrame({
            "id_sujeto": m.id_sujeto,
            "carpeta_reconstruccion": m.carpeta,
            "t2_map_id": m.t2_map_id,
            "serie": m.label(),
            "x": xs,
            "y": ys,
            "estado": np.where(np.isfinite(valores), "divergido", "no_convergio"),
            "T2_crudo_us": valores,
        }))
    columnas = _COL_ID + ["x", "y", "estado", "T2_crudo_us"]
    return pd.concat(trozos, ignore_index=True) if trozos else pd.DataFrame(columns=columnas)


def tabla_senal_por_eco(
    mapas: Iterable[MapaT2], cache: Optional[Dict[Any, Any]] = None,
) -> pd.DataFrame:
    """
    La señal medida en cada eco para cada píxel de la máscara cortical: la
    entrada cruda del ajuste, para poder reajustarla con otro modelo.

    Una columna por TE (`S_TE00030us`, …) en cuentas —el mismo escalado que
    recibió el ajuste. `ajustado` dice si ese píxel entró en la hoja de píxeles
    ajustados.
    """
    trozos = []
    for m in mapas:
        serie = serie_del_mapa(m)
        if serie is None:
            continue
        signal, te_us = serie
        cortical, _, _ = mascaras_segmentacion(m.segmentation_ref, signal.shape[:2], cache)
        region = cortical if cortical is not None else m.arrays()["valid_mask"]
        ys, xs = np.where(region)
        if ys.size == 0:
            continue
        data: Dict[str, Any] = {
            "id_sujeto": m.id_sujeto,
            "carpeta_reconstruccion": m.carpeta,
            "t2_map_id": m.t2_map_id,
            "serie": m.label(),
            "x": xs,
            "y": ys,
            "ajustado": m.arrays()["clasif"]["fitted_mask"][ys, xs],
        }
        for i, te in enumerate(te_us):
            data[f"S_TE{int(round(float(te))):05d}us"] = signal[ys, xs, i].astype(float)
        trozos.append(pd.DataFrame(data))
    if not trozos:
        return pd.DataFrame(columns=_COL_ID + ["x", "y", "ajustado"])
    # Estudios con distinta rejilla de TEs → unión de columnas (vacías donde
    # el eco no existe).
    return pd.concat(trozos, ignore_index=True, join="outer")


def tabla_pi(mapas: Iterable[MapaT2]) -> pd.DataFrame:
    """Índice de porosidad por píxel de los mapas que lo tienen calculado."""
    trozos = []
    for m in mapas:
        pi = m.imagen("PI_map.npy")
        if pi is None:
            continue
        ys, xs = np.where(np.isfinite(pi))
        if ys.size == 0:
            continue
        info = m.meta.get("pi") or {}
        trozos.append(pd.DataFrame({
            "id_sujeto": m.id_sujeto,
            "carpeta_reconstruccion": m.carpeta,
            "t2_map_id": m.t2_map_id,
            "serie": m.label(),
            "x": xs,
            "y": ys,
            "PI": pi[ys, xs].astype(float),
            "te_corto_us": info.get("te_corto_efectivo_us"),
            "te_largo_us": info.get("te_largo_efectivo_us"),
        }))
    columnas = _COL_ID + ["x", "y", "PI", "te_corto_us", "te_largo_us"]
    return pd.concat(trozos, ignore_index=True) if trozos else pd.DataFrame(columns=columnas)


def tabla_pixeles_sesion(
    mapas: Sequence[MapaT2],
    wf: Optional[Dict[str, Any]],
    cache: Optional[Dict[Any, Any]] = None,
) -> pd.DataFrame:
    """
    UNA fila por píxel con todo lo que se sabe de él en la sesión: T2* (con su
    incertidumbre, R² y PI) de cada serie y, si hubo separación, los mapas de
    hmrGC (R2*, PDFF, B0, agua, grasa) en la misma coordenada. Es la tabla para
    cruzar píxel a píxel el T2* ajustado con el R2* del que nace.
    """
    primero = mapas[0]
    shape = primero.arrays()["T2"].shape
    cortical, medula, _ = mascaras_segmentacion(primero.segmentation_ref, shape, cache)
    if cortical is not None:
        region = cortical | medula if medula is not None else cortical
    else:
        region = np.logical_or.reduce([m.arrays()["valid_mask"] for m in mapas])
    ys, xs = np.where(region)

    data: Dict[str, Any] = {
        "id_sujeto": primero.id_sujeto,
        "carpeta_reconstruccion": primero.carpeta,
        "x": xs,
        "y": ys,
    }
    if cortical is not None:
        data["en_cortical"] = cortical[ys, xs]
    if medula is not None:
        data["en_medula"] = medula[ys, xs]

    for m in mapas:
        arr = m.arrays()
        s = m.serie
        data[f"t2_map_id_{s}"] = m.t2_map_id
        data[f"ajustado_{s}"] = arr["clasif"]["fitted_mask"][ys, xs]
        data[f"T2_{s}_us"] = valores_en(ys, xs, arr["T2"])
        data[f"T2std_{s}_us"] = valores_en(ys, xs, arr["T2_std"])
        data[f"R2_{s}"] = valores_en(ys, xs, arr["R2"])
        data[f"PI_{s}"] = valores_en(ys, xs, m.imagen("PI_map.npy"))

    if wf is not None:
        data["wf_id"] = wf["wf_id"]
        r2s = valores_en(ys, xs, cargar_mapa_np(wf["job_dir"], "R2s_s_inv.npy"))
        data["R2s_hmrgc_s_inv"] = r2s
        # R2* = 0 (sin decaimiento) no tiene T2* finito: queda vacío, no inf.
        with np.errstate(divide="ignore"):
            data["T2s_hmrgc_us"] = np.where(r2s > 0, 1e6 / r2s, np.nan)
        data["PDFF_hmrgc_pct"] = valores_en(ys, xs, cargar_mapa_np(wf["job_dir"], "PDFF_percent.npy"))
        data["df_hmrgc_hz"] = valores_en(ys, xs, cargar_mapa_np(wf["job_dir"], "df_hz.npy"))
        data["agua_W_abs"] = valores_en(ys, xs, cargar_mapa_np(wf["job_dir"], "water_complex.npy"), abs_=True)
        data["grasa_F_abs"] = valores_en(ys, xs, cargar_mapa_np(wf["job_dir"], "fat_complex.npy"), abs_=True)
        # Cada T2* separado contra su origen: (T2* ajustado − 1/R2*) / (1/R2*).
        t2o = data["T2s_hmrgc_us"]
        for m in mapas:
            s = m.serie
            if s == "total":
                continue
            t2 = data[f"T2_{s}_us"]
            with np.errstate(divide="ignore", invalid="ignore"):
                data[f"dif_T2_{s}_vs_origen_pct"] = np.where(
                    np.isfinite(t2) & np.isfinite(t2o), (t2 - t2o) / t2o * 100.0, np.nan,
                )
    return pd.DataFrame(data)


def cargar_mapa_np(job_dir: Path, nombre: str) -> Optional[np.ndarray]:
    p = job_dir / nombre
    return np.load(p) if p.is_file() else None


def valores_en(ys: np.ndarray, xs: np.ndarray, a: Optional[np.ndarray], abs_: bool = False) -> np.ndarray:
    """Valores de un mapa en las posiciones (ys, xs); NaN donde no hay dato."""
    if a is None:
        return np.full(ys.size, np.nan)
    v = a[ys, xs]
    v = np.abs(v) if abs_ else v
    v = v.astype(float)
    return np.where(np.isfinite(v), v, np.nan)


# ── Hojas: metadatos, máscara, sujetos ────────────────────────────────────────


def tabla_identificacion(
    mapa: MapaT2, mapas: Sequence[MapaT2], wf: Optional[Dict[str, Any]],
) -> pd.DataFrame:
    """El `Resumen` del análisis: quién, qué, con qué parámetros y qué salió."""
    meta = mapa.meta
    inp = meta.get("input") or {}
    params = meta.get("params") or {}
    refs = meta.get("refs") or {}
    fuente = inp.get("fuente") or {}
    modelo_serie = meta.get("modelo_serie") or {}
    filas: List[Tuple[str, Any]] = [
        ("id_sujeto", mapa.id_sujeto),
        ("carpeta_reconstruccion", mapa.carpeta),
        ("fecha_reconstruccion", mapa.fecha_recon),
        ("hora_reconstruccion", hora_de(mapa.carpeta)),
        ("t2_map_id", mapa.t2_map_id),
        ("serie", mapa.label()),
    ]
    for m in mapas:
        if m is not mapa:
            filas.append((f"t2_map_id_{m.serie}", m.t2_map_id))
    for k in ("tipo", "created_at", "elapsed_s"):
        if k in meta:
            filas.append((k, meta[k]))
    filas.append(("n_ecos", len(inp.get("te_us_list") or [])))

    # Lo que condiciona leer el resultado: espacio de datos de la serie y, en
    # water/fat, que la serie nace de un R2* compartido.
    filas.append(("fuente_formato", fuente.get("formato")))
    filas.append(("fuente_alineadas", fuente.get("alineadas")))
    filas.append(("decaimiento_intacto", fuente.get("decaimiento_intacto")))
    filas.append(("fuente_aviso", fuente.get("aviso")))
    for k in ("origen", "r2_compartido", "nota", "formula"):
        if modelo_serie.get(k) is not None:
            filas.append((f"modelo_serie.{k}", modelo_serie[k]))
    if wf is not None:
        e = wf["meta"].get("input") or {}
        entrada = e.get("entrada_hmrgc") or {}
        filas.append(("wf_separation_ref", wf["wf_id"]))
        # Qué entró a hmrGC. `fase_preservada` directo en `input` es de las
        # separaciones anteriores a `entrada_hmrgc`.
        filas.append(("hmrgc_entrada", entrada.get("tipo")))
        filas.append((
            "hmrgc_fase_preservada",
            entrada.get("fase_preservada", e.get("fase_preservada")),
        ))
        if entrada.get("tipo") != "complejo":
            # Bandera de las separaciones con entrada de MAGNITUD: la serie
            # compleja existía y no entraba al modelo. Con entrada compleja la
            # serie ES la entrada, y la fila no dice nada.
            filas.append((
                "hmrgc_serie_compleja_disponible",
                entrada.get("serie_compleja_disponible"),
            ))
        # Qué tan bien el modelo explica los ecos medidos. Sólo las
        # separaciones con entrada compleja lo traen.
        residuo = ((wf["meta"].get("stats") or {}).get("residuo_ajuste")) or {}
        for k, etiqueta in (
            ("mediana", "hmrgc_residuo_ajuste_mediana"),
            ("p90", "hmrgc_residuo_ajuste_p90"),
            ("eco_peor_te_us", "hmrgc_residuo_eco_peor_te_us"),
            ("eco_peor_residuo", "hmrgc_residuo_eco_peor"),
        ):
            if residuo.get(k) is not None:
                filas.append((etiqueta, residuo[k]))
        rejilla = (wf["meta"].get("modelo_serie") or {}).get("rejilla_r2s_hmrgc") or {}
        for k in (
            "r2s_rango_s_inv", "r2s_paso_s_inv", "t2_max_representable_ms",
            "t2_min_representable_ms", "n_valores_distintos", "distancia_max_a_nodo",
        ):
            if rejilla.get(k) is not None:
                filas.append((f"hmrgc_rejilla.{k}", _json(rejilla[k])))
        if entrada.get("nota"):
            filas.append(("hmrgc_nota_entrada", entrada["nota"]))
        filas.append(("hmrgc_r2_compartido", (wf["meta"].get("modelo_serie") or {}).get("r2_compartido")))

    # Metadatos completos, con las claves de siempre.
    for k, v in inp.items():
        filas.append((f"input.{k}", _json(v)))
    for k, v in params.items():
        filas.append((f"params.{k}", _json(v)))
    for k, v in refs.items():
        filas.append((f"refs.{k}", v))
    for k, v in (meta.get("stats") or {}).items():
        if not isinstance(v, (list, dict)):
            filas.append((f"stats.{k}", v))
    # Cada T2* de una serie separada hasta su R2* de origen (Etapa 7 nueva).
    traza = (meta.get("stats") or {}).get("trazabilidad_r2_origen")
    if isinstance(traza, dict):
        for k, v in traza.items():
            filas.append((f"trazabilidad_r2_origen.{k}", _json(v)))
    for k, v in (meta.get("derivado_de") or {}).items():
        filas.append((f"derivado_de.{k}", _json(v)))

    st = mapa.stats()
    for k in (
        "n_pixels_cortical", "n_pixels_fitted", "n_pixels_diverged",
        "t2_mean_us", "t2_median_us", "t2_std_us",
        "t2_p05_us", "t2_p25_us", "t2_p75_us", "t2_p95_us",
        "r2_mean",
    ):
        filas.append((k, st[k]))
    if st["histogram"]["counts"]:
        filas.append(("histogram_bins", len(st["histogram"]["counts"])))

    ov = meta.get("overlay_params")
    if isinstance(ov, dict):
        for k, v in ov.items():
            if not isinstance(v, (list, dict)):
                filas.append((f"overlay.{k}", v))
    # Con qué encuadre se pintaron la vista previa y el overlay al calcular el
    # mapa, y qué caja de la imagen original ocupan.
    imagenes = meta.get("imagenes")
    if isinstance(imagenes, dict):
        filas.append(("imagenes.encuadre", imagenes.get("encuadre")))
        rec = imagenes.get("recorte")
        if isinstance(rec, dict) and rec:
            filas.append((
                "imagenes.recorte",
                f"filas {rec.get('y0')}:{rec.get('y1')}, columnas {rec.get('x0')}:{rec.get('x1')}",
            ))
    pi = meta.get("pi")
    if isinstance(pi, dict):
        for k in (
            "te_corto_us", "te_largo_us", "te_corto_efectivo_us",
            "te_largo_efectivo_us", "vmin", "vmax", "escala", "encuadre",
            "generated_at",
        ):
            if k in pi:
                filas.append((f"pi.{k}", pi[k]))
        for k, v in (pi.get("stats") or {}).items():
            filas.append((f"pi.stats.{k}", v))

    filas.append(("correccion_tr", _nota_correccion_tr()))
    filas.append((
        "hojas_de_sesion",
        "Comparacion / Distribucion / Percentiles / Pixeles_sesion incluyen las "
        "otras series de la misma segmentación (ids arriba).",
    ))
    return pd.DataFrame(filas, columns=["Clave", "Valor"])


def tabla_histograma(m: MapaT2) -> pd.DataFrame:
    """El histograma del propio mapa (hoja histórica `Histograma`)."""
    d = _filas_distribucion(m)
    columnas = ["id_sujeto", "t2_map_id", "serie", "bin_left_us", "bin_right_us",
                "bin_center_us", "count"]
    return d.reindex(columns=columnas)


def tabla_mascara(mapa: MapaT2) -> pd.DataFrame:
    """Vértices de los polígonos de la segmentación, con sus áreas."""
    seg_ref = mapa.segmentation_ref
    ids = {"id_sujeto": mapa.id_sujeto, "segmentation_ref": seg_ref}
    seg_dir = resolve_job_path(seg_ref) if seg_ref else None
    if seg_dir is None or not (seg_dir / "metadata.json").is_file():
        return pd.DataFrame([{**ids, "nota": "No hay segmentación disponible en disco"}])
    try:
        seg_meta = _load_meta(seg_dir)
    except Exception:
        return pd.DataFrame([{**ids, "nota": "metadata.json de la segmentación ilegible"}])

    polys = seg_meta.get("polygons") or {}
    ext = polys.get("polygon_external") or []
    inn = polys.get("polygon_internal") or []
    n = max(len(ext), len(inn), 1)
    areas = seg_meta.get("areas_px") or {}
    return pd.DataFrame({
        "id_sujeto": mapa.id_sujeto,
        "segmentation_ref": seg_ref,
        "vertex_idx": list(range(n)),
        "external_x": [ext[i][0] if i < len(ext) else None for i in range(n)],
        "external_y": [ext[i][1] if i < len(ext) else None for i in range(n)],
        "internal_x": [inn[i][0] if i < len(inn) else None for i in range(n)],
        "internal_y": [inn[i][1] if i < len(inn) else None for i in range(n)],
        "area_cortical_px": areas.get("cortical"),
        "area_marrow_px": areas.get("marrow"),
        "reference_te_us": (seg_meta.get("input") or {}).get("reference_te_us"),
    })


def tabla_mapas(mapas: Sequence[MapaT2]) -> pd.DataFrame:
    """Una fila por mapa T2: identidad, parámetros y stats (todo en columnas)."""
    filas = []
    for m in mapas:
        meta = m.meta
        inp = meta.get("input") or {}
        params = meta.get("params") or {}
        refs = meta.get("refs") or {}
        fuente = inp.get("fuente") or {}
        modelo_serie = meta.get("modelo_serie") or {}
        st = m.stats()
        pi = meta.get("pi") or {}
        ov = meta.get("overlay_params") or {}
        fila: Dict[str, Any] = {
            "id_sujeto": m.id_sujeto,
            "carpeta_reconstruccion": m.carpeta,
            "fecha_reconstruccion": m.fecha_recon,
            "hora_reconstruccion": hora_de(m.carpeta),
            "t2_map_id": m.t2_map_id,
            "serie": m.label(),
            "created_at": m.created_at,
            "algoritmo": inp.get("algoritmo"),
            "image_type": inp.get("image_type"),
            "n_ecos": len(inp.get("te_us_list") or []),
            "te_us_list": _json(inp.get("te_us_list") or []),
            "modelo": params.get("modelo"),
            "threshold_snr": params.get("threshold_snr"),
            "noise_std": params.get("noise_std"),
            "downsampling": params.get("downsampling"),
            "fuente_formato": fuente.get("formato"),
            "fuente_alineadas": fuente.get("alineadas"),
            "decaimiento_intacto": fuente.get("decaimiento_intacto"),
            "origen_serie": modelo_serie.get("origen", fuente.get("origen")),
            "r2_compartido": modelo_serie.get("r2_compartido", fuente.get("r2_compartido")),
            # Cómo se leyó la serie en este ajuste: flotante (.npy) o PNG.
            "serie_leida_de": (inp.get("lectura_serie") or {}).get("formato"),
            "segmentation_ref": refs.get("segmentation_ref"),
            "wf_separation_ref": refs.get("wf_ref"),
            "elapsed_s": meta.get("elapsed_s"),
        }
        # Trazabilidad al R2* de origen de las series separadas.
        traza = (meta.get("stats") or {}).get("trazabilidad_r2_origen")
        if isinstance(traza, dict):
            fila["traza_n_r2s_cero"] = traza.get("n_r2s_cero")
            fila["traza_n_en_techo_rejilla"] = traza.get("n_en_techo_rejilla")
            fila["traza_t2_techo_rejilla_us"] = traza.get("t2_techo_rejilla_us")
            dif = traza.get("dif_relativa_t2_vs_inverso_r2s_pct") or {}
            fila["traza_dif_vs_origen_mediana_pct"] = dif.get("mediana")
            fila["traza_dif_vs_origen_p95_pct"] = dif.get("p95")
            fila["traza_dif_vs_origen_max_pct"] = dif.get("max")
        for k, v in (meta.get("stats") or {}).items():
            if not isinstance(v, (list, dict)):
                fila[f"meta.{k}"] = v
        for k, v in st.items():
            if k not in ("t2_map_id", "histogram"):
                fila[k] = v
        fila["overlay_vmin_us"] = ov.get("vmin_us", (meta.get("stats") or {}).get("vmin_us"))
        fila["overlay_vmax_us"] = ov.get("vmax_us", (meta.get("stats") or {}).get("vmax_us"))
        for k in ("te_corto_efectivo_us", "te_largo_efectivo_us"):
            fila[f"pi_{k}"] = pi.get(k)
        for k, v in (pi.get("stats") or {}).items():
            fila[f"pi_{k}"] = v
        filas.append(fila)
    return pd.DataFrame(filas)


def tabla_sujetos(
    mapas: Sequence[MapaT2], incluir_sin_analisis: bool = True,
) -> pd.DataFrame:
    """
    Una fila por sujeto de prueba: su ficha de `Paciente` (sexo, edad, índice
    antropométrico, medidas de referencia US/RM…) y cuántos análisis tiene.

    Es la tabla que resuelve el cruce: `id_sujeto` aquí es la misma clave que
    llevan todas las demás hojas. Con `incluir_sin_analisis` entran también los
    sujetos registrados sin análisis, para que se vea quién falta —sólo tiene
    sentido en el libro sin filtros: con uno, quien no aparece es porque el
    filtro lo dejó fuera, no porque no tenga análisis.
    """
    from app.services import parse_service

    fichas = {
        f.get("codigo_estudio"): f
        for f in parse_service.listar_pacientes()
        if f.get("codigo_estudio")
    }
    por_sujeto: Dict[str, List[MapaT2]] = {}
    for m in mapas:
        por_sujeto.setdefault(m.id_sujeto, []).append(m)
    if not incluir_sin_analisis:
        fichas = {k: v for k, v in fichas.items() if k in por_sujeto}

    filas = []
    for id_sujeto in sorted(set(por_sujeto) | set(fichas)):
        fila: Dict[str, Any] = {"id_sujeto": id_sujeto}
        for k, v in (fichas.get(id_sujeto) or {}).items():
            if k != "codigo_estudio":
                fila[f"paciente.{k}"] = _json(v)
        ms = por_sujeto.get(id_sujeto, [])
        fila["n_mapas_t2"] = len(ms)
        # Sesión = reconstrucción + segmentación (la misma cuenta que hace el
        # listado de la plataforma). Los bloques de las hojas por sesión son uno
        # por separación agua/grasa de cada sesión: pueden ser más.
        fila["n_sesiones"] = len({_clave_sesion(m) for m in ms})
        fila["n_bloques_sesion"] = len(sesiones_de(ms))
        fila["carpetas_reconstruccion"] = _json(sorted({m.carpeta for m in ms}))
        fila["t2_map_ids"] = _json([m.t2_map_id for m in ms])
        # Las separaciones agua/grasa de las que nacieron sus mapas Water / Fat.
        fila["wf_separation_ids"] = _json(sorted({m.wf_ref for m in ms if m.wf_ref}))
        for s in SERIES_ORDEN:
            fila[f"n_mapas_{s}"] = sum(1 for m in ms if m.serie == s)
        filas.append(fila)
    return pd.DataFrame(filas)


def tabla_separaciones(
    jobs: Optional[Sequence[Tuple[str, Path]]] = None,
    cache: Optional[Dict[Any, Any]] = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Los jobs hmrGC (Etapa 6): una fila por job con sus parámetros y, aparte,
    los mapas por píxel (R2*, PDFF, B0, agua, grasa) dentro de la máscara de su
    segmentación.
    """
    filas, trozos = [], []
    for jid, d in (jobs if jobs is not None else _jobs()):
        if not jid.startswith("wf"):
            continue
        try:
            meta = _load_meta(d)
        except Exception:
            continue
        if not meta:
            continue
        inp = meta.get("input") or {}
        params = meta.get("params") or {}
        stats = meta.get("stats") or {}
        carpeta = inp.get("folder") or ""
        id_sujeto = id_sujeto_de(carpeta)
        seg_ref = (meta.get("refs") or {}).get("segmentation_ref")

        r2s = cargar_mapa_np(d, "R2s_s_inv.npy")
        enmascarado = np.array([])
        if r2s is not None:
            cortical, medula, _ = mascaras_segmentacion(seg_ref, r2s.shape, cache)
            if cortical is not None:
                region = cortical | medula if medula is not None else cortical
            else:
                region = np.ones(r2s.shape, bool)
            ys, xs = np.where(region)
            vals = valores_en(ys, xs, r2s)
            data: Dict[str, Any] = {
                "id_sujeto": id_sujeto,
                "carpeta_reconstruccion": carpeta,
                "wf_id": jid,
                "x": xs,
                "y": ys,
                "R2s_hmrgc_s_inv": vals,
            }
            if cortical is not None:
                data["en_cortical"] = cortical[ys, xs]
            if medula is not None:
                data["en_medula"] = medula[ys, xs]
            # R2* = 0 no tiene T2* finito: queda vacío, no inf.
            with np.errstate(divide="ignore"):
                data["T2s_hmrgc_us"] = np.where(vals > 0, 1e6 / vals, np.nan)
            data["PDFF_hmrgc_pct"] = valores_en(ys, xs, cargar_mapa_np(d, "PDFF_percent.npy"))
            data["df_hmrgc_hz"] = valores_en(ys, xs, cargar_mapa_np(d, "df_hz.npy"))
            data["agua_W_abs"] = valores_en(ys, xs, cargar_mapa_np(d, "water_complex.npy"), abs_=True)
            data["grasa_F_abs"] = valores_en(ys, xs, cargar_mapa_np(d, "fat_complex.npy"), abs_=True)
            trozos.append(pd.DataFrame(data))
            enmascarado = vals[np.isfinite(vals)]

        def _q(p):
            return float(np.percentile(enmascarado, p)) if enmascarado.size else None

        # Qué entró a hmrGC y sobre qué rejilla resolvió el R2*. `fase_preservada`
        # directo en `input` es de las separaciones anteriores a `entrada_hmrgc`.
        entrada = inp.get("entrada_hmrgc") or {}
        modelo = meta.get("modelo_serie") or {}
        rejilla = modelo.get("rejilla_r2s_hmrgc") or {}
        descriptor = leer_descriptor_serie(d / "only_water")
        filas.append({
            "id_sujeto": id_sujeto,
            "carpeta_reconstruccion": carpeta,
            "fecha_reconstruccion": inp.get("date"),
            "wf_id": jid,
            "created_at": meta.get("created_at"),
            "algoritmo": inp.get("algoritmo"),
            "image_type": inp.get("image_type"),
            "n_echoes": stats.get("n_echoes"),
            "te_us_list": _json(inp.get("te_us_list") or []),
            "graph_engine": params.get("graph_engine", "hmrgc_python"),
            "field_strength_T": params.get("field_strength_T"),
            "center_freq_Hz": params.get("center_freq_Hz"),
            "r2s_correction": params.get("r2s_correction"),
            "include_marrow_in_mask": params.get("include_marrow_in_mask"),
            "entrada_hmrgc": entrada.get("tipo"),
            "fase_preservada": entrada.get("fase_preservada", inp.get("fase_preservada")),
            "serie_compleja_disponible": entrada.get("serie_compleja_disponible"),
            "decaimiento_intacto_entrada": entrada.get("decaimiento_intacto"),
            "r2_compartido": modelo.get("r2_compartido"),
            "series_en_flotante": descriptor is not None,
            "r2s_paso_rejilla_s_inv": rejilla.get("r2s_paso_s_inv"),
            "r2s_rango_rejilla_s_inv": _json(rejilla.get("r2s_rango_s_inv")),
            "r2s_n_valores_distintos": rejilla.get("n_valores_distintos"),
            "r2s_distancia_max_a_nodo": rejilla.get("distancia_max_a_nodo"),
            "t2_max_representable_ms": rejilla.get("t2_max_representable_ms"),
            "segmentation_ref": seg_ref,
            "n_pixels_in_mask": stats.get("n_pixels_in_mask"),
            "n_pixels_r2s_cero": stats.get("n_pixels_r2s_cero"),
            # Qué tan bien el modelo explica los ecos medidos. None en las
            # separaciones anteriores a la entrada compleja.
            "carpeta_entrada_hmrgc": entrada.get("carpeta"),
            "parte_imaginaria_entrada": entrada.get("parte_imaginaria"),
            "residuo_ajuste_mediana": (stats.get("residuo_ajuste") or {}).get("mediana"),
            "residuo_ajuste_p90": (stats.get("residuo_ajuste") or {}).get("p90"),
            "residuo_eco_peor_te_us": (stats.get("residuo_ajuste") or {}).get("eco_peor_te_us"),
            "residuo_eco_peor": (stats.get("residuo_ajuste") or {}).get("eco_peor_residuo"),
            "residuo_por_eco": _json(stats.get("residuo_por_eco") or []),
            "Ny": stats.get("Ny"),
            "Nx": stats.get("Nx"),
            "R2s_mediana_s_inv": _q(50),
            "R2s_p05_s_inv": _q(5),
            "R2s_p95_s_inv": _q(95),
            "elapsed_s": meta.get("elapsed_s"),
        })
    columnas = ["id_sujeto", "carpeta_reconstruccion", "wf_id", "x", "y", "R2s_hmrgc_s_inv"]
    return (
        pd.DataFrame(filas),
        pd.concat(trozos, ignore_index=True) if trozos else pd.DataFrame(columns=columnas),
    )


#: Carpeta de cada serie separada y prefijo de sus ecos.
_SERIES_SEPARADAS = (
    ("water", "only_water", "water_only"),
    ("fat", "only_fat", "fat_only"),
)


def _rel_job(d: Path) -> str:
    """Carpeta del job relativa a MAPAS_T2_DIR, con `/` (lo que sigue a
    `/mapas-t2-files/` en la URL pública)."""
    try:
        return "/".join(d.resolve().relative_to(Path(MAPAS_T2_DIR).resolve()).parts)
    except ValueError:
        return d.name


def tabla_series_separadas(
    jobs: Optional[Sequence[Tuple[str, Path]]] = None,
) -> pd.DataFrame:
    """
    Manifiesto de las series separadas: un eco por fila, con su TE, el archivo
    `.npy` float32 que consume el ajuste T2* —si la separación lo escribió—, su
    PNG y de dónde nace.

    La serie entera no cabe en una hoja (16 ecos × imagen completa, por
    separación): ésta es la guía para localizarla en disco o descargarla por su
    URL. Los valores píxel a píxel están en `Senal_por_eco`.
    """
    filas = []
    for jid, d in (jobs if jobs is not None else _jobs()):
        if not jid.startswith("wf"):
            continue
        try:
            meta = _load_meta(d)
        except Exception:
            continue
        if not meta:
            continue
        inp = meta.get("input") or {}
        carpeta = inp.get("folder") or ""
        id_sujeto = id_sujeto_de(carpeta)
        tes = inp.get("te_us_list") or []
        rel = _rel_job(d)
        for serie, sub, prefijo in _SERIES_SEPARADAS:
            carpeta_serie = d / sub
            descriptor = leer_descriptor_serie(carpeta_serie)
            if descriptor is not None:
                for eco in descriptor.get("ecos") or []:
                    filas.append({
                        "id_sujeto": id_sujeto,
                        "carpeta_reconstruccion": carpeta,
                        "wf_id": jid,
                        "serie": SERIE_LABEL.get(serie, serie),
                        "i": eco.get("i"),
                        "te_us": eco.get("te_us"),
                        "formato": "npy",
                        "dtype": descriptor.get("dtype"),
                        "npy": f"{rel}/{sub}/{eco.get('npy')}",
                        "png": f"{rel}/{sub}/{eco.get('png')}",
                        "url_npy": f"/mapas-t2-files/{rel}/{sub}/{eco.get('npy')}",
                        "url_png": f"/mapas-t2-files/{rel}/{sub}/{eco.get('png')}",
                        "unidades": descriptor.get("unidades"),
                        "r2_compartido": descriptor.get("r2_compartido"),
                        "origen": descriptor.get("origen"),
                        "descriptor": f"{rel}/{sub}/{SERIES_DESCRIPTOR}",
                    })
                continue
            # Separación anterior al formato flotante: sólo hay PNG 16-bit.
            if not carpeta_serie.is_dir():
                continue
            for i, p in enumerate(sorted(carpeta_serie.glob(f"{prefijo}_TE*us.png"))):
                filas.append({
                    "id_sujeto": id_sujeto,
                    "carpeta_reconstruccion": carpeta,
                    "wf_id": jid,
                    "serie": SERIE_LABEL.get(serie, serie),
                    "i": i,
                    "te_us": tes[i] if i < len(tes) else None,
                    "formato": "png",
                    "dtype": "uint16",
                    "npy": None,
                    "png": f"{rel}/{sub}/{p.name}",
                    "url_npy": None,
                    "url_png": f"/mapas-t2-files/{rel}/{sub}/{p.name}",
                    "unidades": (
                        "cuentas 0–65535, reescaladas al rango global de la serie "
                        "(separación anterior al formato flotante)"
                    ),
                    "r2_compartido": True,
                    "origen": ORIGEN_SERIE_SINTETICA,
                    "descriptor": None,
                })
    return pd.DataFrame(filas)


# ── Diccionario ───────────────────────────────────────────────────────────────


def filas_diccionario() -> List[Tuple[str, str, str]]:
    """Qué es cada hoja y cada concepto (viaja al final de los dos libros)."""
    return [
        ("(todas)", "id_sujeto",
         "Id del sujeto de prueba == Paciente.codigo_estudio (p. ej. TIBIA-20000921234058). Es la "
         "carpeta de reconstrucción sin la hora de adquisición. Clave para cruzar cualquier hoja con Sujetos."),
        ("(todas)", "carpeta_reconstruccion",
         "Carpeta HHMMSS_<id_sujeto> de la reconstrucción. La hora inicial distingue adquisiciones "
         "distintas del mismo sujeto."),
        ("(todas)", "serie: Total / Water / Fat",
         "Total: ajuste sobre la serie medida. Water y Fat: ajuste sobre las series separadas por hmrGC."),
        ("(todas)", "t2_map_id",
         "Id del análisis (t2_ total, t2w_ agua, t2f_ grasa). Es también el nombre de su carpeta."),
        ("(todas)", "Sesión y separación",
         "Una sesión = reconstrucción + segmentación. Si tiene más de una separación agua/grasa (se "
         "reprocesó el mismo sujeto con la misma máscara), las hojas por sesión traen UN bloque por "
         "separación, el más reciente primero: wf_separation_ref y los t2_map_id_* de cada fila dicen de "
         "cuál viene (en Pixeles_sesion y en las hojas de hmrGC la misma separación se llama wf_id), y el "
         "mapa Total se repite en todos. Nunca se mezcla en una fila el Water de una "
         "separación con el Fat de otra, que no son la misma medida. Reprocesar crea análisis nuevos; los "
         "anteriores siguen en el libro."),
        ("Resumen", "Clave / Valor",
         "Identidad del análisis, parámetros del ajuste, origen de la serie y estadísticos globales."),
        ("Comparacion", "métrica × serie",
         "La tabla de stats de la interfaz (una columna por serie), con sus ids en las primeras filas."),
        ("Distribucion", "bin_*_us / count",
         "Datos EXACTOS del gráfico «Distribución T2* (µs) — histogramas superpuestos»: por serie, los "
         "50 bins entre su mínimo y su máximo y cuántos píxeles caen en cada uno. Los bins de una serie "
         "NO coinciden con los de otra."),
        ("Distribucion", "fraccion / densidad_por_us",
         "fraccion = count / píxeles ajustados del mapa. densidad_por_us = fraccion / ancho del bin (el "
         "área total es 1): sirve para comparar series con distinto n y distinto rango."),
        ("Distribucion_comun", "bins comunes lineales",
         "Las series re-binneadas con el MISMO eje lineal sobre la unión de rangos: una columna por "
         "serie, listas para superponer en Excel."),
        ("Distribucion_log", "bins comunes logarítmicos",
         "Igual, con eje logarítmico en T2*. Los T2* cruzan ~2 décadas; en lineal casi todo cae en los "
         "primeros bins. Sólo si todos los valores son > 0."),
        ("Percentiles", "percentil / T2_us",
         "T2* de cada percentil (p1 … p99) por serie, sin bins: comparación directa de distribuciones."),
        ("T2_pixels / Pixeles_T2", "x, y, T2_us, T2_std_us, R2",
         "Un píxel ajustado por fila. T2* en µs; T2_std_us su incertidumbre; R2 = coeficiente de "
         "determinación R² del ajuste en ese píxel (1 = ajuste perfecto). "
         "Origen de coordenadas: esquina superior izquierda; x = columna, y = fila."),
        ("T2_pixels / Pixeles_T2", "R2s_origen_s_inv / T2_origen_us / dif_T2_vs_origen_pct",
         "Sólo en Water y Fat: el R2* de hmrGC del que nació la serie de ese píxel (s⁻¹), su inverso "
         "(µs) y la diferencia (T2* ajustado − 1/R2*) / (1/R2*) en %. Sobre agua es ≈0 —el ajuste "
         "re-deriva 1/R2*, no mide un T2* nuevo—; sobre grasa no, porque la serie lleva la envolvente "
         "multi-pico. R2* = 0 (serie plana) queda vacío: en ese píxel el ajuste entrega el tope del "
         "optimizador (10× el TE más largo) con R2 = 0 —no es una medida—; se filtra por R2s_origen_s_inv > 0."),
        ("Pixeles_no_ajustados", "estado",
         "Píxeles de la máscara válida que NO están en la hoja de píxeles ajustados: divergido "
         "(T2 > 1e9 µs, ajuste sin sentido) o no_convergio (NaN). Excluidos de todas las stats."),
        ("Senal_por_eco", "S_TE…us",
         "Señal medida en cada eco para cada píxel de la máscara cortical: la entrada del ajuste, en "
         "cuentas (el mismo escalado que recibió el fitter). `ajustado` indica si el píxel entró en "
         "T2_pixels. Señal cruda: sin la corrección del TR variable que aplica el ajuste."),
        ("PI", "PI",
         "Índice de porosidad por píxel = 100·S(TE largo)/S(TE corto) sobre la señal cruda, con los TEs "
         "efectivos en sus columnas. Sólo en mapas con PI calculado."),
        ("Pixeles_sesion", "una fila por píxel",
         "Todo lo que se sabe de cada píxel de la sesión: T2* (± std, R², PI) de cada serie y, si hubo "
         "separación, los mapas de hmrGC en la misma coordenada."),
        ("Pixeles_sesion", "R2s_hmrgc_s_inv / T2s_hmrgc_us",
         "R2* del mapa de hmrGC (s⁻¹) y su inverso en µs. OJO: las series Water y Fat se RECONSTRUYEN "
         "desde este R2* compartido (uno por píxel, común a agua y grasa): el T2* ajustado sobre la serie "
         "de agua re-deriva 1/R2*, y el de grasa arrastra además la envolvente de su espectro multi-pico. "
         "Un T2* independiente de agua y grasa exige evaluar otro modelo de ajuste."),
        ("Pixeles_sesion", "agua_W_abs / grasa_F_abs",
         "Módulo de los mapas de agua (W) y grasa (F) de hmrGC: amplitud proporcional de cada componente."),
        ("Pixeles_sesion", "dif_T2_water_vs_origen_pct / dif_T2_fat_vs_origen_pct",
         "Lo mismo que dif_T2_vs_origen_pct de la hoja de píxeles, en la fila del píxel."),
        ("Mask", "external_* / internal_*",
         "Vértices de los polígonos externo e interno de la segmentación cortical y sus áreas en píxeles."),
        ("Sujetos", "paciente.*",
         "Ficha del sujeto de prueba registrada en Paciente (sexo, edad, peso, talla, IMC, sitio "
         "anatómico, medidas US/RM de referencia…). Los campos compuestos van como JSON."),
        ("Sujetos", "n_mapas_* / n_sesiones / n_bloques_sesion / t2_map_ids / wf_separation_ids",
         "Cuántos análisis tiene el sujeto por serie, en cuántas sesiones (reconstrucción + segmentación, "
         "la misma cuenta que hace el listado de la plataforma) y con qué ids. n_bloques_sesion: "
         "cuántos bloques trae este sujeto en las hojas por sesión (Percentiles, Distribucion_comun, "
         "Pixeles_sesion…), uno por separación agua/grasa de cada sesión: es mayor que n_sesiones "
         "cuando una misma máscara se separó más de una vez. "
         "wf_separation_ids: las separaciones agua/grasa de las que nacieron sus mapas Water y Fat."),
        ("Mapas", "una fila por mapa",
         "Todos los análisis T2 con sus parámetros y estadísticos en columnas: base para filtrar y comparar."),
        ("Mapas", "traza_*",
         "Trazabilidad de Water y Fat a su R2* de origen: cuántos píxeles tienen R2* = 0 (serie plana, sin "
         "T2* de origen), cuántos están en el techo de la rejilla de hmrGC, y la diferencia entre el T2* "
         "ajustado y 1/R2* (mediana, p95 y máximo en %)."),
        ("Mapas", "serie_leida_de",
         "Formato con el que el ajuste leyó la serie: npy (flotante, amplitud exacta) o png (16-bit, "
         "cuantizado y reescalado)."),
        ("Separaciones", "una fila por separación",
         "Jobs de separación agua/grasa (hmrGC): campo magnético, corrección R2*, número de ecos, qué "
         "entró a hmrGC (entrada_hmrgc: complejo = los ecos complejos de la reconstrucción con su fase; "
         "magnitud = sólo la magnitud del PNG, en las separaciones anteriores; fase_preservada, "
         "serie_compleja_disponible), si las series están en flotante (series_en_flotante) y la rejilla "
         "de R2* con la que trabaja hmrGC. Las series separadas se reconstruyen desde un R2* compartido."),
        ("Separaciones", "residuo_ajuste_mediana / residuo_ajuste_p90 / residuo_por_eco",
         "Fracción de la energía de los ecos MEDIDOS que el modelo ajustado deja sin explicar (0 = lo "
         "reproduce; 1 = nada). Por píxel: mediana y p90 en la máscara. Por eco (residuo_por_eco, JSON): "
         "lo mismo sobre la máscara entera, la cortical y la médula. Un residual alto repartido en todos "
         "los ecos indica que el modelo no alcanza; un eco que destaca sobre sus vecinos, un problema "
         "de esa adquisición. Solo en separaciones con entrada compleja."),
        ("Separaciones", "r2s_paso_rejilla_s_inv / r2s_n_valores_distintos",
         "hmrGC resuelve el R2* sobre valores discretos (por defecto paso 2 s⁻¹, de 0 a 500): el mapa "
         "sólo toma esos valores, así que el T2* equivalente está cuantizado (500, 250, 167, 125, 100 ms…) "
         "y no puede pasar de t2_max_representable_ms. r2s_distancia_max_a_nodo = 0 confirma que todos "
         "los R2* son nodos exactos."),
        ("Series_AG", "un eco por fila",
         "Manifiesto de las series separadas water/fat de cada separación: TE, archivo .npy float32 que "
         "consume el ajuste T2* (formato = npy) o sólo el PNG (formato = png, separaciones anteriores al "
         "flotante), unidades y URL para descargarlo. La señal de cada píxel está en Senal_por_eco."),
        ("Separacion_AG", "una fila por píxel",
         "Mapas de hmrGC (R2*, PDFF, B0, agua, grasa) dentro de la máscara de su segmentación."),
        ("(nota)", "Unidades",
         "T2* y percentiles en µs (1 ms = 1000 µs). R2, R2_total y R2_*_s son el R² del ajuste "
         "(adimensional). R2s_hmrgc_s_inv es la tasa R2* de hmrGC en s⁻¹ (T2* = 1/R2*). PDFF en %. "
         "df_hz en Hz."),
        ("(nota)", "PNG vs NPY",
         "fuente_formato = png: la serie se leyó de PNG, que lleva el echo_scale_factor de la "
         "reconstrucción (decaimiento aplanado, T2* inflado). npy: flotante, decaimiento intacto."),
        ("(nota)", "Divergencia",
         "n_pixels_diverged cuenta los píxeles cuyo ajuste se fue a T2 ~1e18 µs. No entran en medias, "
         "percentiles ni histogramas; están en Pixeles_no_ajustados."),
    ]


def _tabla_diccionario() -> pd.DataFrame:
    return pd.DataFrame(filas_diccionario(), columns=["Hoja", "Concepto", "Descripción"])


# ── Escritura del libro ───────────────────────────────────────────────────────


def _limpiar(df: pd.DataFrame) -> pd.DataFrame:
    """Excel rechaza caracteres de control y textos de más de 32 767 caracteres."""
    def _txt(v):
        if isinstance(v, str):
            return ILLEGAL_CHARACTERS_RE.sub("", v)[:32000]
        return v

    out = df.copy()
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = out[col].map(_txt)
    return out


def _escribir_excel(hojas: List[Tuple[str, Optional[pd.DataFrame]]]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        usados = set()
        for nombre, df in hojas:
            if df is None:
                continue
            hoja = nombre[:_MAX_HOJA]
            k = 2
            while hoja in usados:            # nombre truncado repetido
                sufijo = f"_{k}"
                hoja = nombre[:_MAX_HOJA - len(sufijo)] + sufijo
                k += 1
            usados.add(hoja)
            _limpiar(df).to_excel(writer, sheet_name=hoja, index=False)
        _estilizar(writer.book)
    return buf.getvalue()


def _estilizar(book) -> None:
    """Cabecera en negrita sobre fondo oscuro, fila de título congelada y ancho
    de columna según el contenido."""
    font = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="1F3864")
    for ws in book.worksheets:
        for c in ws[1]:
            c.font = font
            c.fill = fill
        if ws.max_row > 1:
            ws.freeze_panes = "A2"
        tope = min(ws.max_row, 300)
        for col in range(1, ws.max_column + 1):
            ancho = 0
            for fila in range(1, tope + 1):
                v = ws.cell(fila, col).value
                if v is not None:
                    ancho = max(ancho, len(str(v)))
            ws.column_dimensions[get_column_letter(col)].width = min(ancho + 2, 60)


def _si_hay(df: pd.DataFrame) -> Optional[pd.DataFrame]:
    """None para omitir la hoja cuando no hay nada que mostrar."""
    return df if len(df) else None


def _solo_sujeto(df: pd.DataFrame, id_sujeto: str) -> pd.DataFrame:
    """Deja sólo las filas del sujeto. Una tabla vacía no tiene columnas
    todavía (ninguna separación en disco): se deja vacía, no se rompe."""
    return df[df["id_sujeto"] == id_sujeto] if "id_sujeto" in df.columns else df


def _juntar(trozos: Iterable[pd.DataFrame]) -> Optional[pd.DataFrame]:
    trozos = [t for t in trozos if len(t)]
    return pd.concat(trozos, ignore_index=True, sort=False) if trozos else None


# ── Libros ────────────────────────────────────────────────────────────────────


def excel_analisis(t2_map_id: str) -> Tuple[bytes, str]:
    """
    Libro del análisis: sus hojas propias y las de su sesión (Total / Water /
    Fat de la misma segmentación). Devuelve (bytes .xlsx, nombre de archivo).
    """
    mapas = mapas_de_la_sesion(t2_map_id)        # valida el id y que exista
    principal = next(m for m in mapas if m.t2_map_id == t2_map_id)
    wf = separacion_de_la_sesion(mapas)
    cache: Dict[Any, Any] = {}

    hojas: List[Tuple[str, Optional[pd.DataFrame]]] = [
        ("Resumen", tabla_identificacion(principal, mapas, wf)),
        ("Comparacion", tabla_comparacion(mapas)),
        ("Distribucion", tabla_distribucion(mapas)),
        ("Distribucion_comun", tabla_distribucion_comun(mapas, "lineal")),
        ("Distribucion_log", tabla_distribucion_comun(mapas, "log")),
        ("Percentiles", tabla_percentiles(mapas)),
        ("T2_pixels", tabla_pixeles([principal])),
        ("Pixeles_no_ajustados", _si_hay(tabla_no_ajustados(mapas))),
        ("Senal_por_eco", _si_hay(tabla_senal_por_eco([principal], cache))),
        ("PI", _si_hay(tabla_pi([principal]))),
        ("Histograma", tabla_histograma(principal)),
        ("Mask", tabla_mascara(principal)),
    ]
    if len(mapas) > 1 or wf is not None:
        hojas.append(("Pixeles_sesion", tabla_pixeles_sesion(mapas, wf, cache)))
    # Las otras series de la sesión, rotuladas con su nombre.
    for m in (x for x in mapas if x is not principal):
        hojas.append((f"Pixeles_{m.serie}", tabla_pixeles([m])))
        hojas.append((f"Senal_por_eco_{m.serie}", _si_hay(tabla_senal_por_eco([m], cache))))
        hojas.append((f"PI_{m.serie}", _si_hay(tabla_pi([m]))))
    hojas.append(("Diccionario", _tabla_diccionario()))
    return _escribir_excel(hojas), nombre_archivo(t2_map_id, principal.id_sujeto, "xlsx")


def excel_general(
    fecha_desde: Optional[str] = None,
    fecha_hasta: Optional[str] = None,
    id_sujeto: Optional[str] = None,
) -> Tuple[bytes, str]:
    """
    Libro con TODOS los análisis de TODOS los sujetos, cruzados por `id_sujeto`.
    Devuelve (bytes .xlsx, nombre de archivo).
    """
    jobs = _jobs()
    mapas = listar_mapas(fecha_desde, fecha_hasta, id_sujeto, jobs=jobs)
    if not mapas:
        raise StatsNotFoundError(
            "No hay análisis T2 para los filtros pedidos "
            f"(desde={fecha_desde}, hasta={fecha_hasta}, id_sujeto={id_sujeto})."
        )
    sesiones = sesiones_de(mapas)
    wfs = [separacion_de_la_sesion(s, jobs) for s in sesiones]
    cache: Dict[Any, Any] = {}

    separaciones, separacion_px = tabla_separaciones(jobs, cache)
    series_ag = tabla_series_separadas(jobs)
    if id_sujeto:
        separaciones = _solo_sujeto(separaciones, id_sujeto)
        separacion_px = _solo_sujeto(separacion_px, id_sujeto)
        series_ag = _solo_sujeto(series_ag, id_sujeto)

    # La lista completa de registrados (para ver quién falta) sólo sin filtros.
    sin_filtro = not (fecha_desde or fecha_hasta or id_sujeto)

    hojas: List[Tuple[str, Optional[pd.DataFrame]]] = [
        ("Sujetos", tabla_sujetos(mapas, incluir_sin_analisis=sin_filtro)),
        ("Mapas", tabla_mapas(mapas)),
        ("Distribucion", tabla_distribucion(mapas)),
        ("Distribucion_comun", _juntar(tabla_distribucion_comun(s, "lineal") for s in sesiones)),
        ("Distribucion_log", _juntar(tabla_distribucion_comun(s, "log") for s in sesiones)),
        ("Percentiles", tabla_percentiles_largo(mapas)),
        ("Pixeles_T2", tabla_pixeles(mapas)),
        ("Pixeles_no_ajustados", _si_hay(tabla_no_ajustados(mapas))),
        ("Senal_por_eco", _si_hay(tabla_senal_por_eco(mapas, cache))),
        ("PI", _si_hay(tabla_pi(mapas))),
        ("Pixeles_sesion", _juntar(
            tabla_pixeles_sesion(s, w, cache) for s, w in zip(sesiones, wfs)
        )),
        ("Separaciones", _si_hay(separaciones)),
        ("Series_AG", _si_hay(series_ag)),
        ("Separacion_AG", _si_hay(separacion_px)),
        ("Diccionario", _tabla_diccionario()),
    ]
    sello = datetime.now(tz=TIMEZONE).strftime("%Y%m%d-%H%M")
    sufijo = f"_{id_sujeto}" if id_sujeto else ""
    return _escribir_excel(hojas), f"mapas_t2_todos{sufijo}_{sello}.xlsx"
