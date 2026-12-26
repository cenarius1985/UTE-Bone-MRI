"""Validación aislada. /app contiene la versión anterior, /repo/core la actual.
Entradas /radial y /masks de solo lectura. Se exportan sólo estadísticas sin nombres.
"""
from pathlib import Path
import csv
import importlib.util
import os
import re
import sys
from statistics import median
from time import perf_counter
from app.core import julia_worker as worker
from app.services import t2_pixel_service as maps

import json,numpy as np
root=Path('/radial')
def ident(d):
 raw=next((root/'data'/d.name.split('_',1)[-1]).rglob('*.dat'),None)
 if not raw:return
 with raw.open('rb') as f:key=re.search(rb'ParamString\."PatientName">\s*\{\s*"([^"]+)"',f.read(900000))
 if key:return b' '.join(key[1].lower().split())
ids={}
first={}
for d in sorted(root.glob('resultados/*/*_TIBIA-*/cs/numpy/complex_alineadas')):
 if len(list(d.glob('*.npy')))!=12:continue
 key=ident(d.parents[2])
 if key:
  code=ids.setdefault(key,'S%02d'%(len(ids)+1))
  first.setdefault(code,d)

cases=[]
for path in sorted(Path('/masks').rglob('mask_cortical.npy')):
    meta=json.loads((path.parent/'metadata.json').read_text())
    info=meta['input']
    study=root/'resultados'/info['date']/info['folder']
    series=study/info['algoritmo']
    folder=series/'numpy/complex_alineadas'
    if info['algoritmo']!='cs' or len(list(folder.glob('*.npy')))!=12:
        continue
    code=ids[ident(study)]
    assert info['image_type']=='magnitude'
    assert (series/'png/magnitude_alineadas'/Path(info['reference_png']).name).is_file()
    sig,te,_=maps._load_aligned_series(folder)
    assert len(te)==12 and (np.diff(te)>0).all() and te[0]==info['reference_te_us']
    sig,_=maps._escalar_a_cuentas(sig)
    masks=[np.load(path.parent/f'mask_{k}.npy').astype(bool) for k in ['cortical','marrow']]
    assert all(x.shape==sig.shape[:2] and x.any() for x in masks)
    assert not (masks[0]&masks[1]).any()
    assert [int(x.sum()) for x in masks]==[meta['areas_px'][k] for k in ['cortical','marrow']]
    valid,noise=maps._compute_valid_mask(sig,masks[0]|masks[1],5.)
    cases.append((code,meta['created_at'],masks,(sig,te,valid,noise)))
cases.sort(key=lambda c:c[:2],reverse=True)
assert len({c[0] for c in cases})==9
spec=importlib.util.spec_from_file_location("old_maps","/app/app/services/t2_pixel_service.py")
old=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=old
spec.loader.exec_module(old)
project=worker._PROJECT
# Control separado de la serie S06 del ensayo anterior, sin trasladar máscaras.
s06,te=maps._load_npy_series(first["S06"])
s06*=50000/s06.max()
strong=s06[:,:,0]>np.percentile(s06[:,:,0],90)
strong,noise=maps._compute_valid_mask(s06,strong,3.)
coords=np.where(strong)
idx=np.array([6530,6542,6547,6553])-1
subset=np.zeros_like(strong)
subset[coords[0][idx],coords[1][idx]]=True
results={}
for engine in ['prev','cpu','cuda']:
    worker.close()
    worker._PROJECT=Path('/app/julia') if engine=='prev' else project
    os.environ['JULIA_BACKEND']='cuda' if engine=='cuda' else 'cpu'
    fit=old.fit_pixels if engine=='prev' else maps.fit_pixels
    print(engine,flush=True)
    check=fit(s06,te,subset,noise,"mono-fat")
    print("S06 control",int(check["fiable_map"].sum()),check["T2_map"][subset],check["R2_map"][subset])
    for model in ('mono','mono-fat'):
        fit(*cases[0][3],model)
        for i,(_,_,masks,args) in enumerate(cases):
            times=[]
            for _ in range(1 if engine=='prev' else 5):
                start=perf_counter()
                result=fit(*args,model)
                times.append(1000*(perf_counter()-start))
            results[engine,i,model]=(result,median(times))
worker.close()
rows=[]
plots=[]
for i,(code,_,masks,args) in enumerate(cases):
    rev=1+sum(case[0]==code for case in cases[:i])
    for model in ('mono','mono-fat'):
        (before,_),(cpu,tc),(gpu,tg)=[results[e,i,model] for e in ['prev','cpu','cuda']]
        for field in ('T2_map','T2_std_map','R2_map','converged_map','fat_fraction_map'):
            np.testing.assert_equal(cpu[field],before[field])
        for field in ('converged_map','fiable_map','qc_flags'):
            np.testing.assert_equal(cpu[field],gpu[field])
        for field,tol in [('T2_map',.05),('T2_std_map',.05),('R2_map',1e-6),('fat_fraction_map',1e-6)]:
            if cpu[field] is not None:
                np.testing.assert_allclose(cpu[field],gpu[field],atol=tol,rtol=0,equal_nan=True)
        if rev==1:
            yy,xx=np.where(masks[0]|masks[1])
            def values(result,key):
                return [round(float(n),6) if np.isfinite(n) else None for n in result[key][yy,xx]]
            plots.append(dict(code=code,model=model,x=(xx-xx.min()).tolist(),y=(yy-yy.min()).tolist(),
                marrow=masks[1][yy,xx].tolist(),a=values(cpu,"T2_map"),b=values(gpu,"T2_map"),
                sd=values(cpu,"T2_std_map"),r=values(cpu,"R2_map"),flags=values(cpu,"qc_flags"),
                old=values(before,"fiable_map")))
        for roi,mask in zip(('cortical','medula'),masks):
            ok=mask & cpu['converged_map']
            t,u=cpu['T2_map'][ok],gpu['T2_map'][ok]
            assert len(t)
            flags=cpu['qc_flags'][ok]
            prior=before['fiable_map'][ok]
            now=cpu['fiable_map'][ok]
            assert not (now & ~prior).any()
            uncertain=(flags&2)>0
            assert not (now&uncertain).any()
            rows.append(dict(grupo=code,revision=rev,tejido=roi,modelo=model,
                pixeles=int(mask.sum()),validos=int((args[2]&mask).sum()),convergentes=len(t),
                mediana_cpu_us=float(np.median(t)),mediana_cuda_us=float(np.median(u)),
                diferencia_max_us=float(abs(t-u).max()),fiables_previo=int(prior.sum()),
                fiables_cpu=int(now.sum()),fiables_cuda=int(gpu['fiable_map'][ok].sum()),
                fiables_previos_con_incertidumbre=int((prior&uncertain).sum()),
                std_rel_mayor_50=int((cpu['T2_std_map'][ok]>.5*t).sum()),
                std_ausente=int((~np.isfinite(cpu['T2_std_map'][ok])).sum()),
                r2_bajo=int(((flags&4)>0).sum()),tope=int(((flags&1)>0).sum()),
                mediana_fiables_us=float(np.median(t[now])) if now.any() else '',
                cpu_par_ms=tc,cuda_par_ms=tg))
with open('/tmp/roi.csv','w',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=rows[0])
    writer.writeheader()
    writer.writerows(sorted(rows,key=lambda r:(r['grupo'],r['revision'],r['tejido'],r['modelo'])))
Path('/tmp/plots.json').write_text(json.dumps(plots,allow_nan=False))
print('OK',len(rows))
