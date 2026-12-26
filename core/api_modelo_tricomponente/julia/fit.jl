# Modelos T2* de relajacionTransversalMono/Tri. TE y constantes en µs.
using LinearAlgebra, Random, Statistics, LBFGSB
using Bessels: besseli0x, besseli1x
using SpecialFunctions: besselix, loggamma
BLAS.set_num_threads(1)

struct Curve
    t::Vector{Float64}
    y::Vector{Float64}
    phase::Vector{ComplexF64}
    sigma::Float64
    coils::Float64
    model::Symbol
    mle::Bool
    anchor::Float64
    width::Float64
    roi_sd::Float64
end
Curve(t,y,z,s,n,m,l,a,w)=Curve(t,y,z,s,n,m,l,a,w,0.)

# La media de magnitudes de una ROI no es un solo píxel Rician.
# Mantener el sesgo de magnitud por píxel y estimar por separado
# la dispersión entre ecos, incluyendo el error de modelo.
function roi_curve(c,p,d)
    df=length(c.y)-d
    df>2 || return c
    # E[σ² | RSS] = RSS/(df-2) con prior de escala 1/σ² en la varianza.
    # Aproximación local usando el ajuste LSQ previo como referencia.
    sd=norm(c.y-predict(c,p))/sqrt(df-2)
    isfinite(sd) && sd>sqrt(eps())*maximum(abs,c.y) || return c
    Curve(c.t,c.y,c.phase,c.sigma,c.coils,c.model,c.mle,c.anchor,c.width,sd)
end

function magnitude(s,σ,n)
    θ=0.5*(s/σ)^2
    if n<1.5 || trunc(Int,n)==1
        return σ*sqrt(π/2)*((1+θ)*besseli0x(θ/2)+θ*besseli1x(θ/2))
    end
    # Mismo truncamiento y umbral que noncentral_chi_mean. Serie positiva
    # de Poisson equivalente a 1F1, sin cancelar términos alternantes.
    N=trunc(Int,n)
    θ>500 && return sqrt(s*s+(2N-1)*σ^2)
    a=exp(loggamma(N+0.5)-loggamma(N)-θ)
    total=a
    for k=1:1000
        a *= (θ/k)*((N+k-0.5)/(N+k-1))
        total+=a
        k>θ && a<=eps(total) && break
    end
    σ*sqrt(2.0)*total
end

function nll(y,s,σ,n)
    y=max(y,eps())
    z=y*s/σ^2
    # Completar el cuadrado evita restar números grandes a SNR alta.
    value=2log(σ)-log(y)+0.5*((y-s)/σ)^2
    n<1.5 && return value-log(besseli0x(z))
    s=max(s,eps())
    value+(n-1)*log(s/y)-log(max(besselix(n-1,y*s/σ^2),eps()))
end

@inline function amplitudes(kind,p)
    if kind===:mono
        return (p[1],p[2],0.,1.,0.,1.)
    elseif kind===:bi
        return (p[1],p[2],0.,1.,p[3],p[4])
    end
    a,t,b,u,s,v=p
    (s*a,t,s*(1-a)*b,u,s*(1-a)*(1-b),v)
end

@inline function signal(a,t,z)
    water=a[1]*exp(-t/a[2])
    a[3]!=0 && (water+=a[3]*exp(-t/a[4]))
    a[5]==0 ? water : abs(water+a[5]*exp(-t/a[6])*z)
end

function data_loss(c,p)
    a=amplitudes(c.model,p)
    σ=c.model===:mono ? p[3] : c.sigma
    total=0.
    @inbounds for i in eachindex(c.t)
        s=signal(a,c.t[i],c.phase[i])
        if c.roi_sd>0
            r=(magnitude(s,σ,c.coils)-c.y[i])/c.roi_sd
            total+=0.5*r*r+log(c.roi_sd)+0.5log(2π)
            continue
        end
        total+=c.mle ? nll(c.y[i],s,σ,c.coils) : (magnitude(s,σ,c.coils)-c.y[i])^2
    end
    total
end

