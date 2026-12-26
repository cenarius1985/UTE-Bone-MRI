"""Two services exchange only an explicit manifest and maps in a scratch directory."""
import json,sys,re
from pathlib import Path
import numpy as np

def manifest():
    from paired_history import scan,echoes
    entries=[]
    for uid,p,base,arm in scan():
        files=echoes(base,uid)
        te=lambda k:int(re.search(r"_TE(\d+)$",k)[1])
        ordered=sorted(files,key=te)
        entries.append(dict(key=uid+"_"+arm,seg=str(p),files=[str(files[k]) for k in ordered],te=list(map(te,ordered))))
    assert len(set(e["key"] for e in entries))==66
    Path("manifest.json").write_text(json.dumps(entries))

def estimate(key,z,mask,te):
    from app.services.wf_separation_service import _run_julia
    df=_run_julia(z.astype(np.complex64),mask,np.array(te)*1e-6,
        field_strength_T=.55,center_freq_Hz=None,r2s_correction=False,engine="julia_cpu")[2]
    assert df.shape==mask.shape and np.isfinite(df[mask]).all()
    np.save(key+".npy",df)
    print(key,float(np.median(df[mask])),flush=True)

def real():
    for a in json.loads(Path("manifest.json").read_text()):
        mask=np.logical_or(*(np.load(Path(a["seg"])/f"mask_{k}.npy") for k in ("cortical","marrow")))
        estimate(a["key"],np.stack([np.load(f) for f in a["files"]]),mask,a["te"])

def phantom():
    for line in Path("geom.jsonl").open():
        a=json.loads(line)
        key=a["key"]
        x,y=np.array(a["pixels"]).T+32
        z=np.zeros((len(a["te"]),64,64),complex)
        z[:,y,x]=np.fromfile(key+".bin",complex).reshape(len(x),-1).T
        mask=np.zeros((64,64),bool)
        mask[y,x]=True
        estimate(key,z,mask,a["te"])

def fit():
    from paired_history import Engine,evaluate
    from benchmark_lowfield import regions
    import hashlib
    engine=Engine(spectrum="marrow",tesla=.55,use_fieldmap=True,refit_weights=True)
    def run(z,df,te,med,cort,**meta):
        def raw(m):
            s=z[:,m].T
            return np.column_stack((s.real,s.imag)).tolist()
        assert np.isfinite(df[cort|med]).all() and np.iscomplexobj(z)
        r=evaluate("unified",te=te,free=[0.,200000.],pixel_complex=raw(cort),
            marrow_complex=raw(med),pixel_b0_hz=df[cort].tolist(),marrow_b0_hz=df[med].tolist(),
            engine=engine.model_dump(),**engine.settings(),hz=82.)
        print(json.dumps(dict(**meta,te=te,result=r),allow_nan=False),flush=True)
    arm=sys.argv[2]
    if arm in ("variable","six"):
        for line in Path("sim/geom.jsonl").open():
            a=json.loads(line)
            key=a["key"]
            generated,scenario,seed=key.split("_")
            if generated!=arm or (len(sys.argv)>3 and int(seed)%2!=int(sys.argv[3])):
                continue
            x,y=np.array(a["pixels"]).T+32
            df=np.load("sim/"+key+".npy")[y,x]
            z=np.fromfile("sim/"+key+".bin",complex).reshape(len(x),-1).T
            ids=np.array(a["ids"])
            for i in range(8):
                run(z,df,a["te"],ids==8,ids==i,generated=generated,scenario=scenario,
                    seed=int(seed),label=f"S{i}",field_mae=float(np.mean(abs(df-(8+4*np.cos(np.pi*ids/4))))))
        return
    for a in json.loads(Path("maps/manifest.json").read_text()):
        uid,method=a["key"].split("_",1)
        if arm!=method:
            continue
        mask,med=[np.load(Path(a["seg"])/f"mask_{k}.npy").astype(bool) for k in ("cortical","marrow")]
        df=np.load("maps/"+a["key"]+".npy")
        z=np.stack([np.load(f) for f in a["files"]])
        for kind,label,m in regions(mask,med):
            run(z,df,a["te"],med,m,subject=uid,method=arm,kind=kind,label=label,
                mask_hash=hashlib.sha256(m.tobytes()+med.tobytes()).hexdigest(),
                mid=[re.search(r"MID(\d+)",Path(f).name)[1] for f in a["files"]])

def sensitivity():
    for a in json.loads(Path("maps/manifest.json").read_text()):
        med=np.load(Path(a["seg"])/"mask_marrow.npy").astype(bool)
        df=np.load("maps/"+a["key"]+".npy")[med].astype(float)
        reference=float(np.median(df))
        t=np.array(a["te"],float)
        z=np.stack([np.load(f)[med] for f in a["files"]]).astype(complex)
        z*=np.exp(-2j*np.pi*np.outer(t-min(t),df-reference)/1e6)
        v=(z*np.exp(-1j*np.angle(z[0]))).sum(axis=1)
        print(json.dumps(dict(key=a["key"],te=a["te"],reference=reference,re=v.real.tolist(),im=v.imag.tolist())))

if __name__=="__main__":
    globals()[sys.argv[1]]()
