"""Barrido reproducible. Pasar directorio Twix extraído, referencia CUDA y destino nuevo."""
import json
from pathlib import Path
import subprocess
import sys
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "radial-reconstruction"))
from src.coordinador import adc_nodes, _export, validate_series, parse_te_ms
from src.parametros import parametros_efectivos


def sweep(raw, baseline, out):
    out.mkdir(parents=True, exist_ok=False)
    meta = json.loads((baseline/"metadata.json").read_text())
    params = parametros_efectivos(dict(meta["parametros_usados"], engine="mrireco"))
    files = sorted(raw.glob("*_kspace_data_Python.npy"),key=lambda f: parse_te_ms(f.name))
    tes = [parse_te_ms(f.name) for f in files]
    validate_series(tes, ["fisher"], params)
    points, channels, spokes = np.load(files[0],mmap_mode="r").shape
    nodes = adc_nodes(raw/"ktraj_data.npz",points,spokes)
    np.save(out/"traj.npy",nodes.astype("float32"))
    cs = np.stack([np.load(baseline/"cs/numpy/complex"/(f.stem+"_cs_complex.npy")) for f in files])
    np.save(out/"cs.npy",abs(cs))
    request = dict(dir=str(out),params=dict(params,density="pipe"),tes=tes,channels=channels,
                   files=list(map(str,files)),methods=["m2","uniform","weighted","fisher"])
    (out/"request.json").write_text(json.dumps(request))
    subprocess.run(["julia",f"--project={root}/julia",str(root/"tests-code/sweep.jl"),
                    str(out/"request.json")],check=True)


def export(grid, baseline, dest):
    meta = json.loads((baseline/"metadata.json").read_text())
    q = json.loads((grid/"request.json").read_text())
    stats = json.loads((grid/"stats.json").read_text())
    start = datetime.now(ZoneInfo("America/Santiago"))
    for rank in range(13):
        methods = ["uniform","weighted","fisher"] if rank else ["m2"]
        name = f"ute_rank_{rank:02d}" if rank else "ute_m2"
        key = Path(start.strftime("%Y-%m-%d")) / (start.strftime("%H%M%S_")+name)
        folder = dest/key
        folder.mkdir(parents=True)
        params = parametros_efectivos(dict(meta["parametros_usados"], engine="mrireco", subspace_rank=rank or 12))
        arrays, info = {}, {}
        for m in methods:
            tag = f"{m}_{rank or 12}"
            arrays[m] = np.load(grid/(tag+".npy"))
            entry = stats["results"][tag]
            secs = float(np.median(entry["times"]))
            info[m] = dict(entry, method=m.upper(), seconds=secs/12, solve_seconds=secs,
                           processing_time_s=secs/12, registered=True, scale=1,
                           reduced_rank=0<rank<12, toeplitz=True, tikhonov_param=params["tikhonov_param"])
        rows = []
        for j, f in enumerate(q["files"]):
            echo = {k:stats[k] for k in ("device","operator","channels","samples")}
            echo.update(info=info, phase_rad=stats["phases"][j], ecc_shift_px=stats["shifts"][j])
            rows.append(dict(filename=Path(f).stem,date=start.isoformat(),
                             recons=dict(metadata=echo,**{m:x[j] for m,x in arrays.items()})))
        reco = _export(rows,str(folder),params,methods)
        for m in methods:
            for fmt,types,ext in [("png",["magnitude","phase","real"],"png"),
                    ("numpy",["complex","magnitude","phase","real","imaginary"],"npy"),
                    ("dcm",["magnitude","phase","real"],"dcm")]:
                for kind in types:
                    assert len(list((folder/m/fmt/kind).glob("*."+ext)))==12
        payload = dict(job_id=str(uuid.uuid4()),job_name=name,input_path=meta["input_path"],
            output_path=str(Path("/results")/key),algorithms_requested=methods,algorithms_completed=methods,
            reconstruction_type="radial",status="done",progress=100,created_at=start.isoformat(),
            started_at=start.isoformat(),finished_at=datetime.now(start.tzinfo).isoformat(),error_msg=None,
            rawdata_source="Julia VD/VE",parametros_usados=params,reconstruction=reco,
            channel_ids=meta.get("channel_ids"),benchmark=dict(reference=baseline.name,
                common_prepare_seconds=stats["prep"],repetitions=5,cs_registration=baseline.name))
        (folder/"metadata.json").write_text(json.dumps(payload,allow_nan=False))


if __name__ == "__main__":
    {"sweep":sweep,"export":export}[sys.argv[1]](*[Path(x).resolve() for x in sys.argv[2:]])
