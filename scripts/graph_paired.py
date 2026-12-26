"""Paired validation, separate persistent Julia workers for CPU and CUDA."""
import os, sys, json, time
import numpy as np
from app.core import julia_worker
from app.services import wf_separation_service as wf, t2_pixel_service as fit
from concurrent.futures import ProcessPoolExecutor
import multiprocessing

def compute(job):
    w,backend=job
    os.environ["JULIA_BACKEND"]=backend
    m=json.loads((wf.resolve_job_path(w)/"metadata.json").read_text())
    a,p=m["input"],m["params"]
    s,t,_,_=wf._load_signal_stack(a["date"],a["folder"],a["algoritmo"],a["image_type"])
    assert np.array_equal(np.rint(t*1e6),a["te_us_list"])
    seg=m["refs"]["segmentation_ref"]
    mask=wf._load_hmrgc_mask(seg,s.shape[1:],p["include_marrow_in_mask"])
    cortical=np.load(wf.resolve_job_path(seg)/"mask_cortical.npy").astype(bool)
    te,inds=np.unique(np.rint(t*1e6).astype(int),return_index=True)
    start=time.perf_counter()
    out=wf._run_julia(s,mask,t,engine="julia_"+backend,**{k:p[k] for k in ("field_strength_T","center_freq_Hz","r2s_correction")})
    elapsed=time.perf_counter()-start
    arrays=[]
    for arr in wf._generate_water_fat_series(*out[:4],t,p["field_strength_T"]):
        raw=np.abs(arr[inds]).transpose(1,2,0)
        sig,_=fit._escalar_a_cuentas(raw.copy())
        valid,noise=fit._compute_valid_mask(sig,cortical,5.)
        z=fit.fit_pixels(sig,te.astype(float),valid,noise,modelo="mono")
        fit._flag_source_decay(z,out[3])
        pi=julia_worker.execute("pi",np.column_stack((raw[:,:,0][valid],raw[:,:,np.argmin(abs(te-12200))][valid])),int(valid.sum())).astype(np.float32)
        arrays.append((arr[:,mask],valid[mask],z["T2_map"][valid],z["fiable_map"][valid],pi,out[3][valid]))
    return elapsed, time.perf_counter()-start,arrays

if __name__=="__main__":
    context=multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(1,mp_context=context) as cpu, ProcessPoolExecutor(1,mp_context=context) as gpu:
        for i,w in enumerate(json.load(sys.stdin)):
            a,ta,x=cpu.submit(compute,(w,"cpu")).result()
            b,tb,y=gpu.submit(compute,(w,"cuda")).result()
            for name,u,v in zip(("water","fat"),x,y):
                assert np.array_equal(u[1],v[1])
                pos=u[5]>0
                print(json.dumps(dict(subject=i+1,series=name,cpu=a,cuda=b,total_cpu=ta,total_cuda=tb,
                    max_phase=float(np.max(abs(np.angle(u[0].astype(complex)*v[0].astype(complex).conj())))),
                    max_t2_us=float(np.nanmax(abs(u[2]-v[2]))),
                    max_t2_positive_us=float(np.nanmax(abs(u[2][pos]-v[2][pos]))),
                    max_pi_pp=float(np.nanmax(abs(u[4]-v[4]))),
                    finite_equal=np.array_equal(np.isfinite(u[2]),np.isfinite(v[2])),
                    qc_equal=np.array_equal(u[3],v[3]),complex_exact=np.array_equal(u[0],v[0]))),flush=True)
