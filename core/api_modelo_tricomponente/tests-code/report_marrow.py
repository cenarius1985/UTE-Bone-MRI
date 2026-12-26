"""Reproduce the individual marrow versus fixed six comparison from JSONL."""
import sys,json
from pathlib import Path
import numpy as np
import pandas as pd
from spectral_rows import paired_rows,water,scores

root=Path(sys.argv[1])
out=Path("docs/qa")
def read(tags):
    return pd.DataFrame(row for arm in tags for row in paired_rows(root,arm,"marrow","six"))

def summary(d,by):
    rows=[]
    for keys,g in d.groupby(by):
        for m in ("six","marrow"):
            for k in water:
                pre=m+"_"+k+"_"
                row=dict(zip(by,keys))
                row.update(model=m,water=k,n=len(g),t2_ms=g[pre+"ms"].median(),
                    log_sd=g[pre+"sd"].median(),unknown=g[pre+"sd"].isna().sum(),
                    reliable=g[pre+"reliable"].sum(),joint=g[m+"_joint"].sum(),
                    profiles=g[pre+"profile"].sum())
                if "generated" in g:
                    row.update(error_pct=g[pre+"error_pct"].median(),coverage=100*g[pre+"covered"].mean(),
                        accepted_gt20=(g[pre+"reliable"] & (g[pre+"error_pct"]>20)).sum())
                rows.append(row)
    return pd.DataFrame(rows)

d=read(["CS","M2_OFF","M2_ON"])
keys=["subject","method","kind","label","mask_hash","mid","te","folder","seg"]
base=pd.read_csv(out/"espectro-real.csv",dtype={"subject":str})
cols=["six_bw_ms","six_pw_ms","six_joint","six_balanced"]
check=d.merge(base[keys+cols],on=keys,validate="one_to_one",suffixes=("","_old"))
assert len(check)==870 and check.subject.nunique()==22
for col in cols:
    assert np.allclose(check[col],check[col+"_old"])
weights=["weight"+str(i) for i in range(1,7)]
groups=d.groupby(["subject","method"])
assert groups[weights].nunique().eq(1).all().all() and np.allclose(d[weights].sum(axis=1),1.)
print("calibrations",groups.calibrated.first().value_counts().to_dict())
print(summary(d.assign(total="all"),["total"]).round(4).to_string(index=False))
contrasts={}
for score in scores:
    v=d[score+"_gain_pct"]
    contrasts[score]=v
    print(score,v.count(),(v>0).sum(),v.median())
for k in water:
    contrasts[k]=d["marrow_"+k+"_sd"]-d["six_"+k+"_sd"]
    inc=d["marrow_"+k+"_sd"]-d[k+"_fixed_sd"]
    print(k,"inflation",inc.median(),"time abs %",d[k+"_change_pct"].abs().median())
    assert inc.dropna().min()>-1e-6
rng=np.random.default_rng(55)
paired=[]
for k,x in contrasts.items():
    vals=x.groupby(d.subject).median().dropna().values
    lo,hi=np.quantile(np.median(rng.choice(vals,(10000,len(vals))),axis=1),[.025,.975])
    paired.append(dict(metric=k,pairs=x.count(),subjects=len(vals),positive=(vals>0).sum(),
                       median=np.median(vals),lower=lo,upper=hi))
print(pd.DataFrame(paired).round(5).to_string(index=False))

audit=[]
for line in (root/"audit.jsonl").read_text().splitlines():
    a=json.loads(line)
    audit.append(dict(subject=a["subject"],method=a["method"],water_ms=a["water_us"]/1000,
        fat_ms=a["fat_us"]/1000,short_fat=a["fat_us"]<a["water_us"],
        limit=max(a["fat_us"],a["water_us"])>=199980,
        field_alert=abs(a["hz"])>=.5*42.57747892*.55*3.4,b0=a["hz"],
        **dict(zip(weights,a["weights"]))))
audit=pd.DataFrame(audit)
assert len(audit)==66
assert np.allclose(groups.first()[weights],audit.set_index(["subject","method"]).sort_index()[weights])
audit["review"]=audit.limit|audit.field_alert
print(audit.groupby("method")[["short_fat","limit","field_alert","review"]].sum())
print(audit[audit.review][["subject","method","water_ms","fat_ms","b0"]].round(2))
d=d.merge(audit[["subject","method","review"]],on=["subject","method"],validate="many_to_one")
print(summary(d,["review"]).round(4).to_string(index=False))
if not (root/"six.jsonl").exists():
    sys.exit()
sim=read(["six","variable"])
assert len(sim)==1152 and sim.groupby(["generated","scenario"]).size().eq(96).all()
assert not sim.duplicated(["generated","scenario","seed","label"]).any()
if (root/"audit_sim.jsonl").exists():
    sim_audit=pd.DataFrame(json.loads(line) for line in (root/"audit_sim.jsonl").read_text().splitlines())
    groups=["generated","scenario","seed"]
    verify=sim.merge(sim_audit[groups+["weights","warnings"]],on=groups,validate="many_to_one")
    assert len(verify)==1152 and not verify.warnings.map(bool).any()
    assert np.allclose(verify[weights],np.stack(verify["weights"]))
