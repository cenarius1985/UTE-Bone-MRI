using JSON3
include("fit.jl")
include("results.jl")
include("joint.jl")
include("quality.jl")
include("simulation.jl")
include("hierarchical.jl")
include("complex_fit.jl")
include("unified.jl")
include("regional.jl")

include("batch.jl")
function solve(q)
    if get(q,:op,"fit")=="batch_tri"
        if q.backend=="cuda" && !isdefined(Main,:bank_cuda)
            get(ENV,"T2_BATCH_CUDA","0")=="1" || error("CUDA deshabilitada para lotes")
            push!(LOAD_PATH,joinpath(@__DIR__,"..","numerics"))
            include("batch_cuda.jl")
        end
        return Base.invokelatest(batch_tri,q)
    end
    op=get(q,:op,"fit")
    op=="clock_geometry" && return clock_geometry(q.cort,q.med)
    op=="marrow_label" && return marrow_label(q)
    op=="unified" && return unified_roi(q)
    op=="regional" && return regional(q)
    op=="joint" && return joint_fit(q)
    op=="simulate" && return simulate(q)
    op=="noise" && return estimate_noise(q.mean,q.std,q.fixed)
    op=="decay" && return decay(Vector{Float64}(q.te),Vector{Float64}(q.y),q.sigma,q.threshold,q.hz)
    op=="compare" && return compare_ic(q)
    op=="ic" && return information(q.rss,q.n,q.k)
    op=="fit" || error("Operación de análisis desconocida")
    t=Vector{Float64}(q.te)
    y=Vector{Float64}(q.y)
    model=Symbol(q.model)
    n=length(t)
    n==length(y) && n>=3 && all(isfinite,y) && all(v->isfinite(v)&&v>=0,t) || error("Curva T2* inválida")
    model in (:mono,:bi,:tri) || error("Modelo desconocido")
    hz=Float64(q.hz)
    anchor=Float64(get(q,:anchor,0.))
    width=Float64(get(q,:width,0.))
    width>=0 && (width==0 || (model===:tri && q.mle && anchor>0 && 5 in q.slots)) ||
        error("Prior medular incompatible")
    initial=Curve(t,y,cispi.(2hz.*t./1e6),q.sigma,q.coils,model,q.mle,anchor,width)
    lo=Float64[b[1] for b in q.bounds]
    hi=Float64[b[2] for b in q.bounds]
    all(lo.<=hi) || error("Límites invertidos")
    slots=Int[i+1 for i in q.slots]
    template=Vector{Float64}(q.full)
    d=model===:mono ? 3 : model===:bi ? 4 : 6
    length(template)==d && length(slots)==length(lo) && allunique(slots) &&
        all(i->1<=i<=d,slots) || error("Parámetros libres incompatibles")
    all(isfinite,lo) && all(isfinite,hi) && q.sigma>0 && q.coils>=1 ||
        error("Escala de ruido o límites inválidos")
    valid=true
    function expand(x)
        length(x)==length(template) && return x
        # Mantener local el vector temporal. La Hessiana y el bootstrap
        # llaman a expand después de fijar la solución que se devuelve.
        local expanded=copy(template)
        expanded[slots]=x
        expanded
    end
    c=if get(q,:roi_mean,false) && model===:tri && q.mle && !isempty(q.starts) &&
            all(i->i in slots,1:5)
        roi_curve(initial,expand(Vector{Float64}(first(q.starts))),length(slots))
    else
        initial
    end
    f(x)=loss(c,expand(x))
    canonical=model===:tri && q.unbounded && (slots==1:6 || slots==1:5)
    pools=String[]
    if isempty(q.starts)
        # Dos poblaciones independientes para los mínimos agua/grasa.
        best=argmin(r->f(r.x),[global_fit(f,lo,hi,seed) for seed in (42,137)])
        x=best.x
        valid=best.ok
        if model===:bi
            # Probar el mínimo espejo también cuando los tiempos están acotados.
            alt=polish(f,x[[3,2,1,4]],lo,hi)
            if alt.ok && alt.val<f(x)
                x=alt.x
                valid=true
            end
        end
        if model===:tri
            canonical && canonical!(x,hz)
            x,pools=prune(f,x,lo,hi,n)
            if canonical
                canonical!(x,hz)
                if !isempty(pools)
                    masses=[x[1],(1-x[1])*x[3],(1-x[1])*(1-x[3])]
                    pools=["BW","PW","BM"][masses.<1e-6]
                end
            end
        end
    else
        factor=c.mle ? 1. : max(sum(abs2,y),eps())
        starts=[Vector{Float64}(s) for s in q.starts]
        if width>0
            # El LS sin regularización puede terminar en un extremo.
            # Evaluar también un inicio en el centro de la ROI independiente.
            center=copy(first(starts))
            center[findfirst(==(6),slots)]=anchor
            push!(starts,center)
        end
        candidates=[polish(v->f(v)/factor,s,lo,hi) for s in starts]
        converged=filter(r->r.ok,candidates)
        if isempty(converged) && c.mle
            # Si falla la búsqueda lineal, reiniciar con diferencias más
            # amplias para evitar cancelación. Exigir convergencia real.
            prev=argmin(r->r.val,candidates)
            retry=polish(f,prev.x,lo,hi;step=1e-5)
            if retry.ok && f(retry.x)<=f(prev.x)+eps(max(1.,abs(f(prev.x))))
                push!(converged,retry)
            end
        end
        valid=!isempty(converged)
        best=argmin(r->r.val,valid ? converged : candidates)
        x=best.x
        canonical && canonical!(x,hz)
    end
    all(isfinite,x) && isfinite(f(x)) || error("Ajuste no finito")
    p=expand(x)
    pred=predict(c,p)
    rss=sum(abs2,pred-y)
    total=sum(abs2,y.-mean(y))
    r2=total>0 ? 1-rss/total : 0.
    sd,method=model===:bi ? (nothing,"none") : uncertainty(c,x,expand,lo,hi,canonical,hz)
    ic=information(rss*q.scale^2,n,length(x))
    result=summary_fit(c,x,slots,p,lo,hi,sd,method,pred,rss,r2,ic,q.scale)
    if c.roi_sd>0
        result=merge(result,(;noise_model="roi_mean",roi_sd=c.roi_sd*q.scale))
    end
    result=quality(result,model,slots,p,sd,valid)
    (;x,pools,result)
end

if abspath(PROGRAM_FILE)==@__FILE__
    for line in eachline(stdin)
        try
            q=JSON3.read(line)
            result=solve(q)
            println("T2 ",JSON3.write(result))
        catch err
            showerror(stderr,err,catch_backtrace())
            println(stderr)
            println("T2 ",JSON3.write((;error=sprint(showerror,err))))
        end
        flush(stdout)
    end
end
