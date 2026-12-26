using Bessels: besseli0x, besseli1x
using LinearAlgebra, Statistics
BLAS.set_num_threads(1)

# Parámetros log(S0), log(T2 en µs), [fracción de grasa], log(sigma).
# La derivada analítica evita repetir evaluaciones Rician por parámetro.
function residual!(r, J, p, te, y, fat, phase)
    s0, t2, sigma = exp(p[1]), exp(p[2]), exp(p[end])
    f = fat ? p[3] : 0.
    for i in eachindex(te)
        t = te[i]
        water = exp(-t/t2)
        z = water*(1-f) + f*phase[i]
        mag = abs(z)
        nu = s0*mag
        x = (nu/(2sigma))^2
        a, b = besseli0x(x), besseli1x(x)
        k = sqrt(pi/2)
        r[i] = sigma*k*((1+2x)*a + 2x*b) - y[i]
        dn = k*nu/(2sigma)*(a+b)
        J[i,1] = dn*nu
        proj = dn*s0/max(mag,eps())
        J[i,2] = proj*real(z)*water*(1-f)*t/t2
        if fat
            J[i,3] = proj*real(conj(z)*(phase[i]-water))
        end
        J[i,end] = k*sigma*a
    end
    sum(abs2,r)
end

function at_limit(v,low,high)
    high>low || return false
    u = low>0 && high/low>=10 ? log(v/low)/log(high/low) : (v-low)/(high-low)
    u<=.02 || u>=.98
end

function initial(y,te,noise,fat,shift=0.)
    n = length(te)
    d = fat ? 4 : 3
    y[1]>0 && all(isfinite,y) && noise>0 || return
    ids = findall(>(0),y)
    length(ids)>=d || return
    ts,ys = te[ids],y[ids]
    centered = ts .- mean(ts)
    den = sum(abs2,centered)
    den>0 || return
    logs = log.(ys)
    slope = dot(centered,logs)/den
    t0 = slope<0 ? -1/slope : 500.
    a0 = exp(mean(logs)-slope*mean(ts))
    amin = fat ? minimum(ys)*.3 : minimum(y)*.5
    amax = maximum(y)*(fat ? 3 : 2)
    tmin = max(10.,minimum(fat ? ts : te))
    tmax = fat ? max(ts[end]*20,5t0,1e5) : max(maximum(te)*10,2t0,1e5)
    if !fat && !(amin<=a0<=amax && tmin<=t0<=tmax)
        return # misma admisibilidad de la semilla mono que curve_fit
    end
    lo = [log(max(amin,eps()*amax)),log(tmin)]
    hi = [log(amax),log(tmax)]
    p = [log(a0),log(t0)+shift]
    if fat
        push!(lo,1e-4); push!(hi,.5); push!(p,.05)
    end
    push!(lo,log(noise*.5)); push!(hi,log(noise*2)); push!(p,log(noise))
    p = clamp.(p,lo,hi)
    (;p,lo,hi,amin,amax,tmin,tmax)
end

function pixel!(out,y,te,noise,fat,phase,qc,shift=0.)
    seed=initial(y,te,noise,fat,shift)
    isnothing(seed) && return
    (;p,lo,hi)=seed
    n,d=length(te),length(p)
    r,J = zeros(n),zeros(n,d)
    trial_r,trial_J = similar(r),similar(J)
    cost = residual!(r,J,p,te,y,fat,phase)
    lambda = 1e-3
    ok = false
    for _ in 1:250
        H = J'*J
        g = J'*r
        free = [j for j in 1:d if !((p[j]<=lo[j] && g[j]>0) || (p[j]>=hi[j] && g[j]<0))]
        if isempty(free) || norm(g[free],Inf)<=1e-11*sum(abs2,y)
            ok=true
            break
        end
        for j in free
            H[j,j] += lambda*max(H[j,j],eps()*sum(abs2,y))
        end
        q = copy(p)
        q[free] -= H[free,free] \ g[free]
        q = clamp.(q,lo,hi)
        newcost = residual!(trial_r,trial_J,q,te,y,fat,phase)
        if newcost < cost
            ok = cost-newcost<=1e-12*cost || norm(p-q,Inf)<1e-10
            cost,p = newcost,q
            r,trial_r = trial_r,r
            J,trial_J = trial_J,J
            lambda = max(lambda/3,1e-12)
            ok && break
        elseif norm(p-q,Inf)<1e-10 && lambda<1e6
            ok=true
            break
        else
            lambda *= 10
            lambda>1e12 && break
        end
    end
    ok && isfinite(cost) || return
    finish!(out,y,te,fat,p,J,cost,seed,noise,qc)
