"""Paired audit against the prior fixed-weight profiles without B0."""
import json,sys,gzip
from pathlib import Path
import pandas as pd
import numpy as np

root=Path(sys.argv[1])
out=Path("docs/qa")
realkeys=["subject","method","kind","label","mask_hash","te","mid"]
simkeys=["generated","scenario","seed","label","te"]
def closed(curve):
    return all(side and all(p["ok"] and p["delta"]>=-.001 for p in side)
               and side[-1]["delta"]>=3.84146 for side in curve)

def rows(arms):
    for arm in arms:
        for line in (root/(arm+".jsonl")).open():
            entry=json.loads(line)
            result=entry.pop("result")
            for key in ("te","mid"):
                if key in entry:
                    entry[key]="|".join(str(int(v)) if key=="te" else v for v in entry[key])
            s=result["sectors"][0]
            cal=result["calibration"]
            ref=result["profile_reference"]
            assert result["engine"]["tesla"]==.55 and cal["anchor_sd"]==8
            entry.update(field_ref=cal["reference_hz"],field_fit=cal["hz"],
                water_after=cal["water_us"]/1000,fat_after=cal["fat_us"]/1000,
                alert_after=bool(cal["warnings"]) or not cal["ok"],notes=" | ".join(cal["warnings"]),
                converged=result["converged"],profile_converged=ref["converged"],
                joint=s["reliability"]["reliable"],map_draws=result["draws"])
            entry["all_components"]=all(s["components"][k]["reliable"] for k in ("bw","pw","fat"))
            entry["fat_reliable"]=s["components"]["fat"]["reliable"]
            for i,w in enumerate(cal["weights"]):
                entry["w"+str(i+1)]=w
            for k in ("bw","pw"):
                est=s[k]
                check=s["components"][k]
                curve=s["profiles"][k]
                conditional=s["conditional_profiles"][k]
                assert check["profile_ok"]==closed(curve)
                pts=[p for side in curve for p in side]
                assert all(np.isclose(sum(p["weights"]),1.) and min(p["weights"])>=0 for p in pts)
                entry.update({k+"_"+key:v for key,v in dict(
                    ms=est["us"]/1000,sd=est["interval"]["sd"],map_sd=est["map_sd"],
                    reliable=check["reliable"],reasons=" | ".join(check["reasons"]),
                    fixed_profile=closed(conditional),profile=closed(curve),
                    center_ms=ref["waters"][0][k+"_us"]/1000,
                    max_weight_shift=max(max(abs(np.subtract(p["weights"],ref["weights"]))) for p in pts),
                    lower_ms=(est["interval"]["lower"] or 0)/1000 or None,
                    upper_ms=(est["interval"]["upper"] or 0)/1000 or None).items()})
            yield entry

def pair(arms,keys,tag):
    new=pd.DataFrame(rows(arms))
    old=pd.read_csv(out/("medula-"+tag+".csv"),dtype={"subject":str})
    cols=["marrow_joint"]+["marrow_"+k+"_"+f for k in ("bw","pw") for f in ("ms","sd","profile","reliable")]
    if tag=="simulador":
        cols+=["truth_bw","truth_pw"]
    data=new.merge(old[keys+cols],on=keys,validate="one_to_one")
    assert len(data)==len(new)==len(old)
    for k in ("bw","pw"):
        data[k+"_change_pct"]=100*(data[k+"_ms"]/data["marrow_"+k+"_ms"]-1)
        if tag=="simulador":
            truth=data["truth_"+k]
            data[k+"_covered"]=(data[k+"_lower_ms"]<=truth)&(truth<=data[k+"_upper_ms"])
            for p in ("","marrow_"):
                data[p+k+"_error"]=100*(data[p+k+"_ms"]/truth-1).abs()
    return data

