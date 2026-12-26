# Eight local cortical parameter blocks and one common marrow block.
# Per sector [A_bw,log(T_bw),A_pw,log(T_pw),A_bm], then indices 41:44
# [log(T_bm),A_mw,log(T_mw),A_mf]. The marrow is observed only once.
function ring_penalty!(g,x,tau,m=8,links=nothing)
    value=0.
    m==1 && return value
    for j in 0:m-1
        !isnothing(links) && !links[j+1] && continue
        a=5j
        b=5*mod(j+1,m)
        i=a+(x[a+2]>x[a+4] ? 2 : 4)
        k=b+(x[b+2]>x[b+4] ? 2 : 4)
        d=(x[i]-x[k])/tau
        value+=d*d/2
        g[i]+=d/tau
        g[k]-=d/tau
    end
    value
end

function ring_data!(g,x,curves,J)
    fill!(g,0.)
    value=0.
    fat=exp(x[41])
    for (j,c) in enumerate(curves)
        marrow=j==9
        k=marrow ? 41 : 5*(j-1)
        a,u=x[k+1],exp(x[k+2])
        b=marrow ? 0. : x[k+3]
        v=marrow ? 1. : exp(x[k+4])
        f=marrow ? x[44] : x[k+5]
        rss=da=du=db=dv=df=dt=0.
        n=length(c.t)
        for i in eachindex(c.t)
            t=c.t[i]
            h=exp(-t/fat)*c.phase[i]
            e=exp(-t/u)
            l=marrow ? 0. : exp(-t/v)
            z=a*e+b*l+f*h
            s=abs(z)
            res=magnitude(s,c.sigma,c.coils)-c.y[i]
            rss+=res^2
            slope=joint_slope(s,c)/max(s,eps())
            w=slope*real(z)
            r=slope*real(z*conj(h))
            da+=res*w*e
            du+=res*w*e*a*t/u
            db+=res*w*l
            dv+=res*w*l*b*t/v
            df+=res*r
            dt+=res*r*f*t/fat
            if J!==nothing
                row=(j-1)*n+i
                J[row,k+1]=w*e
                J[row,k+2]=w*e*a*t/u
                if !marrow
                    J[row,k+3]=w*l
                    J[row,k+4]=w*l*b*t/v
                end
                J[row,marrow ? 44 : k+5]=r
                J[row,41]=r*f*t/fat
            end
        end
        # Conservative blockwise variance estimate, including model residual.
        dof=n-(marrow ? 4 : 6)
        value+=dof/2*log(max(rss,eps()))
        weight=rss>eps() ? dof/rss : 0.
        g[k+1]=weight*da
        g[k+2]=weight*du
        if !marrow
            g[k+3]=weight*db
            g[k+4]=weight*dv
        end
        g[marrow ? 44 : k+5]=weight*df
        g[41]+=weight*dt
        if J!==nothing
            J[(j-1)*n+1:j*n,:].*=sqrt(weight)
        end
    end
    value
end

function ring_solve(cs,x,lo,hi,tau;data! = ring_data!,realrows=length(cs[1].t)*9,field_sd=0.,links=nothing,extra=0,anchor=nothing,anchor_sd=0.)
    m=length(cs)-1
    field=5m+6
    lastfield=length(x)-extra
    J=zeros(realrows,length(x))
    tmp=zeros(length(x))
    data!(tmp,x,cs,J)
    scale=clamp.(1 ./sqrt.(vec(sum(abs2,J;dims=1)).+eps()),1e-5,.25)
    for i in field:2:lastfield
        scale[i]=clamp(1/max(norm(J[:,i]),eps()),.01,15.)
    end
    bounds=permutedims(hcat(fill(2.,length(x)),lo./scale,hi./scale))
    function objective!(g,q)
        p=q.*scale
        loss=data!(g,p,cs,nothing)+ring_penalty!(g,p,tau,m,links)
        if anchor_sd>0 && !isnothing(anchor)
            for (j,hz) in enumerate(anchor)
                i=field+2(j-1)
                d=(p[i]-hz)/anchor_sd
                loss+=.5*d*d
                g[i]+=d/anchor_sd
            end
        end
        if field_sd>0
            for i=field:2:lastfield-2
                d=(p[i]-p[lastfield])/field_sd
                loss+=.5*d*d
                g[i]+=d/field_sd
                g[lastfield]-=d/field_sd
            end
        end
        g .*= scale
        loss
    end
    optimizer=L_BFGS_B(length(x),20)
    val,q=optimizer(z->objective!(tmp,z),objective!,x./scale,bounds,m=20,
            factr=1e6,pgtol=1e-6,iprint=-1,maxiter=1800,maxfun=3500)
    p=clamp.(q.*scale,lo,hi)
    for i=0:5:5m-5
        if p[i+2]>p[i+4]
            p[i+1:i+4]=p[i .+ [3,4,1,2]]
        end
    end
    (;p,val,ok=optimizer.task[1:4]==b"CONV")
