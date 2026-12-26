"""Benchmark de solo lectura. Recibe en stdin la lista de separaciones del estudio."""
import sys, json, time, os
from pathlib import Path
import numpy as np
from app.services import wf_separation_service as wf

def run(w, engine):
    base = next(Path("/mapas_t2_analysis").glob("*/*/"+w+"/metadata.json")).parent
    m = json.loads((base/"metadata.json").read_text())
    a,p=m["input"],m["params"]
    s,t,_,_=wf._load_signal_stack(a["date"],a["folder"],a["algoritmo"],a["image_type"])
    assert np.array_equal(np.rint(t*1e6),a["te_us_list"]), "TE diferentes"
    mask=wf._load_hmrgc_mask(m["refs"]["segmentation_ref"],s.shape[1:],p["include_marrow_in_mask"])
    start=time.perf_counter()
    kw={k:p[k] for k in ("field_strength_T","center_freq_Hz","r2s_correction")}
    if engine=="hmrgc_python":
        result=wf._run_hmrgc(s,mask,t,**kw)
    else:
        result=wf._run_julia(s,mask,t,engine=engine,**kw)
    elapsed=time.perf_counter()-start
    fields=["water_complex","fat_complex","df_hz","R2s_s_inv","PDFF_percent"]
    ref=[np.load(base/(k+".npy"))[mask] for k in fields]
    out=[v[mask] for v in result[:5]]
    extra={}
    if engine!="hmrgc_python":
        extra["layers"]=result[5]["graph_layers"]
        extra["exact"]=[bool(np.array_equal(u,v)) for u,v in zip(ref,out)]
        extra["phase_max_rad"]=float(max(np.max(abs(np.angle(u.astype(complex)*v.astype(complex).conj()))) for u,v in zip(ref[:2],out[:2])))
    if engine=="julia_cpu": cpu[w]=out
    delta={}
    if engine=="julia_cuda" and w in cpu:
        delta={k:float(np.max(abs(u-v))) for k,u,v in zip(fields,cpu.pop(w),out)}
    errors={k:float(np.mean(np.abs(u-v))) for k,u,v in zip(fields,ref,out)}
    cortical=np.load(wf.resolve_job_path(m["refs"]["segmentation_ref"])/"mask_cortical.npy").astype(bool)[mask]
    metrics={}
    for tag,sel in [("cortex",cortical),("marrow",~cortical)]:
        if not sel.any(): continue
        long=int(np.argmin(abs(t-0.0122)))
        dt=t[long]-t[0]
        u,v=ref[3][sel],out[3][sel]
        good=(u>0)&(v>0)
        metrics[tag]=dict(te_long_us=round(t[long]*1e6), valid=int(good.sum()),
            t2_mae_ms=float(np.mean(abs(1000/u[good]-1000/v[good]))) if good.any() else None,
            water_pi_mae_pp=float(np.mean(abs(np.exp(-u*dt)-np.exp(-v*dt)))*100),
            phase_water_rad=float(np.mean(abs(np.angle(ref[0][sel].astype(complex)*out[0][sel].astype(complex).conj())))))
    return dict(seconds=elapsed,n=int(mask.sum()),mae=errors,regions=metrics,max_cpu_gpu=delta,**extra)

cpu={}
for i,w in enumerate(json.load(sys.stdin)):
    for engine in sys.argv[1:]:
        try:
            row=run(w,engine)
        except Exception as exc:
            row={"error":type(exc).__name__}
            if i==0: raise
        print(json.dumps(dict(subject=i+1,engine=engine,**row)),flush=True)
