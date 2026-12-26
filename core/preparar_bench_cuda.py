"""Envía datos sin identificadores al contenedor de ensayo, sólo en /tmp."""
import re
import subprocess
import sys
from pathlib import Path
import numpy as np

root=Path(sys.argv[1])
seen=set()
def send(name,values):
    subprocess.run(["docker","exec","-i",sys.argv[2],"bash","-c","cat >/tmp/"+name],
                   input=np.asarray(values,dtype="<f8").tobytes(),check=True)

def prepare(d,code):
    def te(p):
        return float(re.search(r"(\d+)us_TE",p.name)[1])
    paths=sorted(d.glob("*.npy"),key=te)
    y=np.stack([np.abs(np.load(p)) for p in paths],axis=-1).astype(float)
    y*=50000/y.max()
    z=y[:,:,0]
    bg=z[z<np.percentile(z,5)]
    noise=(np.std(bg) or 1.) if len(bg)>=10 else np.std(z)*.1
    # Estrato de señal alta, sin atribuir clase anatómica.
    mask=(z>np.percentile(z,90)) & (z>3*noise)
    send(code+"map",np.r_[len(paths),noise,list(map(te,paths)),y[mask].ravel()])
    send(code+"seg",np.r_[1,30,50,2,42,1,np.stack([z,np.ones_like(z)],-1).ravel()])
    print(code,mask.sum(),z.shape,flush=True)

for d in sorted(root.glob("resultados/*/*_TIBIA-*/cs/numpy/complex_alineadas")):
    if len(list(d.glob("*.npy")))!=12: continue
    folder=d.parents[2].name.split("_",1)[1]
    raw=next((root/"data"/folder).rglob("*.dat"),None)
    if not raw: continue
    with raw.open("rb") as f:
        key=re.search(rb'ParamString\."PatientName">\s*\{\s*"([^"]+)"',f.read(900000))
    if not key: continue
    identity=b" ".join(key[1].lower().split())
    if not identity or identity in seen: continue
    seen.add(identity)
    prepare(d,"S%02d"%len(seen))
for d in sorted(root.glob("resultados/*/*/m2/numpy/complex_alineadas"))[:1]:
    prepare(d,"M2")