end

# Local log-time uncertainty, including all nuisance directions.
function ring_sd(s,i)
    active=s.S .> maximum(s.S)*1e-10
    norm(s.Vt[.!active,i])>1e-6 && return nothing
    v=norm(s.Vt[active,i]./s.S[active])
    isfinite(v) && v>0 ? v : nothing
end

function ring_interval(t,sd,lower,upper)
    if isnothing(sd)
        return (;sd,lower=nothing,upper=nothing,closed=false)
    end
    a=t*exp(-1.96sd)
    b=t*exp(1.96sd)
    (;sd,lower=a>lower ? a : nothing,upper=b<upper ? b : nothing,
      closed=a>lower && b<upper)
end

function spatial_fit(q,sectors,marrow,seeds;phase_seed=nothing)
    te=Vector{Float64}(q.te)
    phase=cispi.(2q.hz.*te./1e6)
    curve(y)=Curve(te,y./maximum(y),phase,q.sigma/maximum(y),q.coils,:tri,false,0.,0.)
    cs=[map(s->curve(s.y),sectors);curve(marrow)]
    n=length(te)
    tau=Float64(q.spatial_tau)
    .01<=tau<=3 || error("Escala espacial inválida")
    lower=max(1e-6,Float64(q.free[1]))
    upper=Float64(q.free[2])
    lo=[repeat([0.,log(lower),0.,log(lower),0.],8);log(lower);0.;log(lower);0.]
    hi=[repeat([3.,log(upper),3.,log(upper),3.],8);log(upper);3.;log(upper);3.]
    seed=reduce(vcat,[r[1:5] for r in seeds])
    mid=median([r[4] for r in seeds])
    starts=Vector{Float64}[]
    for j in (argmin([r[6] for r in seeds]),argmax([r[6] for r in seeds]))
        push!(starts,[seed;seeds[j][6:9]])
    end
    flat=copy(last(starts))
    flat[4:5:39].=mid
    push!(starts,flat)
    fits=[ring_solve(cs,x,lo,hi,tau) for x in starts]
    best=argmin(r->r.val,fits)
    x=best.p
    phase_seed!==nothing && append!(phase_seed,x)
    J=zeros(9n+8,44)
    ring_data!(zeros(44),x,cs,J)
    for j=1:8
        J[9n+j,5j-1]=1/tau
        J[9n+j,5*mod(j,8)+4]=-1/tau
    end
    decomposition=svd(J)
    results=map(1:8) do j
        i=5j-1
        original=sectors[j].fit
        localx=copy(x)
        localx[i-3:i+1]=seeds[j][1:5]
        localx[41:44]=seeds[j][6:9]
        scratch=zeros(9n,44)
        ring_data!(zeros(44),localx,cs,scratch)
        base=scratch[[(j-1)*n+1:j*n;8n+1:9n],[i-3:i+1;41:44]]
        independent=ring_interval(original.pw_us,ring_sd(svd(base),4),lower,upper)
        interval=ring_interval(exp(x[i]),ring_sd(decomposition,i),lower,upper)
        supported=original.converged && original.comparison_ok && original.delta_aicc>0 &&
                  isempty(original.flags) && original.pw.closed && original.bm.closed
        interior=all(a->.02<a<2.94,x[[i-3,i-1,i+1,42,44]]) && x[i]-x[i-2]>1e-4 &&
                 all(a->log(lower)<a<log(upper),x[[i-2,i,41,43]])
        (;name=sectors[j].name,bw_us=exp(x[i-2]),pw_us=exp(x[i]),independent,interval,
          supported,usable=best.ok && supported && interior && interval.closed && interval.sd<=.5)
    end
    (;tau,converged=best.ok,bm_us=exp(x[41]),sectors=results)
end
