"""Paired experimental T2* history, one transaction per reconstruction."""
from benchmark_frequency import cases,region,Engine,evaluate,np,json,re,Path,hashlib
from app.services.regional import RegionalRequest
from app.core.config import ANALYSIS_DIR
import sqlite3,datetime,time,sys,traceback
from contextlib import closing

study="paired_m2_v1"
def scan():
    for uid,p,base in cases():
        if uid=="M2":
            continue
        yield uid,p,base,"CS"
        for path in sorted(Path("/results").glob("*/*_"+p.parent.name.split("_")[1]+"/metadata.json")):
            meta=json.loads(path.read_text())
            if (meta.get("benchmark") or {}).get("study")!=study:
                continue
            assert meta["benchmark"]["reference"]==p.parent.name and meta["benchmark"]["seg"]==p.name
            yield uid,p,path.parent/"m2","M2_ON" if meta["parametros_usados"]["joint_phase"] else "M2_OFF"


def echoes(base,subject):
    files={}
    for f in (base/"numpy/complex_fase_alineadas").glob("*.npy"):
        if subject=="051300" and int(re.search(r"MID(\d+)",f.name)[1])>=32:
            continue
        key=f.name.split("_kspace")[0]
        assert key not in files
        files[key]=f
    return files


def fit(subject,p,base,method):
    files=echoes(base,subject)
    source=Path("/results")/p.parent.parent.name/p.parent.name/"cs"
    assert files.keys()==echoes(source,subject).keys()
    time_of=lambda name:int(re.search(r"_TE(\d+)$",name)[1])
    keys=sorted(files,key=time_of)
    te=list(map(time_of,keys))
    assert len(te)==len(set(te))>=8
    z=np.stack([np.load(files[k]) for k in keys])
    assert np.iscomplexobj(z) and np.isfinite(z).all()
    meta=json.loads((base.parent/"metadata.json").read_text())
    common=dict(study=study,subject=subject,acquisition=p.parent.name.split("_")[1],
        method=method,algorithm=base.name,phase={"CS":"NA","M2_ON":"ON","M2_OFF":"OFF"}[method],
        date=base.parent.parent.name,folder=base.parent.name,seg=p.name,echoes=len(te),
        te_us="|".join(map(str,te)),mid="|".join(re.search(r"MID(\d+)",k)[1] for k in keys),
        job=meta["job_id"],created=datetime.datetime.now(datetime.timezone.utc).isoformat())
    engine=Engine(spectrum="six")
    def raw(mask):
        a=z[:,mask].T
        return np.column_stack([a.real,a.imag]).tolist()
    rows=[]
    def record(roi,r,mask,med):
        for s in r["sectors"]:
            pw=s["pw"]
            interval=pw["interval"]
            lo,hi=s["sensitivity"]
            selected=mask if roi!="clock" else masks[s["name"]]
            assert selected.sum()==s["count"]
            key=hashlib.sha256(selected.tobytes()+med.tobytes()).hexdigest()
            ms=lambda a: None if a is None else a/1000
            profile=all(side and all(pt["ok"] and pt["delta"]>=-.001 for pt in side)
                and side[-1]["delta"]>=3.84146 for side in s["profiles"]["pw"])
            rows.append(dict(**common,roi=roi,sector=s["name"] if roi=="clock" else "",
                roi_hash=key,pixels=s["count"],marrow_pixels=int(med.sum()),spectrum=engine.spectrum,
                pw_ms=ms(pw["us"]),bw_ms=ms(s["bw"]["us"]),fat_ms=ms(r["fat"]["us"]),
                sd_log=interval["sd"],lower_ms=ms(interval["lower"]),upper_ms=ms(interval["upper"]),
                width_ms=ms(interval["upper"]-interval["lower"]) if interval["closed"] else None,
                closed=interval["closed"],profile_pw=profile,profiles=s["closed"],converged=r["converged"],
                sensitivity=s["frequency_ok"],stable=s["stable"],field_hz=s["hz"],marrow_hz=r["marrow_hz"],
                minus_ms=ms(lo["pw_us"]),plus_ms=ms(hi["pw_us"]),near=r["near"],
                phase_sign=engine.phase_sign,starts=engine.starts,frequency_step_hz=engine.frequency_step_hz,
                frequency_sd_hz=engine.frequency_sd_hz,frequency_limit_pct=engine.frequency_limit_pct))
    details={}
    for full in [False,True]:
        (c,cc),(m,mc)=[region(np.load(p/f"mask_{k}.npy"),full) for k in ("cortical","marrow")]
        mode="full" if full else "circle"
        fit=evaluate("unified",te=te,free=[0.,200000.],pixel_complex=raw(c),marrow_complex=raw(m),
            pixel_b0_hz=None,marrow_b0_hz=None,engine=engine.model_dump(),**engine.settings(),hz=82.)
        record(mode,fit,c,m)
        details[mode]=dict(fit=fit,cortical=cc,marrow=mc)
    xy=lambda mask:np.column_stack(np.where(mask)[::-1])
    req=RegionalRequest(engine=engine,sigma=float(abs(z[:,:20,:20]).mean()/np.sqrt(np.pi/2)),te=te,
        pixels=np.column_stack([xy(c),abs(z[:,c]).T]).tolist(),selected=list(range(8)),
        marrow_xy=xy(m).tolist(),marrow=abs(z[:,m]).mean(1).tolist(),
        pixel_complex=raw(c),marrow_complex=raw(m))
    result=req.fit()
    ids=np.asarray(result["geometry"]["ids"])
    masks={}
    for j in range(8):
        sector=np.zeros_like(c)
        sector[c]=ids==j
        masks["S"+str(j)]=sector
    details["clock"]=dict(fit=result["unified"],geometry=result["geometry"])
    record("clock",result["unified"],c,m)
    assert len(rows)==10
    return rows,details


if __name__=="__main__":
    with closing(sqlite3.connect(Path(ANALYSIS_DIR)/"paired_m2.sqlite3",timeout=30)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS comparisons(study TEXT, subject TEXT, method TEXT, summary TEXT, details TEXT, PRIMARY KEY(study,subject,method))")
        while True:
            for subject,p,base,method in scan():
                pk=(study,subject,method)
                if db.execute("SELECT 1 FROM comparisons WHERE study=? AND subject=? AND method=?",pk).fetchone():
                    continue
                rows,details=fit(subject,p,base,method)
                with db:
                    db.execute("INSERT INTO comparisons VALUES(?,?,?,?,?)",(*pk,json.dumps(rows,allow_nan=False),json.dumps(details,allow_nan=False)))
                print(subject,method,len(rows),flush=True)
            if "--watch" not in sys.argv or db.execute("SELECT count(*) FROM comparisons WHERE study=?",(study,)).fetchone()[0]==66:
                break
            time.sleep(30)
