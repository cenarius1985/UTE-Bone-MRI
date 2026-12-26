"""Prepare a reusable field on the aligned complex series before ROI selection."""
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import cv2
import numpy as np

from app.services import alignment_service as align

_pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="prepare-b0")
_guard=threading.Lock()
_compute=threading.Lock()
_jobs={}
_active={}


def echoes_for(folder):
    result=[]
    for p in sorted(folder.glob("*.npy")):
        match=re.search(r"_TE(\d+)_kspace",p.name,re.I) or re.search(r"TE(\d+)us|_(\d+)_?US|_TE_?(\d+)[_.]",p.name,re.I)
        if not match:
            raise ValueError("B₀ requiere tiempos de eco reconocibles en todos los archivos")
        result.append((float(next(x for x in match.groups() if x)),p))
    result.sort()
    if len(result)<8 or len(set(t for t,_ in result))!=len(result) or result[0][0]<=0:
        raise ValueError("B₀ para análisis T2 requiere al menos ocho ecos complejos alineados con TE únicos")
    return result


def support_mask(stack):
    # Estimate only the spatial support, never rescale the fitted signal.
    level=np.mean(np.abs(stack[:3]),axis=0)
    scale=np.percentile(level,99.8)
    if not np.isfinite(scale) or scale<=0:
        raise ValueError("Señal insuficiente para preparar B₀")
    image=np.clip(level*(255/scale),0,255).astype(np.uint8)
    _,binary=cv2.threshold(cv2.GaussianBlur(image,(5,5),0),0,255,cv2.THRESH_OTSU)
    binary=cv2.morphologyEx(binary,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    contours,_=cv2.findContours(binary,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    filled=np.zeros_like(binary)
    cv2.drawContours(filled,[c for c in contours if cv2.contourArea(c)>=16],-1,1,-1)
    mask=(filled>0)&(level>0)
    if mask.sum()<8:
        raise ValueError("No hay suficiente señal para construir la máscara B₀")
    return mask


def series_map(echoes,tesla,stack,on_compute=None):
    from app.services.unified import cached_field
    if stack.ndim!=3 or not np.iscomplexobj(stack) or not np.isfinite(stack).all():
        raise ValueError("Ecos de fase incompatibles para B₀")
    with _compute:
        return cached_field(echoes,tesla,stack,support_mask(stack),series=True,on_compute=on_compute)


def field_for_analysis(folder,echoes,tesla,stack,mask):
    # Custom inputs or subsets retain the exact-ROI path.
    directory=folder.with_name("complex_fase_alineadas")
    if not directory.is_dir() or any(p.parent!=directory for _,p in echoes):
        return None
    if echoes_for(directory)!=list(echoes):
        return None
    try:
        source,df=series_map(echoes,tesla,stack)
    except ValueError as exc:
        logging.warning("Mapa de serie no disponible, se intentará hmrGC de ROI: %s",exc)
        return None
    return (source,df) if np.isfinite(df[mask]).all() else None


def status(job_id):
    with _guard:
        return dict(_jobs[job_id]) if job_id in _jobs else None


def _worker(key,job_id):
    date,folder,algorithm,tesla=key
    def update(**fields):
        with _guard:
            _jobs[job_id].update(fields)
    try:
        update(status="ALIGNING")
        align.ensure_alignment(date,folder,algorithm)
        update(status="CHECKING")
        pairs=echoes_for(align.get_aligned_complex_folder(date,folder,algorithm))
        stack=np.stack([np.load(p,allow_pickle=False) for _,p in pairs])
        def computing():
            update(status="COMPUTING",reused=False)
        source,df=series_map(pairs,tesla,stack,computing)
        update(status="READY",source=source,echoes=len(pairs),pixels=int(np.isfinite(df).sum()))
    except Exception as exc:
        logging.exception("No se pudo preparar B₀ para %s",algorithm)
        update(status="FAILED",error=str(exc))
    finally:
        with _guard:
            _active.pop(key,None)


def prepare(date,folder,algorithm,tesla=.55):
    align._validate_path_components(date,folder,algorithm,"magnitude")
    if not folder or folder==".":
        raise ValueError("Falta la carpeta de la reconstrucción")
    key=(date,folder,algorithm,float(tesla))
    with _guard:
        if key in _active:
            return dict(_jobs[_active[key]])
        for old in list(_jobs):
            if len(_jobs)<256:
                break
            if old not in _active.values():
                del _jobs[old]
        job_id=uuid4().hex
        _active[key]=job_id
        _jobs[job_id]=dict(job_id=job_id,status="QUEUED",algorithm=algorithm,reused=True)
        _pool.submit(_worker,key,job_id)
        return dict(_jobs[job_id])
