"""Replay real complex echoes and downstream maps. No writes to patient jobs."""
import json,sys
import numpy as np
from pathlib import Path
from app.services import wf_separation_service as wf, t2_pixel_service as fit
from app.core.julia_worker import execute

for i,(w,water,fat) in enumerate(json.load(sys.stdin)):
    folder=wf.resolve_job_path(w)
    m=json.loads((folder/"metadata.json").read_text())
    a,p=m["input"],m["params"]
    s,t,_,_=wf._load_signal_stack(a["date"],a["folder"],a["algoritmo"],a["image_type"])
    assert np.array_equal(np.rint(t*1e6),a["te_us_list"])
    seg=m["refs"]["segmentation_ref"]
    mask=wf._load_hmrgc_mask(seg,s.shape[1:],p["include_marrow_in_mask"])
    cortical=np.load(wf.resolve_job_path(seg)/"mask_cortical.npy").astype(bool)
    te,inds=np.unique(np.rint(t*1e6).astype(int),return_index=True)
    refjobs={}
    engines=("hmrgc_python","julia_cpu") if "--cpu-only" in sys.argv else ("hmrgc_python","julia_cpu","julia_cuda")
    for engine in engines:
        solver=wf._run_hmrgc if engine=="hmrgc_python" else wf._run_julia
        out=solver(s,mask,t,**({} if engine=="hmrgc_python" else dict(engine=engine)),**{k:p[k] for k in ("field_strength_T","center_freq_Hz","r2s_correction")})
        synth=wf._generate_water_fat_series(*out[:4],t,p["field_strength_T"])
        for name,arr,jid in zip(("water","fat"),synth,(water,fat)):
            job=wf.resolve_job_path(jid)
            meta=json.loads((job/"metadata.json").read_text())
            base=folder/("only_"+name)
            complex_match=True
            max_phase=0.
            for index in inds:
                file=base/"complejo"/f"{name}_only_TE{int(round(t[index]*1e6)):05d}us.npy"
                ref=np.load(file)
                complex_match &= np.array_equal(ref,arr[index])
                max_phase=max(max_phase,float(np.max(abs(np.angle(ref[mask].astype(complex)*arr[index][mask].astype(complex).conj())))))
            raw=np.abs(arr[inds]).transpose(1,2,0)
            sig,_=fit._escalar_a_cuentas(raw.copy())
            valid,noise=fit._compute_valid_mask(sig,cortical,meta["params"]["threshold_snr"])
            fitted=fit.fit_pixels(sig,te.astype(float),valid,noise,modelo="mono")
            fit._flag_source_decay(fitted,out[3])
            z=fitted["T2_map"]
            ref=np.load(job/"T2_map.npy")
            result=dict(subject=i+1,engine=engine,series=name,echoes=len(te),complex_exact=bool(complex_match),
                        max_phase=max_phase,mask_equal=np.array_equal(valid,np.load(job/"valid_mask.npy")),
                        t2_finite_equal=np.array_equal(np.isfinite(z),np.isfinite(ref)),
                        max_t2_us=float(np.nanmax(abs(z-ref))),pixels=int(valid.sum()))
            if (job/"PI_map.npy").exists():
                j=np.argmin(abs(te-12200))
                pi=execute("pi",np.column_stack((raw[:,:,0][valid],raw[:,:,j][valid])),int(valid.sum())).astype(np.float32)
                old=np.load(job/"PI_map.npy")[valid]
                result.update(max_pi_pp=float(np.nanmax(abs(pi-old))),pi_finite_equal=np.array_equal(np.isfinite(pi),np.isfinite(old)))
            positive=valid & (out[3]>0)
            result["max_t2_positive_us"]=float(np.nanmax(abs(z[positive]-ref[positive])))
            result["zero_source"]=int(np.count_nonzero(valid & ~positive))
            assert not np.any(fitted["fiable_map"] & ~positive)
            pi_full=execute("pi",np.column_stack((raw[:,:,0][valid],raw[:,:,np.argmin(abs(te-12200))][valid])),int(valid.sum())).astype(np.float32)
            actual=(arr[:,mask],z,valid,pi_full)
            if engine=="hmrgc_python":
                refjobs[name]=actual
            result["current_exact"]=all(np.array_equal(u,v,equal_nan=True) for u,v in zip(actual,refjobs[name]))
            assert result["current_exact"]
            print(json.dumps(result),flush=True)
