"""Aggregate only paired closed intervals. No subject identifiers in the output."""
import csv
import json
from pathlib import Path
import sys
import numpy as np


def read(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf8").splitlines()]


def summarize(group, records):
    methods=["mag","old","sectors"]
    rows=[[s for item in records for s in item[k]["sectors"]] for k in methods]
    def width(ci):
        return (ci["upper"]-ci["lower"])/1000 if ci["closed"] else np.nan
    widths=np.array([[width(s["pw"]["interval"] if i==2 else s["interval"]) for s in row]
                     for i,row in enumerate(rows)])
    common=np.isfinite(widths).all(0)
    truth=np.array([v for r in records for v in r["truth"]]) if records[0]["truth"] else None
    for i,row in enumerate(rows):
        pw=np.array([s["pw"]["us"] if i==2 else s["pw_us"] for s in row])
        ci=[s["pw"]["interval"] if i==2 else s["interval"] for s in row]
        yield dict(group=group,method=methods[i],n=len(row),common=int(common.sum()),
            closed=int(np.isfinite(widths[i]).sum()),median_width_ms=round(float(np.median(widths[i,common])),4),
            median_pw_ms=round(float(np.median(pw))/1000,4),
            mae_ms=round(float(np.mean(abs(pw-truth)))/1000,4) if truth is not None else "",
            covered=sum(c["closed"] and c["lower"]<=t<=c["upper"] for c,t in zip(ci,truth)) if truth is not None else "",
            stable=sum(s["stable"] for s in row) if i==2 else "",
            profiles_closed=sum(s["closed"] for s in row) if i==2 else "",
            converged=sum(r[methods[i]]["converged"] for r in records))
    roi=[x["roi"]["sectors"][0] for x in records]
    w=np.array([width(s["pw"]["interval"]) for s in roi])
    uniform = truth is not None and np.ptp(truth)==0
    pw_roi=np.array([s["pw"]["us"] for s in roi])
    intervals=[s["pw"]["interval"] for s in roi]
    yield dict(group=group,method="ROI",
        mae_ms=round(float(np.mean(abs(pw_roi-truth[0])))/1000,4) if uniform else "",
        covered=sum(c["closed"] and c["lower"]<=truth[0]<=c["upper"] for c in intervals) if uniform else "",n=len(roi),common="",closed=int(np.isfinite(w).sum()),
        median_width_ms=round(float(np.nanmedian(w)),4) if np.isfinite(w).any() else "",
        median_pw_ms=round(float(np.median([s["pw"]["us"] for s in roi]))/1000,4),
        stable=sum(s["stable"] for s in roi),profiles_closed=sum(s["closed"] for s in roi),
        converged=sum(r["roi"]["converged"] for r in records))


def report(single,variants,cs,six):
    assert [len(g) for g in (single,variants,cs,six)]==[60,37,6,60]
    yield from summarize("CS",cs)
    yield from summarize("M2",[r for r in variants if r["case"]=="m2_m2"])
    for kind in ("uniform","weighted","fisher"):
        group=[r for r in variants if r["case"].endswith("_"+kind)]
        assert len(group)==12
        yield from summarize(kind,group)
    for spectrum,records in [("single",single),("six",six)]:
        for mode in ("sim","vary"):
            group=[r for r in records if r["case"].startswith(mode)]
            assert {r["case"] for r in group}=={mode+str(i) for i in range(30)}
            yield from summarize(spectrum+"_"+mode,group)


if __name__=="__main__":
    out=list(report(*map(read,sys.argv[1:5])))
    with open(sys.argv[5],"w",newline="",encoding="utf8") as f:
        writer=csv.DictWriter(f,fieldnames=out[0])
        writer.writeheader()
        writer.writerows(out)
