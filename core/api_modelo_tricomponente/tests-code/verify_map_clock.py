import sys, numpy as np, pandas as pd, json, sqlite3, subprocess
from pathlib import Path
base=Path(sys.argv[1]).resolve()
sys.dont_write_bytecode=True
sys.path.insert(0,str(base/'src'))
import analisis_mapas as am

with sqlite3.connect((base/'database/mapas_t2.sqlite3').resolve().as_uri()+'?mode=ro',uri=True) as db:
    session=pd.read_sql_query("select id_sujeto,carpeta_reconstruccion,x,y,en_cortical,en_medula from pixeles_sesion",db)
orientation=am.orientaciones(session)
pixels=am.alinear_orientacion(am.geometria(session),orientation)
cases=[]
geometries={}
for subject,g in session.groupby('id_sujeto'):
    code=g.carpeta_reconstruccion.iloc[0][:6]
    env=pixels[pixels.id_sujeto==subject]
    cortex=env[['x','y']].values.tolist()
    med=g[g.en_medula==1][['x','y']].values.tolist()
    cases.append(dict(c=cortex,m=med))
    geometries[code]=dict(c=cortex,m=med,ids=env.sector.tolist(),angle=float(orientation.loc[subject,'desfase_grados']))
print(len(cases),len(pixels))
script='''using JSON3,Statistics,LinearAlgebra
include("regional.jl")
for q in JSON3.read(read(stdin,String))
    println(JSON3.write(clock_geometry(q.c,q.m)))
end'''
proc=subprocess.run(["docker","run","--rm","-i","-v",str(Path(__file__).resolve().parents[1]/"julia")+":/bench:ro",
                     "-w","/bench","proyecto-informatico-mri-us-dockerizado-tricomponent-api",
                     "julia","--project=.","-e",script],
                    input=json.dumps(cases),text=True,capture_output=True)
if proc.returncode:raise RuntimeError(proc.stderr)
total=0
for g,line in zip(geometries.values(),proc.stdout.splitlines(),strict=True):
    j=json.loads(line)
    total+=sum(x!=y for x,y in zip(g['ids'],j['ids'],strict=True))
    assert j['offset']==g['angle'],(j['offset'],g['angle'])
print("Sectores discordantes",total)
assert total==0