end

function finish!(out,y,te,fat,p,J,cost,seed,noise,qc)
    (;amin,amax,tmin,tmax)=seed
    n,d=size(J)
    t = exp(p[2])
    hit = at_limit(t,tmin,tmax)
    total = sum(abs2,y .- mean(y))
    sd = NaN
    if n>d && (fat || !hit)
        # Pseudoinversa en unidades físicas, como la covarianza de curve_fit.
        J[:,1] ./= exp(p[1])
        J[:,2] ./= t
        J[:,end] ./= exp(p[end])
        sd = norm(pinv(J)[2,:])*sqrt(cost/(n-d))
    end
    r2=total>0 ? 1-cost/total : 0.
    # Control posterior, independiente de la convergencia. No altera el ajuste.
    flags=0
    (hit || at_limit(exp(p[1]),amin,amax)) && (flags |= 1)
    (!isfinite(sd) || sd<0 || sd>qc[1]*t) && (flags |= 2)
    (!isfinite(r2) || r2<qc[2] || total==0) && (flags |= 4)
    y[1]<=qc[3]*noise && (flags |= 8)
    out[1:5].=(t,sd,r2,flags==0,fat ? p[3] : NaN)
    length(out)==6 && (out[6]=flags)
end

function separated(data,gpu)
    ne,nf = Int.(data[1:2])
    te=data[3:2+ne]
    freq=data[3+ne:2+ne+nf]
    weights=data[3+ne+nf:2+ne+2nf]
    pixels=reshape(view(data,3+ne+2nf:length(data)),6,:)
    gpu && return separated_cuda(pixels,te,freq,weights)
    out=Array{Float64}(undef,4,size(pixels,2),ne)
    Threads.@threads for e in eachindex(te)
        t=te[e]
        spectrum=sum(weights[j]*cispi(2freq[j]*t) for j in eachindex(freq))
        for i in axes(pixels,2)
            w=complex(pixels[1,i],pixels[2,i])
            f=complex(pixels[3,i],pixels[4,i])
            decay=exp(-pixels[6,i]*t)*cispi(2pixels[5,i]*t)
            a,b=w*decay,f*decay*spectrum
            out[:,i,e].=(real(a),imag(a),real(b),imag(b))
        end
    end
    out
end

function dispatch(op,data;gpu=false)
    op=="waterfat" && return separated(data,gpu)
    if op=="pi"
        gpu && return pi_cuda(data)
        z=reshape(data,2,:)
        return [z[1,i]>0 && isfinite(z[1,i]) && isfinite(z[2,i]) ?
                100z[2,i]/z[1,i] : NaN for i in axes(z,2)]
    end
    shift=0.
    if startswith(op,"restart-")
        shift=data[1]
        isfinite(shift) && abs(shift)<=2 || error("Inicio inválido")
        data=view(data,2:length(data))
        op=op[9:end]
    end
    extended=startswith(op,"qc-")
    qc=(0.5,0.8,3.)
    if extended
        op=op[4:end]
        qc=(data[1],data[2],data[3])
        all(isfinite,qc) && qc[1]>0 && 0<=qc[2]<=1 && qc[3]>=0 || error("Control de calidad inválido")
        data=view(data,4:length(data))
    end
    op in ("mono","mono-fat") || error("Modelo desconocido")
    n,noise = Int(data[1]),data[2]
    te = data[3:n+2]
    all(isfinite,te) && minimum(te)>=0 || error("TE inválidos")
    phase = exp.(-te./80000) .* cispi.(164 .* te ./ 1e6)
    Y = reshape(view(data,n+3:length(data)),n,:)
    out = fill(NaN,extended ? 6 : 5,size(Y,2))
    gpu && return fit_cuda!(out,Y,te,noise,op=="mono-fat",phase,qc,shift)
    Threads.@threads for i in axes(Y,2)
        pixel!(view(out,:,i),view(Y,:,i),te,noise,op=="mono-fat",phase,qc,shift)
    end
    out
end
