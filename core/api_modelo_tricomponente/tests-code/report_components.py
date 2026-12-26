"""Publish only complete paired runs, retaining the previous complex verdict."""
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd

root=Path(sys.argv[1])
out=Path("docs/qa")
arms=["CS","M2_OFF","M2_ON"]
components=("bw","pw","fat")
def records(tag):
    with (root/f"components_{tag}.jsonl").open(encoding="utf-8-sig") as stream:
        for line in stream:
            yield json.loads(line)

def metrics(s,fat,key):
    v=s["components"][key]
    est=fat if key=="fat" else s[key]
    assert v["version"]=="component-v1" and v["reliable"]== (not v["reasons"])
    out={k:v[k] for k in ("reliable","profile_ok","precision_ok","amplitude_ok","echo_ok",
                           "frequency_ok","max_frequency_pct","maximum_pct","worst_te_us")}
    ci=est["interval"]
    return dict(**out,ms=est["us"]/1000,sd_log=ci["sd"],spread=est["spread"],
        lower_ms=ci["lower"]/1000 if ci["lower"] else None,upper_ms=ci["upper"]/1000 if ci["upper"] else None,
        reasons=" | ".join(v["reasons"]))

rows=[]
for arm in arms:
    for d in records(arm):
        r=d.pop("result")
        assert r["engine"]["tesla"]==.55 and arm==d["method"]
        s=r["sectors"][0]
        row=dict(**d,joint=s["reliability"]["reliable"],joint_reasons=" | ".join(s["reliability"]["reasons"]),
                 pixels=s["count"])
        for f in ("te","mid"):
            row[f]="|".join(map(str,d[f]))
        for key in components:
            row.update({key+"_"+k:v for k,v in metrics(s,r["fat"],key).items()})
        rows.append(row)
df=pd.DataFrame(rows)
prior=pd.read_csv(out/"bajo-campo-ajustes.csv",dtype={"subject":str})
index=["subject","method","kind","label","mask_hash","te","mid","pixels","seg","folder"]
real=df.merge(prior[index+["reliable","pw_ms","bw_ms","fat_ms","mixed","job"]],on=index,
              suffixes=("","_prior"),validate="one_to_one")
assert len(df)==len(real)==len(prior)==870 and real.subject.nunique()==22
assert real.joint.eq(real.reliable).all()
for c in components:
    assert np.allclose(real[c+"_ms"],real.pop(c+"_ms_prior"),rtol=1e-9,atol=1e-9)
real=real.drop(columns="reliable")
real["pw_additional"]=real.pw_reliable & ~real.joint
real["all_components"]=real[[k+"_reliable" for k in components]].all(axis=1)
def summary(g):
    return pd.Series(dict(n=len(g),joint=g.joint.sum(),bw=g.bw_reliable.sum(),pw=g.pw_reliable.sum(),
        fat=g.fat_reliable.sum(),all_three=g.all_components.sum(),extra_pw=g.pw_additional.sum(),
        subjects_pw=g.loc[g.pw_reliable,'subject'].nunique() if 'subject' in g else int(g.pw_reliable.any()),pw_sd=g.pw_sd_log.median(),
        accepted_sd=g.loc[g.pw_reliable,"pw_sd_log"].median(),
        accepted_ms=g.loc[g.pw_reliable,"pw_ms"].median()))
by=["kind","method"]
table=real.groupby(by).apply(summary,include_groups=False).reset_index()
print(table.round(4).to_string(index=False))
print("total",real.joint.sum(),real.pw_reliable.sum(),real.bw_reliable.sum(),real.fat_reliable.sum(),
      real.pw_additional.sum(),real.all_components.sum(),real[real.pw_reliable].subject.nunique())
print("mixed",real[real.mixed].pw_reliable.sum())
matched=real.pivot(index=["subject","kind","label"],columns="method",values="pw_reliable")
print(matched[matched.all(axis=1)].to_string())
simrows=[]
for v in records('sim'):
    for key in components:
        measures=metrics(v,v['fat'],key)
        true=v['truth'][key]/1000
        error=100*abs(measures['ms']/true-1)
        lo,hi=measures['lower_ms'],measures['upper_ms']
        simrows.append(dict(scenario=v['scenario'],mode=v['mode'],seed=v['seed'],sector=v['sector'],
            component=key,truth_ms=true,joint=v['reliable'],error_pct=error,above20=error>20,
            covered=lo is not None and hi is not None and lo<=true<=hi,**measures))
sim=pd.DataFrame(simrows)
assert len(sim)==2880 and not sim.duplicated(['mode','scenario','seed','sector','component']).any()
assert sim.groupby(['mode','scenario','component']).size().eq(96).all()
baseline=pd.read_csv(out/'fiabilidad-fantomas.csv')
old=sim.query("mode=='spatial' and component=='pw'").merge(baseline,on=['scenario','seed','sector'],validate='one_to_one',suffixes=('','_old'))
assert len(old)==480 and old.joint.eq(old.reliable_old).all() and np.allclose(old.ms*1000,old.pw_us)
sim["additional"]=sim.reliable & ~sim.joint
def performance(g):
    selected=g[g.reliable]
    return pd.Series(dict(total=len(g),accepted=len(selected),extra=g.additional.sum(),
        extra_error_gt20=(g.additional&g.above20).sum(),accepted_error_gt20=selected.above20.sum(),
        rejected_error_le20=((~g.reliable)&(~g.above20)).sum(),all_error_gt20=g.above20.sum(),
        median_accepted_error_pct=selected.error_pct.median(),max_accepted_error_pct=selected.error_pct.max(),
        coverage_pct=100*selected.covered.mean(),joint=g.joint.sum()))
performance_table=sim.groupby(['mode','component']).apply(performance,include_groups=False).reset_index()
scenarios=sim.groupby(['mode','scenario','component']).apply(performance,include_groups=False).reset_index()
print(performance_table.round(3).to_string(index=False))
print(scenarios.query("scenario=='mismatch'")[['mode','component','accepted','accepted_error_gt20']])
print("agreement",matched.all(axis=1).sum())
causes=[]
for (kind,arm),g in real.groupby(by):
    for c in components:
        causes.append(dict(kind=kind,method=arm,component=c,n=len(g),
            **{key:int((~g[c+"_"+key]).sum()) for key in ['profile_ok','precision_ok','amplitude_ok','frequency_ok','echo_ok']}))
subjects=real.groupby(['subject','kind','method']).apply(summary,include_groups=False).reset_index()
real.to_csv(out/"componentes-870.csv",index=False,encoding="utf-8-sig")
sim.to_csv(out/"componentes-simulador.csv",index=False,encoding="utf-8-sig")
from openpyxl import load_workbook
from openpyxl.styles import PatternFill,Font
from openpyxl.utils import get_column_letter
path=out/"fiabilidad-componentes.xlsx"
tabs={"Resumen":table,"Simulador":performance_table,"Escenarios":scenarios,"Sujetos":subjects,
      "Controles fallidos":pd.DataFrame(causes),"Poro aceptado":real[real.pw_reliable],
      "Coincidencias PW":matched[matched.all(axis=1)].reset_index(),"Ajustes":real,"Fantomas":sim}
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
    assert workbook["Ajustes"].max_row==871 and workbook["Fantomas"].max_row==2881
    workbook.close()
