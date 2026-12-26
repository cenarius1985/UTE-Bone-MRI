"""Queue alignment after reconstruction without invalidating a completed acquisition."""
import json
import logging
import os
from pathlib import Path
from urllib.request import Request, urlopen


def queue_alignment(output_path, algorithms):
    root=Path(output_path)
    api=os.environ.get("ALIGN_SERVICE_URL","http://tricomponent-api:8002/api/v1")
    jobs={}
    for algorithm in algorithms:
        if len(list((root/algorithm/"png/magnitude").glob("*.png")))<2:
            continue
        payload=dict(date=root.parent.name,folder=root.name,algorithm=algorithm,image_type="magnitude",force=False)
        try:
            req=Request(api+"/align",data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
            with urlopen(req,timeout=15) as response:
                jobs[algorithm]=json.load(response)
        except (OSError,ValueError) as exc:
            jobs[algorithm]={"error":str(exc)}
            logging.warning("No se pudo iniciar la alineación de %s: %s",algorithm,exc)
        # The field worker verifies alignment under the shared lock before
        # reading phase. Absence of a usable field cannot invalidate a recon.
        if len(list((root/algorithm/"numpy/complex").glob("*.npy")))>=8:
            try:
                field=dict(date=root.parent.name,folder=root.name,algorithm=algorithm,
                           tesla=float(os.environ.get("B0_TESLA","0.55")))
                req=Request(api+"/b0/prepare",data=json.dumps(field).encode(),headers={"Content-Type":"application/json"})
                with urlopen(req,timeout=15) as response:
                    jobs[algorithm]["b0"]=json.load(response)
            except (OSError,ValueError) as exc:
                jobs[algorithm]["b0"]={"error":str(exc)}
                logging.warning("No se pudo iniciar B₀ de %s: %s",algorithm,exc)
    return jobs
