"""
Servicio de asociación al análisis (Etapa 12).

Agrupa la cadena seg_ → mask_ → thk_ bajo un `analysis_id` y un `sujeto_id`.
Si un job no trae `analysis_id` explícito (flujo parcial), se deriva la clave de
agrupación desde la raíz de la cadena (el seg_ correspondiente) siguiendo los
`refs`. Lectura desde disco (mismo patrón que `storage.scan_disk_history`).
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from app.core.config import TIMEZONE
from app.core.storage import iter_job_dirs, public_base_url
from app.schemas.analysis import (
    AnalysisDetail,
    AnalysisJob,
    AnalysisListResponse,
    AnalysisStartResponse,
    AnalysisSummary,
)
from app.services.patient_service import list_reconstructions


_KIND_BY_PREFIX = {"seg": "segmentation", "mask": "mask", "thk": "thickness"}

# ── Caché del escaneo de jobs ────────────────────────────────────────────────
# _collect_jobs() hacía rglob + lectura de TODOS los metadata.json (423 jobs)
# en CADA request: ~5 s sobre el volumen Docker (Windows), y /admin/segmentacion
# llama /analysis + /reconstructions al cargar → la página quedaba "cargando".
# Los jobs sólo los escribe ESTA api: el middleware de main.py invalida en
# cualquier POST/PUT/PATCH/DELETE, y el job de segmentación (background)
# invalida al completarse. El TTL queda como red de seguridad para edits
# manuales del disco (borrar una carpeta a mano en Explorer) — por eso puede
# ser holgado: tras un write la invalidación es inmediata, no espera al TTL.
_JOBS_CACHE_TTL_S = 30.0
_jobs_cache: dict = {"ts": 0.0, "data": None}
# Respuestas de list_analyses por sujeto ("" = sin filtro): {"ts": float,
# "data": List[AnalysisSummary]}. El armado hace ~2 is_file() por grupo que
# cuestan ~1.5 s en caliente — ver list_analyses.
_summaries_cache: dict = {}


def invalidate_jobs_cache() -> None:
    """Fuerza re-escaneo en la próxima llamada (write de un job)."""
    _jobs_cache["data"] = None
    _jobs_cache["ts"] = 0.0
    _summaries_cache.clear()


def _sujeto_from_folder(folder: str) -> str:
    return folder.split("_Paciente-")[-1] if "_Paciente-" in folder else folder


def mint_analysis_id(date: str, folder: str) -> AnalysisStartResponse:
    """Genera un analysis_id estable para una reconstrucción/sujeto."""
    sujeto_id = _sujeto_from_folder(folder)
    ts = datetime.now(tz=TIMEZONE).strftime("%Y%m%d_%H%M%S")
    return AnalysisStartResponse(
        analysis_id=f"analisis_{sujeto_id}_{ts}",
        sujeto_id=sujeto_id,
        date=date,
        folder=folder,
    )


def _read_job(entry: tuple) -> Optional[tuple]:
    """Lee el metadata.json de UN job → (job_id, rec) o None si falla."""
    job_id, job_dir = entry
    try:
        meta = json.loads((job_dir / "metadata.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    prefix = job_id.split("_")[0]
    return job_id, {
        "kind": _KIND_BY_PREFIX.get(prefix, "unknown"),
        "meta": meta,
        "dir": job_dir,
    }


def _collect_jobs() -> Dict[str, dict]:
    """Lee todos los jobs del disco → {job_id: {kind, meta, dir}} (con caché).

    Los callers sólo LEEN el resultado (list_analyses/get_analysis); la caché
    devuelve el dict compartido sin copia — no mutar aquí ni allá.
    """
    cached = _jobs_cache["data"]
    if cached is not None and time.monotonic() - _jobs_cache["ts"] < _JOBS_CACHE_TTL_S:
        return cached

    # Lecturas I/O puras sobre el volumen: en paralelo bajan de ~1.5 s a ~0.3 s
    # (el rglob de iter_job_dirs, ~3 s, queda absorbido por la misma caché).
    with ThreadPoolExecutor(max_workers=8) as ex:
        entries = list(ex.map(_read_job, iter_job_dirs()))
    jobs: Dict[str, dict] = {}
    for e in entries:
        if e is not None:
            jobs[e[0]] = e[1]
    _jobs_cache["data"] = jobs
    _jobs_cache["ts"] = time.monotonic()
    return jobs


def _group_key(job_id: str, jobs: Dict[str, dict]) -> str:
    """analysis_id explícito, o la raíz de la cadena (seg_) siguiendo refs."""
    rec = jobs.get(job_id)
    if not rec:
        return job_id
    aid = rec["meta"].get("analysis_id")
    if aid:
        return aid
    kind = rec["kind"]
    refs = rec["meta"].get("refs", {})
    if kind == "segmentation":
        return job_id
    if kind == "mask":
        return refs.get("seg_ref") or job_id
    if kind == "thickness":
        mask_ref = refs.get("mask_ref")
        if mask_ref and mask_ref in jobs:
            return _group_key(mask_ref, jobs)
        return refs.get("seg_ref") or job_id
    return job_id


def _job_files(job_dir: Path) -> Dict[str, str]:
    """Mapa {ruta relativa → URL pública} de todos los artefactos del job."""
    base = public_base_url(job_dir)
    out: Dict[str, str] = {}
    for p in sorted(job_dir.rglob("*")):
        if p.is_file():
            rel = p.relative_to(job_dir).as_posix()
            out[rel] = f"{base}/{rel}"
    return out


def _preview_for(rec: dict) -> Optional[str]:
    """URL de preview preferente según el tipo de job."""
    job_dir = rec["dir"]
    base = public_base_url(job_dir)
    candidates = {
        "thickness": "thickness_overlay.png",
        "mask": "overlay_final.png",
        "segmentation": "levels_preview.png",
    }
    name = candidates.get(rec["kind"])
    if name and (job_dir / name).is_file():
        return f"{base}/{name}"
    # fallback mask: overlay_raw
    if rec["kind"] == "mask" and (job_dir / "overlay_raw.png").is_file():
        return f"{base}/overlay_raw.png"
    return None


def list_analyses(sujeto_id: Optional[str] = None, limit: int = 200) -> AnalysisListResponse:
    """Lista análisis agrupados, opcionalmente filtrados por sujeto.

    Además del caché de jobs (_collect_jobs), el armado de resúmenes hace
    ~2 chequeos is_file() POR GRUPO (overlay/preview) que sobre el volumen
    Docker cuestan ~1.5 s con 178 grupos — así que la RESPUESTA completa también
    se cachea por sujeto, con el mismo TTL e invalidación que los jobs.
    """
    cache_key = sujeto_id or ""
    entry = _summaries_cache.get(cache_key)
    if entry is not None and time.monotonic() - entry["ts"] < _JOBS_CACHE_TTL_S:
        return AnalysisListResponse(total=len(entry["data"]), analyses=entry["data"][:limit])

    jobs = _collect_jobs()
    groups: Dict[str, List[str]] = {}
    for job_id in jobs:
        groups.setdefault(_group_key(job_id, jobs), []).append(job_id)

    summaries: List[AnalysisSummary] = []
    for key, members in groups.items():
        recs = [(jid, jobs[jid]) for jid in members]
        # metadatos comunes (del primero con info)
        metas = [r["meta"] for _, r in recs]
        suj = next((m.get("sujeto_id") for m in metas if m.get("sujeto_id")), None)
        if not suj:
            folder = next((m.get("input", {}).get("folder") for m in metas
                           if m.get("input", {}).get("folder")), "")
            suj = _sujeto_from_folder(folder) if folder else None
        if sujeto_id and suj != sujeto_id:
            continue

        date = next((m.get("input", {}).get("date") for m in metas
                     if m.get("input", {}).get("date")), None)
        folder = next((m.get("input", {}).get("folder") for m in metas
                       if m.get("input", {}).get("folder")), None)
        # Fuente de imagen (3ª actualización): UTE vs DICOM (+ eje/corte)
        source_type = next((m.get("input", {}).get("source_type") for m in metas
                            if m.get("input", {}).get("source_type")), "reconstruction")
        dicom_block = next((m.get("input", {}).get("dicom") for m in metas
                            if m.get("input", {}).get("dicom")), None)
        created = sorted(m.get("created_at") for m in metas if m.get("created_at"))
        thks = [(jid, r) for jid, r in recs if r["kind"] == "thickness"]
        thks.sort(key=lambda t: t[1]["meta"].get("created_at") or "")
        last_thk_id = thks[-1][0] if thks else None
        last_thk = thks[-1][1] if thks else None
        last_overlay_url = None
        if last_thk and (last_thk["dir"] / "thickness_overlay.png").is_file():
            last_overlay_url = f"{public_base_url(last_thk['dir'])}/thickness_overlay.png"

        # Última máscara → modo + áreas cortical/medular (Etapa 10)
        masks = [r for _, r in recs if r["kind"] == "mask"]
        masks.sort(key=lambda r: r["meta"].get("created_at") or "")
        last_mask = masks[-1] if masks else None
        mask_stats = last_mask["meta"].get("stats", {}) if last_mask else {}
        modo = last_mask["meta"].get("modo") if last_mask else None
        area_cortical_mm2 = mask_stats.get("area_cortical_mm2", mask_stats.get("area_mm2"))
        area_marrow_mm2 = mask_stats.get("area_marrow_mm2")
        # preview: último thk → última mask → seg
        preview = None
        for kind_order in ("thickness", "mask", "segmentation"):
            cand = [r for _, r in recs if r["kind"] == kind_order]
            cand.sort(key=lambda r: r["meta"].get("created_at") or "")
            if cand:
                preview = _preview_for(cand[-1])
                if preview:
                    break

        summaries.append(AnalysisSummary(
            analysis_id=key,
            sujeto_id=suj,
            date=date,
            folder=folder,
            created_at=created[0] if created else None,
            n_seg=sum(1 for _, r in recs if r["kind"] == "segmentation"),
            n_mask=sum(1 for _, r in recs if r["kind"] == "mask"),
            n_thk=len(thks),
            preview_url=preview,
            # summary del último thk. En modo TRAMO no hay "summary" sino
            # "overall" (ambas paredes combinadas) — mismo shape, se usa igual.
            thickness_summary=(
                (last_thk["meta"].get("stats", {}).get("summary")
                 or last_thk["meta"].get("stats", {}).get("overall"))
                if last_thk else None
            ),
            # Tipo de la última medición: 'punto' (cruz) | 'tramo' (runbook
            # grosor-cortical-tramo) — para distinguirla en el historial.
            medicion=(last_thk["meta"].get("medicion", "punto") if last_thk else None),
            modo=modo,
            area_cortical_mm2=area_cortical_mm2,
            area_marrow_mm2=area_marrow_mm2,
            last_thk_id=last_thk_id,
            last_overlay_url=last_overlay_url,
            source_type=source_type,
            dicom=dicom_block,
        ))

    summaries.sort(key=lambda s: s.created_at or "", reverse=True)
    _summaries_cache[cache_key] = {"ts": time.monotonic(), "data": summaries}
    return AnalysisListResponse(total=len(summaries), analyses=summaries[:limit])


def get_analysis(analysis_id: str) -> Optional[AnalysisDetail]:
    """Devuelve la cadena completa de un análisis (por analysis_id o seg-root)."""
    jobs = _collect_jobs()
    members = [jid for jid in jobs if _group_key(jid, jobs) == analysis_id]
    if not members:
        return None

    by_kind: Dict[str, List[AnalysisJob]] = {"segmentation": [], "mask": [], "thickness": []}
    suj = date = folder = None
    for jid in sorted(members):
        rec = jobs[jid]
        meta = rec["meta"]
        inp = meta.get("input", {})
        suj = suj or meta.get("sujeto_id") or (_sujeto_from_folder(inp.get("folder", "")) or None)
        date = date or inp.get("date")
        folder = folder or inp.get("folder")
        aj = AnalysisJob(
            job_id=jid,
            kind=rec["kind"],
            created_at=meta.get("created_at"),
            refs=meta.get("refs", {}),
            files=_job_files(rec["dir"]),
        )
        by_kind.setdefault(rec["kind"], []).append(aj)

    # reconstrucción asociada (si está disponible)
    reconstruccion = None
    if date and folder:
        for r in list_reconstructions():
            if r.date == date and r.folder == folder:
                reconstruccion = r.model_dump()
                break

    return AnalysisDetail(
        analysis_id=analysis_id,
        sujeto_id=suj,
        date=date,
        folder=folder,
        reconstruccion=reconstruccion,
        seg=by_kind["segmentation"],
        mask=by_kind["mask"],
        thickness=by_kind["thickness"],
    )


def list_subject_reconstructions(sujeto_id: str) -> List[dict]:
    """Reconstrucciones existentes del sujeto (reuso de patient_service)."""
    return [r.model_dump() for r in list_reconstructions() if r.patient_id == sujeto_id]
