"""Spatial benchmark. Read-only mounts of /results and segmentations."""
import os
import json
from pathlib import Path
import re
import sys

import numpy as np
from app.services.regional import RegionalRequest


def series(folder):
    files = list((folder / "numpy/complex_fase_alineadas").glob("*.npy"))
    pairs = sorted((int(re.search(r"_TE(\d+)_kspace", p.name)[1]), p) for p in files)
    samples = [np.load(p, allow_pickle=False) for _, p in pairs]
    if not all(np.iscomplexobj(x) and np.isfinite(x).all() for x in samples):
        raise ValueError("Fase ausente o no finita")
    return [t for t, _ in pairs], np.stack(samples)


def run(path, masks, label):
    te, z = series(path)
    z = z.astype(np.complex128)
    data = np.abs(z)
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
    kwargs = {}
    if os.getenv("FIELD_DIR"):
        df = np.load(Path(os.environ["FIELD_DIR"]) / f"{label}.npy", allow_pickle=False)
        if df.shape != cort.shape:
            raise ValueError("Dimensiones B₀ incompatibles")
        kwargs = dict(use_fieldmap=True, pixel_b0_hz=df[cort].tolist(), marrow_b0_hz=df[med].tolist())
    req = RegionalRequest(**kwargs, use_phase=True, b0_sd_hz=float(os.getenv("B0_SD_HZ","15")),
                          te=te, phase_sign=int(os.getenv("PHASE_SIGN","-1")),
                          pixel_complex=np.column_stack([z.real[:,cort].T,z.imag[:,cort].T]).tolist(),
                          marrow_complex=np.column_stack([z.real[:,med].T,z.imag[:,med].T]).tolist(),
                          pixels=np.column_stack([x,y,data[:,cort].T]).tolist(),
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
            result=RegionalRequest(use_phase=True, b0_sd_hz=float(os.getenv("B0_SD_HZ","15")), synthetic=True,
                                   use_fieldmap="GRADIENT_HZ" in os.environ, sim_gradient_hz=float(os.getenv("GRADIENT_HZ",0)),
                                   pw_by_sector=[4000.,4500.,6000.,9000.,11000.,7500.,5000.,4000.] if mode=="vary" else None, seed=seed, sigma=2., anterior_deg=180.,
                                   lateral_clockwise=True).fit()
            print(json.dumps(dict(case=seed, **result), allow_nan=False), flush=True)
    elif mode=="maps":
        from app.services.sector_maps import sources, MapRequest
        for _, _, info in sources():
            if info["id"] in sys.argv[2:]:
                req = MapRequest(id=info["id"], use_fieldmap=True).load()
                print(json.dumps(dict(study=info["study"], result=req.fit()), allow_nan=False), flush=True)
    elif mode=="real":
        for n,code in enumerate("141826 152615 164342 175753 205445 212528 221657 222825".split()):
            path, = root.glob("*/"+code+"_TIBIA*/cs")
            if (path/"numpy/complex_fase_alineadas").is_dir(): run(path, Path(sys.argv[2]) / code, n+1)
    elif mode=="m2":
        for p in sorted((root/"2026-12-25").glob("012528_ute_*/*")):
            if (p/"numpy/complex_fase_alineadas").exists():
                run(p,Path(sys.argv[2]),p.parent.name[11:]+"_"+p.name)
