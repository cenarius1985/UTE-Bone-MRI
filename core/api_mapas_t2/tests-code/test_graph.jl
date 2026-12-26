using Test, Random, Printf
include(joinpath(@__DIR__,"..","julia","graph.jl"))
include(joinpath(@__DIR__,"..","..","api_modelo_tricomponente","julia","quality.jl"))
@testset "Integer flow and maximal source ties" begin
    rng=Xoshiro(82)
    for n=1:8, _=1:20
        src=n+1
        sink=n+2
        edges=NTuple{4,Int}[]
        for u=1:n
            push!(edges,(src,u,rand(rng,0:5),0),(u,sink,rand(rng,0:5),0))
            for v=u+1:n
                rand(rng)<.4 && push!(edges,(u,v,rand(rng,0:4),rand(rng,0:4)))
            end
        end
        a,b=solve_gc(edges,src,sink)
        cost(x)=sum(c*(x[u]&&!x[v])+d*(!x[u]&&x[v]) for (u,v,c,d) in edges)
        states=[vcat(digits(Bool,i;base=2,pad=n),true,false) for i=0:2^n-1]
        best=minimum(cost,states)
        @test best==a
        @test b==reduce((u,v)->u.|v,filter(x->cost(x)==best,states))
    end
end

@testset "Quality flags" begin
    withenv("T2_ROI_MAX_REL_STD"=>"0.5") do
        q=(;fiable=true)
        f(sd;free=[2],model=:mono,ok=true)=quality(q,model,free,[1.,100.,1.,500.,1.,5000.],sd,ok)
        @test f([50.]).fiable
        @test !f([51.]).fiable
        @test !f([nothing]).fiable
        @test !f([Inf]).fiable
        @test !f([0.]).fiable
        @test !f([1.];ok=false).fiable
        @test f([10.,20.];free=[2,4],model=:tri).fiable
        @test !f([10.,20.,3000.];free=[2,4,6],model=:tri).fiable
        @test f([10.,nothing];free=[2,3]).fiable
    end
end
