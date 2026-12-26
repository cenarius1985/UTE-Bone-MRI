"""Read-only integration test of cortical and marrow means, without writing jobs."""
import json,sys,time,urllib.request
from pathlib import Path
import numpy as np
from app.services import wf_separation_service as wf
p=dict(hz=82.,truth=[.4,400.,.65,6000.,1.,50000.],
       bounds=[[0.,1.],[20.,1500.],[0.,1.],[1500.,30000.],[.1,3.],[30000.,100000.]],
       seed=42,candidates=4096,starts=3,sigma=.01,channels=1,mle=False,mode="roi")
for i,w in enumerate(json.load(sys.stdin)):
    path=next(Path("/mapas_t2_analysis").glob("*/*/"+w+"/metadata.json"))
    m=json.loads(path.read_text())
    a=m["input"]
    s,t,_,_=wf._load_signal_stack(a["date"],a["folder"],a["algoritmo"],a["image_type"])
    assert np.array_equal(np.rint(t*1e6),a["te_us_list"])
    observed=[]
    for name in ["cortical","marrow"]:
        mask=np.load(wf.resolve_job_path(m["refs"]["segmentation_ref"])/("mask_"+name+".npy")).astype(bool)
        curve=np.mean(abs(s[:,mask]),axis=1,dtype=float)
        observed.append((curve/max(curve)).tolist())
    row=dict(subject=i+1,n=len(t))
    for engine in ["cpu","cuda"]:
        payload=json.dumps(dict(p,observed=observed,te=a["te_us_list"],backend=engine)).encode()
        req=urllib.request.Request("http://tricomponent-api:8002/api/v1/test/tri-lote",payload,{"Content-Type":"application/json"})
        start=time.perf_counter()
        with urllib.request.urlopen(req,timeout=610) as r:
            o=json.load(r)
        row[engine]=time.perf_counter()-start
        row[engine+"_converged"]=o["converged"]
        row[engine+"_reliable"]=[f["fiable"] for f in o["fits"]]
        row[engine+"_uncertain"]=[bool(f.get("motivos_fiabilidad")) for f in o["fits"]]
        row[engine+"_limits"]=[bool(f.get("params_en_tope")) for f in o["fits"]]
        y=np.array([f["params"] for f in o["fits"]])
        if engine=="cpu": ref=y
        else:
            row["max_abs_t2_us"]=np.max(abs(y[:,1::2]-ref[:,1::2]))
            row["max_abs_fractions"]=np.max(abs(y[:,[0,2]]-ref[:,[0,2]]))
    print(json.dumps(row),flush=True)
