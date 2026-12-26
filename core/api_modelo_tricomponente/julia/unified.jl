# Same complex likelihood for one or eight cortical blocks and one marrow.
# Frequencies and relative amplitudes from Mapas T2 / wf_separation_service.
const FAT_PPM=[-3.80,-3.40,-2.60,-1.94,-.39,.60]
const FAT_BASE=[.087,.693,.128,.004,.039,.048]
const SAT=[1,3,4,5,6]
fat_basis(te,q)=cispi.((-2q.phase_sign*42.57747892*q.engine.tesla/1e6).*(te*FAT_PPM'))
function fat_spectrum(te,q,model=q.engine.spectrum,weights=nothing)
    e=q.engine
    model=="single" && return cispi.(2q.phase_sign*q.hz.*te./1e6)
    w=isnothing(weights) ? FAT_BASE : Float64.(weights)
    fat_basis(te,q)*(w/sum(w))
end

# Five log ratios relative to the dominant line. The calibration sees only
# marrow and is repeated inside each training fold.
function shape_warnings(a,q,reference=0.)
    notes=String[]
    lo,hi=max(1e-6,q.free[1]),q.free[2]
    all(t->lo*1.0001<t<hi*.9999,(a.fat_us,a.water_us)) ||
        push!(notes,"T2* medular en el límite")
    # Screening only: a true field offset can also exceed half the separation.
    abs(a.hz-reference)<.5*42.57747892*q.engine.tesla*3.4 ||
        push!(notes,"B₀ medular compatible con intercambio agua-grasa")
    notes
end

map_anchor(q)=get(q,:use_fieldmap,false) ? get(q.engine,:map_anchor_sd_hz,8.) : 0.

# Same simplex and prior in the marrow calibration and the joint profiles.
function spectral_shape(r,B)
    w=copy(FAT_BASE)
    w[SAT].*=exp.(r)
    w./=sum(w)
    D=(Diagonal(w)-w*w')[:,SAT]
    w,D,B*w,B*D
end

function marrow_shape(c,q,reference=0.)
    anchor_sd=map_anchor(q)
    B=fat_basis(c.t,q)
    tau=q.engine.weight_log_sd
    n=length(c.t)
    unpack(x)=spectral_shape(x[7:11],B)
    function objective!(g,x)
        _,_,phase,dphase=unpack(x)
        loss=phase_data!(g,x,[PhaseCurve(c.t,c.y,phase)],nothing)
        rss=0.
        for i=1:n
            t=c.t[i]
            rot=cis(x[5]+2π*t*x[6]/1e6)
            f=x[4]*exp(-t/exp(x[1]))*rot
            r=x[2]*exp(-t/exp(x[3]))*rot+f*phase[i]-c.y[i]
            rss+=abs2(r)
            for a=1:5
                g[6+a]+=real(conj(r)*f*dphase[i,a])
            end
        end
        g[7:11].*=rss>eps() ? (2n-6)/rss : 0.
        g[7:11].+=x[7:11]/tau^2
        if anchor_sd>0
            loss+=.5*((x[6]-reference)/anchor_sd)^2
            g[6]+=(x[6]-reference)/anchor_sd^2
        end
        loss+sum(abs2,x[7:11])/(2tau^2)
    end
    l,h=log(max(1e-6,q.free[1])),log(q.free[2])
    span=q.b0_span_hz
    lo=[l,0.,l,0.,-4π,-span,fill(-10.,5)...]
    hi=[h,3.,h,3.,4π,span,fill(10.,5)...]
    bounds=permutedims(hcat(fill(2.,11),lo,hi))
    starts=anchor_sd>0 ? (50000.,15000.,50000.,15000.) : (50000.,15000.)
    candidates=map(enumerate(starts)) do (idx,tf)
        x=clamp.([log(tf),.15,log(20000.),.85,0.,0.,zeros(5)...],lo,hi)
        phase_start!(x,[c],span,0.;reference=idx>2 ? [reference] : nothing)
        opt=L_BFGS_B(11,15)
        val,p=opt(z->objective!(zero(z),z),objective!,x,bounds,m=15,
            factr=1e6,pgtol=1e-6,iprint=-1,maxiter=900,maxfun=1800)
        (;val,p,ok=opt.task[1:4]==b"CONV" && isfinite(val))
    end
    best=argmin(r->( !r.ok,r.val),candidates)
    w,D,phase,dphase=unpack(best.p)
    (;weights=w,D,phase,dphase,ok=best.ok && .02<best.p[4]<2.94 && abs(best.p[6])<span-.01,
      hz=best.p[6],water_us=exp(best.p[3]),fat_us=exp(best.p[1]))
end

function unified_roi(q)
    n=length(q.te)
    function unpack(rows,hz)
        [(complex.(Float64.(r[1:n]),Float64.(r[n+1:end])),q.use_fieldmap ? Float64(hz[k]) : 0.)
         for (k,r) in enumerate(rows)]
    end
    unified_fit(q,[unpack(q.pixel_complex,q.pixel_b0_hz),unpack(q.marrow_complex,q.marrow_b0_hz)])
end

# Repeat the complete complex fit on fixed data. Only the initialization
# changes. Keep the first fit as the nominal estimate for reproducibility.
function unified_fit(q,pixels;ids=nothing)
    n=get(q.engine,:repeats,1)
    first_fit=fit_once(q,pixels,ids,1)
    if get(q.engine,:compare_spectra,false)
        model=q.engine.spectrum=="six" ? "single" : "six"
        other=fit_once(q,pixels,ids,1;model)
        contrast=(;model,validation=other.validation,converged=other.converged,
            loss=other.trial_losses[1],fat=other.fat,marrow_water_us=other.marrow_water_us,marrow_hz=other.marrow_hz,
            sectors=[(;s.name,s.bw,s.pw,s.hz,s.components,s.reliability) for s in other.sectors])
        first_fit=merge(first_fit,(;contrast))
    end
    n==1 && return first_fit
    fits=[first_fit; [fit_once(q,pixels,ids,k) for k in 2:n]]
    sectors=map(eachindex(first_fit.sectors)) do j
        samples=map(eachindex(fits)) do k
            r=fits[k]
            s=r.sectors[j]
            (;index=k,seed=q.engine.seed+k-1,loss=r.trial_losses[1],converged=r.converged,
              bw_us=s.bw.us,pw_us=s.pw.us,fat_us=r.fat.us,hz=s.hz,marrow_hz=r.marrow_hz,
              sd=s.pw.interval.sd,lower=s.pw.interval.lower,upper=s.pw.interval.upper,
              stable=s.stable,reliable=s.reliability.reliable,reasons=s.reliability.reasons,
              reliable_bw=s.components.bw.reliable,reliable_pw=s.components.pw.reliable,
              reliable_fat=s.components.fat.reliable)
        end
        function stats(field)
            values=[r.converged ? getproperty(r,field) : nothing for r in samples]
            good=Float64[v for v in values if !isnothing(v) && isfinite(v)]
            quartiles=isempty(good) ? nothing : quantile(good,[.25,.5,.75])
            (;values,quartiles,converged=length(good))
        end
        runs=(;bw=stats(:bw_us),pw=stats(:pw_us))
        merge(first_fit.sectors[j],(;runs,samples))
    end
    merge(first_fit,(;sectors,trial_losses=[r.trial_losses[1] for r in fits]))
end

function fit_once(q,pixels,ids,rep;model=q.engine.spectrum)
    e=q.engine
    m=length(pixels)-1
    links=isnothing(ids) ? nothing : [mod(ids[j]+1,8)==ids[mod1(j+1,m)] for j=1:m]
    1<=m<=8 && all(!isempty,pixels) || error("Faltan píxeles corticales o medulares")
    te=Vector{Float64}(q.te)
    spectrum=fat_spectrum(te,q,model)
    rng=Xoshiro(e.seed)
    function curves(sd,keep=eachindex(te);held=nothing,k=nothing)
        times=te[keep]
        z=(;te=times,signal=zeros(ComplexF64,length(times),m+1))
        local refs=zeros(m+1)
        local cs=PhaseCurve[]
        for (j,region) in enumerate(pixels)
            fields=[f+(sd>0 ? sd*randn(rng) : 0.) for (_,f) in region]
            refs[j]=median(fields)
            target=zero(ComplexF64)
            for (idx,(s,_)) in enumerate(region)
                sampled=s[keep]
                deviation=q.use_fieldmap ? fields[idx]-refs[j] : 0.
                phase_add!(z,j,q.use_fieldmap ? field_rotate(sampled,times,deviation) : sampled)
                if !isnothing(held)
                    target+=s[k]*cispi(-2deviation*(te[k]-minimum(times))/1e6)*cis(-angle(sampled[argmin(times)]))
                end
            end
            y=z.signal[:,j]
            if maximum(abs,y)==0 && length(times)<length(te)
                return nothing,refs
            end
            maximum(abs,y)>0 || error("Señal compleja nula")
            !isnothing(held) && push!(held,target/maximum(abs,y))
            push!(cs,PhaseCurve(times,y./maximum(abs,y),spectrum[keep]))
        end
        cs,refs
    end
    individual=model=="marrow"
    function calibrate(c,reference)
        individual || return c,nothing
        a=marrow_shape(last(c),q,reference)
        [PhaseCurve(u.t,u.y,a.phase) for u in c],a
    end
    raw,refs=curves(0.)
    cs,cal=calibrate(raw,refs[end])
    anchor_sd=map_anchor(q)
    valid_shape=!individual || cal.ok
    warnings=individual ? shape_warnings(cal,q,refs[end]) : String[]
    folds=map(eachindex(te)) do k
        held=ComplexF64[]
        training,_=curves(0.,setdiff(eachindex(te),[k]);held,k)
        isnothing(training) && return nothing
        train,a=calibrate(training,refs[end])
        individual && !a.ok && return nothing
        phase=individual ? only(fat_basis(te[k:k],q)*a.weights) : spectrum[k]
        (;train,held,phase)
    end
    low,high=max(1e-6,q.free[1]),Float64(q.free[2])
    span=q.b0_span_hz
    lo=[repeat([0.,log(low),0.,log(low),0.],m);log(low);0.;log(low);0.;repeat([-4π,-span],m+1)]
    hi=[repeat([3.,log(high),3.,log(high),3.],m);log(high);3.;log(high);3.;repeat([4π,span],m+1)]
    rows=2length(te)*(m+1)
    solve(start,c=cs,l=lo,h=hi;anchor=refs)=ring_solve(c,clamp.(start,l,h),l,h,q.spatial_tau;
        data! = phase_data!,realrows=2length(c[1].t)*(m+1),field_sd=q.b0_sd_hz,links=links,anchor,anchor_sd)
    function run_batch(trial,model=cs;fresh=false)
        # First run keeps the established deterministic starts. Subsequent
        # runs randomize only initialization. All echo samples stay fixed.
        start_rng=trial==1 && !fresh ? rng : Xoshiro(e.seed+trial-1)
        map(1:e.starts) do k
            a,b,f=trial==1 && k<=2 ? (400.,6000.,50000.) :
                (exp(rand(start_rng)*3+5),exp(rand(start_rng)*3+8),exp(rand(start_rng)*2+9))
            s=clamp.([repeat([.3,log(a),.45,log(b),.25],m);log(f);.15;log(20000.);.85;zeros(2m+2)],lo,hi)
            phase_start!(s,model,span,0.;reference=q.use_fieldmap && iseven(k) ? refs : nothing)
            if k==2 && !q.use_fieldmap
                s[5m+6:2:end-2].=s[end]
            end
            solve(s,model)
        end
    end
    # True held-out predictions. Unlike the influence check, do not start
    # from a fit that has already seen the held-out echo. Recalculate phase,
    # scaling and the field search on the retained echoes alone.
    function prediction(k)
        fold=folds[k]
        isnothing(fold) && return nothing
        training,held=fold.train,fold.held
        candidates=filter(r->r.ok && isfinite(r.val),run_batch(1,training;fresh=true))
        isempty(candidates) && return nothing
        p=argmin(r->r.val,candidates).p
        t=te[k]
        errors=map(1:m+1) do j
            tail=5m+1
            b=5*(j-1)
            water=j>m ? p[tail+1]*exp(-t/exp(p[tail+2])) :
                p[b+1]*exp(-t/exp(p[b+2])) + p[b+3]*exp(-t/exp(p[b+4]))
            fat=p[j>m ? tail+3 : b+5]*exp(-t/exp(p[tail]))*fold.phase
            h=tail+2+2j
            abs2((water+fat)*cis(p[h]+2π*t*p[h+1]/1e6)-held[j])
        end
        all(isfinite,errors) ? errors : nothing
    end
    function validate_spectrum()
        errors=map(prediction,eachindex(te))
        valid=count(!isnothing,errors)
        valid==length(te) || return (;valid,total=length(te),cortical=nothing,marrow=nothing,
            balanced=nothing,per_sector=nothing,errors)
        per_sector=[sqrt(mean(row[j] for row in errors)) for j=1:m]
        cortical=sqrt(mean(abs2,per_sector))
        marrow=sqrt(mean(row[end] for row in errors))
        (;valid,total=length(te),cortical,marrow,balanced=hypot(cortical,marrow)/sqrt(2),per_sector,errors)
    end
    validation=get(e,:compare_spectra,false) && rep==1 ? validate_spectrum() : nothing
    fits=run_batch(rep)
    trials=[argmin(r->r.val,fits)]
    function summary(i)
        values=[r.ok ? exp(r.p[i]) : nothing for r in trials]
        ok=Float64[v for v in values if !isnothing(v) && isfinite(v)]
        quartiles=isempty(ok) ? nothing : quantile(ok,[.25,.5,.75])
        (;values,quartiles,converged=length(ok))
    end
    best=argmin(r->r.val,fits)
    x=best.p
    near=filter(r->r.ok && r.val<=best.val+1.92073,fits)
    J=zeros(rows+2m+(anchor_sd>0 ? m+1 : 0),length(x))
    if anchor_sd>0
        for j=1:m+1
            J[rows+2m+j,5m+4+2j]=1/anchor_sd
        end
    end
    phase_data!(zero(x),x,cs,J)
    for j=1:m
        if m>1 && (isnothing(links) || links[j])
            J[rows+j,5j-1]=1/q.spatial_tau
            J[rows+j,5mod(j,m)+4]=-1/q.spatial_tau
        end
        if q.b0_sd_hz>0
            J[rows+m+j,5m+4+2j]=1/q.b0_sd_hz
            J[rows+m+j,end]=-1/q.b0_sd_hz
        end
    end
    # Shared spectral offset and fitted B0 are distinct nuisance directions.
    # Rotate the weighted fat amplitude derivative by i*2π*TE*amplitude.
    conditional=svd(J)
    freq_sd=get(e,:frequency_sd_hz,4.)
    step_hz=get(e,:frequency_step_hz,8.)
    limit_pct=get(e,:frequency_limit_pct,20.)
    aug=J
    dec=conditional
    if freq_sd>0
        aug=zeros(size(J,1)+1,size(J,2)+1)
        aug[1:end-1,1:end-1].=J
        aug[end,end]=1/freq_sd
        for j=1:m+1, k in eachindex(te)
            f=j<=m ? 5j : 5m+4
            row=2*((j-1)*length(te)+k)-1
            w=2π*q.phase_sign*te[k]*x[f]/1e6
            aug[row,end]=-w*J[row+1,f]
            aug[row+1,end]=w*J[row,f]
        end
        dec=svd(aug)
    end
    # Local joint curvature at the marrow plug-in estimate. Add the five
    # nuisance directions and their prior once, never a second marrow block.
    fixed_dec=dec
    calibration=nothing
    if individual
        nr,nc=size(aug)
        A=zeros(nr+5,nc+5)
        A[1:nr,1:nc].=aug
        A[nr+1:end,nc+1:end].=Matrix(I,5,5)/e.weight_log_sd
        for j=1:m+1, k in eachindex(te)
            f=j<=m ? 5j : 5m+4
            row=2*((j-1)*length(te)+k)-1
            d=complex(J[row,f],J[row+1,f])*x[f]/cal.phase[k]
            for a=1:5
                v=d*cal.dphase[k,a]
                A[row,nc+a]=real(v)
                A[row+1,nc+a]=imag(v)
            end
        end
        dec=svd(A)
        active=dec.S .> maximum(dec.S)*1e-10
        sd=[norm((dec.Vt[active,nc+1:end]*cal.D[i,:])./dec.S[active]) for i=1:6]
        calibration=(;reference_hz=refs[end],anchor_sd,warnings,ppm=FAT_PPM,cal.weights,cal.ok,cal.hz,cal.water_us,cal.fat_us,sd)
    end
    # Refit all tissue and field parameters. Shift all peaks together,
    # preserving their relative positions, weights and the observed phases.
    checks=map((-step_hz,step_hz)) do shift
        phase=cs[end].phase .* cispi.(2q.phase_sign*shift.*te./1e6)
        shifted=[PhaseCurve(c.t,c.y,phase) for c in cs]
        candidates=map(fits) do r
            solve(r.p,shifted)
        end
        # Also search from the nominal initial conditions in the shifted model.
        append!(candidates,run_batch(rep,shifted))
        argmin(r->r.val,candidates)
    end
    draws=Vector{Float64}[]
    if q.use_fieldmap
        for _=1:e.draws
            c,perturbed=curves(e.pixel_sd_hz)
            c,a=calibrate(c,perturbed[end])
            individual && !a.ok && continue
            r=solve(x,c;anchor=perturbed)
            r.ok && push!(draws,r.p)
        end
    end
    function estimate(i)
        local_sd=ring_sd(dec,i)
        map_sd=length(draws)>=2 ? std([p[i] for p in draws]) : nothing
        total=isnothing(local_sd) ? nothing : hypot(local_sd,something(map_sd,0.))
        spread=isempty(near) ? nothing : maximum(abs(r.p[i]-x[i]) for r in near)
        (;fixed_weights_sd=ring_sd(fixed_dec,i),us=exp(x[i]),interval=ring_interval(exp(x[i]),total,low,high),conditional_sd=ring_sd(conditional,i),local_sd,map_sd,spread)
    end
    # Constrained refits on both sides. Order the two waters in this block
    # so the optimizer cannot swap the fixed label with the free one.
    flexible=individual && get(e,:refit_weights,true) && e.profile_steps>0
    B=flexible ? fat_basis(te,q) : nothing
    function spectral_data!(g,p,c,J)
        r=p[end-4:end]
        _,_,phase,dphase=spectral_shape(r,B)
        curves_w=[PhaseCurve(u.t,u.y,phase) for u in c]
        loss=phase_data!(g,p,curves_w,J,dphase)
        g[end-4:end].+=r/e.weight_log_sd^2
        loss+.5sum(abs2,r)/e.weight_log_sd^2
    end
    function refit(p,l,h)
        lower=[l;fill(-10.,5)]
        upper=[h;fill(10.,5)]
        ring_solve(cs,clamp.(p,lower,upper),lower,upper,q.spatial_tau;
            data! = spectral_data!,realrows=rows,field_sd=q.b0_sd_hz,links,
            extra=5,anchor=refs,anchor_sd)
    end
    # Use the unrestricted penalized optimum for the LR denominator. Never
    # compare a free-weight constrained fit against a fixed-weight denominator.
    center=if flexible
        ratios=log.((cal.weights[SAT]./FAT_BASE[SAT]).*(FAT_BASE[2]/cal.weights[2]))
        refit([x;ratios],lo,hi)
    else
        best
    end
    profile_reference=flexible ? (;converged=center.ok,loss=center.val,
        weights=first(spectral_shape(center.p[end-4:end],B)),
        waters=[(;bw_us=exp(center.p[5j-3]),pw_us=exp(center.p[5j-1])) for j=1:m],
        fat_us=exp(center.p[5m+1])) : nothing
    function profile(i,short;variable=flexible)
        base=variable ? center : best
        d=clamp(something(ring_sd(dec,i),.4),.025,1.)
        map((-1,1)) do direction
            points=NamedTuple[]
            for k=1:e.profile_steps
                v=clamp(base.p[i]+direction*d*2.0^(k-1),lo[i],hi[i])
                l,h=copy(lo),copy(hi)
                l[i]=h[i]=v
                if !isnothing(short)
                    short ? (l[i+2]=v) : (h[i-2]=v)
                end
                r=variable ? refit(base.p,l,h) : solve(x,cs,l,h)
                delta=2(r.val-base.val)
                weights=variable ? first(spectral_shape(r.p[end-4:end],B)) : nothing
                push!(points,(;us=exp(v),delta,ok=r.ok && base.ok,weights))
                (delta>=3.84146 || v==lo[i] || v==hi[i]) && break
            end
            points
        end
    end
    # Influence diagnostic, independent of the magnitude fit. Rebuild the
    # reference phase, normalization and all regional curves after each omission.
    echo_limit=get(e,:echo_limit_pct,20.)
    omissions=map(eachindex(te)) do k
        isnothing(folds[k]) && return nothing
        reduced=folds[k].train
        warm=solve(x,reduced)
        fresh=copy(x)
        phase_start!(fresh,reduced,span,0.;reference=q.use_fieldmap ? refs : nothing)
        cold=solve(fresh,reduced)
        argmin(r->r.val,(warm,cold))
    end
    # Test each parameter with its own profile and refit perturbations.
    # The fat time is shared, but its cortical amplitude is sector-specific.
    fat=estimate(5m+1)
    fat_profile=profile(5m+1,nothing)
    function component(k,est,curve,amp,water_pair,field_ok)
        reasons=String[]
        interior(p)=lo[k]+1e-4<p[k]<hi[k]-1e-4 &&
            (isnothing(water_pair) || p[water_pair]-p[water_pair-2]>1e-4)
        function change(r)
            if isnothing(r) || !r.ok || !isfinite(r.p[k])
                return nothing
            end
            100*expm1(r.p[k]-x[k])
        end
        freq=map(change,checks)
        echo=map(change,omissions)
        function assess(values,refits,limit)
            valid=findall(!isnothing,values)
            worst=isempty(valid) ? nothing : argmax(j->abs(values[j]),valid)
            peak=isnothing(worst) ? nothing : abs(values[worst])
            ok=length(valid)==length(refits) && !isempty(valid) && peak<=limit &&
                all(r->interior(r.p),refits)
            (;ok,peak,worst)
        end
        f=assess(freq,checks,limit_pct)
        t=assess(echo,omissions,echo_limit)
        profile_ok=all(side->!isempty(side) && all(p->p.ok && p.delta>=-1e-3,side) &&
                           last(side).delta>=3.84146,curve)
        precision_ok=est.interval.closed && est.interval.sd<=.5 &&
                     !isnothing(est.spread) && est.spread<=.25
        append!(reasons,warnings)
        valid_shape || push!(reasons,"Calibración medular insuficiente")
        best.ok && length(near)>=2 || push!(reasons,"Arranques sin consenso")
        field_ok || push!(reasons,"Campo fuera de tolerancia")
        (!q.use_fieldmap || length(draws)==e.draws) || push!(reasons,"Perturbaciones B₀ incompletas")
        amp || push!(reasons,"Amplitud en el límite")
        interior(x) || push!(reasons,"Tiempo en el límite o aguas sin separación")
        profile_ok || push!(reasons,"Perfil abierto o inconsistente")
        precision_ok || push!(reasons,"Incertidumbre o dispersión")
        f.ok || push!(reasons,"Sensibilidad a frecuencia o reajuste inválido")
        t.ok || push!(reasons,"Sensibilidad a ecos o reajuste inválido")
        (;version="component-v1",reliable=isempty(reasons),reasons,profile_ok,precision_ok,
          amplitude_ok=amp,frequency_ok=f.ok,frequency_pct=freq,max_frequency_pct=f.peak,
          echo_ok=t.ok,changes_pct=echo,maximum_pct=t.peak,
          worst_te_us=isnothing(t.worst) ? nothing : te[t.worst])
    end
    sectors=map(1:m) do j
        i=5j-1
        bw,pw=estimate(i-2),estimate(i)
        profiles=(;bw=profile(i-2,true),pw=profile(i,false))
        conditional_profiles=flexible ? (;bw=profile(i-2,true;variable=false),pw=profile(i,false;variable=false)) : nothing
        closed=all(side->!isempty(side) && all(p->p.ok && p.delta>=-1e-3,side) &&
                   last(side).delta>=3.84146,(profiles.bw...,profiles.pw...))
        hz=x[5m+4+2j]
        sensitivity=map(checks,(-step_hz,step_hz)) do r,shift
            change_pct=100*expm1(r.p[i]-x[i])
            interior=lo[i]+1e-4<r.p[i]<hi[i]-1e-4 && r.p[i]-r.p[i-2]>1e-4
            (;shift,pw_us=exp(r.p[i]),change_pct,ok=r.ok,interior,
              field_hz=r.p[5m+4+2j],marrow_hz=r.p[end])
        end
        frequency_ok=all(t->t.ok && t.interior && abs(t.change_pct)<=limit_pct,sensitivity)
        changes=map(omissions) do r
            isnothing(r) || !r.ok || !isfinite(r.p[i]) ? nothing : 100*expm1(r.p[i]-x[i])
        end
        successful=findall(!isnothing,changes)
        worst=isempty(successful) ? nothing : argmax(k->abs(changes[k]),successful)
        maximum_pct=isnothing(worst) ? nothing : abs(changes[worst])
        echo_ok=length(successful)==length(te) && maximum_pct<=echo_limit &&
            all(r->lo[i]+1e-4<r.p[i]<hi[i]-1e-4 && r.p[i]-r.p[i-2]>1e-4,omissions)
        reasons=String[]
        append!(reasons,warnings)
        valid_shape || push!(reasons,"Calibración medular insuficiente")
        best.ok && length(near)>=2 || push!(reasons,"Arranques sin consenso")
        closed || push!(reasons,"Perfiles abiertos o inconsistentes")
        frequency_ok || push!(reasons,"Sensibilidad a frecuencia")
        all(t->t.interval.closed && t.interval.sd<=.5 && !isnothing(t.spread) && t.spread<=.25,(bw,pw)) ||
            push!(reasons,"Incertidumbre o dispersión de las aguas")
        (!q.use_fieldmap || length(draws)==e.draws) || push!(reasons,"Perturbaciones B₀ incompletas")
        all(v->.02<v<2.94,x[[i-3,i-1,i+1,5m+2,5m+4]]) || push!(reasons,"Amplitud en el límite")
        x[i]-x[i-2]>1e-4 && lo[5m+1]<x[5m+1]<hi[5m+1] || push!(reasons,"Componentes sin separación o en el límite")
        abs(hz-x[end])<abs(q.hz)/2 && max(abs(hz),abs(x[end]))<span-.01 || push!(reasons,"Campo fuera de tolerancia")
        stable=isempty(reasons)
        echo_ok || push!(reasons,"Sensibilidad a ecos o reajuste inválido")
        reliability=(;version="complex-v1",reliable=stable && echo_ok,reasons,echo_ok,
            limit_pct=echo_limit,maximum_pct,worst_te_us=isnothing(worst) ? nothing : te[worst],
            omitted_te_us=te,changes_pct=changes,successful=length(successful))
        field_ok=abs(hz-x[end])<abs(q.hz)/2 && max(abs(hz),abs(x[end]))<span-.01
        components=(
            bw=component(i-2,bw,profiles.bw,.02<x[i-3]<2.94,i,field_ok),
            pw=component(i,pw,profiles.pw,.02<x[i-1]<2.94,i,field_ok),
            fat=component(5m+1,fat,fat_profile,.02<x[i+1]<2.94 && .02<x[5m+4]<2.94,nothing,field_ok))
        (;conditional_profiles,components,reliability,name=!isnothing(ids) ? "S$(ids[j])" : m==1 ? "ROI" : "S$(j-1)",runs=(;bw=summary(i-2),pw=summary(i)),bw,pw,profiles,closed,stable,hz,sensitivity,frequency_ok,
          phase_rad=angle(cis(x[5m+3+2j])),count=length(pixels[j]))
    end
    (;profile_reference,marrow_water_us=exp(x[5m+3]),calibration,validation,frequency_sd_fitted_hz=freq_sd>0 ? ring_sd(dec,length(x)+1) : nothing,
      sectors,trial_losses=[r.val for r in trials],fat,fat_profile,marrow_hz=x[end],converged=best.ok && valid_shape,
      starts=[(;loss=r.val,ok=r.ok) for r in fits],near=length(near),draws=length(draws),
      engine=e,free=q.free,phase_sign=q.phase_sign,hz=q.hz,spatial_tau=q.spatial_tau,
      b0_sd_hz=q.b0_sd_hz,b0_span_hz=span,use_fieldmap=q.use_fieldmap)
end

# The magnitude likelihood is invariant to permutation. Compare both
# assignments with the complex marrow signal, profiling scale, phase and B0.
function marrow_label(q)
    t=Float64.(q.te)
    y=complex.(Float64.(q.re),Float64.(q.im))
    u=q.aw*exp.(-t/q.tw)
    v=q.af*exp.(-t/q.tf)
    phase=fat_spectrum(t,q)
    if q.engine.spectrum=="marrow"
        shape=marrow_shape(PhaseCurve(t,y./maximum(abs,y),phase),q,get(q,:field_reference,0.))
        shape.ok && isempty(shape_warnings(shape,q,get(q,:field_reference,0.))) || return (;identified=false)
        phase=shape.phase
    end
    function score(z)
        c=conj.(z).*y
        power(h)=abs2(sum(c.*cispi.((-2h/1e6).*t)))
        span=q.b0_span_hz
        h=argmax(power,-span:1.:span)
        h=argmax(power,max(-span,h-1):.02:min(span,h+1))
        (;hz=h,error=max(0.,1-power(h)/(sum(abs2,z)*sum(abs2,y))))
    end
    direct,reverse=score(u+v.*phase),score(v+u.*phase)
    swap=reverse.error<direct.error
    winner,other=swap ? (reverse,direct) : (direct,reverse)
    shift=q.engine.spectrum=="single" ? abs(q.hz) : 42.57747892*q.engine.tesla*3.4
    identified=abs(winner.hz-get(q,:field_reference,0.))<shift/2 && abs(winner.hz)<q.b0_span_hz-.01 && winner.error<.2 &&
        winner.error<.9other.error && other.error-winner.error>1e-6
    (;identified,swap,direct,reverse)
end