# Prior gaussiano independiente de la ROI cortical. Solo afecta al MAP.
function loss(c,p)
    base=data_loss(c,p)
    c.width>0 ? base + 0.5*((p[6]-c.anchor)/c.width)^2 : base
end

function predict(c,p)
    σ=c.model===:mono ? p[3] : c.sigma
    a=amplitudes(c.model,p)
    [magnitude(signal(a,c.t[i],c.phase[i]),σ,c.coils) for i in eachindex(c.t)]
end

# L-BFGS-B con variables adimensionales y diferencias centradas dentro de la caja.
function polish(f,x,lo,hi;step=2e-6)
    scale=map((v,b)->max(abs(v),1e-4*abs(b),eps()),x,hi)
    lower,upper=lo./scale,hi./scale
    bounds=permutedims(hcat(fill(2.,length(x)),lower,upper))
    obj(q)=f(q.*scale)
    function grad!(g,q)
        for j in eachindex(q)
            v=q[j]
            h=step*max(1.,abs(v))
            l,r=max(v-h,lower[j]),min(v+h,upper[j])
            q[j]=r
            a=obj(q)
            q[j]=l
            b=obj(q)
            q[j]=v
            g[j]=r>l ? (a-b)/(r-l) : 0.
        end
    end
    opt=L_BFGS_B(length(x),10)
    val,q=opt(obj,grad!,clamp.(x,lo,hi)./scale,bounds,m=10,factr=100.,pgtol=1e-9,
              iprint=-1,maxiter=1500,maxfun=5000)
    (;x=clamp.(q.*scale,lo,hi),val,ok=opt.task[1:4]==b"CONV")
end

# DE/best/1/bin. Población estratificada, actualización inmediata y semilla local.
function global_fit(f,lo,hi,seed)
    rng=MersenneTwister(seed)
    d=length(lo)
    n=15d
    pop=zeros(d,n)
    for k=1:d
        order=randperm(rng,n)
        for i=1:n
            pop[k,i]=lo[k]+(hi[k]-lo[k])*(order[i]-rand(rng))/n
        end
    end
    scores=[f(view(pop,:,i)) for i=1:n]
    best=argmin(scores)
    trial=similar(lo)
    settled=false
    for iteration=1:1000
        weight=0.5+0.5rand(rng)
        for i=1:n
            a=rand(rng,1:n)
            while a==i
                a=rand(rng,1:n)
            end
            b=rand(rng,1:n)
            while b==a || b==i
                b=rand(rng,1:n)
            end
            cross=rand(rng,1:d)
            for k=1:d
                v=(k==cross || rand(rng)<0.7) ? pop[k,best]+weight*(pop[k,a]-pop[k,b]) : pop[k,i]
                trial[k]=lo[k]<=v<=hi[k] ? v : lo[k]+rand(rng)*(hi[k]-lo[k])
            end
            score=f(trial)
            if score<=scores[i]
                pop[:,i]=trial
                scores[i]=score
                score<scores[best] && (best=i)
            end
        end
        if std(scores;corrected=false)<=1e-12*abs(mean(scores))
            settled=true
            break
        end
    end
    x=pop[:,best]
    refined=polish(f,x,lo,hi)
    (;x=refined.val<scores[best] ? refined.x : x, ok=settled || refined.ok)
end

function canonical!(p,hz)
    # Con BM congelada solo se pueden permutar las dos aguas.
    a,t,b,u,s=p
    w=(1-a)*b
    m=(1-a)*(1-b)
    if length(p)==6 && 2π*hz*p[6]/1e6<1 && m>min(a,w)
        v=p[6]
        if a<=w
            p[1],p[2],p[3],p[6]=m,v,w/(a+w),t
        else
            p[3],p[4],p[6]=1-b,v,u
        end
    end
    if p[2]>p[4]
        x=(1-p[1])*p[3]
        p[1],p[2],p[3],p[4]=x,p[4],1-x>1e-12 ? clamp(p[1]/(1-x),0.,1.) : 0.,p[2]
    end
    p
end

