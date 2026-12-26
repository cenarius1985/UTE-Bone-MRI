"""Controlled CS comparison using the paired study echo selection and Julia engine."""
from paired_history import scan, echoes, Engine, evaluate, np, re, json
from app.services.bands import partition, components

def run(separate=False):
    engine=Engine(spectrum="six")
    for subject,p,base,method in scan():
        if method!="CS":
            continue
        mask,med=[np.load(p/f"mask_{label}.npy").astype(bool) for label in ("cortical","marrow")]
        y,x=np.nonzero(mask)
        a,b=int(x.min()),int(x.max())
        # Legacy automatic vertical lines, equivalent to Math.round for positive x.
        n=max(2,min(200,(b-a)//3+1))
        cols=np.floor(a+(b-a)*(np.arange(n)/(n-1))+.5).astype(int)
        old=mask & np.isin(np.arange(mask.shape[1]),cols)
        for theta in (0, 30, -45, 90):
            v=np.deg2rad(theta)
            u=x*np.cos(v)+y*np.sin(v)
            start=(int(x[u.argmin()]),int(y[u.argmin()]))
            end=(int(x[u.argmax()]),int(y[u.argmax()]))
            for count in (1,4,8,20):
                pts,ids=partition(mask,start,end,theta,count)
                groups=[part for i in np.unique(ids) for part in components(pts[ids==i])]
                flat=np.concatenate(groups)
                assert len(flat)==len(x) and set(map(tuple,flat))==set(zip(x,y))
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
        def fit(m):
            r=evaluate("unified",te=te,free=[0.,200000.],pixel_complex=raw(m),marrow_complex=raw(med),
                pixel_b0_hz=None,marrow_b0_hz=None,engine=engine.model_dump(),**engine.settings(),hz=82.)
            s=r["sectors"][0]
            assert s["count"]==int(m.sum())
            return {"pw_ms":s["pw"]["us"]/1000,"bw_ms":s["bw"]["us"]/1000,
                    "sd":s["pw"]["interval"]["sd"],"reliable":s["reliability"]["reliable"]}
        for count in ((4,) if separate else (1,4)):
            points,ids=partition(mask,(a,0),(b,0),0,count)
            for i in range(count):
                for index,part in enumerate(components(points[ids==i]) if separate else [points[ids==i]],1):
                    new=np.zeros_like(mask)
                    new[tuple(part.T[::-1])]=True
                    prev=new & old
                    row=dict(component=index,subject=subject,bands=count,band=i+1,echoes=len(te),
                             old_px=int(prev.sum()),new_px=int(new.sum()))
                    for label,m in (("old",prev),("new",new)):
                        if m.any():
                            row.update({label+"_"+k:v for k,v in fit(m).items()})
                    print(json.dumps(row,allow_nan=False),flush=True)

if __name__=="__main__":
    import sys
    run("--components" in sys.argv)
