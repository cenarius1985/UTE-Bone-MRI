module Maps
include("api_mapas_t2/julia/kernel.jl")
include("api_mapas_t2/julia/gpu.jl")
end
module Seg
include("api_segmentacion/julia/kernel.jl")
include("api_segmentacion/julia/gpu.jl")
end
using CUDA, Statistics
@info "Equipo" CUDA.name(CUDA.device()) Threads.nthreads()
function timed(f,op,data,gpu)
    times=Float64[]
    local out
    for rep in 1:3
        t=@elapsed out=f(op,data;gpu)
        push!(times,t*1000)
    end
    out,median(times)
end
function compare_maps(code,op,m)
    a,c=timed(Maps.dispatch,op,m,false)
    b,g=timed(Maps.dispatch,op,m,true)
    valid=isfinite.(a[1,:]).&isfinite.(b[1,:])
    delta=abs.(a[1,valid]-b[1,valid])
    @assert all(isnan.(a).==isnan.(b))
    @assert all(a[4,valid].==b[4,valid])
    @assert maximum(delta)<0.05
    @assert maximum(abs.(a[3,valid]-b[3,valid]))<1e-8
    maxsd=maximum(abs.(a[2,valid]-b[2,valid])[isfinite.(a[2,valid])])
    @assert maxsd<0.05
    maxff=op=="mono-fat" ? maximum(abs.(a[5,valid]-b[5,valid])) : 0.
    println(join((code,op,c,g,sum(valid),sum(isnan.(a[1,:]).!=isnan.(b[1,:])),
        sum(a[4,valid].!=b[4,valid]),median(delta),quantile(delta,.99),maximum(delta),
        sum(delta.>1),maximum(abs.(a[3,valid]-b[3,valid])),maxsd,maxff),","))
    flush(stdout)
end
function compare_seg(code,s)
    for obj in 1:3, op in ("GWO","TSO","HBA","BES","HHO","CSA","WOA","SCSO")
        s[1]=obj
        a,c=timed(Seg.dispatch,op,s,false)
        b,g=timed(Seg.dispatch,op,s,true)
        @assert isequal(a,b)
        println(join((code,op,obj,c,g,sum(a.!=b),sum(a[end-65535:end].!=b[end-65535:end])),","))
        flush(stdout)
    end
    s[1]=1
end
function main()
    codes=sort([p[1:end-3] for p in readdir("/tmp") if occursin(r"^(S[0-9]+|M2)map$",p)])
    inputs=[(copy(reinterpret(Float64,read("/tmp/"*c*"map"))),copy(reinterpret(Float64,read("/tmp/"*c*"seg")))) for c in codes]
    @assert length(codes)>1
    m,s=inputs[1]
    testpi=[1.,.3,0.,1.,NaN,1.]
    @assert isequal(Maps.dispatch("pi",testpi),Maps.dispatch("pi",testpi;gpu=true))
    for gpu in (false,true)
        Maps.dispatch("mono",m;gpu)
        Maps.dispatch("mono-fat",m;gpu)
        Seg.dispatch("GWO",s;gpu)
    end
    @info "Preparado"
    if haskey(ENV,"BENCH_START_FILE")
        while !isfile(ENV["BENCH_START_FILE"])
            sleep(.2)
        end
    end
    for (code,(m,s)) in zip(codes,inputs)
        compare_maps(code,"mono",m)
        compare_maps(code,"mono-fat",m)
        compare_seg(code,s)
    end
    for gpu in (false,true)
        function pair(m,s,parallel)
            if parallel
                t=Threads.@spawn Maps.dispatch("mono-fat",m;gpu)
                b=Seg.dispatch("GWO",s;gpu)
                return fetch(t),b
            end
            Maps.dispatch("mono-fat",m;gpu),Seg.dispatch("GWO",s;gpu)
        end
        pair(m,s,true)
        pair(m,s,false)
        for parallel in (false,true)
            samples=Float64[]
            for rep in 1:3
                push!(samples,@elapsed [pair(x,y,parallel) for (x,y) in inputs])
            end
            println("BATCH,",gpu,",",parallel,",",median(samples))
        end
        function subjects()
            results=Vector{Any}(undef,length(inputs))
            @sync for i in 1:2:length(inputs)
                j=i+1
                a=Threads.@spawn pair(inputs[i]...,false)
                if j<=length(inputs)
                    results[j]=pair(inputs[j]...,false)
                end
                results[i]=fetch(a)
            end
            results
        end
        reference=[pair(x,y,false) for (x,y) in inputs]
        @assert isequal(reference,subjects())
        println("SUBJECTS,",gpu,",",median([@elapsed(subjects()) for _ in 1:3]))
        for (x,y) in inputs
            @assert isequal(pair(x,y,true),pair(x,y,false))
        end
    end
    println("OK")
end
main()
