# Profile the marrow alone before and after applying the absolute B0 prior.
using LinearAlgebra,Random,Statistics,LBFGSB,JSON3
include("../julia/complex_fit.jl")
include("../julia/unified.jl")
for line in eachline(stdin)
    a=JSON3.read(line)
    t=Float64.(a.te)
    c=complex.(Float64.(a.re),Float64.(a.im))
    models=map((0.,4.,8.,16.)) do sd
        q=(;free=[0.,200000.],engine=(;spectrum="marrow",weight_log_sd=.35,
           tesla=.55,map_anchor_sd_hz=sd),phase_sign=-1,use_fieldmap=true,b0_span_hz=120)
        curve=PhaseCurve(t,c./maximum(abs,c),fat_spectrum(t,q))
        shape=marrow_shape(curve,q,a.reference)
        (;sd,shape.hz,shape.fat_us,shape.water_us,shape.ok,warnings=shape_warnings(shape,q,a.reference))
    end
    println(JSON3.write((;a.key,a.reference,models)))
end
