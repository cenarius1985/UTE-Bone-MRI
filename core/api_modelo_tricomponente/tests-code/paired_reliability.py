"""Apply the existing magnitude reliability gate as well as complex stability."""
from paired_history import *
import io,contextlib,pandas as pd
from app.services.test_modelo_service import ajustar_tabla
from app.services.extraction_service import _extract_results


def add_checks(summary,details):
    item=summary[0]
    base=Path('/results')/item["date"]/item["folder"]/item["algorithm"]
    ref=Path('/mapas_t2_analysis')
    seg=next(ref.glob("*/"+item["subject"]+"_"+item["acquisition"]+"/"+item["seg"]))
    paths=echoes(base,item["subject"])
    keys=sorted(paths,key=lambda k:int(re.search(r"_TE(\d+)$",k)[1]))
    te=list(map(int,item["te_us"].split("|")))
    assert [int(re.search(r"_TE(\d+)$",k)[1]) for k in keys]==te
    z=np.abs(np.stack([np.load(paths[k]) for k in keys])).astype(float)
    z*=50000/z.max()
    bg=z[:,:20,:20].reshape(len(z),-1)
    ids=np.asarray(details["clock"]["geometry"]["ids"])
    for r in summary:
        c,m=[region(np.load(seg/f"mask_{k}.npy"),r["roi"]!="circle")[0] for k in ("cortical","marrow")]
        if r["roi"]=="clock":
            c[c]=ids==int(r["sector"][1:])
        assert hashlib.sha256(c.tobytes()+m.tobytes()).hexdigest()==r["roi_hash"]
        df=pd.DataFrame({"TE":te,"Promedio":z[:,c].mean(1),"Desviación Estándar":z[:,c].std(1),
            "Promedio Medula":z[:,m].mean(1),"STD Medula":z[:,m].std(1),
            "Promedio Ruido":bg.mean(1),"STD Ruido":bg.std(1),"Num Pixeles Tejido":int(c.sum())})
        priors=dict(algoritmo=r["algorithm"],ajuste_conjunto=True,media_roi=True,
            modo_bandas_t2="libre",t2_libre_suelo_us=0.,t2_libre_techo_us=200000.,
            delta_f_hz=82.,origen_t2_bm="roi_medula",congelar_ancla_medida=False)
        with contextlib.redirect_stdout(io.StringIO()):
            fit=ajustar_tabla(df,priors=priors,silencioso=True)
            res=_extract_results(fit,len(z))
        r.update(magnitude_ok=res.fiable,fiable=bool(r["stable"] and res.fiable),
                 magnitude_pw_ms=res.t2_pw_us/1000 if res.t2_pw_us else None,
                 reasons=" | ".join(list(res.motivos_fiabilidad or [])+([] if r["stable"] else ["Revisar ajuste complejo"])))
    return summary


if __name__=="__main__":
    with closing(sqlite3.connect(Path(ANALYSIS_DIR)/"paired_m2.sqlite3",timeout=60)) as db:
        while True:
            entries=db.execute("SELECT subject,method,summary,details FROM comparisons WHERE study=? AND json_extract(summary,'$[0].fiable') IS NULL",(study,)).fetchall()
            for subject,method,summary,details in entries:
                rows=add_checks(json.loads(summary),json.loads(details))
                with db:
                    db.execute("UPDATE comparisons SET summary=? WHERE study=? AND subject=? AND method=?",
                        (json.dumps(rows,allow_nan=False),study,subject,method))
                print(subject,method,sum(r["fiable"] for r in rows),flush=True)
            if db.execute("SELECT count(*) FROM comparisons WHERE study=? AND json_extract(summary,'$[0].fiable') IS NOT NULL",(study,)).fetchone()[0]==66 or "--watch" not in sys.argv:
                break
            time.sleep(35)
