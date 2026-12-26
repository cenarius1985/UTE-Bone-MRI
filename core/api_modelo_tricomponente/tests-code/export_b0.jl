using JSON3,Random,Statistics,LinearAlgebra
include("../julia/complex_fit.jl")
include("../julia/regional.jl")
include("../julia/unified.jl")
for line in eachline(stdin)
    q=JSON3.read(line)
    geom,cort,med=regional_clock(q)
    te=Float64.(q.te)
    pixels=[cort;med]
    ids=[geom.ids;fill(8,length(med))]
    z=zeros(ComplexF64,length(te),length(ids))
    for (k,id) in enumerate(ids)
        j=id+1
        v=(;S_bw=100.,T2_bw=q.bw[min(j,8)],S_pw=60.,T2_pw=q.pw_by_sector[min(j,8)],S_bm=40.,T2_bm=60000.)
        z[:,k]=phase_sample(te,v,q,q.seed*10000+k+(j==9 ? 5000-length(cort) : 0),j)
    end
    write(q.key*".bin",z)
    println(JSON3.write((;q.key,te,ids,pixels)))
end
