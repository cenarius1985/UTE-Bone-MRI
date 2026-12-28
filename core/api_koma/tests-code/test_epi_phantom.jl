# Synthetic asymmetric resolution phantom, one spin per occupied pixel.
using KomaMRI, Test, HDF5
include(joinpath(@__DIR__,"..","src","episeq.jl"))

function epi_phantom(n,fov)
    rho = zeros(Float64,n,n)
    for j in 1:n, i in 1:n
        x,y = (j-1-n÷2)/n, (i-1-n÷2)/n
        r = (x/0.35)^2+(y/0.43)^2
        rho[i,j] = r < 0.84 ? 0.6 : r < 1 ? 1.0 : 0.
        ((x+0.13)/0.095)^2+((y+0.08)/0.16)^2 < 1 && (rho[i,j]=0.08)
        ((x-0.125)/0.08)^2+((y+0.10)/0.10)^2 < 1 && (rho[i,j]=1.25)
        for (k,radius) in enumerate((0.060,0.045,0.031,0.021))
            (x+0.32-0.125k)^2+(y-0.17)^2 < radius^2 && (rho[i,j]=0.12)
        end
    end
    idx=findall(>(0),rho)
    obj=Phantom(x=[(j[2]-1-n÷2)*fov/n for j in idx],
                y=[(j[1]-1-n÷2)*fov/n for j in idx],ρ=rho[idx],
                T1=fill(1.,length(idx)),T2=fill(0.16,length(idx)))
    obj,rho
end

function compare_epi(dir)
    mkpath(dir)
    n=parse(Int,get(ENV,"EPI_MATRIX","48"))
    obj,rho=epi_phantom(n,0.256)
    h5open(joinpath(dir,"truth.h5"),"w") do h
        h["density"]=permutedims(rho)
    end
    for pf in (8,6)
        p=Dict("Nx"=>n,"Ny"=>n,"nSlices"=>1,"nRepetitions"=>1,
               "roDuration"=>(n==48 ? 0.0008 : 0.00126),"oversampleFactor"=>(n==48 ? 1 : 4),"pfEighths"=>pf)
        folder=joinpath(dir,"epi$pf")
        mkpath(folder)
        meta=EPISeq.generate_epi(p,folder)
        seq=EPISeq.build_epi(p)
        raw=simulate(obj,seq,EPISeq.SYS;sim_params=Dict{String,Any}(
            "gpu"=>false,"return_type"=>"raw","Nblocks"=>32))
        signal=reduce(hcat,[p.data for p in raw.profiles])
        @test length(signal)==seq.DEF["ADCSamples"]*cld(n*pf,8)
        @test all(isfinite,signal)
        @show pf meta["TE_ms"] size(signal)
        EPISeq.save_signal(joinpath(folder,"epi_signal.h5"),seq,signal)
    end
end
if isempty(ARGS)
    mktempdir(compare_epi)
else
    compare_epi(ARGS[1])
end
