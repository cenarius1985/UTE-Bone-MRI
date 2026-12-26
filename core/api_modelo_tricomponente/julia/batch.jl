# Reuse the noise-free tricomponent signal for the entire candidate dictionary.
@inline function response_at(t,z,p)
    a,t1,b,t2,s,t3=p
    signal((s*a,t1,s*(1-a)*b,t2,s*(1-a)*(1-b),t3),t,z)
end

function batch_bank(t,z,params,gpu)
    n=length(t)
    k=size(params,2)
    gpu && return bank_cuda(t,z,params)
    out=zeros(n,k)
    Threads.@threads for i=1:k
        p=ntuple(j->params[j,i],6)
        for e=1:n
            out[e,i]=response_at(t[e],z[e],p)
        end
    end
    out
end

function batch_tri(q)
    gpu=q.backend=="cuda"
    gpu && !isdefined(Main,:CUDA) && error("Activa T2_BATCH_CUDA=1 en Docker")
    t=Vector{Float64}(q.te)
    n=length(t)
    z=cispi.(2Float64(q.hz).*t./1e6)
    truth=Vector{Float64}(q.truth)
    bounds=reduce(hcat,[Float64.(collect(x)) for x in q.bounds])
    lo,hi=bounds[1,:],bounds[2,:]
    n>=7 && length(truth)==length(lo)==6 && all(lo.<hi) || error("Dimensiones invalidas")
    rng=Xoshiro(q.seed)
    params=lo.+(hi.-lo).*rand(rng,6,q.candidates)
    bank=batch_bank(t,z,params,gpu)
    clean=batch_bank(t,z,reshape(truth,6,1),false)
    if !isempty(q.observed)
        y=reduce(hcat,[Vector{Float64}(x) for x in q.observed])
        size(y,1)==n || error("Longitud de ROI incompatible")
    elseif q.mode=="bootstrap"
        residual=Vector{Float64}(q.residual)
        length(residual)==n || error("Faltan residuos")
        y=clean.+rand(rng,residual.-mean(residual),n,q.samples)
    else
        # Same Xoshiro stream across backends, including multicoil RSS.
        y=zeros(n,q.samples)
        for batch in Iterators.partition(1:q.samples,64)
            noise=randn(rng,n,length(batch),2q.channels)
            if gpu
                y[:,batch]=noise_cuda(clean,noise,q.sigma)
            else
                for j in axes(noise,2), e=1:n
                    y[e,batch[j]]=sample_rss(clean,noise,q.sigma,e,j)
                end
            end
        end
    end
    # Rank initializations only. The final ML or LS estimator and standard errors
    # still use the original objective, priors and bounded optimizer on CPU.
    scores=gpu ? rank_cuda(bank,y) : sum(abs2,bank;dims=1)'.-2 .* (bank'*y)
    fits=map(axes(y,2)) do i
        idx=partialsortperm(view(scores,:,i),1:q.starts)
        req=(;op="fit",model="tri",te=t,y=y[:,i],hz=q.hz,sigma=q.sigma,coils=q.channels,
             mle=q.mle,scale=1.,bounds=q.bounds,full=truth,slots=collect(0:5),unbounded=false,
             starts=[params[:,j] for j in idx])
        fit=solve(req)
        (;params=fit.x,converged=fit.result.converged,fiable=fit.result.fiable,
          std_method=fit.result.std_method,rmse=fit.result.RMSE,
          motivos_fiabilidad=fit.result.motivos_fiabilidad,params_en_tope=fit.result.params_en_tope)
    end
    good=[f.params for f in fits if f.converged]
    avg=isempty(good) ? nothing : mean(good)
    spread=length(good)<2 ? nothing : vec(std(reduce(hcat,good);dims=2))
    bias=isnothing(avg) || !isempty(q.observed) || q.mode=="bootstrap" ? nothing : avg.-truth
    (;backend=q.backend,converged=length(good),mean=avg,std=spread,bias,fits)
end

@inline function sample_rss(clean,noise,sigma,e,j)
    a=(clean[e,1]+sigma*noise[e,j,1])^2
    for k=2:size(noise,3)
        a+=(sigma*noise[e,j,k])^2
    end
    sqrt(a)
end
