"""
Helper centralizado de storage para mapas T2.

Estructura jerárquica (nuevo layout):
  {MAPAS_T2_DIR}/{date}/{folder}/{job_id}/
       ├── metadata.json
       ├── *.npy
       └── *.png

Esto agrupa todos los jobs (segmentación, T2 total, WF, T2 water/fat) de UNA
reconstrucción específica bajo una sola carpeta, replicando la convención de
`reconstruccion_radial/resultados/{date}/{folder}/` y `secuencias/{date}/{folder}/`.

Compat hacia atrás: el layout plano antiguo `{MAPAS_T2_DIR}/{job_id}/` también
es legible — `resolve_job_path()` busca primero en jerárquico, fallback al plano.
"""

import itertools
import json
import logging
import os
import re
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from app.core.config import MAPAS_T2_DIR


logger = logging.getLogger(__name__)


# ── Construcción y resolución de rutas ────────────────────────────────────────


def build_job_path(job_id: str, date: str, folder: str) -> Path:
    """
    Construye la ruta jerárquica para un job nuevo:
        {MAPAS_T2_DIR}/{date}/{folder}/{job_id}/
    """
    return Path(MAPAS_T2_DIR) / date / folder / job_id


def resolve_job_path(job_id: str) -> Optional[Path]:
    """
    Encuentra la carpeta de un job sin saber su (date, folder) — útil para
    endpoints que reciben sólo el `job_id` (GET, DELETE, stats, etc).

    Prioridad:
      1. Layout plano legacy `{MAPAS_T2_DIR}/{job_id}/`            (compat)
      2. Layout jerárquico `{MAPAS_T2_DIR}/<date>/<folder>/{job_id}/`  (nuevo)
      3. Fallback por escaneo de `metadata.json` (consistente con scan_disk_history)

    Retorna None si no existe en ninguna ubicación.
    """
    root = Path(MAPAS_T2_DIR)
    if not root.exists():
        logger.warning("resolve_job_path: MAPAS_T2_DIR no existe: %s", root)
        return None

    # 1. Layout plano (compat)
    flat = root / job_id
    if flat.is_dir():
        return flat

    # 2. Layout jerárquico — profundidad fija `{date}/{folder}/{job_id}/`
    for candidate in root.glob(f"*/*/{job_id}"):
        if candidate.is_dir():
            return candidate

    # 3. Fallback robusto: misma lógica que scan_disk_history (recorre todos
    #    los `metadata.json` y matchea por nombre del directorio padre).
    #    Esto garantiza que si el historial encuentra el job, DELETE también.
    for candidate_id, candidate_path in iter_job_dirs():
        if candidate_id == job_id:
            return candidate_path

    logger.info(
        "resolve_job_path: '%s' no encontrado bajo %s (layout plano, jerárquico, ni metadata.json scan)",
        job_id, root,
    )
    return None


# ── URLs públicas ────────────────────────────────────────────────────────────


def public_base_url(job_path: Path) -> str:
    """
    Convierte una ruta absoluta de job dentro de MAPAS_T2_DIR en su URL pública
    nginx. Maneja tanto layout plano como jerárquico.

    Ejemplos:
      job_path = .../mapas_t2_analysis/t2_xxx           → /mapas-t2-files/t2_xxx
      job_path = .../mapas_t2_analysis/2026-05-19/foo/t2_xxx → /mapas-t2-files/2026-05-19/foo/t2_xxx
    """
    root = Path(MAPAS_T2_DIR).resolve()
    try:
        rel = job_path.resolve().relative_to(root)
    except ValueError:
        # Ruta fuera de MAPAS_T2_DIR — anti-traversal safety
        raise ValueError(f"Job path fuera de MAPAS_T2_DIR: {job_path}")
    rel_url = "/".join(rel.parts)
    return f"/mapas-t2-files/{rel_url}"


def public_file_url(job_path: Path, filename: str) -> str:
    """URL pública para un archivo dentro de la carpeta del job."""
    return f"{public_base_url(job_path)}/{filename}"


# ── Escaneo de disco para historial sin Parse ───────────────────────────────


# Mapeo de prefijo de carpeta → kind del historial
_KIND_BY_PREFIX = {
    "seg": "segmentation",
    "wf":  "wf",
    "t2":  "t2_map",
    "t2w": "t2_map",
    "t2f": "t2_map",
}


def _infer_kind(job_id: str) -> str:
    """Deduce el kind desde el prefijo del job_id."""
    # Probar prefijos de mayor a menor longitud para evitar matches parciales
    for p in ("t2w_", "t2f_", "seg_", "wf_", "t2_"):
        if job_id.startswith(p):
            return _KIND_BY_PREFIX[p.rstrip("_")]
    return "unknown"


def _infer_serie(job_id: str) -> Optional[str]:
    """t2w_* → "water", t2f_* → "fat", otros → None."""
    if job_id.startswith("t2w_"):
        return "water"
    if job_id.startswith("t2f_"):
        return "fat"
    return None


_JOB_ID_RE = re.compile(r"^(seg|wf|t2[wf]?)_\d{8}_\d{6}_[0-9a-f]{6}$")


def _subcarpetas(carpeta: Path) -> List[Path]:
    """Las carpetas hijas de `carpeta` (vacío si no se puede leer)."""
    try:
        with os.scandir(carpeta) as it:
            return [Path(e.path) for e in it if e.is_dir()]
    except OSError:
        return []


