"""Independent per-ROI Julia fits, same masks, marrow and echo selection across arms."""
import hashlib, sys
from paired_history import scan, echoes, Engine, evaluate, np, re, json
from app.services.bands import partition, components


def regions(mask, med):
    y,x=np.nonzero(mask)
    pts,ids=partition(mask,(int(x.min()),0),(int(x.max()),0),0,4)
    groups={f"F{i+1}.{j}":part for i in range(4)
            for j,part in enumerate(components(pts[ids==i]),1)}
    xy=lambda m:np.column_stack(np.where(m)[::-1])
    cort=xy(mask)
    clock=evaluate("clock_geometry",cort=cort.tolist(),med=xy(med).tolist())
    for kind,rois in [("franjas",groups),("reloj",{f"S{i}":cort[np.array(clock["ids"])==i] for i in range(8)})]:
        seen=np.zeros_like(mask)
        for label,points in rois.items():
            m=np.zeros_like(mask)
            m[tuple(points.T[::-1])]=True
            assert len(points)==m.sum()>0 and not (m&seen).any()
            seen |= m
            yield kind,label,m
        assert np.array_equal(seen,mask)


def run(arm,steps=3,starts=4,repeats=1,limit=22,compare=False,hz=82.,spectrum="six",audit=False):
    engine=Engine(spectrum=spectrum,tesla=.55,compare_spectra=compare,profile_steps=steps,starts=starts,repeats=repeats)
    done=0
    for subject,p,base,method in scan():
        if method!=arm:
            continue
        if done>=limit:
            break
        done+=1
        mask,med=[np.load(p/f"mask_{label}.npy").astype(bool) for label in ("cortical","marrow")]
        files=echoes(base,subject)
        time=lambda k:int(re.search(r"_TE(\d+)$",k)[1])
        keys=sorted(files,key=time)
        te=list(map(time,keys))
        assert len(set(te))==len(te)>=8
        z=np.stack([np.load(files[k]) for k in keys])
        assert np.iscomplexobj(z) and np.isfinite(z).all()
        def raw(m):
            q=z[:,m].T
            return np.column_stack((q.real,q.imag)).tolist()
        for kind,label,m in regions(mask,med):
            r=evaluate("unified",te=te,free=[0.,200000.],pixel_complex=raw(m),marrow_complex=raw(med),
                pixel_b0_hz=None,marrow_b0_hz=None,engine=engine.model_dump(),**engine.settings(),hz=hz)
            if audit:
                print(json.dumps(dict(subject=subject,method=method,**r["calibration"])),flush=True)
                break
            s=r["sectors"][0]
            assert s["count"]==int(m.sum())
            print(json.dumps(dict(subject=subject,method=method,kind=kind,label=label,
                seg=p.name,folder=base.parent.name,te=te,mid=[re.search(r"MID(\d+)",k)[1] for k in keys],
                mask_hash=hashlib.sha256(m.tobytes()+med.tobytes()).hexdigest(),
                result=r),allow_nan=False),flush=True)


if __name__=="__main__":
    if sys.argv[1:]==["audit"]:
        for arm in ("CS","M2_OFF","M2_ON"):
            run(arm,spectrum="marrow",audit=True)
    elif sys.argv[2:]==["marrow"]:
        run(sys.argv[1],compare=True,spectrum="marrow")
    elif sys.argv[2:]==["dominant"]:
        run(sys.argv[1],compare=True,hz=42.57747892*.55*3.4)
    else:
        run(sys.argv[1],*map(int,sys.argv[2:]))