print(summary(sim,["generated"]).round(4).to_string(index=False))
print(sim.groupby("generated")[["weight_mae","balanced_gain_pct","cortical_gain_pct","marrow_gain_pct"]].median().round(4))
def predict(d,by):
    for keys,g in d.groupby(by):
        for score in scores:
            v=g[score+"_gain_pct"]
            yield dict(zip(by,keys),signal=score,valid=v.count(),wins=(v>0).sum(),gain_pct=v.median())
book=out/"medula-055T.xlsx"
tables={"Resumen":summary(d.assign(total="Todos"),["total"]),"Cambios por sujeto":pd.DataFrame(paired),
        "Calibraciones":audit,"Por método":summary(d,["method","kind"]),
        "Predicción":pd.DataFrame(predict(d,["method","kind"])),
        "Alertas":summary(d,["review"]),"Simulación":summary(sim,["generated"]),
        "Escenarios":summary(sim,["generated","scenario"]),
        "Predicción simulada":pd.DataFrame(predict(sim,["generated","scenario"])),
        "Reales":d,"Fantomas":sim}
with pd.ExcelWriter(book,engine="openpyxl") as writer:
    from openpyxl.styles import Font, PatternFill
    for name,frame in tables.items():
        frame.to_excel(writer,sheet_name=name,index=False)
        sheet=writer.sheets[name]
        sheet.freeze_panes="C2"
        sheet.auto_filter.ref=sheet.dimensions
        for cell in sheet[1]:
            cell.fill=PatternFill("solid",fgColor="144A61")
            cell.font=Font(color="FFFFFF",bold=True)
            sheet.column_dimensions[cell.column_letter].width=max(15,len(cell.value)+4)
        for cells in sheet.iter_rows(min_row=2):
            for cell in cells:
                if isinstance(cell.value,float):
                    cell.number_format="0.000000"
from openpyxl import load_workbook
wb=load_workbook(book,read_only=True)
assert wb["Reales"].max_row==871 and wb["Fantomas"].max_row==1153
wb.close()
for name,frame in [("real",d),("simulador",sim),("calibraciones",audit)]:
    frame.to_csv(out/f"medula-{name}.csv",index=False,encoding="utf-8-sig")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig,(left,right)=plt.subplots(1,2,figsize=(12.8,5.4),layout="constrained")
fig.suptitle("Grasa medular a 0,55 T",fontsize=18,fontweight="bold",color="#15364c")
left.plot([3,230],[3,230],color="#728797",lw=1,ls="--")
for keep,color,mark,label in [(~audit.review,"#08796e","o","Sin alerta"),
        (audit.limit,"#bb5424","s","Tiempo en el límite"),
        (audit.field_alert,"#7d4789","^","Revisar B₀")]:
    left.scatter(audit.water_ms[keep],audit.fat_ms[keep],c=color,marker=mark,s=48,label=label,
                 edgecolors="white",linewidth=.7,alpha=.86)
left.set(xscale="log",yscale="log",xlim=(3,240),ylim=(3,240),
         xlabel="T2* de agua medular (ms)",ylabel="T2* de grasa medular (ms)")
for axis in (left.xaxis,left.yaxis):
    axis.set_ticks([5,10,20,50,100,200],labels=["5","10","20","50","100","200"])
left.legend(loc="center right",bbox_to_anchor=(.99,.73),fontsize=9,frameon=True)
left.set_title("Calibración por sujeto y reconstrucción",loc="left",pad=14)
right.axvline(0,ls="--",color="#728797",lw=1)
for i,(key,label) in enumerate([("marrow","Médula"),("cortical","Cortical"),("balanced","Equilibrado")]):
    x=contrasts[key].groupby(d.subject).median()
    right.scatter(x,i+np.linspace(-.09,.09,len(x)),c="#137188",alpha=.6,s=34,edgecolors="white",linewidth=.4)
    right.scatter(np.median(x),i,s=100,marker="D",color="#15364c",edgecolors="white",label="Mediana" if not i else None)
right.set_yticks([0,1,2],["Médula","Cortical","Equilibrado"])
right.set_ylim(-.5,2.55)
right.set_xlabel("Reducción del error con pesos individuales (%)")
right.set_title("Predicción de ecos por sujeto",loc="left",pad=14)
right.legend(loc="upper right",frameon=False)
for ax in (left,right):
    ax.grid(alpha=.14)
    ax.set_axisbelow(True)
    ax.spines[["right","top"]].set_visible(False)
fig.savefig(out/"medula-055T.png",dpi=160)
