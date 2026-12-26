import json
import numpy as np
water=("bw","pw")
scores=("balanced","cortical","marrow")

def paired_rows(root,tag,primary,reference):
    with (root/(tag+".jsonl")).open(encoding="utf-8-sig") as stream:
        for line in stream:
            d=json.loads(line)
            r=d.pop("result")
            assert r["engine"]["tesla"]==.55 and r["engine"]["spectrum"]==primary
            assert r["contrast"]["model"]==reference and r["engine"]["compare_spectra"]
            row={k:v for k,v in d.items() if k not in ("truth","mid","te")}
            row.update(hz=r["hz"],echoes=len(d["te"]),te="|".join(str(int(x)) for x in d["te"]))
            if primary=="marrow":
                cal=r["calibration"]
                row.update(calibrated=cal["ok"],cal_hz=cal["hz"],cal_fat_ms=cal["fat_us"]/1000)
                for i,w in enumerate(cal["weights"]):
                    row[f"weight{i+1}"]=w
                    row[f"joint_sd{i+1}"]=cal["sd"][i]
                for key in water:
                    row[key+"_fixed_sd"]=r["sectors"][0][key]["fixed_weights_sd"]
                if "truth" in d:
                    weights=d["truth"]["weights"]
                    default=np.array([.087,.693,.128,.004,.039,.048])/.999
                    truth=default if weights is None else np.array(weights)
                    row["weight_mae"]=np.mean(abs(np.array(cal["weights"])-truth))
                    for i,v in enumerate(truth):
                        row[f"truth_weight{i+1}"]=v
            if "mid" in d:
                row["mid"]="|".join(d["mid"])
            if "truth" in d:
                for key in water:
                    row["truth_"+key]=d["truth"][key]/1000
            for model,fit in ((reference,r["contrast"]),(primary,r)):
                s=fit["sectors"][0]
                cv=fit["validation"]
                assert cv["total"]==len(d["te"]) and len(fit["sectors"])==1
                if cv["valid"]==cv["total"]:
                    assert np.isclose(cv["balanced"],np.sqrt(np.mean(cv["errors"])))
                metrics=dict(valid=cv["valid"],converged=fit["converged"],joint=s["reliability"]["reliable"],
                             b0=s["hz"],marrow_b0=fit["marrow_hz"],fat_ms=fit["fat"]["us"]/1000)
                metrics.update({score:cv[score] for score in scores})
                for key in water:
                    estimate=s[key]
                    ci=estimate["interval"]
                    checks=s["components"][key]
                    ms=estimate["us"]/1000
                    m=dict(ms=ms,sd=ci["sd"],closed=ci["closed"],profile=checks["profile_ok"],
                           reliable=checks["reliable"],max_freq_pct=checks["max_frequency_pct"],
                           max_echo_pct=checks["maximum_pct"],reasons=" | ".join(checks["reasons"]),
                           lower=ci["lower"]/1000 if ci["lower"] else None,
                           upper=ci["upper"]/1000 if ci["upper"] else None)
                    if "truth" in d:
                        true=row["truth_"+key]
                        m.update(error_pct=100*abs(ms/true-1),
                                 covered=ci["closed"] and m["lower"]<=true<=m["upper"])
                    metrics.update({key+"_"+k:v for k,v in m.items()})
                row.update({model+"_"+k:v for k,v in metrics.items()})
            for score in scores:
                a,b=row[reference+"_"+score],row[primary+"_"+score]
                complete=(a is not None and b is not None and row[reference+"_converged"] and row[primary+"_converged"])
                row[score+"_gain_pct"]=100*(1-b/a) if complete and a>0 else None
                row[score+"_choice"]=(primary if b<a else reference if a<b else "tie") if complete else "incomplete"
            for key in water:
                row[key+"_change_pct"]=100*(row[primary+"_"+key+"_ms"]/row[reference+"_"+key+"_ms"]-1)
            yield row
