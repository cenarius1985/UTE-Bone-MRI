using Random, Statistics

# Las sumas parciales permiten evaluar una partición en O(número de cortes).
function histogram(data)
    p = zeros(256)
    for v in data
        p[Int(v)+1] += 1
    end
    prefixes(p,length(data))
end

function prefixes(p,n)
    p ./= n
    prefix(x) = [0.;cumsum(x)]
    (;mass=prefix(p),moment=prefix(p .* (0:255)),
      power=prefix(p.^1.5),entropy=prefix([x>0 ? x*log(x) : 0. for x in p]),
      empty=prefix(Float64.(iszero.(p))))
end

function score(h,objective,x)
    # Compatibilidad con los tres objetivos originales, incluido el extremo
    # exclusivo 255 en las dos entropías y el aporte de bins vacíos de Kapur.
    otsu = objective==1
    cuts = sort!(otsu ? trunc.(Int,x) : round.(Int,x))
    push!(cuts,otsu ? 256 : 255)
    lower,ans,prod = 1,0.,1.
    for cut in cuts
        upper = cut+1
        w = h.mass[upper]-h.mass[lower]
        if otsu
            if w>0
                mu = (h.moment[upper]-h.moment[lower])/w
                ans += w*(mu-h.moment[end])^2
            end
        elseif objective==2
            if w>0
                ans += .001*(h.empty[upper]-h.empty[lower])
                ans += log(w)-(h.entropy[upper]-h.entropy[lower])/w
            end
        elseif objective==3
            entropy = w>0 ? 2*(1-(h.power[upper]-h.power[lower])) : 1e-8
            prod *= entropy
            ans += w*entropy
        else
            error("Objetivo desconocido")
        end
        lower=upper
    end
    objective==3 ? ans-.5prod : ans
end

# Lévy de Mantegna, índice 1.5.
levy(rng) = .6965745025576968*randn(rng)/max(abs(randn(rng)),eps())^(2/3)
direction(rng) = rand(rng,Bool) ? 1 : -1

