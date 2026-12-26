"""Generar informe autónomo de resultados pareados sin identificadores de paciente."""
import csv
import json
import sys
from pathlib import Path
import numpy as np

grid,dest=map(Path,sys.argv[1:])
dest.mkdir(exist_ok=True,parents=True)
stats=json.loads((grid/"stats.json").read_text())
rows=list(csv.DictReader((grid/"results.csv").open()))
b=np.load(grid/"m2_12.npy").reshape(12,-1).astype(complex)
def curve(x):
    return np.linalg.norm(x,axis=1)/np.linalg.norm(x[0])
for row in rows:
    m,r=row["method"],int(row["rank"])
    x=np.load(grid/f"{m}_{r}.npy").reshape(12,-1).astype(complex)
    v=np.load(grid/f"{m}_basis.npy")[:,:r]
    p=v@v.conj().T
    row["global_solver_error"]=np.linalg.norm(x-p@b)/np.linalg.norm(x)
    row["magnitude_only_curve_max"]=max(abs(curve(p@abs(b))-curve(b)))
    for j,s in enumerate(stats["results"][f"{m}_{r}"]["times"]):
        row[f"time_{j+1}_ms"]=s*1000
    for key,value in list(row.items()):
        if key!="method":
            row[key]=float(value)
    for t,a in zip([k for k in row if k.startswith("te_")],curve(x)):
        row["global_"+t]=a
assert len(rows)==37 and min(r["paired"] for r in rows)==240
with (dest/"barrido.csv").open("w",newline="") as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
template=Path(__file__).with_name("rank_report.html").read_text(encoding="utf8")
(dest/"informe.html").write_text(template.replace("/*DATA*/",json.dumps(rows,allow_nan=False)),encoding="utf8")
