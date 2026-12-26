"""Read-only replay of corrected cortical ROI. Never call persistence methods."""
import csv,json,sys,contextlib,io
from app.services.parse_service import parse_service
from app.services import test_modelo_service as svc,extraction_service as ex
from app.services.recalc_service import df_desde_doc
for i,row in enumerate(csv.DictReader(sys.stdin)):
    doc=parse_service.get_analysis_by_analysis_id(row["id"])
    if not doc:
        raise ValueError("Missing analysis")
    ts=doc["datos_te_us"]
    assert len(ts)==16 and ts[1] in [50,60]
    doc["datos_te_us"]=[60 if t==50 else t for t in ts]
    config=dict(doc.get("priors_usados") or {})
    config["algoritmo"]=doc["algoritmo"].lower()
    with contextlib.redirect_stdout(io.StringIO()):
        an=svc.ajustar_tabla(df_desde_doc(doc),tipo_tejido=doc["tipo_tejido"],priors=config,silencioso=True)
        r=ex._extract_results(an,n_imagenes=1)
    delta=[abs(float(row["t2_"+name+"_us_corregido60"])-getattr(r,"t2_"+name+"_us"))
           for name in ("bw","pw","bm") if row["t2_"+name+"_us_corregido60"] and getattr(r,"t2_"+name+"_us") is not None]
    print(json.dumps(dict(index=i+1,previous=row["fiable_corregido60"],reliable=r.fiable,
        max_delta_us=max(delta,default=None),converged=r.converged,limits=bool(r.params_en_tope),
        reasons=r.motivos_fiabilidad)),flush=True)
