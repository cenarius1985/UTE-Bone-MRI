using JSON3, SpecialFunctions
function estimate_noise(m,s,fixed)
    m>0 && s>0 || error("Fondo inválido")
    g(n)=exp(loggamma(n+0.5)-loggamma(n))
    ratio(n)=g(n)/sqrt(max(n-g(n)^2,1e-12))
    if isnothing(fixed)
        lo,hi=1.,512.
        if m/s<=ratio(lo)
            n=lo
        elseif m/s>=ratio(hi)
            n=hi
        else
            for _=1:40
                mid=(lo+hi)/2
                if ratio(mid)<m/s
                    lo=mid
                else
                    hi=mid
                end
            end
            n=(lo+hi)/2
        end
    else
        n=Float64(fixed)
    end
    (;sigma=m/(sqrt(2.)*g(n)),coils=n)
end

function decay(t,y,σ,threshold,hz)
    rises=NamedTuple[]
    limit=hz==0 ? Inf : 1e6/(8hz)
    low=Inf
    start=0.
    for i in sortperm(t)
        t[i]>limit && break
        if y[i]<low
            low,start=y[i],t[i]
            continue
        end
        diff=y[i]-low
        ratio=diff/max(abs(low),1e-30)
        if diff>0 && ratio>=threshold && (isnothing(σ) || diff>=2σ)
            push!(rises,(;te_desde=start,te_hasta=t[i],subida_rel=ratio))
        end
    end
    (;rises)
end

function compare_ic(q)
    scores=Float64.(collect(q.scores))
    delta=scores.-minimum(scores)
    tied=findall(<(2.),delta)
    recommended=argmin(i->q.counts[i],tied)
    (;best=argmin(scores),delta,tied,recommended)
end

function information(rss,n,k)
    rss>0 || return (;aic=nothing,bic=nothing,aicc=nothing)
    term=n*log(rss/n)
    aic=term+2k
    (;aic,bic=term+k*log(n),aicc=n>k+1 ? aic+2k*(k+1)/(n-k-1) : nothing)
end

function solve(q)
    op=q.op
    op=="noise" && return estimate_noise(q.mean,q.std,q.fixed)
    op=="decay" && return decay(Vector{Float64}(q.te),Vector{Float64}(q.y),q.sigma,q.threshold,q.hz)
    op=="compare" && return compare_ic(q)
    op=="ic" && return information(q.rss,q.n,q.k)
    error("Operación inválida")
end
for line in eachline(stdin)
    result=try
        solve(JSON3.read(line))
    catch e
        (;error=sprint(showerror,e))
    end
    println("T2 ",JSON3.write(result))
    flush(stdout)
end
