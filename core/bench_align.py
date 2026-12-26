from pathlib import Path
import csv
import importlib.util
import os
import re
import sys
from statistics import median
from time import perf_counter
import cv2
import alineacion_imagenes as align
import registro_julia as worker
from app.services.alignment_service import _sorted_pngs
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
    cases.append((code,meta['created_at'],series,path.parent))
selected={}
for code,_,series,maskdir in sorted(cases,reverse=True):
    selected.setdefault(code,(series,maskdir))
assert len(selected)==9
def load(code):
    series,md=selected[code]
    png=_sorted_pngs(series/'png/magnitude')
    npy=sorted((series/'numpy/complex').glob('*.npy'),key=lambda p:maps._extract_te_us(p.name))
    te=np.array([maps._extract_te_us(p.name) for p in png])
    assert len(te)==len(npy)==12 and (np.diff(te)>0).all()
    assert all(maps._extract_te_us(p.name)==t for p,t in zip(npy,te))
    imgs=[cv2.imread(str(p),-1) for p in png]
    z=[np.load(p) for p in npy]
    assert all(np.iscomplexobj(x) for x in z)
    masks=[np.load(md/f'mask_{r}.npy').astype(bool) for r in ['cortical','marrow']]
    return imgs,z,te,masks

def run(imgs,z):
    a=align.AlineadorImagenes()
    start=perf_counter()
    png,_=a.alinear_serie(imgs,False)
    reg=perf_counter()-start
    planes=[]
    for x,mat in zip(z,a.transformaciones):
        def warp(y):
            return a._aplicar_transformacion(y.astype(np.float32),mat[:2],"ECC")
        planes.append((warp(abs(x)),warp(x.real)+1j*warp(x.imag)))
    elapsed=perf_counter()-start
    shifts=np.array([t[:2,2] for t in a.transformaciones])
    valid=sum(not item.get("exitoso",True) for item in a.metricas_alineacion)
    return shifts,np.stack([x for x,c in planes],-1),np.stack([c for x,c in planes],-1),reg,elapsed,valid

def switch(backend):
    worker.close()
    os.environ["ALIGN_BACKEND"]=backend

def compare(code,ref,r,te,masks,mode):
    shift,mag,z,reg,elapsed,failed=r
    delta=np.max(np.abs(shift-ref[0]))
    assert failed==ref[5]==0
    assert np.array_equal(z[...,0],ref[2][...,0])
    params=[]
    for image in (ref[1],mag):
        data,_=maps._escalar_a_cuentas(image.astype(float))
        valid,sigma=maps._compute_valid_mask(data,masks[0]|masks[1],5.)
        params.append({name:maps.fit_pixels(data,te,valid,sigma,name) for name in ("mono","mono-fat")})
    for label,mask in zip(("cortical","medula"),masks):
        a,b=ref[2][mask],z[mask]
        ok=abs(a)>1e-5*np.max(abs(a))
        phase=abs(np.angle(b[ok].astype(complex)*a[ok].astype(complex).conj()))
        decay=lambda v:v[mask].astype(float).mean(axis=0)/v[mask][:,0].astype(float).mean()
        diff=np.max(abs(decay(mag)-decay(ref[1])))
        row=dict(grupo=code,motor=mode,tejido=label,registro_ms=round(1000*reg,3),
                 total_ms=round(1000*elapsed,3),delta_px=delta,
                 fase_max_rad=phase.max(),fase_p99_rad=np.quantile(phase,.99),
                 curva_max=diff)
        for name in params[0]:
            m,n=(p[name] for p in params)
            x,y=m["T2_map"][mask],n["T2_map"][mask]
            row[name+"_max_us"]=np.nanmax(abs(x-y))
            row[name+"_mediana_delta_us"]=abs(np.nanmedian(x)-np.nanmedian(y))
            row[name+"_convergencia"]=np.count_nonzero(np.isfinite(x)!=np.isfinite(y))
            row[name+"_fiable"]=np.count_nonzero(m["fiable_map"][mask]!=n["fiable_map"][mask])
        assert row["fase_max_rad"] < 1e-5 and row["curva_max"] < 1e-6
        for key in ("mono","mono-fat"):
            assert row[key+"_max_us"]<.05
            assert row[key+"_fiable"]==row[key+"_convergencia"]==0
        yield row

def main():
    records={}
    for mode in ["opencv","cpu","cuda"]:
        switch(mode)
        print(mode,flush=True)
        for code in sorted(selected):
            imgs,z,te,masks=load(code)
            if not records or code==min(selected):
                run(imgs,z)
            samples=[run(imgs,z) for _ in range(3)]
            r=sorted(samples,key=lambda s:s[4])[1]
            records[code,mode]=r
            print(code,mode,round(r[4],4),r[5],float(abs(r[0]-records[code,"opencv"][0]).max()),flush=True)
    worker.close()
    rows=[]
    for code in sorted(selected):
        _,_,te,masks=load(code)
        for mode in ["opencv","cpu","cuda"]:
            rows.extend(compare(code,records[code,"opencv"],records[code,mode],te,masks,mode))
        for k in range(3):
            np.testing.assert_array_equal(records[code,"cpu"][k],records[code,"cuda"][k])
    with open("/tmp/align.csv","w",newline="") as f:
        out=csv.DictWriter(f,fieldnames=rows[0]);out.writeheader();out.writerows(rows)
    print("OK")
if __name__=="__main__": main()
