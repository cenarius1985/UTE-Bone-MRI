include("kernel.jl")

const backend=lowercase(get(ENV,"JULIA_BACKEND","cpu"))
backend in ("cpu","cuda") || error("JULIA_BACKEND debe ser cpu o cuda")
if backend=="cuda"
    include("gpu.jl")
    CUDA.functional() || error("CUDA no disponible")
    @info "CUDA.jl" device=CUDA.name(CUDA.device())
end
for header in eachline(stdin)
    operation, count = split(header)
    data = read!(stdin, Vector{Float64}(undef, parse(Int, count)))
    try
        result = dispatch(operation, data;gpu=backend=="cuda")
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
