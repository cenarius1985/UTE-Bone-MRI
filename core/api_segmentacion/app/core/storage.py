"""
Helper centralizado de storage para segmentación ósea.

Estructura jerárquica (layout principal):
  {SEGMENTACION_DIR}/{date}/{folder}/{job_id}/
       ├── metadata.json
       ├── *.npy
       ├── *.png
       └── *.xlsx

Esto agrupa todos los jobs (segmentación metaheurística `seg_`, máscara
consolidada `mask_`, grosor cortical `thk_`) de UNA reconstrucción específica
bajo una sola carpeta, replicando la convención de
`reconstruccion_radial/resultados/{date}/{folder}/` y `mapas_t2_analysis/`.

Compat hacia atrás: el layout plano `{SEGMENTACION_DIR}/{job_id}/` también es
legible — `resolve_job_path()` busca primero en jerárquico, fallback al plano.

Copiado/adaptado de `core/api_mapas_t2/app/core/storage.py` (independencia de
ciclo de vida — no se importa cross-core).
"""

import json
import logging
import re
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from app.core.config import SEGMENTACION_DIR


logger = logging.getLogger(__name__)


# ── Construcción y resolución de rutas ────────────────────────────────────────


def build_job_path(job_id: str, date: str, folder: str) -> Path:
    """
    Construye la ruta jerárquica para un job nuevo:
        {SEGMENTACION_DIR}/{date}/{folder}/{job_id}/
    """
    return Path(SEGMENTACION_DIR) / date / folder / job_id


def resolve_job_path(job_id: str) -> Optional[Path]:
    """
    Encuentra la carpeta de un job sin saber su (date, folder) — útil para
    endpoints que reciben sólo el `job_id` (GET, DELETE, stats, etc).

    Prioridad:
      1. Layout plano legacy `{SEGMENTACION_DIR}/{job_id}/`            (compat)
      2. Layout jerárquico `{SEGMENTACION_DIR}/<date>/<folder>/{job_id}/`  (nuevo)
      3. Fallback por escaneo de `metadata.json` (consistente con scan_disk_history)

    Retorna None si no existe en ninguna ubicación.
    """
    root = Path(SEGMENTACION_DIR)
    if not root.exists():
        logger.warning("resolve_job_path: SEGMENTACION_DIR no existe: %s", root)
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
    Convierte una ruta absoluta de job dentro de SEGMENTACION_DIR en su URL
    pública nginx. Maneja tanto layout plano como jerárquico.

    Ejemplos:
      job_path = .../segmentacion_analysis/seg_xxx           → /segmentacion-files/seg_xxx
      job_path = .../segmentacion_analysis/2026-05-19/foo/mask_xxx → /segmentacion-files/2026-05-19/foo/mask_xxx
    """
    root = Path(SEGMENTACION_DIR).resolve()
    try:
        rel = job_path.resolve().relative_to(root)
    except ValueError:
        # Ruta fuera de SEGMENTACION_DIR — anti-traversal safety
        raise ValueError(f"Job path fuera de SEGMENTACION_DIR: {job_path}")
    rel_url = "/".join(rel.parts)
    return f"/segmentacion-files/{rel_url}"


def public_file_url(job_path: Path, filename: str) -> str:
    """URL pública para un archivo dentro de la carpeta del job."""
    return f"{public_base_url(job_path)}/{filename}"


# ── Escaneo de disco para historial sin Parse ───────────────────────────────


# Mapeo de prefijo de carpeta → kind del historial
_KIND_BY_PREFIX = {
    "seg":  "segmentation",
    "mask": "mask",
    "thk":  "thickness",
}

# Patrón de job_id válido para este core: seg_ / mask_ / thk_
_JOB_ID_RE = re.compile(r"^(seg|mask|thk)_\d{8}_\d{6}_[0-9a-f]{6}$")


def _infer_kind(job_id: str) -> str:
    """Deduce el kind desde el prefijo del job_id."""
    for p in ("seg_", "mask_", "thk_"):
        if job_id.startswith(p):
            return _KIND_BY_PREFIX[p.rstrip("_")]
    return "unknown"


def iter_job_dirs() -> Iterable[Tuple[str, Path]]:
    """
    Itera todos los jobs persistidos en disco (cualquier layout), devolviendo
    `(job_id, job_path)`. Detecta presencia de `metadata.json` como criterio.

    Recorre:
      - Layout jerárquico: `{date}/{folder}/{job_id}/metadata.json`
      - Layout plano:       `{job_id}/metadata.json`
    """
    root = Path(SEGMENTACION_DIR)
    if not root.exists():
        return

    seen: set[str] = set()
    for meta in root.rglob("metadata.json"):
        if not meta.is_file():
            continue
        job_dir = meta.parent
        job_id = job_dir.name
        # Filtrar falsos positivos
        if not _JOB_ID_RE.match(job_id):
            continue
        if job_id in seen:
            continue
        seen.add(job_id)
        yield job_id, job_dir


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
        sujeto_id = meta.get("sujeto_id") or (
            folder.split("_Paciente-")[-1] if "_Paciente-" in folder else folder
        )

        kind = _infer_kind(job_id)

        item = {
            "_kind": kind,
            "_disk_path": str(job_dir.relative_to(Path(SEGMENTACION_DIR))),
            "objectId": "",            # vacío cuando viene de disco (no de Parse)
            "createdAt": meta.get("created_at"),
            "sujeto_id": sujeto_id,
            "analysis_id": meta.get("analysis_id"),
            "fecha_reconstruccion": inp.get("date"),
            "carpeta_reconstruccion": folder,
            "algoritmo": inp.get("algoritmo"),
            "image_type": inp.get("image_type"),

            # Campos específicos según kind
            "seg_id":  job_id if kind == "segmentation" else None,
            "mask_id": job_id if kind == "mask" else None,
            "thk_id":  job_id if kind == "thickness" else None,

            "metaheuristic": params.get("metaheuristic"),
            "objective":     params.get("objective"),
            "dimension":     params.get("dimension"),
            "elapsed_s":     meta.get("elapsed_s"),
            "stats":         stats,

            "seg_ref":  refs.get("seg_ref"),
            "mask_ref": refs.get("mask_ref"),
        }
        items.append(item)

    items.sort(key=lambda d: d.get("createdAt") or "", reverse=True)
    return items
