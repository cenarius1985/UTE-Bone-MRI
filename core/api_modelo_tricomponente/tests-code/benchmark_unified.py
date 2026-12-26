"""Read-only paired comparison for the shared engine."""
import json
import sys
from pathlib import Path
import numpy as np
from app.services.regional import RegionalRequest
from app.services.sector_maps import MapRequest, sources
from app.schemas.engine import Engine
from t2_julia import evaluate
from benchmark_phase import series


def compare(case, req, truth=None):
    result = req.fit()
    one = evaluate("unified", **req.model_dump())
    print(json.dumps(dict(case=case, truth=truth, roi=one, sectors=result["unified"],
                          old=result["field_result"], mag=result["hierarchical"]),allow_nan=False),flush=True)


def run(case,te,z,c,df,truth=None,sigma=2.):
    xy=lambda a: np.column_stack(np.where(a)[::-1])
    raw=lambda s: np.column_stack([s.real,s.imag]).tolist()
    # c contains cortical and marrow masks in the layout of the original echoes
    cort,med=c
    req=RegionalRequest(engine=Engine(use_fieldmap=True),sigma=sigma,te=te,
        pixels=np.column_stack([xy(cort),abs(z[:,cort]).T]).tolist(),
        marrow_xy=xy(med).tolist(),marrow=abs(z[:,med]).mean(1).tolist(),
        pixel_complex=raw(z[:,cort].T),marrow_complex=raw(z[:,med].T),
        pixel_b0_hz=df[cort].tolist(),marrow_b0_hz=df[med].tolist())
    compare(case,req,truth)


if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="maps":
        for p,d,info in sources():
            if info["study"] in "141826 152615 164342 175753 205445 221657".split() and p.name.startswith("seg_20261211"):
                compare(info["study"],MapRequest(id=p.name,engine=Engine(use_fieldmap=True)).load())
    elif mode=="m2":
        masks=[np.load(Path(sys.argv[2])/f"mask_{k}.npy").astype(bool) for k in ("cortical","marrow")]
        for p in sorted(Path("/results/2026-12-25").glob("012528_ute_*/*")):
            if not (p/"numpy/complex_fase_alineadas").exists():
                continue
            case=p.parent.name[11:]+"_"+p.name
            te,z=series(p)
            z=z.astype(np.complex128)
            run(case,te,z,masks,np.load(Path(sys.argv[3])/(case+".npy")),
                sigma=float(abs(z[:,:20,:20]).mean()/np.sqrt(np.pi/2)))
    elif mode=="sim":
        with open(sys.argv[2]) as samples, open(sys.argv[3]) as fields:
            for line,field in zip(samples,fields,strict=True):
                s=json.loads(line)
                entry=json.loads(field)
                if isinstance(entry,dict):
                    assert (entry["mode"],entry["seed"])==(s["mode"],s["seed"])
                    entry=entry["df"]
                rows=np.array(s["rows"])
                x,y=rows[:,:2].T.astype(int)
                n=len(s["te"])
                z=np.zeros((n,64,64),complex)
                z[:,y,x]=(rows[:,4:4+n]+1j*rows[:,4+n:]).T
                df=np.zeros((64,64))
                df[y,x]=entry
                ids=np.zeros_like(df)
                ids[y,x]=rows[:,2]
                run(s["mode"]+str(s["seed"]),s["te"],z,[(ids>0)&(ids<9),ids==9],df,s["pw"])
