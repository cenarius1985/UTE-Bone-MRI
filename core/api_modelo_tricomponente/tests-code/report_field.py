"""Summarize paired PW results. Input order: MapRequest, M2, estimated, known."""
from pathlib import Path
import csv
import json
import sys
import numpy as np


def read(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf8").splitlines()]


def summarize(label, data):
    keys = ["hierarchical", "phase_result", "field_result"]
    if "pw" in data[0]:
        keys.append("known")
    sectors = [[s for x in data for s in x[key]["sectors"]] for key in keys]
    pw = np.array([[s["pw_us"]/1000 for s in row] for row in sectors])
    widths = np.array([[(s["interval"]["upper"]-s["interval"]["lower"])/1000
                        if s["interval"]["closed"] else np.nan for s in row] for row in sectors])
    paired = np.isfinite(widths).all(axis=0)
    coherence = np.array([[v for x in data for v in x["field_result"][key]]
                          for key in ["coherence_before", "coherence_after"]])
    print(label, "coherence", np.median(coherence,axis=1), "improved", (coherence[1]>coherence[0]).sum())
    if "pw" in data[0]:
        print("B0 MAE", np.mean([x["field_mae"] for x in data]))
    for i,key in enumerate(keys):
        row = dict(group=label, method=key, sectors=len(paired), closed=int(np.isfinite(widths[i]).sum()),
                   common=int(paired.sum()), paired_width_ms=round(float(np.median(widths[i,paired])),4),
                   median_pw_ms=round(float(np.median(pw[i])),4),
                   usable=sum(s["usable"] for s in sectors[i]),
                   converged_series=sum(x[key]["converged"] for x in data),
                   mae_ms="", coverage_count="")
        if "pw" in data[0]:
            truth = np.array([v for x in data for v in x["pw"]])
            row["mae_ms"] = round(float(np.mean(abs(pw[i]-truth/1000))),4)
            row["coverage_count"] = sum(s["interval"]["closed"] and
                s["interval"]["lower"]<=v<=s["interval"]["upper"] for s,v in zip(sectors[i],truth))
        yield row


def report(real, variants, estimated, oracle):
    yield from summarize("CS", [x["result"] for x in real])
    yield from summarize("M2", [x for x in variants if x["case"]=="m2_m2"])
    for kind in ["uniform","weighted","fisher"]:
        yield from summarize(kind, [x for x in variants if x["case"].endswith("_"+kind)])
    for x,y in zip(estimated,oracle,strict=True):
        assert (x["mode"],x["case"],x["pw"]) == (y["mode"],y["case"],y["pw"])
        assert x["phase_result"] == y["phase_result"] and x["hierarchical"] == y["hierarchical"]
        x["known"] = y["field_result"]
    for mode in ["sim","vary"]:
        group = [x for x in estimated if x["mode"]==mode]
        assert sorted(x["case"] for x in group)==list(range(30))
        yield from summarize(mode,group)


if __name__=="__main__":
    rows=list(report(*[read(path) for path in sys.argv[1:5]]))
    with open(sys.argv[5],"w",newline="",encoding="utf8") as out:
        writer=csv.DictWriter(out,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
