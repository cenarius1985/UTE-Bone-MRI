"""Counterfactual phase exchange on the only matched M2 acquisition."""
import benchmark_frequency as b
from pathlib import Path
import numpy as np
import json,re
from app.schemas.engine import Engine
from t2_julia import evaluate


def files(folder):
    return {re.search("MID(.*)_kspace",p.name)[1]:p for p in folder.glob("numpy/complex_fase_alineadas/*.npy")}


if __name__=="__main__":
    cases={case:(seg,folder) for case,seg,folder in b.cases()}
    seg=cases["073259"][0]
    a,bfiles=[files(cases[key][1]) for key in ["073259","M2"]]
    assert len(a)==12 and a.keys()==bfiles.keys()
    keys=sorted(a,key=lambda k:int(k.split("_TE")[-1]))
    te=[int(k.split("_TE")[-1]) for k in keys]
    x,y=[np.stack([np.load(f[k]) for k in keys]) for f in (a,bfiles)]
    e=Engine(spectrum="single",starts=24)
    for full in (False,True):
        c,m=[b.region(np.load(seg/f"mask_{name}.npy"),full)[0] for name in ("cortical","marrow")]
        for name,z in [("CS",x),("M2",y),("CSmag_M2phase",abs(x)*np.exp(1j*np.angle(y.astype(complex)))),
                       ("M2mag_CSphase",abs(y)*np.exp(1j*np.angle(x.astype(complex))))]:
            def raw(mask):
                v=z[:,mask].T
                return np.column_stack([v.real,v.imag]).tolist()
            for hz in (82,90):
                r=evaluate("unified",te=te,pixel_b0_hz=None,marrow_b0_hz=None,free=[0.,200000.],
                    pixel_complex=raw(c),marrow_complex=raw(m),engine=e.model_dump(),**e.settings(),hz=hz)
                s=r["sectors"][0]
                print(json.dumps(dict(full=full,name=name,hz=hz,pw=s["pw"]["us"]/1000,
                        sd=s["pw"]["local_sd"],closed=s["pw"]["interval"]["closed"],ok=r["converged"])),flush=True)
