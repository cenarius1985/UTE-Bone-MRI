"""Run after benchmark_bands.py with and without --components and verify_band_clock.py."""
from pathlib import Path
import sys
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import PatternFill, Font
from openpyxl.utils import get_column_letter

src=Path(sys.argv[1])
out=Path("docs/qa")
def load(name):
    d=pd.read_json(src/(name+".jsonl"),lines=True,dtype={"subject":str})
    d["subject"]=d.subject.str.zfill(6)
    d["delta_pw_ms"]=d.new_pw_ms-d.old_pw_ms
    d["delta_bw_ms"]=d.new_bw_ms-d.old_bw_ms
    d["abs_pct"]=100*d.delta_pw_ms.abs()/d.old_pw_ms
    d["old_coverage_pct"]=100*d.old_px/d.new_px
    d["new_coverage_pct"]=100
    return d

all_bands=load("bands")
full=all_bands[all_bands.bands==1].drop(columns=["bands","band","component"],errors="ignore")
parts=load("parts")
clock=pd.read_csv(src/"bandclock.txt",sep=" ",names=["subject","pixels"]+["S"+str(i) for i in range(8)],dtype={"subject":str})
clock["subject"]=clock.subject.str.zfill(6)
assert len(clock)==len(full)==22 and clock.subject.nunique()==22
assert (clock.iloc[:,2:].sum(axis=1)==clock.pixels).all()
assert not parts.duplicated(["subject","band","component"]).any()
for df in (full,parts):
    assert df.subject.nunique()==22 and df.old_px.sum()==1886 and df.new_px.sum()==5756
    assert (df.groupby("subject").new_px.sum().sort_index()==clock.set_index("subject").pixels.sort_index()).all()
    assert df[["new_pw_ms","old_pw_ms"]].notna().all().all()
    print(len(df),df.old_bw_ms.median(),df.new_bw_ms.median(),(df.abs_pct>20).sum(),
          (df.old_reliable&df.new_reliable).sum())

ref=pd.read_csv(out/"fiabilidad-ajustes.csv",dtype={"subject":str})
ref=ref[(ref.method=="CS")&(ref.roi=="full")]
check=full.merge(ref,on="subject",validate="one_to_one")
assert len(check)==22 and (check.new_pw_ms-check.pw_ms).abs().max()<1e-5
tables={"Cortical":full,"Franjas":parts,"Reloj":clock}
path=out/"barrido-t2.xlsx"
with pd.ExcelWriter(path,engine="openpyxl") as writer:
    for name,df in tables.items():
        df.to_csv(out/("barrido-"+name.lower()+".csv"),index=False,encoding="utf-8-sig")
        df.to_excel(writer,sheet_name=name,index=False)
        ws=writer.sheets[name]
        ws.freeze_panes="B2"
        ws.auto_filter.ref=ws.dimensions
        ws.row_dimensions[1].height=25
        for j,key in enumerate(df.columns,1):
            ws.column_dimensions[get_column_letter(j)].width=max(13,len(key)+5)
            h=ws.cell(1,j)
            h.fill=PatternFill("solid",fgColor="12565B" if key.startswith("new") else "173452")
            h.font=Font(color="FFFFFF",bold=True)
            for i in range(2,len(df)+2):
                cell=ws.cell(i,j)
                if isinstance(cell.value,float):
                    cell.number_format="0.000"
                if key=="abs_pct" and cell.value>20:
                    cell.fill=PatternFill("solid",fgColor="FFD4AA")
                if key.endswith("reliable") and cell.value:
                    cell.fill=PatternFill("solid",fgColor="90E4CF")
assert load_workbook(path,read_only=True)["Franjas"].max_row==len(parts)+1
