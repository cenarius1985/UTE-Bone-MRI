"""Read-only paired evaluation. Pipe ajustes.csv to stdin for corrected records."""
import contextlib
import csv
import io
import json
from pathlib import Path
import sys

import numpy as np
from app.services import test_modelo_service as svc, extraction_service as ex
from app.services.parse_service import parse_service
from app.services.recalc_service import df_desde_doc
from benchmark_t2 import table
import simulador_t2 as sim


def compare(df, group, index, priors, tissue=None, truth=None):
    pair = {}
    for mode in ("0", "1"):
        with contextlib.redirect_stdout(io.StringIO()):
            kwargs = {} if tissue is None else {"tipo_tejido": tissue}
            an = svc.ajustar_tabla(df.copy(), priors=dict({"modo_bandas_t2": "contiguas"}, **priors, media_roi=mode == "1"), silencioso=True, **kwargs)
            r = ex._extract_results(an, len(df))
        fit = an.resultados_modelos.get("MLE-3-Comp-CS") or {}
        pair[mode] = dict(pw=r.t2_pw_us, sd=fit.get("T2_pw_std"),
                          roi=fit.get("noise_model") == "roi_mean", ok=r.fiable,
                          bounds=r.params_en_tope, pruned=r.pool_podado,
                          selected=r.modelo_recomendado, reasons=r.motivos_fiabilidad,
                          converged=r.converged, method=fit.get("std_method"))
    print(json.dumps(dict(group=group, index=index, truth=truth, **pair),
                     default=float, allow_nan=False), flush=True)


def replay():
    curves = {}
    for i, row in enumerate(csv.DictReader(sys.stdin), 1):
        doc = parse_service.get_analysis_by_analysis_id(row["id"])
        te = doc["datos_te_us"]
        if len(te) != 16 or te[1] not in (50, 60):
            raise ValueError("Unexpected echo protocol")
        te[1] = 60
        curve = tuple(doc["datos_promedio_tejido"])
        key = curves.setdefault(curve, len(curves))
        config = dict(doc.get("priors_usados") or {}, algoritmo=doc["algoritmo"].lower())
        compare(df_desde_doc(doc), "real", [i, key], config, doc["tipo_tejido"])


def recon(root, masks):
    cortex = np.load(masks / "mask_cortical.npy").astype(bool)
    marrow = np.load(masks / "mask_marrow.npy").astype(bool)
    for path in sorted(root.glob("012528_ute_*/*")):
        if (path / "numpy/complex_alineadas").exists():
            df = table(path, cortex, marrow)
            compare(df, "recon", path.parent.name[11:] + "_" + path.name,
                    dict(algoritmo=path.name, origen_t2_bm="roi_medula",
                         congelar_ancla_medida=False, sigma_prior_bm_relativa=.1))


def simulate(n):
    te = np.array([30,60,100,200,500,600,800,1000,2500,4000,8000,10000,12200,16000,20000,25000])
    for seed in range(n):
        for case, count in [("S1_tricomponente_sano", 1), ("S1_tricomponente_sano", 16),
                            ("S4_snr_bajo", 16), ("P2_serie_plana", 1)]:
            series = [sim.generar_serie(case, semilla=1000+seed*100+j, te_us=te, con_medula=True)
                      for j in range(count)]
            df, truth = series[0]
            for field in ("Promedio", "Promedio Medula"):
                df[field] = np.mean([x[field] for x, _ in series], axis=0)
            compare(df, case[:2]+"-"+str(count), seed, dict(origen_t2_bm="roi_medula",
                    congelar_ancla_medida=False, sigma_prior_bm_relativa=.1), truth=truth.get("T2_pw"))


if __name__ == "__main__":
    if sys.argv[1] == "real":
        replay()
    elif sys.argv[1] == "recon":
        recon(Path(sys.argv[2]), Path(sys.argv[3]))
    elif sys.argv[1] == "sim":
        simulate(int(sys.argv[2]))
    else:
        raise ValueError("Expected real, recon ROOT MASKS or sim N")
