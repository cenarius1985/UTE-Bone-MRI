"""Compara amplitudes y curvas de magnitud por nombre de adquisición."""
import json
import sys
from pathlib import Path

import numpy as np


def compare(current, reference):
    def load_meta(root):
        return json.loads((root / "metadata.json").read_text(encoding="utf8"))

    meta = load_meta(current)
    baseline = load_meta(reference)
    params = baseline.get("parametros_usados", {})
    for field in ("im_size", "tv_scale", "cs_max_iter", "tikhonov_param", "sense_max_iter", "hann_width"):
        assert params[field] == meta["parametros_usados"][field], field
    shared = set(meta["algorithms_completed"]).intersection(baseline["algorithms_completed"])
    assert shared, "No hay métodos en común"
    for method in sorted(shared):
        def magnitudes(root):
            directory = root / method / "numpy" / "complex"
            return np.stack([np.abs(np.load(directory / f"{e['filename']}_{method}_complex.npy").squeeze())
                             for e in meta["reconstruction"]["echoes"]]).astype(float)
        a, b = magnitudes(current), magnitudes(reference)
        assert a.shape == b.shape
        corr = [np.corrcoef(x.ravel(), y.ravel())[0, 1] for x, y in zip(a, b)]
        ratio = np.linalg.norm(a, axis=(1, 2)) / np.linalg.norm(b, axis=(1, 2))
        drift = np.max(abs(ratio / ratio[0] - 1))
        print(method, "min correlation", min(corr), "norm ratio", ratio.min(), ratio.max(),
              "max normalized drift", drift)


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
