"""Paired M2 with/without spectral phase reference. Run in reconstruction image."""
import json,sys,re,tempfile,uuid,time,traceback
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import numpy as np
sys.path.insert(0,"/workspace/radial-reconstruction")
from src.coordinador import adc_nodes,validate_series,parse_te_ms,_export
from src.reconstruccion import extract_twix,reconstruct_joint
from src.parametros import parametros_efectivos

root=Path("/results")
tz=ZoneInfo("America/Santiago")
study="paired_m2_v1"
def cases():
    subjects={}
    for f in sorted(Path("/maps").glob("*/*_TIBIA-*/seg_*/mask_cortical.npy")):
        subjects[f.parents[1].name.split("_")[1]]=f.parent
    assert len(subjects)==22
    for uid,p in sorted(subjects.items()):
        yield uid,p

def mixed(files,te,nc,params,cs,trajectories):
    with tempfile.TemporaryDirectory() as tmp:
        np.save(Path(tmp)/"cs.npy",np.abs(np.stack(cs)))
        from src.reconstruccion import _request
        meta=_request(dict(op="mixed_m2",dir=tmp,files=list(map(str,files)),
            channels=nc,trajectories=trajectories,params=dict(params,density="pipe")))
        return {"m2":np.load(Path(tmp)/"m2.npy")},meta


def trajectories_for(files,base,tmp):
    import hashlib
    source=json.loads((base/"metadata.json").read_text())["reconstruction"]["echoes"]
    lookup={e["filename"]:e for e in source}
    paths=[]
    info=[]
    for file in files:
        e=lookup[file.stem]
        ref=Path(e["trajectory_reference"])
        assert ref.is_relative_to("/data") and ".." not in ref.parts
        points,_,spokes=np.load(file,mmap_mode="r").shape
        assert points*spokes==e["samples"]
        target=Path(tmp)/(e["trajectory_sha256"]+".npy")
        if not target.exists():
            assert hashlib.sha256(ref.read_bytes()).hexdigest()==e["trajectory_sha256"]
            np.save(target,adc_nodes(ref,points,spokes).astype("float32"))
        paths.append(str(target))
        info.append({k:e[k] for k in ("samples","trajectory_reference","trajectory_sha256","trajectory_inferred")})
    return paths,info


def activate_mixed(tmp):
    from src import reconstruccion as rec
    import shutil
    root=shutil.copytree(rec.PROJECT,Path(tmp)/"julia")
    worker=root/"worker.jl"
    text=worker.read_text()
    assert "function run_request(q)" in text
    worker.write_text(text.replace("function run_request(q)",
        Path(__file__).with_name("paired_mixed.jl").read_text()+
        '\nfunction run_request(q)\n    q.op=="mixed_m2" && return mixed_m2(q)'))
    rec.PROJECT=root

def run(uid,seg):
    base=root/seg.parent.parent.name/seg.parent.name
    raw=Path("/data")/uid
    refs=sorted((base/"cs/numpy/complex_fase_alineadas").glob("*.npy"),key=lambda f:parse_te_ms(f.name))
    if seg.parent.name.startswith("051300"):
        refs=[f for f in refs if int(re.search(r"MID(\d+)",f.name)[1])<32]
    dat=[raw/(f.name.split("_kspace")[0]+".dat") for f in refs]
    te=[parse_te_ms(f.name) for f in refs]
    assert te==[int(re.search(r"_TE(\d+)_kspace",f.name)[1])/1000 for f in refs]
    done=set()
    for f in root.glob("*/*_"+uid+"/metadata.json"):
        d=json.loads(f.read_text())
        if (d.get("benchmark") or {}).get("study")==study and d.get("status")=="done":
            done.add(int(d["parametros_usados"]["joint_phase"]))
    if len(done)==2:return
    template=json.loads((root/"2026-12-25/012528_ute_m2/metadata.json").read_text())
    print("start",uid,len(te),flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        ids=extract_twix(dat,tmp,joint=True)
        files=[Path(tmp)/(f.stem+"_kspace_data_Python.npy") for f in dat]
        shapes={np.load(f,mmap_mode="r").shape for f in files}
        nc=len(ids)
        mixed_geometry=len(shapes)>1
        if mixed_geometry:
            trajectories,info=trajectories_for(files,base,tmp)
        else:
            points,nc,spokes=shapes.pop()
            nodes=adc_nodes(raw/"ktraj_data.npz",points,spokes)
            assert nodes.shape==(points*spokes,2),nodes.shape
        cs=[np.load(base/"cs/numpy/complex"/f.name) for f in refs]
        for phase in [1,0]:
            if phase in done:continue
            params=parametros_efectivos(dict(template["parametros_usados"],joint_phase=phase,joint_ecc=1))
            validate_series(te,["m2"],params)
            start=datetime.now(tz)
            if mixed_geometry:
                stacks,meta=mixed(files,te,nc,params,cs,trajectories)
            else:
                stacks,meta=reconstruct_joint(files,nodes,te,nc,params,["m2"],cs)
            images=stacks["m2"]
            assert images.shape==(len(te),256,256) and np.isfinite(images).all()
            print("solved",uid,phase,meta["device"],flush=True)
            rows=[]
            for j,f in enumerate(files):
                echo=dict(device=meta["device"],operator=meta["operator"],channels=nc,samples=meta["samples"],
                    info=meta["info"],phase_rad=meta["phases"][j],ecc_shift_px=meta["shifts"][j])
                if mixed_geometry:echo.update(info[j])
                rows.append(dict(filename=f.stem,date=start.isoformat(),recons=dict(metadata=echo,m2=images[j])))
            while True:
                now=datetime.now(tz)
                dest=root/now.strftime("%Y-%m-%d")/(now.strftime("%H%M%S_")+uid)
                if not dest.exists():break
                time.sleep(1)
            dest.mkdir(parents=True)
            reco=_export(rows,str(dest),params,["m2"])
            assert len(list((dest/"m2/numpy/complex_fase_alineadas").glob("*.npy")))==len(te)
            name="M2 "+("con corrección de fase" if phase else "sin corrección de fase")+" · "+base.name[:6]
            payload=dict(job_id=str(uuid.uuid4()),job_name=name,input_path=str(raw),output_path=str(dest),
                algorithms_requested=["m2"],algorithms_completed=["m2"],reconstruction_type="radial",
                status="done",progress=100,created_at=start.isoformat(),started_at=start.isoformat(),
                finished_at=datetime.now(tz).isoformat(),error_msg=None,rawdata_source="Julia VD/VE",
                parametros_usados=params,reconstruction=reco,channel_ids=ids,
                benchmark=dict(study=study,reference=base.name,date=base.parent.name,seg=seg.name,
                    phase_correction=bool(phase),subject=uid))
            if mixed_geometry:
                payload.update(quantitative_validated=False,warnings=["Trayectorias mixtas. Escala entre protocolos sin calibrar."])
            pending=dest/"metadata.pending"
            pending.write_text(json.dumps(payload,allow_nan=False))
            pending.replace(dest/"metadata.json")
            print("done",uid,phase,dest,flush=True)

if __name__=="__main__":
    project=tempfile.TemporaryDirectory()
    activate_mixed(project.name)
    for uid,p in cases():
        if len(sys.argv)>1 and uid not in sys.argv[1:]:continue
        try:run(uid,p)
        except Exception:
            traceback.print_exc()
            continue
