"""Datos montados en /radial, escritura temporal dentro del contenedor."""
from pathlib import Path
import json,numpy as np
import re,sys,os,contextlib,io,tempfile,time
sys.path.insert(0,str(Path(__file__).parent/'api_extraer_rawdata/science'))
import raw_julia as jr
import extraer_rawdata as py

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

import importlib.util,shutil,csv
spec=importlib.util.spec_from_file_location("gpu",jr.__file__)
cuda=importlib.util.module_from_spec(spec)
spec.loader.exec_module(cuda)

def measure(src,reader,mode,out):
    os.environ["RAWDATA_BACKEND"]=mode
    t=time.perf_counter()
    log=io.StringIO()
    with contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
        result=reader.extract_rawdata_batch(src.parent,out)
    elapsed=time.perf_counter()-t
    if len(result)!=1:
        raise RuntimeError(mode+" "+log.getvalue()[-150:])
    return Path(result[0]["output_file"]),elapsed,result[0].get("channel_ids")

modes=[("twixtools",jr),("cpu",jr),("cuda",cuda)]
with tempfile.TemporaryDirectory() as temp,open("/tmp/raw.csv","w",newline="") as log:
    writer=csv.writer(log)
    writer.writerow(["grupo","te_us","muestras_complejas","twixtools_s","cpu_s","cuda_s"])
    folder=Path(temp)
    src=folder/"input/echo.dat"
    src.parent.mkdir()
    warm=True
    for code in ["S01","S05","S09"]:
        series=selected[code][0]
        mid=lambda p:re.search(r"MID(\d+)",p.name)[1]
        files={mid(p):p for p in (root/"data"/series.parent.name.split("_",1)[1]).glob("*.dat")}
        echoes=sorted((int(re.search(r"TE(\d+)us",p.name)[1]),files[mid(p)]) for p in (series/"numpy/complex").glob("*.npy"))
        assert len(echoes)==12
        for te,file in echoes:
            shutil.copyfile(file,src)
            if warm:
                for mode,reader in modes:measure(src,reader,mode,folder/"warm")
                warm=False
            times=[]
            for mode,reader in modes:
                path,t,ids=measure(src,reader,mode,folder/mode)
                test=np.load(path,mmap_mode="r")
                if mode=="twixtools":
                    ref=test
                else:
                    assert test.shape==ref.shape and test.dtype==ref.dtype==np.complex64
                    assert np.array_equal(test.view("V8"),ref.view("V8"))
                    if mode=="cpu":order=ids
                    else:assert order==ids and len(order)==test.shape[1]
                times.append(round(t,6))
            writer.writerow([code,te,test.size,*times])
            log.flush()
            print(code,te,times,flush=True)
            del ref,test
print("OK")
