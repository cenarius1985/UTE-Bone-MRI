"""Publish paired fat spectrum comparison. Re-run from repository root."""
import json,sys
from pathlib import Path
import numpy as np
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

root=Path(sys.argv[1])
out=Path("docs/qa")
arms=("CS","M2_OFF","M2_ON")
water=("bw","pw")
models=("single","six")
scores=("balanced","cortical","marrow")

from spectral_rows import paired_rows

def read(tag):
    return paired_rows(root,tag,"six","single")

def cohort(tag):
    data=pd.DataFrame(row for arm in arms for row in read(tag+"_"+arm))
    keys=["subject","method","kind","label","mask_hash","mid","te","folder","seg"]
    base=pd.read_csv(out/"componentes-870.csv",dtype={"subject":str})
    cols=keys+["mixed","job","pixels","joint"]+[k+v for k in water for v in ("_ms","_reliable")]
    data=data.merge(base[cols],on=keys,validate="one_to_one")
    assert len(data)==870 and data.subject.nunique()==22
    assert np.allclose(data.hz,82. if tag=="spectra" else .55*42.57747892*3.4)
    if tag=="spectra":
        assert data.six_joint.eq(data.joint).all()
        for key in water:
            assert np.allclose(data["six_"+key+"_ms"],data[key+"_ms"],rtol=1e-9)
            assert data["six_"+key+"_reliable"].eq(data[key+"_reliable"]).all()
    return data.drop(columns=cols[-5:])

def summarize(data,by):
    for group,g in data.groupby(by):
        for m in models:
            for w in water:
                key=m+"_"+w+"_"
                x=g[key+'sd']
                accepted=g[key+"reliable"]
                row=dict(zip(by,group))
                row.update(model=m,water=w,n=len(g),median_ms=g[key+"ms"].median(),
                    sd_log=x.median(),sd_missing=x.isna().sum(),lower_quartile_sd=x.quantile(.25),upper_quartile_sd=x.quantile(.75),
                    closed=g[key+"closed"].sum(),profiles=g[key+"profile"].sum(),accepted=accepted.sum(),
                    width_ms=(g[key+"upper"]-g[key+"lower"]).median(),joint=g[m+"_joint"].sum())
                if key+"error_pct" in g:
                    err=g[key+"error_pct"]
                    row.update(median_error_pct=err.median(),accepted_error_pct=err[accepted].median(),
                        accepted_above20=(accepted & (err>20)).sum(),coverage_pct=100*g[key+"covered"].mean(),
                        coverage_closed_pct=100*g.loc[g[key+"closed"],key+"covered"].mean())
                yield row

def prediction(data,by):
    for group,g in data.groupby(by):
        for score in scores:
            v=g[score+"_gain_pct"]
            winner=g[score+"_choice"]
            row=dict(zip(by,group))
            row.update(signal=score,n=len(g),valid=v.count(),single=(winner=="single").sum(),
                six=(winner=="six").sum(),six_gain_pct=v.median(),gain_gt10=(v>10).sum(),
                rmse_single=g.loc[v.notna(),"single_"+score].median(),rmse_six=g.loc[v.notna(),"six_"+score].median())
            if "generated" in g:
                row["correct"]=(winner==g.generated).sum()
            yield row

real=cohort("spectra")
print(pd.DataFrame(summarize(real,["kind","method"]))[["kind","method","model","water","sd_log","sd_missing","profiles","accepted","joint"]].round(3).to_string(index=False))
print(pd.DataFrame(prediction(real,["kind","method"])).round(4).to_string(index=False))
keys=["subject","kind","method","label","mask_hash"]
dom=cohort("dom")
assert real[keys].equals(dom[keys])
for k in water:
    assert np.allclose(real["six_"+k+"_ms"],dom["six_"+k+"_ms"],rtol=1e-8)
for score in scores:
    assert np.allclose(real["six_"+score],dom["six_"+score],equal_nan=True,rtol=1e-8)
