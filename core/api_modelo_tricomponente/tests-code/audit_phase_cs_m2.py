"""Phase audit of matched echoes, from repository root. No resampling."""
from pathlib import Path
import csv,re
import numpy as np
root=Path("resultados/reconstruccion_radial/resultados")
def files(folder,kind):
    return {re.search("MID(.*)_kspace",p.name)[1]:p for p in (folder/"numpy"/kind).glob("*.npy")}

folders=[next(root.glob("*/073259*/cs")),root/'2026-12-25/012528_ute_m2/m2']
arrays=[files(folder,kind) for kind in ("complex","complex_fase_alineadas") for folder in folders]
keys=sorted(arrays[0],key=lambda k:int(k.split("_TE")[-1]))
assert len(keys)==12 and all(set(a)==set(keys) for a in arrays)
z=np.array([[np.load(f[k]).astype(complex) for k in keys] for f in arrays])
assert np.isfinite(z).all()
with open("docs/qa/fase-cs-m2.csv","w",newline="") as output:
    writer=csv.writer(output)
    writer.writerow(["region","TE_us","raw_cs_m2_deg","aligned_cs_m2_deg","cs_change_deg","m2_change_deg","relative_change_deg"])
    for k in ("cortical","marrow"):
        mask=np.load(next(Path('resultados/mapas_t2_analysis').glob(f'*/073259*/seg_*/mask_{k}.npy'))).astype(bool)
        v=z[:,:,mask]
        a,b,c,d=(v*np.exp(-1j*np.angle(v[:,0:1]))).mean(2)
        values=np.angle([a*b.conj(),c*d.conj(),c*a.conj(),d*b.conj(),c*d.conj()*a.conj()*b],deg=True)
        print(k, np.round(np.max(abs(values),axis=1),3))
        for i,key in enumerate(keys):
            writer.writerow([k,int(key.split("_TE")[-1]),*values[:,i]])
