"""Extract phase in exactly the space and pixel order of the analysis ROIs."""
import numpy as np
from t2_julia import evaluate
from app.services.sector_maps import matched_field, sources


def fit_analysis(request, folder, extractor):
    e = request.engine
    if request.tipo_tejido != "cortical" or request.modo_bandas_t2 != "libre":
        raise ValueError("El motor complejo requiere cortical y banda libre")
    cort, med = extractor.analysis_masks
    if med is None or not med.any() or not cort.any() or np.any(cort & med):
        raise ValueError("Se necesitan dos ROI no vacías y disjuntas de cortical y médula")
    if folder.name not in ("complex","complex_alineadas"):
        raise ValueError("Se requieren archivos numpy complejos")
    directory = folder.with_name("complex_fase_alineadas") if folder.name=="complex_alineadas" else folder
    echoes = sorted((item["te"],directory/item["nombre"]) for item in extractor.imagenes_info
                    if item["te"] is not None)
    te = [float(t) for t,_ in echoes]
    if len(te)!=len(extractor.imagenes_info) or len(te)<8 or len(te)!=len(set(te)):
        raise ValueError("Se requieren ocho o más TE únicos y reconocidos")
    samples = []
    for _, path in echoes:
        if not path.is_file():
            raise ValueError("Falta el complejo correspondiente a un eco de la ROI")
        z = np.load(path,allow_pickle=False)
        if not np.iscomplexobj(z) or z.shape!=cort.shape or not np.isfinite(z[cort|med]).all():
            raise ValueError("Fase o dimensiones incompatibles con la ROI")
        samples.append(z)
    stack=np.stack(samples)
    wf=None
    df=None
    if e.use_fieldmap:
        wf,df=resolve_field(folder,echoes,extractor,e,stack)

    def samples_for(mask):
        data=stack[:,mask].T
        return np.column_stack([data.real,data.imag]).tolist()

    result=evaluate("unified",engine=e.model_dump(),**e.settings(),te=te,hz=request.delta_f_hz,
        free=[request.t2_libre_suelo_us,request.t2_libre_techo_us],
        pixel_complex=samples_for(cort),marrow_complex=samples_for(med),
        pixel_b0_hz=df[cort].tolist() if wf else None,marrow_b0_hz=df[med].tolist() if wf else None)
    return dict(result,source=wf or directory.name,te=te)



def anchor_signal(request, folder, extractor):
    """Only use matched phase, never magnitude converted to complex."""
    from app.schemas.engine import Engine
    if (request.modo_bandas_t2=="libre" and not request.congelar_ancla_medida) or request.origen_t2_bm != "roi_medula" or folder.name not in ("complex", "complex_alineadas"):
        return None
    _, med = getattr(extractor, "analysis_masks", (None,None))
    if med is None or not med.any():
        return None
    e = getattr(request, "engine", None) or Engine()
    directory = folder.with_name("complex_fase_alineadas") if folder.name=="complex_alineadas" else folder
    echoes = sorted((item["te"],directory/item["nombre"]) for item in extractor.imagenes_info if item["te"] is not None)
    te = [float(t) for t,_ in echoes]
    if len(te)<8 or len(set(te))!=len(te) or len(te)!=len(extractor.imagenes_info):
        return None
    rows = []
    for _, path in echoes:
        if not path.is_file():
            return None
        z = np.load(path,allow_pickle=False)
        if not np.iscomplexobj(z) or z.shape!=med.shape or not np.isfinite(z[med]).all():
            return None
        rows.append(z[med])
    samples=np.stack(rows)
    if e.use_fieldmap:
        _,df=resolve_field(folder,echoes,extractor,e)
        field=df[med]
        samples=samples*np.exp(-2j*np.pi*np.outer(np.subtract(te,te[0]),field-np.median(field))/1e6)
    y=(samples*np.exp(-1j*np.angle(samples[0]))).mean(axis=1)
    if not np.max(abs(y))>0:
        return None
    return dict(use_fieldmap=e.use_fieldmap,field_reference=float(np.median(field)) if e.use_fieldmap else 0.,te=te,re=y.real.tolist(),im=y.imag.tolist(),engine=e.model_dump(),
                phase_sign=e.phase_sign,b0_span_hz=e.b0_span_hz,
                free=[request.t2_libre_suelo_us,request.t2_libre_techo_us])


