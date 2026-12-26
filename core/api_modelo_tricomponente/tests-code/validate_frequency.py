"""Validate joint uncertainty and the two spectral refits in the same data space."""
from benchmark_frequency import cases, region, np, re, json, Engine, evaluate
from app.services.regional import RegionalRequest


def record(case, mode, result):
    print(json.dumps(dict(case=case, mode=mode, fitted_sd=result["frequency_sd_fitted_hz"],
        sectors=[dict(name=s["name"],pw=s["pw"]["us"],n=s["count"],stable=s["stable"],
            frequency_ok=s["frequency_ok"],conditional=s["pw"]["conditional_sd"],
            joint=s["pw"]["local_sd"],closed=s["pw"]["interval"]["closed"],
            sensitivity=s["sensitivity"]) for s in result["sectors"]])), flush=True)


def validate(case,p,base):
    paths=sorted((int(re.search(r"_TE(\d+)_kspace",f.name)[1]),f)
        for f in (base/"numpy/complex_fase_alineadas").glob("*.npy")
        if case!="051300" or int(re.search(r"MID(\d+)",f.name)[1])<32)
    te=[t for t,f in paths]
    assert len(set(te))==len(te)
    z=np.stack([np.load(f) for t,f in paths])
    def raw(mask):
        a=z[:,mask].T
        return np.column_stack([a.real,a.imag]).tolist()
    e=Engine()
    for full in [False,True]:
        c,m=[region(np.load(p/f"mask_{k}.npy"),full)[0] for k in ("cortical","marrow")]
        record(case,"full" if full else "circle",evaluate("unified",te=te,free=[0.,200000.],
            pixel_complex=raw(c),marrow_complex=raw(m),pixel_b0_hz=None,marrow_b0_hz=None,
            engine=e.model_dump(),**e.settings(),hz=82.))
    xy=lambda mask: np.column_stack(np.where(mask)[::-1])
    req=RegionalRequest(engine=e,sigma=float(abs(z[:,:20,:20]).mean()/np.sqrt(np.pi/2)),te=te,
        pixels=np.column_stack([xy(c),abs(z[:,c]).T]).tolist(),selected=list(range(8)),
        marrow_xy=xy(m).tolist(),marrow=abs(z[:,m]).mean(1).tolist(),
        pixel_complex=raw(c),marrow_complex=raw(m))
    record(case,"clock",req.fit()["unified"])


if __name__=="__main__":
    for args in cases():
        try:
            validate(*args)
        except Exception as exc:
            print(json.dumps(dict(case=args[0],error=str(exc))),flush=True)
    for seed in range(3):
        record("sim"+str(seed),"clock",RegionalRequest(synthetic=True,sim_six=True,seed=seed,
            sigma=2.,engine=Engine(),selected=list(range(8))).fit()["unified"])
