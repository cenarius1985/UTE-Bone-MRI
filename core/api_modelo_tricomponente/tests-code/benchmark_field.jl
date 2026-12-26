# Run from the service root with --project=julia
using JSON3, Random, Statistics, LinearAlgebra
include("../julia/complex_fit.jl")
include("../julia/regional.jl")
include("../julia/unified.jl")
te=Float64[30,60,100,200,500,600,800,1000,2500,4000,8000,10000,12200,16000,20000,25000]
q=(;synthetic=true,sigma=2.,hz=82.,phase_sign=-1,sim_b0_hz=8.,sim_six="six" in ARGS,engine=(;spectrum="six",tesla=.55))
geometry,cort,med=regional_clock(q)
@assert mod(geometry.offset,360)==0
bw=[280.,1200.,2200.,800.,400.,1600.,1000.,600.]
for mode in ("sim","vary"), seed=0:29
    pw=mode=="sim" ? fill(6000.,8) : [4000.,4500.,6000.,9000.,11000.,7500.,5000.,4000.]
    rows=map(enumerate([cort;med])) do (k,(x,y))
        marrow=k>length(cort)
        j=marrow ? 9 : geometry.ids[k]+1
        i=min(j,8)
        v=(;S_bw=100.,T2_bw=bw[i],S_pw=60.,T2_pw=pw[i],S_bm=40.,T2_bm=60000.)
        z=phase_sample(te,v,q,seed*10000+k+(marrow ? 5000-length(cort) : 0),j)
        z .*= cispi.((36x/22/1e6).*te)
        [x+32;y+32;j;q.sim_b0_hz+4cospi((j-1)/4)+18x/22;real.(z);imag.(z)]
    end
    println(JSON3.write((;mode,seed,te,pw,rows)))
end
