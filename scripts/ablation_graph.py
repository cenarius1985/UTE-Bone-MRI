"""Ablation of the reference pyramid, holding its signal and graph model fixed."""
import sys,json
from pathlib import Path
import numpy as np
from hmrGC.dixon_imaging import MultiEcho
from app.services import wf_separation_service as wf

for idx,w in enumerate(json.load(sys.stdin)):
    base=wf.resolve_job_path(w)
    m=json.loads((base/"metadata.json").read_text())
    a,p=m["input"],m["params"]
    signal,te,_,_=wf._load_signal_stack(a["date"],a["folder"],a["algoritmo"],a["image_type"])
    mask=wf._load_hmrgc_mask(m["refs"]["segmentation_ref"],signal.shape[1:],p["include_marrow_in_mask"])
    cortical=np.load(wf.resolve_job_path(m["refs"]["segmentation_ref"])/"mask_cortical.npy").astype(bool)
    assert np.array_equal(np.rint(te*1e6),a["te_us_list"])
    params=dict(TE_s=te.astype(float),centerFreq_Hz=p["center_freq_Hz"] or 42.577e6*p["field_strength_T"],
        fieldStrength_T=p["field_strength_T"],voxelSize_mm=[1.,1.,1.],
        FatModel=dict(freqs_ppm=wf._FAT_FREQS_PPM,relAmps=wf._FAT_REL_AMPS))
    g=MultiEcho(signal.transpose(2,1,0)[:,:,None,:],mask.T[:,:,None],params)
    g.verbose=False
    g.r2star_correction=p["r2s_correction"]
    g.perform(method="single-res")
    old=wf._single_scale(signal,mask,te,engine="julia_cpu",**{k:p[k] for k in ("field_strength_T","center_freq_Hz","r2s_correction")})
    ref=[np.load(base/(key+".npy")) for key in ("df_hz","R2s_s_inv")]
    dt=te[np.argmin(abs(te-.0122))]-te[0]
    for method,field,rate in [("single_hmrgc",g.fieldmap.squeeze().T,g.r2starmap.squeeze().T),("old_dixon",old[2],old[3])]:
        for label,sel in (("cortex",mask&cortical),("marrow",mask&~cortical)):
            if not sel.any():continue
            df=abs(field[sel]-ref[0][sel])
            pi=abs(np.exp(-rate[sel]*dt)-np.exp(-ref[1][sel]*dt))*100
            print(json.dumps(dict(subject=idx+1,method=method,region=label,n=int(sel.sum()),
                field_mae=float(np.mean(df)),pi_mae=float(np.mean(pi)),large_shift=int(np.sum(df>40)))),flush=True)
