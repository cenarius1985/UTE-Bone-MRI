"""Read-only validation against the deployed clock geometry and stored cortical masks."""
import csv
from pathlib import Path
import numpy as np
import requests

def verify(base="http://localhost:5770/api/tricomponent/api/v1"):
    seen=set()
    for row in csv.DictReader(open("docs/qa/fiabilidad-ajustes.csv",encoding="utf-8-sig")):
        if row["method"]!="CS" or row["subject"] in seen:
            continue
        seen.add(row["subject"])
        folder=row["folder"]
        seg=row["seg"]
        maps=base+"/test/regional/mapas"
        r=requests.get(maps,params=dict(folder=folder),timeout=60)
        r.raise_for_status()
        assert any(m["id"]==seg and m["algorithm"]=="cs" and m["date"]==row["date"] for m in r.json())
        r=requests.get(f"{maps}/{seg}/preview",timeout=90)
        r.raise_for_status()
        sectors=r.json()["sectors"]
        assert len(sectors)==8 and all(sectors)
        root=Path("resultados/mapas_t2_analysis")/row["date"]/folder/seg
        mask=np.load(root/"mask_cortical.npy").astype(bool)
        pixels=[tuple(pt) for sector in sectors for pt in sector]
        assert len(pixels)==int(mask.sum()) and set(pixels)==set(zip(*np.where(mask)[::-1]))
        print(row["subject"],len(pixels),*[len(s) for s in sectors],flush=True)
    assert len(seen)==22

if __name__=="__main__":
    verify()