function search(h,objective,algo,n,epochs,d,seed)
    rng=Xoshiro(seed)
    sample()=255 .* rand(rng,d)
    evaluate(x)=score(h,objective,x)
    pop=[sample() for _ in 1:n]
    values=evaluate.(pop)
    best=copy(pop[argmax(values)])
    fitness=maximum(values)
    history=zeros(epochs)
    for epoch in 1:epochs
        t=epoch/epochs
        a=2*(1-t)
        leaders=pop[partialsortperm(values,1:3,rev=true)]
        center=mean(pop)
        if algo=="BES"
            angles=10pi .* rand(rng,n)
            radius=angles .+ 1.5 .* rand(rng,n)
            spiral=10pi .* rand(rng,n)
            unit(v)=v ./ max(maximum(v),eps())
            sx=unit(radius.*sin.(angles))
            sy=unit(radius.*cos.(angles))
            ux=unit(spiral.*sinh.(spiral))
            uy=unit(spiral.*cosh.(spiral))
        end
        for stage in 1:(algo=="BES" ? 3 : 1)
            stage>1 && (center=mean(pop))
            for i in 1:n
                x=pop[i]
                diff=best-x
                if algo=="GWO"
                    y=zeros(d)
                    for leader in leaders
                        A=a .* (2 .*rand(rng,d) .- 1)
                        y .+= leader .- A .* abs.(2 .* rand(rng,d).*leader .- x)
                    end
                    y ./= 3
                elseif algo=="WOA"
                    r=rand(rng)
                    A=a*(2r-1)
                    if rand(rng)<.5
                        ref=abs(A)<1 ? best : sample()
                        y=ref .- A .* abs.(2r .* ref .- x)
                    else
                        l=2rand(rng)-1
                        y=best .+ (exp(l)*cospi(2l)) .* abs.(diff)
                    end
                elseif algo=="HBA"
                    ratio=(sqrt(sum(abs2,x-pop[mod1(i+1,n)]))+eps())/(sqrt(sum(abs2,diff))+eps())
                    intensity=rand(rng)*ratio^2/(4pi)
                    F=direction(rng)
                    step=F*(2/exp(1)) .* diff
                    digging=best.*(1+6F*intensity) .+ step.*rand(rng,d).*
                        abs.(cospi.(2 .*rand(rng,d)).*(1 .-cospi.(2 .*rand(rng,d))))
                    y=ifelse.(rand(rng,d).<.5,digging,best .+step.*rand(rng,d))
                elseif algo=="BES"
                    if stage==1
                        y=best+2rand(rng)*(center-x)
                    elseif stage==2
                        other=pop[mod1(i+rand(rng,1:n-1),n)]
                        y=x+sy[i]*(x-other)+sx[i]*(x-center)
                    else
                        y=rand(rng)*best+ux[i]*(x-2center)+uy[i]*(x-2best)
                    end
                elseif algo=="CSA"
                    y=x-(.001*levy(rng)*direction(rng)/sqrt(epoch))*diff
                elseif algo=="SCSO"
                    r=rand(rng)*a
                    R=a*(2rand(rng)-1)
                    y=similar(x)
                    for j in eachindex(x)
                        if abs(R)<=1
                            angle=floor((sqrt(1+8rand(rng)*64980)-1)/2)
                            y[j]=best[j]-r*abs(rand(rng)*best[j]-x[j])*cos(angle)
                        else
                            y[j]=r*(rand(rng,pop)[j]-rand(rng)*x[j])
                        end
                    end
                elseif algo=="TSO"
                    if rand(rng)<.05
                        y=sample()
                    elseif rand(rng)<.5
                        ref=rand(rng)<t ? best : sample()
                        u=rand(rng)
                        beta=exp(u*exp(3cospi(1-t)))*cospi(2u)
                        y=(.7+.3t)*(ref+beta*abs.(ref-x))+.3*(1-t)*pop[max(1,i-1)]
                    else
                        factor=direction(rng)*(1-t)^(2t)
                        y=rand(rng)<.5 ? best+rand(rng,d).*diff+factor*diff : factor*x
                    end
                elseif algo=="HHO"
                    energy=a*(2rand(rng)-1)
                    jump=2*(1-rand(rng))
                    if abs(energy)>=1
                        ref=rand(rng,pop)
                        y=rand(rng)<.5 ? ref-rand(rng)*abs.(ref-2rand(rng)*x) :
                            best-center .- 255rand(rng)*rand(rng)
                    elseif rand(rng)>=.5
                        y=abs(energy)>=.5 ? diff-energy*abs.(jump*best-x) : best-energy*abs.(diff)
                    else
                        y=best-energy*abs.(jump*best-(abs(energy)>=.5 ? x : center))
                        if evaluate(clamp.(y,0.,255.))<=values[i]
                            y .+= .01levy(rng) .*sample()
                        end
                    end
                else
                    error("Metaheurística desconocida")
                end
                y=clamp.(y,0.,255.)
                v=evaluate(y)
                if v>values[i] || algo in ("TSO","SCSO")
                    pop[i],values[i]=y,v
                end
            end
        end
        if algo=="CSA"
            for j in partialsortperm(values,1:floor(Int,.3n))
                pop[j]=sample()
                values[j]=evaluate(pop[j])
            end
        end
        k=argmax(values)
        if values[k]>fitness
            fitness=values[k]
            best=copy(pop[k])
        end
        history[epoch]=fitness
    end
    fitness,sort(best),history
end

include("geometry.jl")

function dispatch(op,data;gpu=false)
    op=="tangents" && return tangents(data)
    op=="rays" && return rays(data)
    op=="fill" && return fill_holes(data)
    if op=="evaluate"
        objective,d=Int.(data[1:2])
        return [score(histogram(view(data,3+d:length(data))),objective,data[3:2+d])]
    end
    objective,n,epochs,d,seed=Int.(data[1:5])
    n>=3 && epochs>=1 && 1<=d<=20 || error("Configuración inválida")
    if startswith(op,"thresholds_")
        v,x,trace=search(histogram(view(data,6:length(data))),objective,op[12:end],n,epochs,d,seed)
        return [v;x;trace]
    end
    percentile=data[6]/100
    input=reshape(view(data,7:length(data)),2,:)
    roi=view(input,2,:).>0
    pixels=input[1,roi]
    low,high=quantile(pixels,[percentile,1-percentile])
    if high<=low
        low,high=minimum(pixels),maximum(pixels)+1
    end
    gpu && return segment_cuda(input,low,high,objective,op,n,epochs,d,seed,length(pixels))
    base=floor.(255 .* clamp.((view(input,1,:).-low)./(high-low),0.,1.))
    v,x,trace=search(histogram(base[roi]),objective,op,n,epochs,d,seed)
    levels=searchsortedfirst.(Ref(x),base)
    labels=floor.(levels ./ maximum(levels) .* 255)
    levels[.!roi].=0
    labels[.!roi].=0
    [low;high;v;x;trace;base;levels;labels]
end
