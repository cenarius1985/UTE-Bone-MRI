# Complex eight-sector likelihood. For each ROI, fit an independent initial
# phase and B0 (Hz), with a common signed fat shift and a single marrow curve.
struct PhaseCurve
    t::Vector{Float64}
    y::Vector{ComplexF64}
    phase::Vector{ComplexF64}
end

function phase_sample(te,v,q,seed,j)
    rng=Xoshiro(seed)
    noise=complex.(randn(rng,length(te)),randn(rng,length(te)))
    fat=v.S_bm*(j==9 ? 6 : 1)
    multi=get(q,:sim_six,false) ? fat_spectrum(te,q,"six",get(q,:sim_weights,nothing)) : nothing
    offset=q.sim_b0_hz+4cospi((j-1)/4)
    [begin
        water=j==9 ? fat*(.15/.85)*exp(-t/20000) :
            v.S_bw*exp(-t/v.T2_bw)+v.S_pw*exp(-t/v.T2_pw)
        z=water+fat*exp(-t/v.T2_bm)*(isnothing(multi) ? cispi(2q.phase_sign*q.hz*t/1e6) : multi[i])
        # Circular noise expressed in the signal frame to pair the exact same
        # magnitudes and random numbers as the magnitude-only simulator.
        (z+q.sigma*noise[i]*cis(angle(z)))*cis(.7j+2π*offset*t/1e6)
    end for (i,t) in enumerate(te)]
end

# A unit rotation, referenced to the first TE. The sector field stays
# in the signal so the fit can still estimate it independently.
function field_rotate(samples,te,deviation)
    samples .* cispi.((-2deviation/1e6).*(te .- minimum(te)))
end

function phase_add!(z,j,samples)
    # One static rotation per pixel. Never rephase individual echoes.
    ref=argmin(z.te)
    rot=cis(-angle(samples[ref]))
    z.signal[:,j].+=samples.*rot
end

function phase_data!(g,x,cs,J,dphase=nothing)
    fill!(g,0.)
    cost=0.
    m=length(cs)-1
    tail=5m+1
    tf=exp(x[tail])
    for (j,c) in enumerate(cs)
        marrow=j>m
        k=marrow ? tail : 5*(j-1)
        bidx=marrow ? tail+3 : k+5
        a,u=x[k+1],exp(x[k+2])
        b=marrow ? 0. : x[k+3]
        v=marrow ? 1. : exp(x[k+4])
        f=x[bidx]
        p=tail+2+2j
        n=length(c.t)
        dg=isnothing(dphase) ? nothing : zeros(5)
        rss=da=du=db=dv=df=dt=dp=dh=0.
        for i in 1:n
            t=c.t[i]
            w=2π*t/1e6
            rot=cis(x[p]+w*x[p+1])
            e=exp(-t/u)*rot
            l=exp(-t/v)*rot
            carrier=exp(-t/tf)*rot
            h=carrier*c.phase[i]
            pred=a*e+b*l+f*h
            r=pred-c.y[i]
            rss+=abs2(r)
            if !isnothing(dphase)
                for a=1:5
                    d=f*carrier*dphase[i,a]
                    dg[a]+=real(conj(r)*d)
                    if J!==nothing
                        row=2*((j-1)*n+i)-1
                        J[row,end-5+a]=real(d)
                        J[row+1,end-5+a]=imag(d)
                    end
                end
            end
            A=real(conj(r)*e)
            B=real(conj(r)*l)
            F=real(conj(r)*h)
            P=real(conj(r)*im*pred)
            da+=A
            du+=A*a*t/u
            db+=B
            dv+=B*b*t/v
            df+=F
            dt+=F*f*t/tf
            dp+=P
            dh+=P*w
            if J!==nothing
                row=2*((j-1)*n+i)-1
                for (idx,d) in ((k+1,e),(k+2,e*a*t/u),(bidx,h),(tail,h*f*t/tf),
                                (p,im*pred),(p+1,im*pred*w))
                    J[row,idx]=real(d)
                    J[row+1,idx]=imag(d)
                end
                if !marrow
                    J[row,k+3]=real(l)
                    J[row+1,k+3]=imag(l)
                    J[row,k+4]=real(l)*b*t/v
                    J[row+1,k+4]=imag(l)*b*t/v
                end
            end
        end
        dof=2n-(marrow ? 6 : 8)
        cost+=dof/2*log(max(rss,eps()))
        weight=rss>eps() ? dof/rss : 0.
        !isnothing(dg) && (g[end-4:end].+=weight.*dg)
        g[k+1]=weight*da
        g[k+2]=weight*du
        if !marrow
            g[k+3]=weight*db
            g[k+4]=weight*dv
        end
        g[bidx]=weight*df
        g[tail]+=weight*dt
        g[p]=weight*dp
        g[p+1]=weight*dh
        J!==nothing && (J[2n*(j-1)+1:2n*j,:].*=sqrt(weight))
    end
    cost
