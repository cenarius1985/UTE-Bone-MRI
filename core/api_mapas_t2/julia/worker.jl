include("kernel.jl")
include("dixon.jl")
include("graph.jl")
if haskey(ENV,"MRI_SHARED_SRC")
    include(joinpath(ENV["MRI_SHARED_SRC"],"MRIProcessing.jl"))
end

const backend=lowercase(get(ENV,"JULIA_BACKEND","cpu"))
backend in ("cpu","cuda") || error("JULIA_BACKEND debe ser cpu o cuda")
if backend=="cuda"
    include("gpu.jl")
    include("dixon_cuda.jl")
    include("graph_cuda.jl")
    CUDA.functional() || error("CUDA no disponible")
    @info "CUDA.jl" device=CUDA.name(CUDA.device())
end
for header in eachline(stdin)
    operation, count = split(header)
    data = read!(stdin, Vector{Float64}(undef, parse(Int, count)))
    try
        result = if operation in ("graph-cpu","graph-cuda")
            operation=="graph-cuda" && backend!="cuda" && error("CUDA disabled")
            multicut(data,operation=="graph-cuda")
        elseif operation in ("histogram","percentiles","residuals","snr")
            MRIProcessing.statistic(operation,data)
        elseif operation in ("dixon-cpu","dixon-cuda")
            operation=="dixon-cuda" && backend!="cuda" && error("CUDA disabled")
            dixon(data,operation=="dixon-cuda")
        else
            dispatch(operation, data;gpu=backend=="cuda")
        end
        @assert eltype(result) == Float64
        println("OK ", length(result))
        write(stdout, result)
    catch err
        showerror(stderr, err, catch_backtrace())
        println(stderr)
        println("ERROR ", replace(sprint(showerror, err), '\n'=>' '))
    end
    flush(stdout)
end
