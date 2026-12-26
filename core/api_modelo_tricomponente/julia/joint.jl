# Dos medias de magnitud con un T2* de grasa común. Amplitudes independientes
# y tiempos logarítmicos. Se perfilan las dos varianzas gaussianas por separado.
function joint_cost(c,m,x)
    bw,pw,bm,mw=exp(x[2]),exp(x[4]),exp(x[6]),exp(x[8])
    rc=rm=0.
    @inbounds for i in eachindex(c.t)
        t,z=c.t[i],c.phase[i]
        fat=exp(-t/bm)*z
        sc=abs(x[1]*exp(-t/bw)+x[3]*exp(-t/pw)+x[5]*fat)
        sm=abs(x[7]*exp(-t/mw)+x[9]*fat)
        rc+=abs2(magnitude(sc,c.sigma,c.coils)-c.y[i])
        rm+=abs2(magnitude(sm,m.sigma,m.coils)-m.y[i])
    end
    length(c.t)/2*(log(max(rc,eps()))+log(max(rm,eps())))
end

# Derivada de la media Rician respecto a la magnitud de la señal.
function joint_slope(s,c)
    if c.coils<2
        a=.25*(s/c.sigma)^2
        return sqrt(π/8)*(s/c.sigma)*(besseli0x(a)+besseli1x(a))
    end
    h=1e-5*c.sigma
    (magnitude(s+h,c.sigma,c.coils)-magnitude(s-h,c.sigma,c.coils))/(2h)
end

function joint_grad!(g,c,m,x)
    fill!(g,0.)
    bw,pw,bm,mw=exp(x[2]),exp(x[4]),exp(x[6]),exp(x[8])
    rc=rm=dm=0.
    @inbounds for i in eachindex(c.t)
        t,z=c.t[i],c.phase[i]
        a,b,d,e=exp(-t/bw),exp(-t/pw),exp(-t/bm),exp(-t/mw)
        sc=x[1]*a+x[3]*b+x[5]*d*z
        sm=x[7]*e+x[9]*d*z
        u,v=abs(sc),abs(sm)
        yc=magnitude(u,c.sigma,c.coils)-c.y[i]
        ym=magnitude(v,m.sigma,m.coils)-m.y[i]
        rc+=yc^2
        rm+=ym^2
        wc=yc*joint_slope(u,c)/max(u,eps())
        wm=ym*joint_slope(v,m)/max(v,eps())
        g[1]+=wc*real(sc)*a
        g[2]+=wc*real(sc)*a*x[1]*t/bw
        g[3]+=wc*real(sc)*b
        g[4]+=wc*real(sc)*b*x[3]*t/pw
        g[5]+=wc*real(sc*conj(z))*d
        g[6]+=wc*real(sc*conj(z))*d*x[5]*t/bm
        g[7]+=wm*real(sm)*e
        g[8]+=wm*real(sm)*e*x[7]*t/mw
        g[9]+=wm*real(sm*conj(z))*d
        dm+=wm*real(sm*conj(z))*d*x[9]*t/bm
    end
    n=length(c.t)
    g[1:6].*=rc>eps() ? n/rc : 0.
    g[7:9].*=rm>eps() ? n/rm : 0.
    g[6]+=rm>eps() ? dm*n/rm : 0.
end

struct JointObjective
    c::Curve
    m::Curve
end
(f::JointObjective)(x)=joint_cost(f.c,f.m,x)

function joint_polish(f,x,lo,hi)
    scale=[.3,1.,.3,1.,.3,1.,.3,1.,.3]
    bounds=permutedims(hcat(fill(2.,9),lo./scale,hi./scale))
    opt=L_BFGS_B(9,10)
    function grad!(g,q)
        joint_grad!(g,f.c,f.m,q.*scale)
        g .*= scale
    end
    val,q=opt(v->f(v.*scale),grad!,clamp.(x,lo,hi)./scale,bounds,m=10,
              factr=1e5,pgtol=1e-7,iprint=-1,maxiter=1000,maxfun=3000)
    (;x=clamp.(q.*scale,lo,hi),val,ok=opt.task[1:4]==b"CONV")
end

# Mantener libres todos los parámetros excepto el T2* evaluado.
function joint_opt(f,starts,lo,hi)
    fits=[joint_polish(f,s,lo,hi) for s in starts]
    best=argmin(r->r.val,fits)
    if !best.ok
        retry=polish(f,best.x,lo,hi;step=2e-7)
        retry.ok && retry.val<=best.val+1e-5 && return retry
    end
    best
end

# Transformar el umbral F(1,n-k) al eje n*log(RSS/RSSmin).
# Aproximación de muestra pequeña para el bloque de la ROI dominante.
# No es un intervalo exacto en el problema no lineal de dos varianzas.
function joint_cutoff(n,k)
    df=n-k
    l,h=0.,1.
    for _ in 1:52
        u=(l+h)/2
        if first(beta_inc(.5,df/2,u))<.95
            l=u
        else
            h=u
        end
    end
    -n*log1p(-(l+h)/2)
end

