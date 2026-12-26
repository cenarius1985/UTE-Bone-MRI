using Test
include(joinpath(@__DIR__,"..","julia","worker.jl"))
@testset "Anillo regional" begin
    x=[repeat([.45,log(400.),.3,log(6000.),.25],8);log(55000.);.15;log(17000.);.85]
    x[4]+=0.1
    g=zeros(44)
    @test ring_penalty!(g,x,.25) ≈ (.1/.25)^2
    @test g[9] ≈ g[39] ≈ -.1/.25^2
    @test sum(g) ≈ 0 atol=1e-12
    t=Float64[30,60,100,200,500,600,800,1000,2500,4000,8000,10000,12200,16000,20000,25000]
    for coils in (1.,3.)
        cs=[Curve(t,exp.(-t./(2000j)),cispi.(164t./1e6),.03,coils,:tri,false,0.,0.) for j=1:9]
        loss!(g,p)=ring_data!(g,p,cs,nothing)+ring_penalty!(g,p,.25)
        loss!(g,x)
        for i in eachindex(x)
            step=zeros(44)
            step[i]=1e-6
            d=(loss!(zeros(44),x+step)-loss!(zeros(44),x-step))/2e-6
            @test isapprox(g[i],d;rtol=2e-5,atol=1e-6)
        end
    end
    @test isnothing(ring_sd(svd(zeros(16,9)),4))
    @test !ring_interval(150000.,.25,1e-6,200000.).closed
end
