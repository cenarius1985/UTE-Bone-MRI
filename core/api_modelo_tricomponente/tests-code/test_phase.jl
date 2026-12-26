using Test
include(joinpath(@__DIR__,"..","julia","worker.jl"))
@testset "Fase compleja y gradiente espacial" begin
    t=Float64[30,60,100,200,500,600,800,1000,2500,4000,8000,10000,12200,16000,20000,25000]
    x=[repeat([.45,log(400.),.3,log(6000.),.25],8);log(55000.);.15;log(17000.);.85;repeat([.24,7.],9)]
    cs=[PhaseCurve(t,exp.(-t./(2000j)).*cis.(t./4000),cispi.(-164t./1e6)) for j=1:9]
    g=zeros(62)
    phase_data!(g,x,cs,zeros(18length(t),62))
    for i in eachindex(x)
        step=zeros(62)
        step[i]=1e-6
        d=(phase_data!(zeros(62),x+step,cs,nothing)-phase_data!(zeros(62),x-step,cs,nothing))/2e-6
        @test isapprox(g[i],d;rtol=2e-5,atol=1e-6)
    end
    z=(;te=t,signal=zeros(ComplexF64,length(t),2))
    phase_add!(z,1,cs[1].y)
    phase_add!(z,2,cs[1].y.*cis(2.31))
    @test z.signal[:,1] ≈ z.signal[:,2]
    @test abs.(z.signal[:,1]) ≈ abs.(cs[1].y)
end

@testset "Gradiente conjunto de los cinco log-cocientes y los tiempos" begin
    t=Float64[30,60,100,200,500,600,800,1000,2500,4000,8000,10000,12200,16000,20000,25000]
    B=fat_basis(t,(;phase_sign=-1,engine=(;tesla=.55)))
    for m in (1,8)
        x=[repeat([.45,log(400.),.3,log(6000.),.25],m);log(55000.);.15;log(17000.);.85;
           repeat([.24,7.],m+1);.11;-.23;.12;-.31;.04]
        function cost(p,g)
            w,_,phase,dphase=spectral_shape(p[end-4:end],B)
            cs=[PhaseCurve(t,exp.(-t./(2000j)).*cis.(t./4000),phase) for j=1:m+1]
            phase_data!(g,p,cs,zeros(2(m+1)*length(t),length(p)),dphase)
        end
        g=zero(x)
        cost(x,g)
        for i in eachindex(x)
            step=zero(x)
            step[i]=1e-6
            d=(cost(x+step,zero(g))-cost(x-step,zero(g)))/2e-6
            @test isapprox(g[i],d;rtol=2e-5,atol=1e-6)
        end
    end
end