def summary(data,by):
    for keys,d in data.groupby(by):
        for k in ("bw","pw"):
            old="marrow_"+k+"_"
            new=k+"_"
            r=dict(zip(by,keys),water=k,n=len(d),before_ms=d[old+"ms"].median(),
                after_ms=d[new+"ms"].median(),abs_change_pct=d[new+"change_pct"].abs().median(),
                before_sd=d[old+"sd"].median(),after_sd=d[new+"sd"].median(),
                before_missing=d[old+"sd"].isna().sum(),after_missing=d[new+"sd"].isna().sum(),
                before_profile=d[old+"profile"].sum(),map_fixed=d[new+"fixed_profile"].sum(),
                map_refit=d[new+"profile"].sum(),before_reliable=d[old+"reliable"].sum(),
                after_reliable=d[new+"reliable"].sum(),before_joint=d.marrow_joint.sum(),after_joint=d.joint.sum(),all_components=d.all_components.sum())
            if "generated" in d:
                r.update(before_error=d[old+"error"].median(),after_error=d[new+"error"].median(),
                    coverage=100*d[new+"covered"].mean(),field_mae=d.field_mae.median(),
                    accepted_gt20=(d[new+"reliable"]&(d[new+"error"]>20)).sum())
            yield r

real=pair(["CS","M2_OFF","M2_ON"],realkeys,"real")
groups=real.groupby(["subject","method"])
assert len(real)==870 and len(groups)==66 and real.subject.nunique()==22
cols=["field_ref","field_fit","water_after","fat_after","alert_after","notes"]+["w"+str(i) for i in range(1,7)]
assert groups[cols].nunique().eq(1).all().all()
cal=pd.read_csv(out/"medula-calibraciones.csv",dtype={"subject":str}).merge(
    groups[cols].first().reset_index(),on=["subject","method"],validate="one_to_one")
assert len(cal)==66 and cal.review.sum()==11
print(cal[cal.review|cal.alert_after][["subject","method","b0","field_ref","field_fit","water_after","fat_after","alert_after","notes"]].round(2).to_string(index=False))
print(pd.crosstab(cal.review,cal.alert_after))
real=real.merge(cal[["subject","method","review"]],on=["subject","method"],validate="many_to_one")
overall=pd.DataFrame(summary(real.assign(group="all"),["group"]))
print(overall.round(4).to_string(index=False))
print("converged",real.converged.sum(),real.profile_converged.sum())
rng=np.random.default_rng(55)
stats=[]
for k in ("bw","pw"):
    change=real[k+"_sd"]-real["marrow_"+k+"_sd"]
    medians=change.groupby(real.subject).median().dropna().to_numpy()
    limits=np.quantile(np.median(rng.choice(medians,(10000,len(medians))),axis=1),[.025,.975])
    stats.append(dict(water=k,pairs=change.count(),subjects=len(medians),median=np.median(medians),
                      lower=limits[0],upper=limits[1]))
print(pd.DataFrame(stats).round(6).to_string(index=False))
if "--real" in sys.argv:
    sys.exit()
sim=pair(["six0","six1","variable0","variable1"],simkeys,"simulador")
assert len(sim)==1152 and sim.groupby(["generated","scenario"]).size().eq(96).all()
simsummary=pd.DataFrame(summary(sim,["generated"]))
print(simsummary.round(4).to_string(index=False))
print("sim",sim.converged.sum(),sim.profile_converged.sum(),sim.alert_after.sum())

audit=[]
for line in (root/"sensitivity.txt").open():
    a=json.loads(line)
    subject,method=a["key"].split("_",1)
    for m in a["models"]:
        audit.append(dict(subject=subject,method=method,reference=a["reference"],
            anchor_sd=m["sd"],field=m["hz"],fat_ms=m["fat_us"]/1000,water_ms=m["water_us"]/1000,
            review=bool(m["warnings"]) or not m["ok"],reason=" | ".join(m["warnings"])))
audit=pd.DataFrame(audit)
assert len(audit)==264
test=cal.merge(audit[audit.anchor_sd==8],on=["subject","method"],validate="one_to_one",suffixes=("","_check"))
assert np.allclose(test.field_fit,test.field,atol=.01)
print(audit.groupby("anchor_sd").review.sum())
sheets={"Global":overall,"Cambio por sujeto":pd.DataFrame(stats),"Alertas previas":cal[cal.review],
        "Calibraciones":cal,"Sensibilidad B0":audit,"Reconstrucción":pd.DataFrame(summary(real,["method"])),
        "Particiones":pd.DataFrame(summary(real,["method","kind"])),
        "Revisión previa":pd.DataFrame(summary(real,["review"])),
        "Simulador":simsummary,"Escenarios":pd.DataFrame(summary(sim,["generated","scenario"])),
        "Reales":real,"Fantomas":sim}
