"""Read a confirmed mask for an identical materialized DICOM slice. Never re-confirm."""
import re
import numpy as np
from pydantic import BaseModel
from app.schemas.mask import ConfirmResponse, AreaResponse
from app.services import perpendicular_service as ps
from app.services.analysis_service import _collect_jobs
from app.services.input_resolver import _resolve_dicom, InputResolveError


class ResumeMask(BaseModel):
    confirmation: ConfirmResponse
    area: AreaResponse | None
    analysis_id: str | None
    created_at: str


def same_slice(a,b):
    if not a.get("file_id") or not b.get("file_id"):
        return False
    if a.get("es_3d") and (a.get("indice") is None or not a.get("eje")):
        return False
    return all(a.get(k)==b.get(k) for k in (
        "file_id","codigo_estudio","paciente_id","es_3d","eje","indice"))


def confirmed(src_id: str) -> list[ResumeMask]:
    if not re.fullmatch(r"src_[0-9]{8}_[0-9]{6}_[a-f0-9]{6}",src_id):
        return []
    try:
        source = _resolve_dicom(src_id)
    except InputResolveError:
        return []
    image = ps._read_image_file(source.image_path)
    if image is None:
        return []
    result = []
    for mask_id,rec in _collect_jobs().items():
        m = rec["meta"]
        if rec["kind"]!="mask" or m.get("estado")!="confirmada":
            continue
        if not same_slice(source.input_meta["dicom"],(m.get("input") or {}).get("dicom") or {}):
            continue
        if source.pixel_spacing_mm != m.get("pixel_spacing_mm"):
            continue
        folder = rec["dir"]
        try:
            previous,_ = ps._load_image(mask_id)
            if not np.array_equal(image,previous):
                continue
            mask = np.load(folder/"mask_final.npy",allow_pickle=False)
            if mask.shape!=image.shape or not mask.any():
                continue
        except (ps.ThicknessMaskNotFoundError,OSError,ValueError):
            continue
        def url(name):
            return ps.public_file_url(folder,name) if (folder/name).is_file() else ""
        stats=m.get("stats") or {}
        confirmation=ConfirmResponse(
            mask_id=mask_id,source_stage=m.get("source_stage") or "final",
            modo=m.get("modo") or "metaheuristic",mask_final_url=url("mask_final.npy"),
            overlay_url=url("overlay_final.png"),contour_external_url=url("contour_external.npy"),
            contour_internal_url=url("contour_internal.npy") or None,
            area_px=int(np.count_nonzero(mask)),area_mm2=stats.get("area_mm2"),
            mask_marrow_url=url("mask_marrow.npy") or None,
            area_marrow_px=stats.get("area_marrow_px"),area_marrow_mm2=stats.get("area_marrow_mm2"),
            pixel_spacing_mm=source.pixel_spacing_mm,is_ring=bool(stats.get("is_ring")))
        area=None
        try:
            stored=AreaResponse.model_validate_json((folder/"area.json").read_bytes())
            if stored.mask_id==mask_id and stored.area_cortical_px==confirmation.area_px:
                area=stored
        except (OSError,ValueError):
            pass
        result.append(ResumeMask(confirmation=confirmation,area=area,
                      analysis_id=m.get("analysis_id"),created_at=m.get("created_at") or ""))
    return sorted(result,key=lambda r:r.created_at,reverse=True)