function joint_profile(f,best,lo,hi,j)
    # Con banda común, PW designa el agua de mayor T2*. No hay frontera fija.
    shared=lo[2]==lo[4] && hi[2]==hi[4]
    start=shared ? max(lo[j],log(10.)) : lo[j]
    grid=sort(unique([lo[j];range(start,hi[j],length=shared ? 29 : 17);best.x[j]]))
    center=findfirst(==(best.x[j]),grid)
    costs=fill(best.val,length(grid))
    winner=best
    valid=true
    for direction in (-1,1)
        seed=best.x
        for i in center+direction:direction:(direction<0 ? 1 : length(grid))
            l,h=copy(lo),copy(hi)
            l[j]=h[j]=grid[i]
            shared && j==4 && (h[2]=grid[i])
            r=joint_opt(f,[seed,best.x],l,h)
            costs[i]=r.val
            r.val<winner.val && (winner=r)
            seed=r.x
            valid &= r.ok
        end
    end
    delta=2 .* (costs .- best.val)
    cutoff=joint_cutoff(length(f.c.t),j==4 ? 6 : 4)
    accepted=findall(<=(cutoff),delta)
    a,b=first(accepted),last(accepted)
    valid &= minimum(delta)>=-1e-4 && length(accepted)==b-a+1
    function edge(i,d)
        k=i+d
        checkbounds(Bool,grid,k) || return nothing
        inside,outside=grid[i],grid[k]
        for _ in 1:8
            u=(inside+outside)/2
            l,h=copy(lo),copy(hi)
            l[j]=h[j]=u
            shared && j==4 && (h[2]=u)
            fit=joint_opt(f,[best.x],l,h)
            valid &= fit.ok && fit.val>=best.val-1e-4
            if 2*(fit.val-best.val)<=cutoff
                inside=u
            else
                outside=u
            end
        end
        exp((inside+outside)/2)
    end
    lower,upper=edge(a,-1),edge(b,1)
    winner,(;us=exp.(grid),delta,cutoff,lower,upper,valid,closed=valid && lower!==nothing && upper!==nothing)
end

function joint_fit(q; seeds=nothing)
    t,y,z=Vector{Float64}(q.te),Vector{Float64}(q.y),Vector{Float64}(q.marrow)
    n=length(t)
    n==length(y)==length(z) && length(unique(t))>=8 && all(isfinite,t) &&
        minimum(t)>=0 && all(isfinite,y) && all(isfinite,z) && min(minimum(y),minimum(z))>=0 &&
        min(maximum(y),maximum(z),q.sigma)>0 && q.coils>=1 || error("Datos conjuntos inválidos")
    phase=cispi.(2q.hz.*t./1e6)
    curve(v)=Curve(t,v./maximum(v),phase,q.sigma/maximum(v),q.coils,:tri,false,0.,0.)
    c,m=curve(y),curve(z)
    f=JointObjective(c,m)
    low,split,top,bmin,bmax=Float64.(Tuple(q.bands))
    0<low<split<top && 0<bmin<bmax || error("Bandas conjuntas inválidas")
    lo=[0.,log(low),0.,log(split),0.,log(bmin),0.,log(100.),0.]
    hi=[3.,log(split),3.,log(top),3.,log(bmax),3.,log(120000.),3.]
    free=get(q,:free,nothing)
    if free!==nothing
        floor_us,ceiling_us=Float64.(Tuple(free))
        0<=floor_us<ceiling_us && ceiling_us>=10000 || error("Rango común inválido")
        lo[2:2:8].=log(max(1e-6,floor_us))
        hi[2:2:8].=log(ceiling_us)
        low=max(1e-6,floor_us)
    end
    function ordered(r)
        if free!==nothing && r.x[2]>r.x[4]
            r.x[1:4]=r.x[[3,4,1,2]]
        end
        r
    end
    starts=[[a,log(b),1-a-g,log(p),g,log(sqrt(bmin*bmax)),.15,log(20000.),.85]
        for (a,b,p,g) in ((.5,300.,6000.,.2),(.15,1100.,18000.,.25),
                           (.3,.85split,9000.,.05),(.05,500.,28000.,.55))]
    push!(starts,[.2,log(800.),.5,log(13000.),.3,log(bmin),.75,log(12000.),.25])
    if free!==nothing
        append!(starts,[[.3,log(t),.45,log(u),.25,log(v),.15,log(20000.),.85]
                         for (t,u,v) in ((200.,6000.,60000.),(2500.,12000.,18000.),(5000.,40000.,80000.))])
    end
    best=ordered(joint_opt(f,starts,lo,hi))
    winner,pw=joint_profile(f,best,lo,hi,4)
    other,bm=joint_profile(f,best,lo,hi,6)
    for _ in 1:2
        min(winner.val,other.val)>=best.val-1e-4 && break
        best=ordered(joint_opt(f,[best.x,winner.x,other.x],lo,hi))
        winner,pw=joint_profile(f,best,lo,hi,4)
        other,bm=joint_profile(f,best,lo,hi,6)
    end
    x=best.x
    seeds!==nothing && push!(seeds,copy(x))
    # Comparar con una sola agua + grasa, y con dos aguas sin grasa cortical.
    # La médula sigue aportando su propia curva en ambos modelos.
    function reduced(j)
        l,h=copy(lo),copy(hi)
        h[j]=0.
        l[j+1]=h[j+1]=x[j+1]
        j==1 && (l[4]=log(low))
        if j==5
            # T2* de grasa sigue libre en médula.
            l[6],h[6]=lo[6],hi[6]
        end
        joint_opt(f,[x,starts...],l,h)
    end
    waterfat,waters=reduced(1),reduced(5)
    ic(r,k)=2r.val+2k+2k*(k+1)/(2n-k-1)
    advantage=min(ic(waterfat,9),ic(waters,10))-ic(best,11)
    physical(v)=[iseven(i) ? exp(t) : t for (i,t) in enumerate(v)]
    flags,_=limits(physical(x),physical(lo),physical(hi),["BW","T2_bw","PW","T2_pw","BM","T2_bm","MW","T2_mw","MF"])
    free!==nothing && x[4]-x[2]<1e-4 && push!(flags,"BW≈PW")
    (;bw_us=exp(x[2]),pw_us=exp(x[4]),bm_us=exp(x[6]),pw,bm,flags,
      nll_relative=best.val,delta_aicc=advantage,converged=best.ok,
      comparison_ok=waterfat.ok && waters.ok)
end