from openpyxl import load_workbook
from openpyxl.styles import Font,PatternFill
book=out/"b0-perfiles.xlsx"
with pd.ExcelWriter(book,engine="openpyxl") as writer:
    for name,data in sheets.items():
        data.to_excel(writer,sheet_name=name,index=False)
        ws=writer.sheets[name]
        ws.freeze_panes="C2"
        ws.auto_filter.ref=ws.dimensions
        for c in ws[1]:
            c.fill=PatternFill("solid",fgColor="123954")
            c.font=Font(color="FFFFFF",bold=True)
            ws.column_dimensions[c.column_letter].width=max(15,len(c.value)+3)
        for row in ws.iter_rows(min_row=2):
            for c in row:
                if isinstance(c.value,float):
                    c.number_format="0.0000"
                if c.value is True and ws.cell(1,c.column).value=="alert_after":
                    c.fill=PatternFill("solid",fgColor="FFE0BF")
wb=load_workbook(book,read_only=True)
assert wb["Reales"].max_row==871 and wb["Fantomas"].max_row==1153
wb.close()
for name,data in (("calibraciones",cal),("real",real),("simulador",sim)):
    data.to_csv(out/f"b0-{name}.csv",index=False,encoding="utf-8-sig")
# Keep each refitted weight vector available for downstream profile analysis.
with gzip.open(out/"b0-perfiles.jsonl.gz","wt",encoding="utf8",compresslevel=6) as archive:
    for arm in ("CS","M2_OFF","M2_ON","six0","six1","variable0","variable1"):
        for line in (root/(arm+".jsonl")).open():
            row=json.loads(line)
            r=row.pop("result")
            s=r["sectors"][0]
            row.update(reference=r["profile_reference"],calibration=r["calibration"],
                       profile=s["profiles"],conditional=s["conditional_profiles"],fat=r["fat_profile"])
            archive.write(json.dumps(row,ensure_ascii=False,separators=(",",":"))+chr(10))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig,(ax,bx)=plt.subplots(1,2,figsize=(13.8,6),layout="constrained",gridspec_kw=dict(width_ratios=[1.3,1]))
fig.suptitle("Calibración medular y perfiles de T2* a 0,55 T",fontsize=17,fontweight="bold",color="#123954")
z=cal[cal.review].sort_values(["field_alert","subject","method"])
y=np.arange(len(z))
ax.hlines(y,z.b0,z.field_fit,color="#acbdc8",linewidth=2)
for col,symbol,color,title in [("b0","o","#bc5423","Anterior"),("field_fit","D","#077977","Ajustado"),("field_ref","|","#132e50","Mapa")]:
    ax.scatter(z[col],y,marker=symbol,color=color,label=title,s=108 if col=="field_ref" else 48,zorder=4)
labels={"CS":"CS","M2_OFF":"M2 sin corr.","M2_ON":"M2 con corr."}
ax.set_yticks(y,[r.subject+" · "+labels[r.method] for r in z.itertuples()])
ax.set_xlabel("B₀ medular (Hz)")
ax.set_title("Calibraciones con alerta previa",loc="left",fontweight="bold")
ax.legend(loc="center right",frameon=False)
ax.set_ylim(-.6,len(z)-.4)
for i,(name,lab,color) in enumerate([("before_profile","Anterior","#8da3b3"),("map_fixed","Mapa y pesos fijos","#488eb0"),("map_refit","Mapa y pesos reajustados","#077977")]):
    bars=bx.bar(np.arange(2)+(i-1)*.24,overall[name],.22,color=color,label=lab)
    bx.bar_label(bars,padding=4)
bx.set_xticks(range(2),["Ligada","Poro"])
bx.set_ylim(0,overall.map_refit.max()*1.42)
bx.set_title("Perfiles cerrados por componente",loc="left",fontweight="bold")
bx.legend(loc="upper right",frameon=False)
for a in [ax,bx]:
    a.spines[["right","top","left"]].set_visible(False)
    a.grid(axis="x" if a==ax else "y",alpha=.15)
    a.set_axisbelow(True)
fig.savefig(out/"b0-perfiles.png",dpi=160)
