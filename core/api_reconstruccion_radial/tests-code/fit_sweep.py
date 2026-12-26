"""Run in mapas-t2-api with sweep folder and matching cortical mask."""
import csv
import json
import sys
from pathlib import Path
from multiprocessing import get_context
import numpy as np
from app.services.t2_pixel_service import _compute_valid_mask, fit_pixels

def fit(tag):
    series = np.load(grid/(tag+".npy")).astype(complex)
    mag = np.moveaxis(abs(series),0,-1)*gain
    # Keep the same noise convention as maps, without re-selecting voxels by rank.
    _, noise = _compute_valid_mask(mag,mask,5)
    data = fit_pixels(mag,te,valid,noise)
    values = np.where(data["fiable_map"], data["T2_map"]/1000.,np.nan)
    np.save(grid/(tag+"_t2.npy"),values)
    return tag,values[valid],series

def compare(tag,t,x):
    row = stats["results"][tag]
    m,r = tag.split("_")
    ok = np.isfinite(ref) & np.isfinite(t)
    def curve(z):
        a = abs(z[:,valid]).mean(1)
        return a/a[0]
    def norm(z):
        return np.linalg.norm(z,axis=(1,2))
    def rel(a,b):
        return np.linalg.norm(a-b)/np.linalg.norm(b)
    u=np.load(grid/(m+"_basis.npy"))[:,:int(r)]
    proj=u@u.conj().T
    raw=base[:,valid]
    ideal=proj@raw
    absolute=np.abs(raw)
    e=abs(t[ok]-ref[ok])
    return dict(method=m,rank=r,ms=round(1000*np.median(row["times"]),4),
        min_ms=1000*min(row["times"]),max_ms=1000*max(row["times"]),
        paired=int(ok.sum()),reliable=int(np.isfinite(t).sum()),median_t2_ms=np.nanmedian(t),
        mae_ms=e.mean(),median_abs_ms=np.median(e),p95_ms=np.percentile(e,95),
        bias_ms=np.mean(t[ok]-ref[ok]),median_pct=np.median(100*e/ref[ok]),
        curve_roi_max=max(abs(curve(x)-curve(base))),
        curve_global_max=max(abs(norm(x)/norm(x)[0]-norm(base)/norm(base)[0])),
        projection_solver_error=rel(x[:,valid],ideal),roi_complex_projection=rel(ideal,raw),
        roi_magnitude_projection=rel(abs(proj@absolute),absolute),
        roi_magnitude_error=rel(abs(ideal),absolute),
        global_magnitude_projection=rel(abs(proj@abs(base.reshape(12,-1))),abs(base.reshape(12,-1))),
        global_magnitude_error=rel(abs(x),abs(base)),
        global_solver_error=rel(x.reshape(12,-1),proj@base.reshape(12,-1)),
        **{f"time_{j+1}_ms":s*1000 for j,s in enumerate(row["times"])},
        **{f"te_{int(v)}us":a for v,a in zip(te,curve(x))})

if __name__=="__main__":
    grid=Path(sys.argv[1])
    mask=np.load(sys.argv[2]).astype(bool)
    stats=json.loads((grid/"stats.json").read_text())
    te=np.array(json.loads((grid/"request.json").read_text())["tes"])*1000.
    first=abs(np.load(grid/"m2_12.npy")).astype(float)
    gain=50000/first.max()
    valid,noise=_compute_valid_mask(np.moveaxis(first,0,-1)*gain,mask,5)
    print(stats["operator"],stats["device"],"mask",mask.sum(),valid.sum(),noise,flush=True)
    _,ref,base=fit("m2_12")
    print("M2",np.nanmedian(ref),np.isfinite(ref).sum(),flush=True)
    rows=[compare("m2_12",ref,base)]
    with get_context("fork").Pool(4) as pool:
        for tag,t,x in pool.imap(fit,[f"{m}_{r}" for r in range(1,13) for m in ("uniform","weighted","fisher")]):
            rows.append(compare(tag,t,x))
            print(tag,rows[-1]["mae_ms"],flush=True)
    with (grid/"results.csv").open("w",newline="") as file:
        w=csv.DictWriter(file,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
