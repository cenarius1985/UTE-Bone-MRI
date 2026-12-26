"""Compara ambos modelos en la misma máscara real, sin modificar la serie."""
import time
import sys
from pathlib import Path

import numpy as np
from app.services.t2_pixel_service import _compute_valid_mask, fit_pixels

root = Path(sys.argv[1])
mask = np.load(sys.argv[2]).astype(bool)
files = sorted((root/"numpy/complex_alineadas").glob("*.npy"))
te = np.array([float(p.name.split("us_TE")[1].split("_")[0]) for p in files])
order = np.argsort(te)
signal = np.stack([np.abs(np.load(files[i])) for i in order], -1).astype(float)
signal *= 50000/signal.max()
valid, noise = _compute_valid_mask(signal,mask,3.)
for model in ("mono","mono-fat"):
    for _ in range(int(sys.argv[3])):
        start=time.perf_counter()
        maps=fit_pixels(signal,te[order],valid,noise,model)
        elapsed=time.perf_counter()-start
        print(model,elapsed,maps["n_fitted"],maps["n_failed"],maps["n_en_tope"],flush=True)
    np.savez("/tmp/"+model+".npz",seconds=elapsed,
             **{k:v for k,v in maps.items() if k.endswith("_map") and v is not None})
