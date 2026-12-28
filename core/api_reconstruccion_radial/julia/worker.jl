# Operadores adaptados de RESULTADOS-RECO-UTE, radial.jl e iterative.jl.
import MRIReco, CUDA, NFFT, NFFTTools, JSON3
using LinearAlgebra, NPZ, FFTW, Statistics
include("iterative.jl")
include("twix.jl")
include("joint.jl")
include("epi.jl")
const cache = Ref{Any}(nothing)

function plan_for(nodes,nc,n,cfg,iterative)
    nodes[nodes .== 0.5f0] .= -0.5f0
    key=(cfg.engine,nc,n,cfg.density,cfg.pipe_iterations,cfg.rss_pipe_iterations,cfg.hann_width,iterative)
    prev=cache[]
    if !isnothing(prev) && prev.key==key && prev.nodes==nodes
        return prev.g
    end
    cache[]=nothing
    g=geometry(nodes,nc,n,cfg,iterative)
    cache[]=(;key,nodes,g)
    g
end

function radial(dir,raw,q)
    cfg=q.params
    n=Int(cfg.im_size)
    nodes=permutedims(Float32.(npzread(joinpath(dir,"traj.npy"))))
    nc,ns=size(raw)
    size(nodes)==(2,ns) && maximum(abs,nodes)<=0.5f0 || error("Trayectoria inválida")
    iterative=any(!=("rss"),q.methods)
    prep=@elapsed begin
        g=plan_for(nodes,nc,n,cfg,iterative)
        raw=reshape(permutedims(raw),ns,1,nc)
        if iterative
            b,s,scale=prepare(raw,g,n,Int(cfg.walsh_steps))
            A=x->normal(x,s,g)
        end
        CUDA.synchronize()
    end
    info=Dict()
    for method in q.methods
        k=0
        primal=dual=0f0
        elapsed=@elapsed begin
            if method=="rss"
                rss=CUDA.zeros(Float32,n,n)
                for c=1:nc
                    x=backward(g.p,g.rss_w .* CuArray(vec(view(raw,:,:,c))),n)
                    rss .+= abs2.(x)
                end
                image=C32.(Array(sqrt.(rss)))
            elseif method=="sense"
                λ=Float32(cfg.tikhonov_param)
                x,k=cg(v->A(v)+λ*v,b,Int(cfg.sense_max_iter),cfg.cg_tolerance)
                primal=norm(A(x)+λ*x-b)/max(norm(b),eps(Float32))
                image=cfg.filter_corners==1 ? filtered(x,g,scale) : Array(x).*scale
            elseif method=="cs"
                x,k,primal,dual=admm(A,b,cfg)
                image=cfg.filter_corners==1 ? filtered(x,g,scale) : Array(x).*scale
            else
                error("Algoritmo desconocido")
            end
        end
        all(isfinite,image) || error("Salida no finita")
        npzwrite(joinpath(dir,method*".npy"),image)
        info[method]=(;iterations=k,seconds=elapsed,primal,dual,
            scale=method=="rss" ? 1 : scale,normal_error=method=="rss" ? 0 : g.err)
    end
    (;operator=operator_name(cfg),info,rss_density_gain=g.rss_gain,channels=nc,samples=ns,prepare_seconds=prep)
end

function run_request(q)
    dir=q.dir
    if q.op in ("epi_full","epi_pocs")
        raw = npzread(joinpath(dir,"data.npy"))
        mag = epi_reconstruct(raw,Int(q.nx),Int(q.ny),q.op=="epi_pocs"; iterations=Int(q.steps))
        npzwrite(joinpath(dir,"out.npy"),mag)
        return (;)
    end
    if q.op=="twix"
        expected = get(q,:cartesian,false) ? npzread(joinpath(dir,"offsets.npy")) : nothing
        raw,ids=twix(q.source; expected)
        npzwrite(joinpath(dir,"raw.npy"),permutedims(raw,(1,3,2)))
        return (;ids)
    end
    CUDA.functional(true) || error("CUDA no disponible")
    q.op=="joint" && return joint(q)
    raw=npzread(joinpath(dir,"data.npy"))
    all(isfinite,raw) || error("Datos no finitos")
    if q.op=="radial"
        return radial(dir,raw,q)
    end
    x=CuArray(raw)
    dims=Tuple(Int.(q.axes) .+ 1)
    if q.op=="ifft"
        y=fftshift(cuFFT.ifft(ifftshift(x,dims),dims),dims)
        y .*= sqrt(Float32(prod(size(x,i) for i in dims)))
    elseif q.op=="rms"
        y=sqrt.(dropdims(mean(abs2.(x);dims=dims);dims=dims))
    elseif q.op in ("walsh","cart_sense")
        if q.op=="cart_sense"
            # Hann separable sobre los dos ejes espaciales del corte.
            hann(n)=Float32[0.5-0.5cospi(2i/max(n-1,1)) for i=0:n-1]
            window=CuArray(reshape(hann(size(x,1)),:,1,1).*reshape(hann(size(x,3)),1,1,:))
            axes=(1,3)
            low=cuFFT.ifft(cuFFT.fft(x,axes).*ifftshift(window,axes),axes)
            low_rss=sqrt.(sum(abs2.(low);dims=2))
        else
            low=x
        end
        # La fase cartesiana se refiere a la primera bobina.
        v=walsh(permutedims(low,(1,3,2)),Int(q.steps))
        ref=v[:,:,1]
        phase=ifelse.(abs.(ref).>1f-12,conj.(ref)./max.(abs.(ref),1f-12),one(C32))
        y=permutedims(v .* phase,(1,3,2))
        if q.op=="cart_sense"
            den=sum(abs2.(y);dims=2)
            comb=sum(conj.(y).*x;dims=2) ./ max.(den .+ 1f-3*maximum(den),1f-30)
            y=permutedims(cat(comb,C32.(low_rss);dims=2),(2,1,3))
        end
    else
        error("Operación inválida")
    end
    all(isfinite,y) || error("Salida no finita")
    npzwrite(joinpath(dir,"out.npy"),Array(y))
    (;)
end

if abspath(PROGRAM_FILE) == @__FILE__
    for line in eachline(stdin)
        try
            q=JSON3.read(line)
            result=run_request(q)
            device=q.op in ("twix","epi_full","epi_pocs") ? "CPU" : CUDA.name(CUDA.device())
            println("RECO ",JSON3.write((;device,result...)))
        catch e
            cache[]=nothing
            showerror(stderr,e,catch_backtrace())
            println(stderr)
            println("RECO ",JSON3.write((;error=sprint(showerror,e))))
        end
        flush(stdout)
    end
end
