"""Solo GET. Comparación local sin escribir análisis ni exportar identificadores."""
import csv
import json
import sys
from app.services import parse_service as p
from app.services.recalc_service import recalcular_analisis

fields = ["t2_bw_us","t2_pw_us","t2_bm_us","t2_medula_medido_us",
          "fraccion_bw","fraccion_pw","fraccion_bm","rmse","r2_ajuste",
          "fiable","modelo_recomendado","modelo_prior_medula","t2_bm_congelado",
          "estimador_tricomp","sigma_ancla_us","motor_ajuste"]
keys = ",".join(fields + ["paciente_id","algoritmo","tipo_tejido","datos_te_us",
    "datos_promedio_medula","datos_promedio_tejido","datos_std_ruido",
    "datos_promedio_ruido","priors_usados","origen_t2_bm","pool_podado","params_en_tope"])


def originals():
    with p.httpx.Client(timeout=60) as client:
        skip=0
        while True:
            response=client.get(p.PARSE_SERVER_URL+"/classes/"+p.PARSE_CLASS_ANALYSIS,
                headers=p._headers(),params=dict(limit=250,skip=skip,order="-createdAt,objectId",
                keys=keys,where=json.dumps({"recalculo_de":{"$exists":False}})))
            response.raise_for_status()
            page=response.json()["results"]
            if not page:
                break
            for d in page:
                if d.get("paciente_id") and d.get("tipo_tejido")=="cortical" and d.get("datos_te_us"):
                    yield d
            skip+=len(page)


def run(path):
    docs=list(originals())
    ids={s:f"S{i:02d}" for i,s in enumerate(sorted({d["paciente_id"] for d in docs}),1)}
    seen=set()
    with open(path,"w",newline="",encoding="utf8") as out:
        writer=None
        n=0
        for d in docs:
            subject=ids[d["paciente_id"]]
            algo=d["algoritmo"]
            origin=d["origen_t2_bm"]
            if algo=="rss" and not d.get("datos_promedio_ruido"):
                continue
            groups=[("principal",subject),("algoritmo",subject,algo),("origen",subject,origin)]
            if d.get("fiable"):
                groups.append(("fiable",subject))
            if origin=="roi_medula" and not d.get("t2_bm_congelado"):
                groups.append(("medida",subject))
            labels=[g[0] for g in groups if g not in seen]
            if not labels:
                continue
            seen.update(groups)
            n+=1
            if len(sys.argv)>2 and n not in set(map(int,sys.argv[2:])):
                continue
            row=dict(sujeto=subject,seleccion="|".join(labels),algoritmo=algo,
                     ecos=len(d["datos_te_us"]),origen=origin)
            new,warning=recalcular_analisis(d)
            assert not warning
            for k in ("datos_te_us","datos_promedio_tejido","datos_promedio_medula","datos_std_ruido"):
                assert d[k]==new[k], k
            cases=[("original",d),("julia" if new.get("motor_ajuste")=="Julia" else "anterior",new)]
            if len(sys.argv)==2 and origin=="roi_medula" and not new.get("t2_bm_congelado"):
                cfg=dict(d["priors_usados"],sigma_prior_bm_relativa=.1)
                trial,_=recalcular_analisis(d,priors=cfg)
                if trial.get("estimador_tricomp")=="MAP":
                    cases.append(("map",trial))
            for label,case in cases:
                values=dict(row,version=label,poda="|".join(case.get("pool_podado") or []),
                            topes="|".join(case.get("params_en_tope") or []))
                values.update({k:case.get(k) for k in fields})
                if writer is None:
                    writer=csv.DictWriter(out,fieldnames=list(values))
                    writer.writeheader()
                writer.writerow(values)
            out.flush()


if __name__=="__main__":
    run(sys.argv[1])
