"""Compara el mismo ajuste de ROI con la imagen congelada y con Julia."""
import json, sys, time
from pathlib import Path
import numpy as np
import pandas as pd
from app.services.test_modelo_service import ajustar_tabla
from app.services.extraction_service import _extract_results, _build_plot_data

def table(path, mask, marrow):
    echoes=json.loads((path.parent/"metadata.json").read_text())["reconstruction"]["echoes"]
    arr=np.stack([np.load(path/"numpy/complex_alineadas"/(e["filename"]+"_"+path.name+"_complex.npy")) for e in echoes]).astype(float)
    arr*=50000/arr.max()
    bg=np.zeros_like(mask)
    bg[:20,:20]=True
    return pd.DataFrame({"TE":[1000*e["te_ms"] for e in echoes],
        "Promedio":arr[:,mask].mean(1),"Desviación Estándar":arr[:,mask].std(1),
        "Promedio Medula":arr[:,marrow].mean(1),"STD Medula":arr[:,marrow].std(1),
        "Promedio Ruido":arr[:,bg].mean(1),"STD Ruido":arr[:,bg].std(1)})

def bench():
    root=Path(sys.argv[1])
    masks=Path(sys.argv[2])
    mask=np.load(masks/"mask_cortical.npy").astype(bool)
    marrow=np.load(masks/"mask_marrow.npy").astype(bool)
    for path in sorted(root.glob("012528_ute_*/*")):
        if not (path/"numpy/complex_alineadas").exists():
            continue
        df=table(path,mask,marrow)
        for origin in (["fijo","roi_medula"] if path.name=="m2" else ["fijo"]):
            times=[]
            for _ in range(int(sys.argv[3])):
                start=time.perf_counter()
                an=ajustar_tabla(df,priors={"algoritmo":path.name,"origen_t2_bm":origin},silencioso=True)
                times.append(time.perf_counter()-start)
            result=_extract_results(an,len(df))
            plot=_build_plot_data(an,path.name)
            result.model_dump_json()
            plot.model_dump_json()
            info={k:{x:v.get(x) for x in ("T2","T2_bw","T2_pw","T2_bm","S0","RSS","RMSE","R2","fiable","pool_podado","recomendado")} for k,v in an.resultados_modelos.items()}
            print(json.dumps(dict(id=path.parent.name+"_"+path.name+"_"+origin,times=times,models=info, reliable=result.fiable, selected=result.modelo_recomendado, pruned=result.pool_podado),default=float),flush=True)

if __name__=="__main__":
    bench()