sim=pd.DataFrame(row for generated in models for row in read("spectra_"+generated))
assert len(sim)==1152 and sim.groupby(["generated","scenario"]).size().eq(96).all()
assert not sim.duplicated(["generated","scenario","seed","label"]).any()
# Verify that the original six-peak validation remains reproducible.
ref=pd.read_csv(out/"componentes-simulador.csv")
ref=ref[(ref["mode"]=="independent") & (ref.component=="pw")].copy()
ref["generated"]=np.where(ref.scenario=="mismatch","single","six")
ref["scenario"]=ref["scenario"].replace({"mismatch":"regional"})
old=ref.rename(columns={"sector":"label"}).merge(sim,on=["generated","scenario","seed","label"],validate="one_to_one")
assert len(old)==480 and np.allclose(old.ms,old.six_pw_ms) and old.reliable.eq(old.six_pw_reliable).all()
def overall(data):
    print("n",len(data))
    for signal in scores:
        v=data[signal+"_gain_pct"]
        print(signal,v.count(),(v>0).sum(),round(v.median(),4), (v>10).sum())
    for w in water:
        a,b=data["single_"+w+"_sd"],data["six_"+w+"_sd"]
        d=b-a
        print(w,"sd,paired,delta",a.median(),b.median(),d.count(),d.median())
        print("time median",*[data[m+"_"+w+"_ms"].median() for m in models])
        for field in ("profile","reliable","closed"):
            print(field,*[data[m+"_"+w+"_"+field].sum() for m in models])
        print("abs change",data[w+"_change_pct"].abs().median(),(data[w+"_change_pct"].abs()>20).sum())
    print("joint",data.single_joint.sum(),data.six_joint.sum())
overall(real)
overall(dom)
rng=np.random.default_rng(550)
def subject_pairs(data):
    for excluded in (False,True):
        selected=data[~data.mixed] if excluded else data
        for kind,method,g in [("all","all",selected)]+[(kind,method,g) for (kind,method),g in selected.groupby(["kind","method"])]:
            contrasts={k+"_gain_pct":g[k+"_gain_pct"] for k in scores}
            for k in water:
                a=g["single_"+k+"_sd"]
                b=g["six_"+k+"_sd"]
                contrasts[k+"_delta_sd"]=b-a
                contrasts[k+"_abs_change_pct"]=g[k+"_change_pct"].abs()
            for name,values in contrasts.items():
                subject=values.groupby(g.subject).median().dropna().to_numpy()
                ci=np.quantile(np.median(rng.choice(subject,size=(10000,len(subject))),axis=1),[.025,.975])
                yield dict(exclude_mixed=excluded,kind=kind,method=method,metric=name,
                    pairs=values.count(),subjects=len(subject),positive=(subject>0).sum(),
                    median=np.median(subject),p025=ci[0],p975=ci[1])
paired=pd.DataFrame(subject_pairs(real))
print(paired.query("kind=='all'").round(4).to_string(index=False))
sim_summary=pd.DataFrame(summarize(sim,["generated"]))
print(sim_summary.round(3).to_string(index=False))
print(pd.DataFrame(prediction(sim,["generated"])).round(4).to_string(index=False))
subjects=real.groupby(["subject","method","kind"],as_index=False)[[s+"_gain_pct" for s in scores]+
    [m+"_"+w+"_sd" for m in models for w in water]].median()
full_results=[]
for freq,data in [(82,real),(.55*42.57747892*3.4,dom)]:
    data=data.assign(frequency=freq)
    for label in ("all","by_arm"):
        by=["frequency"] if label=="all" else ["frequency","kind","method"]
        full_results.extend(summarize(data,by))
score_rows=[]
for data in [real,dom]:
    score_rows.extend(prediction(data,["hz"]))
    score_rows.extend(prediction(data,["hz","kind","method"]))
    score_rows.extend(prediction(data,["hz","echoes"]))
sim_pred=pd.DataFrame(list(prediction(sim,["generated"]))+list(prediction(sim,["generated","scenario"])))
for data,name in [(real,"espectro-real"),(sim,"espectro-simulador"),(dom,"espectro-control")]:
    data.to_csv(out/(name+".csv"),index=False,encoding="utf-8-sig")
