using Test, Random
include(joinpath(@__DIR__,"..","julia","dixon.jl"))
include(joinpath(@__DIR__,"..","..","MRIProcessing","src","MRIProcessing.jl"))

@testset "Cortes binarios frente a enumeracion" begin
    rng=Xoshiro(233)
    for n in 1:7, trial in 1:15
        a,b=rand(rng,n),rand(rng,n)
        edges=[(i,j,rand(rng)) for i=1:n for j=i+1:n if rand(rng)<0.5]
        cost(x)=sum(ifelse.(x,b,a))+sum((w for (u,v,w) in edges if x[u]!=x[v]);init=0.)
        target=minimum(cost(digits(Bool,i;base=2,pad=n)) for i in 0:2^n-1)
        @test cost(cut_labels(a,b,edges)) ≈ target
    end
end

@testset "Dixon intrinseco y escalado" begin
    te=[30,60,100,200,500,1000,2500,4000,8000,12200]./1e6
    spec=cis.(-2pi*82 .* te)
    w,f,hz,r=1.0+0.8im,0.4-0.1im,32.,120.
    signal=(w.+f.*spec).*exp.((-r+2pi*hz*im).*te)
    for scale in (1e-5,1.,1e3)
        y=reshape(scale.*signal,:,1)
        loss,water,fat=project_wf(y,te,spec,1,hz,r)
        @test water ≈ scale*w
        @test fat ≈ scale*f
        @test loss<1e-12
        @test loss < first(project_wf(y,te,spec,1,-hz,r))
    end
end

@testset "Estadisticas" begin
    @test MRIProcessing.histogram([-1.,0.,1.,2.,3.,NaN],[0.,1.,2.])==[1.,2.]
    @test MRIProcessing.percentiles([2.,6.],[0.,25.,50.,100.])==[2.,3.,4.,6.]
    @test MRIProcessing.statistic("snr",[1.,5.,4.,4.,5.,6.])==[0.,0.,1.]
    @test MRIProcessing.residuals([1.,1.,2.,1.,0.,0.,2.])==[0.]
end