end

function phase_start!(x,cs,span,shift;reference=nothing)
    m=length(cs)-1
    tail=5m+1
    for (j,c) in enumerate(cs)
        k=5*(j-1)
        pred=[begin
            water=j>m ? x[tail+1]*exp(-t/exp(x[tail+2])) :
                x[k+1]*exp(-t/exp(x[k+2]))+x[k+3]*exp(-t/exp(x[k+4]))
            water+x[j>m ? tail+3 : k+5]*exp(-t/exp(x[tail]))*c.phase[i]
        end for (i,t) in enumerate(c.t)]
        cross(hz)=sum(conj(pred[i])*c.y[i]*cispi(-2hz*c.t[i]/1e6) for i in eachindex(c.t))
        h=isnothing(reference) ? argmax(hz->abs2(cross(hz)),-span:1.:span) : reference[j]
        p=tail+2+2j
        x[p+1]=clamp(h+shift,-span,span)
        x[p]=angle(cross(x[p+1]))
    end
    x
end

function phase_fit(q,z,counts,prior,sectors;reference=nothing)
    te=Vector{Float64}(q.te)
    n=length(te)
    phase=cispi.(2q.phase_sign*q.hz.*te./1e6)
    signals=z.signal./reshape(counts,1,9)
    maxes=vec(maximum(abs,signals;dims=1))
    minimum(maxes)>0 || error("Señal compleja nula")
    cs=[PhaseCurve(te,signals[:,j]./maxes[j],phase) for j=1:9]
    low=max(1e-6,q.free[1])
    high=q.free[2]
    lo=[repeat([0.,log(low),0.,log(low),0.],8);log(low);0.;log(low);0.;repeat([-4π,-q.b0_span_hz],9)]
    hi=[repeat([3.,log(high),3.,log(high),3.],8);log(high);3.;log(high);3.;repeat([4π,q.b0_span_hz],9)]
    starts=[[prior;zeros(18)]]
    for (t,u,f) in ((400.,6000.,50000.),(1500.,18000.,20000.),(800.,12000.,70000.))
        push!(starts,clamp.([repeat([.3,log(t),.45,log(u),.25],8);
                            log(f);.15;log(20000.);.85;zeros(18)],lo,hi))
    end
    for s in starts
        phase_start!(s,cs,q.b0_span_hz,0.)
    end
    # Also search the common field basin: a shift close to the fat frequency
    # can compensate for a swap between fat and water in an isolated sector.
    if q.b0_sd_hz>0
        for s in copy(starts)
            other=copy(s)
            other[46:2:60].=s[62]
            other[45:2:61].=0.
            push!(starts,other)
        end
    end
    if !isnothing(reference)
        push!(starts,phase_start!(copy(first(starts)),cs,q.b0_span_hz,0.;reference))
    end
    fits=[ring_solve(cs,s,lo,hi,q.spatial_tau;data! = phase_data!,realrows=18n,
                     field_sd=q.b0_sd_hz) for s in starts]
    best=argmin(r->r.val,fits)
    x=best.p
    J=zeros(18n+16,62)
    phase_data!(zeros(62),x,cs,J)
    for j=1:8
        if q.b0_sd_hz>0
            J[18n+8+j,44+2j]=1/q.b0_sd_hz
            J[18n+8+j,62]=-1/q.b0_sd_hz
        end
        J[18n+j,5j-1]=1/q.spatial_tau
        J[18n+j,5*mod(j,8)+4]=-1/q.spatial_tau
    end
    decomposition=svd(J)
    results=map(1:8) do j
        i=5j-1
        pw=exp(x[i])
        interval=ring_interval(pw,ring_sd(decomposition,i),low,high)
        interior=all(a->.02<a<2.94,x[[i-3,i-1,i+1,42,44]]) && x[i]-x[i-2]>1e-4 &&
                 all(a->log(low)<a<log(high),x[[i-2,i,41,43]]) &&
                 max(abs(x[44+2j]),abs(x[62]))<q.b0_span_hz-.01
        field_jump=abs(x[44+2j]-x[62])>=abs(q.hz)/2
        (;field_jump,name=sectors[j].name,bw_us=exp(x[i-2]),pw_us=pw,b0_hz=x[44+2j],
          phase_rad=angle(cis(x[43+2j])),interval,interior,
          usable=best.ok && !field_jump && sectors[j].supported && interior && interval.closed && interval.sd<=.5)
    end
    (;converged=best.ok,bm_us=exp(x[41]),marrow_b0_hz=x[62],b0_sd_hz=q.b0_sd_hz,phase_sign=q.phase_sign,
      sectors=results)
end
