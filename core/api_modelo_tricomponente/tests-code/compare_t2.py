"""Uso: python compare_t2.py scipy.log julia.log > comparacion.csv"""
import csv
import json
from pathlib import Path
import sys


def rows(path):
    cases = {}
    for line in Path(path).read_text(encoding="utf8").splitlines():
        if line.startswith("{"):
            case = json.loads(line)
            key = case["id"]
            if key in cases:
                raise ValueError(f"Duplicado {key}")
            cases[key] = case
    return cases


def compare(before, after):
    if not before or before.keys() != after.keys():
        raise ValueError("Los lotes deben contener los mismos casos")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["caso", "scipy_ms", "julia_ms", "modelo_igual", "poda_igual",
                     "fiabilidad_igual", "fiable_julia", "delta_abs_mono_us",
                     "delta_abs_mono_mle_us", "delta_abs_rmse_tri", "delta_abs_rmse_tri_mle"])
    for name, old in before.items():
        new = after[name]

        def delta(model, key):
            return abs(old["models"][model][key] - new["models"][model][key])

        writer.writerow([name, *(round(x["times"][-1]*1000, 4) for x in (old,new)),
                         *(old[k] == new[k] for k in ("selected","pruned","reliable")),
                         new["reliable"], delta("Mono","T2"), delta("MLE-Mono","T2"),
                         delta("3-Comp-CS","RMSE"), delta("MLE-3-Comp-CS","RMSE")])


if __name__ == "__main__":
    compare(rows(sys.argv[1]), rows(sys.argv[2]))
