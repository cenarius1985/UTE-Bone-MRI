# Isolate mixing of short times with the true spatial field held fixed.
include("../julia/worker.jl")
function control(seed,heterogeneous)
    te=Float64[30,60,100,200,500,600,800,1000,2500,4000,8000,10000,12200,16000,20000,25000]
    e=(;spectrum="six",tesla=.55,seed=42,starts=4,profile_steps=3,draws=0)
    q=(;synthetic=true,sim_six=true,sim_b0_hz=8.,sigma=2.,hz=82.,phase_sign=-1,engine=e,
       use_fieldmap=true,free=(0.,200000.),b0_span_hz=120,b0_sd_hz=15.,spatial_tau=.25,te)
    geometry,cort,med=regional_clock(q)
    bw=heterogeneous ? [280.,1200.,2200.,800.,400.,1600.,1000.,600.] : fill(800.,8)
    pixels=[Tuple{Vector{ComplexF64},Float64}[] for _=1:2]
    for (k,(x,y)) in enumerate([cort;med])
        marrow=k>length(cort)
        j=marrow ? 9 : geometry.ids[k]+1
        v=(;S_bw=100.,T2_bw=bw[min(j,8)],S_pw=60.,T2_pw=6000.,S_bm=40.,T2_bm=60000.)
        z=phase_sample(te,v,q,seed*10000+k+(marrow ? 5000-length(cort) : 0),j)
        z .*= cispi.((36x/22/1e6).*te)
        push!(pixels[marrow ? 2 : 1],(z,8+4cospi((j-1)/4)+18x/22))
    end
    only(unified_fit(q,pixels).sectors).pw
end
for hetero in (false,true)
    fits=[control(seed,hetero) for seed=0:29]
    println(JSON3.write((;hetero,median_us=median([s.us for s in fits]),
        covered=count(s->s.interval.closed && s.interval.lower<=6000<=s.interval.upper,fits))))
end
