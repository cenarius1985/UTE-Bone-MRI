"""Ensayo pareado del ajuste cortical y la medición independiente de médula."""
import csv
import sys
import time
from pathlib import Path

from benchmark_t2 import table, np, ajustar_tabla, _extract_results
import simulador_t2 as sim


def analyze(df, case, origin, algorithm, seed=None):
    priors = dict(origen_t2_bm="fijo" if origin=="fijo" else "roi_medula",
                  congelar_ancla_medida=origin=="congelada")
    priors["sigma_prior_bm_relativa"] = 0. if origin=="sin_prior" else 0.10
    if origin=="ampliada":
        priors["t2_bm_rango_fisiologico_us"] = [10000.,120000.]
    if algorithm:
        priors["algoritmo"] = algorithm
    start = time.perf_counter()
    an = ajustar_tabla(df, priors=priors, silencioso=True)
    elapsed = time.perf_counter()-start
    r = _extract_results(an,len(df))
    ls = an.resultados_modelos["3-Comp-CS"]
    return dict(estimador=r.estimador_tricomp,caso=case,modo=origin,semilla=seed,fiable=r.fiable,
                topes="|".join(r.params_en_tope),poda="|".join(r.pool_podado or []),
                monotona=ls.get("serie_monotona"),converge=r.converged,
                recomendado=r.modelo_recomendado,bw=r.t2_bw_us,pw=r.t2_pw_us,bm=r.t2_bm_us,
                ancla=r.t2_medula_medido_us,prior=r.modelo_prior_medula,
                rmse=ls["RMSE"],r2=ls["R2"],ms=elapsed*1000)


def run(root, masks, output):
    cortex = np.load(masks/"mask_cortical.npy").astype(bool)
    marrow = np.load(masks/"mask_marrow.npy").astype(bool)
    reference = table(root/"012528_ute_m2"/"m2",cortex,marrow)
    def profile(df):
        y = df["Promedio"].to_numpy()
        return y/y[0]
    with open(output,"w",newline="",encoding="utf8") as f:
        writer = None
        def record(row):
            nonlocal writer
            if writer is None:
                writer = csv.DictWriter(f,fieldnames=list(row))
                writer.writeheader()
            writer.writerow(row)
            f.flush()
        for path in sorted(root.glob("012528_ute_*/*")):
            if not (path/"numpy/complex_alineadas").exists():
                continue
            df = table(path,cortex,marrow)
            for mode in ("fijo","ventana","congelada","ampliada"):
                assert np.array_equal(reference["TE"], df["TE"])
                row = analyze(df,path.parent.name[11:]+"_"+path.name,mode,path.name)
                row["rmse_curva_m2"] = np.sqrt(np.mean((profile(df)-profile(reference))**2))
                record(row)
        for seed in range(100):
            df,_ = sim.generar_serie("S1_tricomponente_sano",semilla=seed,con_medula=True)
            for mode in ("ventana","sin_prior","congelada"):
                record(analyze(df,"S1",mode,None,seed))


def stress(output):
    """Prueba de sensibilidad con médula distinta a la de la ROI cortical."""
    with open(output,"w",newline="",encoding="utf8") as f:
        writer = None
        for seed in range(100,130):
            df,_ = sim.generar_serie("S1_tricomponente_sano",semilla=seed,con_medula=True)
            for t in (48000.,72000.):
                truth = dict(sim.VERDAD_CORTICAL, T2_bm=t)
                df["Promedio Medula"] = sim.medir(sim.senal_medula(truth),semilla=seed+1000)
                for mode in ("ventana","sin_prior","congelada"):
                    row = analyze(df,str(int(t)),mode,None,seed)
                    if writer is None:
                        writer = csv.DictWriter(f,fieldnames=list(row))
                        writer.writeheader()
                    writer.writerow(row)


if __name__ == "__main__" and sys.argv[1]=="stress":
    stress(sys.argv[2])
elif __name__ == "__main__":
    run(*map(Path,sys.argv[1:]))