def resolve_field(folder,echoes,extractor,engine,stack=None):
    """Use a matching WF map or compute one from this series and this ROI union."""
    if folder.name!="complex_alineadas":
        raise ValueError("B₀ requiere ecos complejos alineados")
    cort,med=extractor.analysis_masks
    support=getattr(extractor,"field_support",cort)
    mask=support|med
    candidates=[]
    for seg,base,_ in sources():
        if base!=folder:
            continue
        a,b=[np.load(seg/f"mask_{k}.npy",allow_pickle=False).astype(bool) for k in ("cortical","marrow")]
        if a.shape!=mask.shape or b.shape!=mask.shape or (support & ~a).any() or (med & ~b).any():
            continue
        try:
            candidates.append(matched_field(seg,echoes,mask))
        except ValueError:
            continue
    if candidates:
        return max(candidates,key=lambda item:item[0])
    if stack is None:
        stack=np.stack([np.load(p,allow_pickle=False) for _,p in echoes])
    if stack.shape[1:]!=mask.shape or not np.iscomplexobj(stack) or not np.isfinite(stack[:,mask]).all():
        raise ValueError("B₀ requiere señal compleja válida en todas las ROI")
    from app.services.series_field import field_for_analysis
    prepared=field_for_analysis(folder,echoes,engine.tesla,stack,mask)
    if prepared is not None:
        return prepared
    return cached_field(echoes,engine.tesla,stack,mask)


def cached_field(echoes,tesla,stack,mask,*,series=False,on_compute=None):
    import base64,hashlib,json,os,tempfile
    from pathlib import Path
    import httpx
    from app.core.config import ANALYSIS_DIR
    raw=np.asarray(stack[:,mask],dtype="<c8").tobytes()
    spec=dict(height=mask.shape[0],width=mask.shape[1],tesla=float(tesla),
              te=[float(t) for t,_ in echoes],indices=np.flatnonzero(mask).tolist())
    key=hashlib.sha256(json.dumps(["hmrgc-julia-v1",spec,[str(p) for _,p in echoes]]).encode()+raw).hexdigest()
    directory=Path(ANALYSIS_DIR)/("b0_series" if series else "b0_roi")
    directory.mkdir(exist_ok=True,parents=True)
    path=directory/(key+".npy")
    try:
        values=np.load(path,allow_pickle=False)
        if values.shape!=(len(spec["indices"]),) or values.dtype.kind!="f" or not np.isfinite(values).all():
            raise ValueError
        if series:
            record=json.loads(path.with_suffix(".json").read_text())
            if record["key"]!=key or record["checksum"]!=hashlib.sha256(values.tobytes()).hexdigest():
                raise ValueError
    except (OSError,ValueError,EOFError,KeyError,TypeError,AttributeError):
        if on_compute:
            on_compute()
        endpoint=os.getenv("MAPAS_T2_URL","http://mapas-t2-api:8003/api/v1").rstrip("/")
        try:
            response=httpx.post(endpoint+"/wf-roi-field",json=dict(spec,samples=base64.b64encode(raw).decode()),timeout=240)
            response.raise_for_status()
            values=np.asarray(response.json()["hz"],float)
        except (httpx.HTTPError,ValueError,KeyError) as exc:
            raise ValueError("No se pudo calcular B₀ en Mapas T2 para las ROI de esta serie. Comprueba el servicio y la señal compleja.") from exc
        if values.shape!=(len(spec["indices"]),) or not np.isfinite(values).all():
            raise ValueError("Mapa B₀ incompleto para estas ROI")
        with tempfile.NamedTemporaryFile(dir=directory,delete=False) as tmp:
            np.save(tmp,values)
        os.replace(tmp.name,path)
        if series:
            with tempfile.NamedTemporaryFile(dir=directory,delete=False,mode="w") as tmp:
                json.dump(dict(key=key,checksum=hashlib.sha256(values.tobytes()).hexdigest(),
                               files=[str(p) for _,p in echoes],engine="hmrGC Julia CPU",**spec),tmp)
            os.replace(tmp.name,path.with_suffix(".json"))
    df=np.full(mask.shape,np.nan)
    df[mask]=values
    return ("hmrGC serie · " if series else "hmrGC ROI · ")+key[:16],df