function information(rss,n,k)
    rss>0 || return (;aic=nothing,bic=nothing,aicc=nothing)
    term=n*log(rss/n)
    aic=term+2k
    (;aic,bic=term+k*log(n),aicc=n>k+1 ? aic+2k*(k+1)/(n-k-1) : nothing)
end

function prune(f,x,lo,hi,n)
    k=length(x)
    criterion(p,d)=something(information(f(p),n,d).aicc,Inf)
    full=criterion(x,k)
    isfinite(full) || return x,String[]
    best,sel,pool=Inf,x,""
    for (slot,v,name) in ((1,0.,"BW"),(3,0.,"PW"),(3,1.,"BM"))
        idx=setdiff(1:k,slot)
        expand(p)=insert!(copy(p),slot,v)
        r=polish(p->f(expand(p)),x[idx],lo[idx],hi[idx])
        # Al quitar un pool, su T2 deja de influir. Explorar también desde
        # otro tiempo inicial evita heredar un mínimo de la solución completa.
        mid=sqrt.(lo[idx].*hi[idx])
        for j in eachindex(mid)
            lo[idx[j]]==0 && (mid[j]=x[idx[j]])
        end
        alt=polish(p->f(expand(p)),mid,lo[idx],hi[idx])
        if alt.ok && (!r.ok || alt.val<r.val)
            r=alt
        end
        if name=="BW"
            # Sin BW hay dos mínimos de agua/grasa casi simétricos.
            mirror=copy(x[idx])
            mirror[2]=1-mirror[2]
            mirror[3]=clamp(x[4],lo[4],hi[4])
            candidate=polish(p->f(expand(p)),mirror,lo[idx],hi[idx])
            if candidate.ok && (!r.ok || candidate.val<r.val)
                r=candidate
            end
        end
        r.ok || continue
        y=expand(r.x)
        c=criterion(y,k-1)
        if c<best
            best,sel,pool=c,y,name
        end
    end
    best<=full+2 ? (sel,[pool]) : (x,String[])
end

function uncertainty(c,x,expand,lo,hi,canonical,hz)
    p=expand(x)
    yhat=predict(c,p)
    d=length(x)
    residual=c.y-yhat
    var_res=sum(abs2,residual)/max(1,length(yhat)-d)
    scale=ifelse.(iszero.(x),1.,abs.(x))
    step=scale.*1e-4
    if c.model===:mono && !c.mle
        J=hcat([begin
            y=copy(x)
            y[i]+=step[i]
            (predict(c,expand(y))-yhat)/step[i]
        end for i=1:d]...)
        cov=pinv(J'*J;rtol=1e-14)*var_res
        return sqrt.(max.(0.,diag(cov))),"jacobian"
    end
    f(z)=loss(c,expand(z))
    if c.mle || var_res>0
        H=zeros(d,d)
        base=f(x)
        for i=1:d,j=1:i
            a,b=copy(x),copy(x)
            a[i]+=step[i]
            b[j]+=step[j]
            ab=copy(a)
            ab[j]+=step[j]
            H[i,j]=H[j,i]=(f(ab)-f(a)-f(b)+base)/1e-8
        end
        if all(isfinite,H)
            vals=eigvals(Symmetric(H))
            if minimum(vals)>maximum(abs,vals)*1e-8
                sd=sqrt.(diag(inv(H))).*scale
                !c.mle && (sd .*= sqrt(2var_res))
                return sd,"hessian"
            end
        end
    end
    rng=MersenneTwister(42)
    samples=Vector{Float64}[]
    for _=1:30
        y=yhat+rand(rng,residual,length(residual))
        cc=Curve(c.t,y,c.phase,c.sigma,c.coils,c.model,c.mle,c.anchor,c.width,c.roi_sd)
        r=polish(z->loss(cc,expand(z)),x,lo,hi)
        r.ok && push!(samples,canonical ? canonical!(r.x,hz) : r.x)
    end
    length(samples)>=5 || return fill(nothing,d),"unavailable"
    sd=vec(std(hcat(samples...);dims=2))
    [v>0 && v>=1e-4*abs(x[i]) ? v : nothing for (i,v) in enumerate(sd)],"bootstrap"
end
