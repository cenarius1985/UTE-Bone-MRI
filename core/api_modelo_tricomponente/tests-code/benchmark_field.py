"""Exchange JSONL between the Julia phantom, Mapas T2 and the regional fitter."""
from pathlib import Path
import re
import sys
import json
import numpy as np


def estimate(z, mask, te):
    from app.services.wf_separation_service import _run_hmrgc
    return _run_hmrgc(z.astype(np.complex64), mask, np.asarray(te)*1e-6, .55, None, False)[2]


def m2_fields(root, seg, out):
    out.mkdir(exist_ok=False)
    mask = np.logical_or(*(np.load(seg/f"mask_{k}.npy") for k in ["cortical","marrow"]))
    for folder in sorted(root.glob("012528_ute_*/*")):
        files = (folder/"numpy/complex_fase_alineadas").glob("*.npy")
        pairs = sorted((int(re.search(r"_TE(\d+)_kspace", f.name)[1]), f) for f in files)
        if not pairs:
            continue
        te = [t for t, _ in pairs]
        z = np.stack([np.load(f) for _, f in pairs])
        if len(set(te)) != len(te) or not np.iscomplexobj(z) or z.shape[1:] != mask.shape:
            raise ValueError(folder)
        name = folder.parent.name[11:]+"_"+folder.name
        np.save(out/(name+".npy"), estimate(z,mask,te))


def main(mode,fields=None):
    if mode!="estimate":
        from app.services.regional import RegionalRequest
    for line in sys.stdin:
        sample=json.loads(line)
        rows=np.asarray(sample["rows"])
        te=sample["te"]
        x,y=rows[:,:2].T.astype(int)
        c=rows[:,2]!=9
        z=rows[:,4:4+len(te)]+1j*rows[:,4+len(te):]
        if mode=="estimate":
            stack=np.zeros((len(te),64,64),np.complex64)
            mask=np.zeros((64,64),bool)
            stack[:,y,x]=z.T
            mask[y,x]=True
            df=estimate(stack,mask,te)[y,x]
            print(json.dumps(dict(mode=sample["mode"], seed=sample["seed"], df=df.tolist()),
                             allow_nan=False), flush=True)
        else:
            df=rows[:,3]
            if mode=="fit":
                entry=json.loads(next(fields))
                if (entry["mode"],entry["seed"]) != (sample["mode"],sample["seed"]):
                    raise ValueError("Mapa de otro fantoma")
                df=np.asarray(entry["df"])
            mag=np.abs(z)
            req=RegionalRequest(use_fieldmap=True,sigma=2.,te=te,
                pixels=np.column_stack([x[c],y[c],mag[c]]).tolist(),
                marrow_xy=rows[~c,:2].tolist(),marrow=mag[~c].mean(0).tolist(),
                pixel_complex=rows[c,4:].tolist(),marrow_complex=rows[~c,4:].tolist(),
                pixel_b0_hz=df[c].tolist(),marrow_b0_hz=df[~c].tolist())
            print(json.dumps(dict(case=sample["seed"],mode=sample["mode"],pw=sample["pw"],
                field_mae=float(np.mean(abs(df[c]-rows[c,3]))),**req.fit())),flush=True)

if __name__=="__main__":
    if sys.argv[1]=="fit":
        with open(sys.argv[2]) as fields:
            main("fit",fields)
    elif sys.argv[1]=="m2":
        m2_fields(*map(Path,sys.argv[2:]))
    elif sys.argv[1] in ("estimate","oracle"):
        main(sys.argv[1])
    else:
        raise SystemExit("estimate | oracle | fit fields.jsonl | m2 root seg out")
