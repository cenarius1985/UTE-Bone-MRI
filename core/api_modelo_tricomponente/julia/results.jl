using Printf
using SpecialFunctions: beta_inc

function limits(x,lo,hi,names)
    flags=String[]
    hit=falses(length(x))
    for i in eachindex(x)
        a,b,v=lo[i],hi[i],x[i]
        a>=b && continue
        d=a>0 && b/a>=10 ? log(max(v,a)/a)/log(b/a) : (v-a)/(b-a)
        if d<=.02 || d>=.98
            hit[i]=true
            edge=d<=.02 ? "min" : "max"
            value=@sprintf("%g",d<=.02 ? a : b)
            push!(flags,"$(names[i])@$edge($value)")
        end
    end
    flags,hit
end

function ranks(x)
    idx=sortperm(x)
    r=similar(x)
    j=1
    while j<=length(x)
        k=j
        while k<length(x) && x[idx[k+1]]==x[idx[j]]
            k+=1
        end
        r[idx[j:k]].=(j+k)/2
        j=k+1
    end
    r
end

function association(a,b)
    r=cor(a,b)
    !isfinite(r) && return (0.,1.)
    r=clamp(r,-1.,1.)
    r,first(beta_inc((length(a)-2)/2,0.5,max(0.,1-r*r)))
end

scaled(a,b)=isnothing(b) ? nothing : a*b
combine(xs...)=any(isnothing,xs) ? nothing : sqrt(sum(abs2,xs))

function summary_fit(c,x,slots,p,lo,hi,sd,method,pred,rss,r2,ic,scale)
    names=c.model===:mono ? ["S0","T2","sigma"] : c.model===:bi ?
        ["S_w","T2_w","S_bm","T2_bm"] : ["f_bw","T2_bw","f_pw","T2_pw","S_0","T2_bm"]
    flags,hit=limits(x,lo,hi,names[slots])
    common=(;R2=r2,RMSE=sqrt(rss/length(pred))*scale,converged=true,
        fiable=isempty(flags),params_en_tope=flags,n_params=length(x),std_method=method)
    if c.model===:bi
        a,t,b,u=p
        return (;common...,ic...,RSS=rss*scale^2,S_w=a*scale,T2_w=t,S_bm=b*scale,
            T2_bm=u,params=[a*scale,t,b*scale,u])
    end
    err=Union{Nothing,Float64}[nothing for _ in names]
    for (i,j) in enumerate(slots)
        !hit[i] && (err[j]=sd[i])
    end
    if c.model===:mono
        pr,pp=association(c.y,pred)
        sr,sp=association(ranks(c.y),ranks(pred))
        return (;common...,S0=p[1],T2=p[2],sigma=p[3],S0_std=err[1],T2_std=err[2],
                sigma_std=err[3],fiable=!any(hit[1:2]),pearson_r=pr,pearson_p=pp,
                spearman_r=sr,spearman_p=sp)
    end
    a,t,b,u,s,v=p
    da,dt,db,du,ds,dv=err
    pw=(1-a)*b
    bm=(1-a)*(1-b)
    w=a+pw
    # Propagación diagonal del método delta con incertidumbre ausente en topes.
    dpw=combine(scaled(b,da),scaled(1-a,db))
    dbm=combine(scaled(1-b,da),scaled(1-a,db))
    s*=scale
    ds=scaled(scale,ds)
    bw_std=combine(scaled(s,da),scaled(a,ds))
    pw_std=combine(scaled(s,dpw),scaled(pw,ds))
    bm_std=combine(scaled(s,dbm),scaled(bm,ds))
    params=[s*a,t,s*pw,u,s*bm,v]
    fields=(;common...,params,S_bw=params[1],T2_bw=t,S_pw=params[3],T2_pw=u,
            S_bm=params[5],T2_bm=v,S_bw_std=bw_std,S_pw_std=pw_std,S_bm_std=bm_std,
            T2_bw_std=dt,T2_pw_std=du,T2_bm_std=dv,S_0=s,S_0_std=ds,
            f_bw=100a,f_pw=100pw,f_bm=100bm,f_bw_std=da,f_pw_std=dpw,f_bm_std=dbm,
            frac_bw=w>0 ? 100a/w : 0.,frac_pw=w>0 ? 100pw/w : 0.,frac_bm=100bm,
            frac_water_bw=100a,frac_water_pw=100pw)
    c.mle ? (;fields...,prediction_mle=pred.*scale,nll=data_loss(c,p),estimador=c.width>0 ? "MAP" : "MLE",sigma_ancla_us=c.width>0 ? c.width : nothing) :
            (;fields...,ic...,RSS=rss*scale^2)
end

# N efectivo de la ROI de fondo. La combinación lineal fija N=1.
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
