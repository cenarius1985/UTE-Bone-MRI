import sys,json,os,concurrent.futures,time
import numpy as np
from fastapi.testclient import TestClient
from app.main import app
from app.services import export_service as ex
from app.services import wf_separation_service as wf
from app.core.config import API_PREFIX
client=TestClient(app)
ids=json.load(sys.stdin)
from app.services.t2_pixel_service import _compute_valid_mask
from src import registro_julia
from scipy.stats import spearmanr
pi=[]
img=np.zeros((32,32),np.float32)
img[10:20,10:20]=10
assert np.array_equal(registro_julia.warp(img,np.array([[1,0,1],[0,1,0]])),np.roll(img,-1,axis=1))
def compare(engine):
    r=client.post(f"{API_PREFIX}/wf-separation/{next(iter(ids))}/compare",json=dict(engine=engine))
    assert r.status_code==200, (r.status_code,r.text[:200])
    return r.json()["regions"]
a=compare("julia_cpu")
with concurrent.futures.ThreadPoolExecutor(2) as pool:
    assert all(v==a for v in pool.map(compare,["julia_cpu","julia_cuda"]))
print("OK HTTP /compare + concurrent CPU/CUDA")
from pathlib import Path
for w in ids:
    folder=next(Path("/mapas_t2_analysis").glob("*/*/"+w+"/metadata.json")).parent
    m=json.loads((folder/"metadata.json").read_text())
    a,p=m["input"],m["params"]
    s,t,_,_=wf._load_signal_stack(a["date"],a["folder"],a["algoritmo"],a["image_type"])
    mask=wf._load_hmrgc_mask(m["refs"]["segmentation_ref"],s.shape[1:],p["include_marrow_in_mask"])
    x=[np.load(folder/(k+".npy")) for k in ["water_complex","fat_complex","df_hz","R2s_s_inv"]]
    vals=x[-1][mask].astype(float)
    edges=np.linspace(0,500,51)
    np.testing.assert_array_equal(ex._distribution("histogram",vals,edges),np.histogram(vals,edges)[0])
    np.testing.assert_allclose(ex._distribution("percentiles",vals,ex.PERCENTILES),np.percentile(vals,ex.PERCENTILES),atol=1e-10)
    wtr,fat=wf._generate_water_fat_series(*x,t,p["field_strength_T"])
    sel=np.load(wf.resolve_job_path(m["refs"]["segmentation_ref"])/"mask_cortical.npy").astype(bool)
    for typ in (np.float32,np.float64):
        sig=np.abs(s).transpose(1,2,0).astype(typ)
        got,sd=_compute_valid_mask(sig,sel,5.)
        assert np.array_equal(got, (sig[:,:,0]/max(sd,1e-8)>5)&sel)
    test=wf._run_julia(s,mask,t,engine="julia_cpu",**{k:p[k] for k in ("field_strength_T","center_freq_Hz","r2s_correction")})
    j=int(np.argmin(abs(t-.0122)))
    dt=t[j]-t[0]
    c=sel&mask&(np.abs(x[0])>0)&(np.abs(test[0])>0)
    pi.append([np.median(100*np.exp(-v[c]*dt)) for v in (x[3],test[3])]+[ids[w],round(t[j]*1e6)])
    args=(s,wtr,fat,mask,mask,a["te_us_list"])
    out=wf._residuo_ajuste(*args)
    shared=os.environ.pop("MRI_SHARED_SRC")
    old=wf._residuo_ajuste(*args)
    os.environ["MRI_SHARED_SRC"]=shared
    np.testing.assert_allclose(out[0],old[0],rtol=1e-5,atol=1e-6)
    assert out[1]==old[1]
print("OK histogram percentiles residuals",len(ids))

pi=np.asarray(pi,float)
for long in [0,12200]:
 v=pi[np.isfinite(pi).all(axis=1)&((pi[:,3]==long)|(long==0))]
 print("Spearman PI agua mediana cortical vs Ct.Po mediana por sujeto",long,len(v),[spearmanr(v[:,i],v[:,2]).statistic for i in (0,1)])
