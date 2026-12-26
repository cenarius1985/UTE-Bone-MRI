"""Run sim, vary, real MASK_DIR, or m2 MASK_DIR. SPATIAL_TAU defaults to 0.25."""
import os
import json
from pathlib import Path
import re
import sys

import numpy as np
from app.services.regional import RegionalRequest


def series(folder):
    files = list((folder / "numpy/complex_alineadas").glob("*.npy"))
    pairs = sorted((int(re.search(r"_TE(\d+)_kspace", p.name)[1]), p) for p in files)
    return [t for t, _ in pairs], np.stack([np.abs(np.load(p)) for _, p in pairs]).astype(float)


def run(path, masks, label):
    te, data = series(path)
    if len(te) not in (12,16):
        raise ValueError("Número de ecos incorrecto")
    cort, med = [np.load(masks / ("mask_"+name+".npy")).astype(bool)
                 for name in ("cortical","marrow")]
    if (med & cort).any():
        raise ValueError("Máscaras superpuestas")
    y,x = np.where(cort)
    my,mx = np.where(med)
    noise = data[:,:20,:20]
    sigma = float(noise.mean()/np.sqrt(np.pi/2))
    req = RegionalRequest(hierarchical=True, spatial_tau=float(os.getenv("SPATIAL_TAU", ".25")), te=te, pixels=np.column_stack([x,y,data[:,cort].T]).tolist(),
                          marrow_xy=np.column_stack([mx,my]).tolist(), center=(mx.mean(),my.mean()), marrow=data[:,med].mean(1).tolist(),
                          sigma=sigma, anterior_deg=180., lateral_clockwise=True)
    result = req.fit()
    np.testing.assert_allclose(result["mean"], data[:,cort].mean(1), rtol=1e-10)
    print(json.dumps(dict(case=label, **result), allow_nan=False), flush=True)


if __name__ == "__main__":
    root = Path("/results")
    mode=sys.argv[1]
    if mode in ("sim","vary"):
        for seed in range(30):
            result=RegionalRequest(hierarchical=True, spatial_tau=float(os.getenv("SPATIAL_TAU", ".25")), synthetic=True,
                                   pw_by_sector=[4000.,4500.,6000.,9000.,11000.,7500.,5000.,4000.] if mode=="vary" else None, seed=seed, sigma=2., anterior_deg=180.,
                                   lateral_clockwise=True).fit()
            print(json.dumps(dict(case=seed, **result), allow_nan=False), flush=True)
    elif mode=="real":
        for n,code in enumerate("141826 152615 164342 175753 205445 212528 221657 222825".split()):
            path, = root.glob("*/"+code+"_TIBIA*/cs")
            run(path, Path(sys.argv[2]) / code, n+1)
    elif mode=="m2":
        for p in sorted((root/"2026-12-25").glob("012528_ute_*/*")):
            if (p/"numpy/complex_alineadas").exists():
                run(p,Path(sys.argv[2]),p.parent.name[11:]+"_"+p.name)