def _jobs_en(carpeta: Path) -> Iterable[Tuple[str, Path]]:
    """Los jobs guardados directamente dentro de `carpeta`: una subcarpeta con
    nombre de job y con `metadata.json` dentro."""
    for d in _subcarpetas(carpeta):
        if _JOB_ID_RE.match(d.name) and (d / "metadata.json").is_file():
            yield d.name, d


def iter_job_dirs() -> Iterable[Tuple[str, Path]]:
    """
    Itera todos los jobs persistidos en disco (cualquier layout), devolviendo
    `(job_id, job_path)`. Detecta presencia de `metadata.json` como criterio.

    Recorre:
      - Layout jerárquico: `{date}/{folder}/{job_id}/metadata.json`
      - Layout plano:       `{job_id}/metadata.json`

    Sólo mira donde puede estar un job. Recorrer el árbol entero entra además
    en todas las carpetas de imágenes de cada job (png, collage…) y en el
    volumen de Docker sobre Windows cada listado cuesta: más de 1,5 s para
    dos decenas de jobs, en cada historial, Excel, informe y gráficas.
    """
    root = Path(MAPAS_T2_DIR)
    if not root.exists():
        return

    candidatos: Iterable[Tuple[str, Path]] = _jobs_en(root)          # layout plano
    for fecha in _subcarpetas(root):                                 # layout jerárquico
        for carpeta in _subcarpetas(fecha):
            candidatos = itertools.chain(candidatos, _jobs_en(carpeta))

    seen: set[str] = set()
    for job_id, job_dir in candidatos:
        if job_id in seen:
            continue
        seen.add(job_id)
        yield job_id, job_dir


def update_metadata(job_dir: Path, clave: str, valor) -> bool:
    """
    Añade (o reemplaza) una clave del `metadata.json` de un job, sin tocar las
    demás. Devuelve False si no se pudo —es trazabilidad, nunca un requisito
    para que la operación que la llama termine bien.

    Se escribe en un archivo temporal y se reemplaza: una escritura directa
    interrumpida a medias dejaría un JSON truncado y el job desaparecería del
    historial (que se descubre por `metadata.json` legible).
    """
    meta_path = job_dir / "metadata.json"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        if not isinstance(meta, dict):
            return False
        meta[clave] = valor
        texto = json.dumps(meta, ensure_ascii=False, indent=2)
        tmp = meta_path.with_name("metadata.json.tmp")
        tmp.write_text(texto, encoding="utf-8")
        tmp.replace(meta_path)
        return True
    except Exception:
        logger.warning("update_metadata: no se pudo guardar '%s' en %s", clave, job_dir, exc_info=True)
        return False


def scan_disk_history() -> List[dict]:
    """
    Construye un listado de jobs persistidos desde los `metadata.json` en disco.
    Reemplaza el listado de Parse cuando éste no está configurado.

    Retorna docs con la MISMA forma que los de Parse (mismas keys) para que el
    endpoint /history pueda devolverlos sin transformaciones adicionales.
    """
    items: List[dict] = []

    for job_id, job_dir in iter_job_dirs():
        try:
            meta = json.loads((job_dir / "metadata.json").read_text(encoding="utf-8"))
        except Exception:
            continue

        inp = meta.get("input", {})
        params = meta.get("params", {})
        refs = meta.get("refs", {})
        stats = meta.get("stats", {})
        folder = inp.get("folder", "")
        paciente_id = (
            folder.split("_Paciente-")[-1] if "_Paciente-" in folder
            else folder
        )

        kind = _infer_kind(job_id)
        # En segmentations el metadata tiene polygons en lugar de stats
        polygons = meta.get("polygons", {})
        areas_px = meta.get("areas_px", {})

        item = {
            "_kind": kind,
            "_disk_path": str(job_dir.relative_to(Path(MAPAS_T2_DIR))),
            "objectId": "",            # vacío cuando viene de disco (no de Parse)
            "createdAt": meta.get("created_at"),
            "paciente_id": paciente_id,
            "fecha_reconstruccion": inp.get("date"),
            "carpeta_reconstruccion": folder,
            "algoritmo": inp.get("algoritmo"),
            "image_type": inp.get("image_type"),

            # Campos específicos según kind
            "segmentation_id": job_id if kind == "segmentation" else None,
            "wf_id":           job_id if kind == "wf" else None,
            "t2_map_id":       job_id if kind == "t2_map" else None,

            "serie": _infer_serie(job_id),
            "modo": (
                "no_separation" if job_id.startswith("t2_") else
                "water" if job_id.startswith("t2w_") else
                "fat" if job_id.startswith("t2f_") else
                None
            ),
            "modelo":   params.get("modelo"),
            "n_pixels_fit": stats.get("n_pixels_fitted"),
            "n_echoes":     stats.get("n_echoes"),
            "elapsed_s":    meta.get("elapsed_s"),
            "area_cortical_px": areas_px.get("cortical"),
            "area_marrow_px":   areas_px.get("marrow"),

            "wf_separation_ref": refs.get("wf_ref"),
            "segmentation_ref":  refs.get("segmentation_ref"),

            # Qué entró a hmrGC. Sólo las separaciones lo traen; lo mismo que
            # guarda `parse_service.save_wf_separation` para los docs de Parse.
            "entrada_hmrgc": (
                (inp.get("entrada_hmrgc") or {}).get("tipo") if kind == "wf" else None
            ),
            "fase_preservada": (
                (inp.get("entrada_hmrgc") or {}).get("fase_preservada") if kind == "wf" else None
            ),
        }
        items.append(item)

    items.sort(key=lambda d: d.get("createdAt") or "", reverse=True)
    return items
