"""Read-only sensitivity test of the deployed complex T2* estimator. Run with /mapas_t2_analysis and /results."""
from pathlib import Path
import json, re, hashlib
import numpy as np
import cv2
from app.schemas.engine import Engine
from t2_julia import evaluate


def region(mask, full):
    if full:
        return mask.astype(bool), None
    d = cv2.distanceTransform(mask.astype("uint8"), cv2.DIST_L2, 0)
    _, radius, _, (x,y) = cv2.minMaxLoc(d)
    r = int(radius-.01)
    assert r >= 1
    j,i = np.indices(mask.shape)
    sel = (i-x)**2 + (j-y)**2 <= r*r
    assert not np.any(sel & ~mask.astype(bool))
    return sel, [x,y,r]


def cases():
    by_uid = {}
    for f in sorted(Path("/mapas_t2_analysis").glob("*/*_TIBIA-*/seg_*/mask_cortical.npy")):
        by_uid[f.parents[1].name.split("_")[1]] = f.parent
    assert len(by_uid) == 22
    for uid,p in sorted(by_uid.items()):
        acq = p.parent
        folder = Path("/results")/acq.parent.name/acq.name/"cs"
        yield acq.name[:6],p,folder
        if acq.name.startswith("073259"):
            yield "M2",p,Path("/results/2026-12-25/012528_ute_m2/m2")


def run(case,p,base,diagnostic=False):
    paths = sorted((int(re.search(r"_TE(\d+)_kspace",f.name)[1]),f)
                   for f in (base/"numpy/complex_fase_alineadas").glob("*.npy"))
    groups = [paths] if case!="051300" else [[pair for pair in paths if
             (int(re.search(r"MID(\d+)",pair[1].name)[1])<32)==first] for first in [True, False]]
    masks = [np.load(p/f"mask_{k}.npy") for k in ["cortical","marrow"]]
    for repeat,group in enumerate(groups):
        te = [t for t,f in group]
        assert len(te)==len(set(te)) and len(te)>=8, (case,te)
        z = np.stack([np.load(f) for t,f in group])
        assert np.iscomplexobj(z) and np.isfinite(z).all()
        for full in [False,True]:
            (c,cc),(m,mc) = [region(mask, full) for mask in masks]
            assert not (c&m).any()
            def raw(mask):
                a=z[:,mask].T
                return np.column_stack([a.real,a.imag]).tolist()
            args = dict(te=te,pixel_b0_hz=None,marrow_b0_hz=None,free=[0.,200000.],pixel_complex=raw(c),marrow_complex=raw(m))
            digest=hashlib.sha256(json.dumps(args).encode()).hexdigest()
            settings=[("single",hz,4) for hz in [82,90,84,86,88]]+[("six",82,4)]
            settings += [("single",hz,24) for hz in [82,90]]
            if diagnostic:
                settings = [("single",hz,24) for hz in [82,90]]
            for spectrum,hz,starts in settings:
                e=Engine(spectrum=spectrum,starts=starts)
                r=evaluate("unified",**args,engine=e.model_dump(),**e.settings(),hz=hz)
                print(json.dumps(dict(case=case,repeat=repeat,mask=p.name,full=full,
                    uid=p.parent.name.split("_")[1],cc=cc,mc=mc,te=te,digest=digest,
                    mids=[re.search(r"MID(\d+)",f.name)[1] for t,f in group],result=r)),flush=True)


if __name__=="__main__":
    for args in cases():
        run(*args)
