"""Re-fit paired reconstructions from phase data and test known eight-sector phantoms."""
import sys,json,sqlite3,math
from contextlib import closing
from pathlib import Path
from paired_history import scan,fit,study,RegionalRequest,Engine,ANALYSIS_DIR

def simulate(components=False):
    for scenario in ("matched","regional","noisy","mismatch","short"):
        for seed in range(100,112):
            settings=dict(engine=Engine(),synthetic=True,sim_six=scenario!="mismatch",
                          sigma=10. if scenario=="noisy" else 2.,seed=seed)
            if scenario!="matched":
                settings["pw_by_sector"]=[4500.,6500.,8500.,12000.,16000.,20000.,25000.,30000.]
            if scenario=="short":
                settings["te"]=[30,60,100,200,500,1000,2500,4000,8000,12200,20000,25000]
            if components:
                for selected in [None]+[[j] for j in range(8)]:
                    result=RegionalRequest(**settings,selected=selected).fit()
                    assert set(result["geometry"]["ids"])==set(range(8))
                    fit=result["unified"]
                    for s in fit["sectors"]:
                        j=int(s["name"][1:])
                        truth=result["truth"]
                        print(json.dumps(dict(scenario=scenario,seed=seed,sector=s["name"],
                            mode="independent" if selected else "spatial",reliable=s["reliability"]["reliable"],
                            truth=dict(bw=truth["bw"][j],pw=truth["pw_by_sector"][j],fat=truth["bm"]),
                            bw=s["bw"],pw=s["pw"],fat=fit["fat"],components=s["components"]),
                            allow_nan=False),flush=True)
                continue
            result=RegionalRequest(**settings).fit()
            for s,true in zip(result["unified"]["sectors"],result["truth"]["pw_by_sector"],strict=True):
                rel=s["reliability"]
                i=s["pw"]["interval"]
                print(json.dumps(dict(scenario=scenario,seed=seed,sector=s["name"],true_us=true,
                    pw_us=s["pw"]["us"],stable=s["stable"],reliable=rel["reliable"],
                    echo_ok=rel["echo_ok"],max_pct=rel["maximum_pct"],worst_te=rel["worst_te_us"],
                    error_pct=100*abs(s["pw"]["us"]/true-1),
                    covered=i["closed"] and i["lower"]<=true<=i["upper"],closed=i["closed"],
                    sd_log=i["sd"],reasons=rel["reasons"]),allow_nan=False),flush=True)


def real():
    with closing(sqlite3.connect(f"file:{ANALYSIS_DIR}/paired_m2.sqlite3?mode=ro",uri=True)) as db:
        for subject,p,base,method in scan():
            old=json.loads(db.execute("SELECT summary FROM comparisons WHERE study=? AND subject=? AND method=?",
                                     (study,subject,method)).fetchone()[0])
            rows,details=fit(subject,p,base,method)
            for before,row in zip(old,rows,strict=True):
                for field in ("roi_hash","sector","roi","mid","te_us","folder","seg","job","stable"):
                    assert before[field]==row[field],(subject,method,field)
                assert math.isclose(before["pw_ms"],row["pw_ms"],rel_tol=1e-6)
                sector=next(s for s in details[row["roi"]]["fit"]["sectors"]
                            if s["name"]==(row["sector"] or "ROI"))
                r=sector["reliability"]
                assert r["reliable"]==(not r["reasons"])
                assert len(r["changes_pct"])==row["echoes"]
                print(json.dumps(dict(subject=subject,method=method,roi=row["roi"],sector=row["sector"],
                                      roi_hash=row["roi_hash"],pw_ms=row["pw_ms"],validation=r),allow_nan=False),flush=True)


if __name__=="__main__":
    {"real":real,"sim":simulate,"components":lambda:simulate(True)}[sys.argv[1]]()
