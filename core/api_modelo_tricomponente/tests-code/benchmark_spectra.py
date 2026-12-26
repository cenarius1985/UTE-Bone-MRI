"""Cross both fitted spectra with each simulated truth, retaining identical complex data."""
import json, sys
from app.services.regional import RegionalRequest, Engine

SHORT=[30,60,100,200,500,1000,2500,4000,8000,12200,20000,25000]
EARLY=[30,60,80,100,150,200,300,400,500,800,1000,2000,2500,4000,8000]
REGIONAL=[4500.,6500.,8500.,12000.,16000.,20000.,25000.,30000.]

def simulate(generated,individual=False,audit=False,export=False):
    assert generated in ("single","six","variable")
    engine=Engine(tesla=.55,compare_spectra=True,spectrum="marrow" if individual else "six")
    for scenario,te in [("regional",None),("short",SHORT),("noisy",None),
                        ("matched",None),("eleven",SHORT[:-1]),("early",EARLY)]:
        for seed in range(100,112):
            weights=None
            if generated=="variable":
                import numpy as np
                ratios=np.random.default_rng(seed).normal(0,.35,6)
                ratios[1]=0.
                w=np.exp(ratios)*[.087,.693,.128,.004,.039,.048]
                weights=(w/w.sum()).tolist()
            options=dict(sim_weights=weights,engine=engine,synthetic=True,sim_six=generated!="single",hz=82.,
                         seed=seed,sigma=10. if scenario=="noisy" else 2.)
            if scenario!="matched":
                options["pw_by_sector"]=REGIONAL
            if te:
                options["te"]=te
            if export:
                print(json.dumps(dict(key=f"{generated}_{scenario}_{seed}",**RegionalRequest(**options).model_dump())))
                continue
            for i in range(1 if audit else 8):
                data=RegionalRequest(selected=[i],**options).fit()
                truth=data["truth"]
                fit=data["unified"]
                if audit:
                    print(json.dumps(dict(generated=generated,scenario=scenario,seed=seed,**fit["calibration"])),flush=True)
                    continue
                assert fit["sectors"][0]["name"]==f"S{i}"
                print(json.dumps(dict(generated=generated,scenario=scenario,seed=seed,
                    label=f"S{i}",te=data["te"],truth=dict(weights=weights,bw=truth["bw"][i],
                    pw=truth["pw_by_sector"][i],fat=truth["bm"]),result=fit),
                    allow_nan=False),flush=True)

if __name__=="__main__":
    if sys.argv[1]=="export":
        for truth in ("six","variable"):
            simulate(truth,True,export=True)
    elif sys.argv[1]=="audit":
        for truth in ("six","variable"):
            simulate(truth,True,True)
    else:
        simulate(sys.argv[1],"marrow" in sys.argv[2:])