path=out/"espectro-055T.xlsx"
tabs={"Aguas":pd.DataFrame(full_results),"Predicción":pd.DataFrame(score_rows),"Pareados":paired,
      "Sujetos":subjects,"Simulador":sim_summary,"Predicción simulada":sim_pred,
      "Escenarios":pd.DataFrame(summarize(sim,["generated","scenario"])),
      "Reales":real,"Control":dom,"Fantomas":sim}
with pd.ExcelWriter(path,engine="openpyxl") as writer:
    for name,tab in tabs.items():
        tab.to_excel(writer,sheet_name=name,index=False)
        sheet=writer.sheets[name]
        sheet.auto_filter.ref=sheet.dimensions
        sheet.freeze_panes="C2"
        sheet.row_dimensions[1].height=25
        for col,key in enumerate(tab.columns,1):
            sheet.column_dimensions[get_column_letter(col)].width=46 if 'reasons' in key else max(14,len(key)+5)
            head=sheet.cell(1,col)
            head.fill=PatternFill('solid',fgColor='136660' if 'pw' in key else '173452')
            head.font=Font(color="FFFFFF",bold=True)
            for i in range(2,len(tab)+2):
                cell=sheet.cell(i,col)
                if isinstance(cell.value,float):
                    cell.number_format="0.0000" if key not in ('n','accepted','total') else "0"
                if cell.value is True and ('reliable' in key or key in ('joint','all_components')):
                    cell.fill=PatternFill('solid',fgColor="A8E6CE")
                if cell.value is True and key=="above20":
                    cell.fill=PatternFill('solid',fgColor="FFD4AA")
with path.open('rb') as stream:
    workbook=load_workbook(stream,read_only=True)
    assert workbook["Reales"].max_row==871 and workbook["Fantomas"].max_row==1153
    workbook.close()

# Subject is the plotting unit. No pooling of echoes or subjects.
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig,axes=plt.subplots(1,2,figsize=(12.4,4.7),layout="constrained")
fig.suptitle("Espectro de grasa y T2* de las aguas a 0,55 T",fontsize=16,fontweight="bold",color="#123247")
def subject_summary(d):
    z=d.copy()
    for key in water:
        z[key]=z["six_"+key+"_sd"]-z["single_"+key+"_sd"]
    return z.groupby("subject").median(numeric_only=True)
for ax,features,names,title,xlabel in [
    (axes[0],["balanced_gain_pct","cortical_gain_pct","marrow_gain_pct"],["Equilibrado","Cortical","Médula"],"Predicción del eco retirado","Reducción del error con seis picos (%)"),
    (axes[1],["bw","pw"],["Ligada","Poro"],"Incertidumbre local","Cambio de DE log (seis menos uno)")]:
    ax.axvline(0,color="#617485",lw=1,ls="--")
    for shift,data,color,tag in [(.14,real,"#075C78","82 Hz"),(-.14,dom,"#BE5718","79,62 Hz")]:
        g=subject_summary(data)
        for i,key in enumerate(features):
            values=g[key].dropna().to_numpy()
            y=len(features)-1-i+shift
            ax.scatter(values,y+np.linspace(-.065,.065,len(values)),s=24,color=color,alpha=.62,edgecolors="white",linewidth=.4)
            ax.scatter(np.median(values),y,s=105,color=color,marker="D",edgecolors="white",linewidth=1.2,label=tag if i==0 else None)
    ax.set_yticks(range(len(names)),names[::-1])
    ax.set_ylim(-.56,len(names)-.32)
    ax.set_title(title,loc="left",pad=14,fontweight="bold",color="#123247")
    ax.set_xlabel(xlabel,labelpad=8)
    ax.spines[["top","right","left"]].set_visible(False)
    ax.tick_params(axis='y',length=0,pad=9)
    ax.grid(axis="x",alpha=.14)
    ax.set_axisbelow(True)
    ax.legend(loc="upper center",bbox_to_anchor=(.5,-.17),ncol=2,frameon=False)
fig.savefig(out/"espectro-055T.png",dpi=175,bbox_inches="tight")
