"""Publish a complete validated run as a separate table without changing any previous verdicts."""
import json,sqlite3,sys
from pathlib import Path
import numpy as np
import pandas as pd
from contextlib import closing

source=Path(sys.argv[1])
dest=Path("docs/qa")
study="paired_m2_v1"
key=["subject","method","roi","sector","roi_hash"]
def read(mode):
    return [json.loads(line) for line in (source/f"complex-{mode}.jsonl").read_text(encoding="utf-8-sig").splitlines()]

real=read("real")
sim=pd.DataFrame(read("sim"))
assert len(real)==660 and len(sim)==480
assert not sim.duplicated(["seed","scenario","sector"]).any()
assert sim.groupby("scenario").size().eq(96).all()
with closing(sqlite3.connect("file:resultados/tricomponent_analysis/paired_m2.sqlite3?mode=rw",uri=True,timeout=60)) as db:
    old=pd.DataFrame([r for s, in db.execute("SELECT summary FROM comparisons WHERE study=?",(study,)) for r in json.loads(s)])
    validated=[]
    records=[]
    for row in real:
        r=row["validation"]
        assert r["version"]=="complex-v1"
        records.append((study,r["version"],*(row[k] for k in key),json.dumps(r,allow_nan=False)))
        validated.append(dict(**{k:row[k] for k in key},new_ms=row["pw_ms"],complex_reliable=r["reliable"],
                              echo_ok=r["echo_ok"],max_pct=r["maximum_pct"],worst_te_us=r["worst_te_us"],
                              successful=r["successful"],reasons_complex=" | ".join(r["reasons"]),
                              changes_pct=json.dumps(r["changes_pct"])))
    data=old.merge(pd.DataFrame(validated),on=key,validate="one_to_one")
    assert len(data)==len(old)==660 and np.allclose(data.pw_ms,data.new_ms,rtol=1e-6)
    assert (data.complex_reliable==(data.stable & data.echo_ok)).all()
    assert data.groupby(["subject","roi","sector"]).roi_hash.nunique().eq(1).all()
    assert data.groupby("method").size().eq(220).all()
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS complex_checks(
          study TEXT, version TEXT, subject TEXT, method TEXT, roi TEXT, sector TEXT, roi_hash TEXT,
          payload TEXT, PRIMARY KEY(study,version,subject,method,roi,sector))""")
        db.executemany("INSERT OR IGNORE INTO complex_checks VALUES(?,?,?,?,?,?,?,?)",records)
        saved=db.execute("SELECT * FROM complex_checks WHERE study=? AND version='complex-v1'",(study,)).fetchall()
        assert sorted(saved)==sorted(records), "Different results already exist for this version"
data["mixed"]=data.subject.isin(list(filter(None, __import__("os").getenv("MRI_MIXED_SUBJECTS", "").split(","))))
data=data.sort_values(["subject","roi","sector","method"])
data=data.rename(columns={"fiable":"combined_previous"})
def summarize(df):
    return df.groupby(["roi","method"]).agg(total=("subject","size"),stable=("stable","sum"),
        echo_ok=("echo_ok","sum"),reliable=("complex_reliable","sum"),previous=("combined_previous","sum"),
        median_ms=("pw_ms","median"),median_sd=("sd_log","median"),median_max_pct=("max_pct","median")).reset_index()
sim["within20"]=sim.error_pct<=20
sim["wrong_accept"]=sim.reliable & ~sim.within20
summ=sim.groupby("scenario").agg(total=("seed","size"),stable=("stable","sum"),accepted=("reliable","sum"),
     wrong_accept=("wrong_accept","sum"),median_error_pct=("error_pct","median"),closed=("closed","sum"))
for col in ["error_pct","covered","within20"]:
    subset=sim[sim.reliable].groupby("scenario")[col]
    summ["accepted_"+col]=subset.median() if col=="error_pct" else subset.mean()
sim.reasons=sim.reasons.map(" | ".join)
priority=["subject","method","roi","sector","complex_reliable","stable","echo_ok","max_pct","worst_te_us",
          "pw_ms","sd_log","lower_ms","upper_ms","combined_previous","magnitude_ok","mixed","reasons_complex"]
data=data[priority+[col for col in data if col not in priority]]
summary=summarize(data)
clock=data.query("roi=='clock'").pivot(index=["subject","sector"],columns="method",values="complex_reliable")
by_subject=clock.groupby(level=0).sum()
print(summary.round(3).to_string(index=False),summ.round(3).to_string(),by_subject.sum(),sep="\n")
print("subjects",by_subject.gt(0).sum().to_dict())
print("omissions",data.echoes.sum(),data.successful.sum(),"max diff",abs(data.pw_ms-data.new_ms).max())
print("common",clock.all(axis=1).sum(),"missing",data.sd_log.isna().sum())
for k in ["M2_OFF","M2_ON"]:
    print(k,"gains/losses",sum(clock[k]&~clock.CS),sum(~clock[k]&clock.CS))
accepted=data[data.complex_reliable]
print(accepted.groupby("method").pw_ms.median())
with pd.ExcelWriter(dest/"fiabilidad-compleja.xlsx",engine="openpyxl") as writer:
    for name,df in [("Resumen",summary),("Reloj",by_subject.reset_index()),("Ajustes",data),
                    ("Fiables",accepted),("Simulador",summ.reset_index()),("Fantomas",sim),
                    ("Sin mixtos",summarize(data[~data.mixed]))]:
        df.to_excel(writer,sheet_name=name,index=False)
        sheet=writer.sheets[name]
        from openpyxl.worksheet.table import Table,TableStyleInfo
        from openpyxl.utils import get_column_letter
        sheet.freeze_panes="C2"
        table=Table(displayName=name.replace(" ",""),ref=sheet.dimensions)
        table.tableStyleInfo=TableStyleInfo(name="TableStyleMedium4",showRowStripes=True)
        sheet.add_table(table)
        for j,c in enumerate(df):
            sheet.column_dimensions[get_column_letter(j+1)].width=min(48,max(14,len(c)+5,df[c].astype(str).str.len().max()+1))
        if name in ("Ajustes","Fantomas","Resumen","Simulador"):
            df.to_csv(dest/f"fiabilidad-{name.lower()}.csv",index=False,encoding="utf-8-sig")
