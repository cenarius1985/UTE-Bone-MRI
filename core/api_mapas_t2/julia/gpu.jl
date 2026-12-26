using CUDA, StaticArrays

# I0 e I1 escaladas. Serie positiva cerca de cero, expansión asintótica
# donde exp(x) desbordaría. Evita depender de funciones host de Bessels.
@inline function scaled_bessel(x)
    a=b=u=v=1.0
    if x<32
        xx=x*x/4
        for j in 1:80
            u*=xx/(j*j)
            v*=xx/(j*(j+1))
            a+=u
            b+=v
            u<1e-17*a && break
        end
        z=exp(-x)
        return z*a,z*b*x/2
    end
    for j in 1:18
        k=(2j-1)^2
        u*=k/(8j*x)
        v*=(k-4)/(8j*x)
        a+=u
        b+=v
        u<1e-17 && break
    end
    z=inv(sqrt(2pi*x))
    z*a,z*b
end

@inline function normal_eq(p,i,Y,te,phase,fat)
    s,t,sigma=exp(p[1]),exp(p[2]),exp(p[4])
    f=p[3]
    H=zero(SMatrix{4,4,Float64,16})
    g=zero(p)
    cost=0.
    @inbounds for j in 1:length(te)
        w=exp(-te[j]/t)
        re=w*(1-f)+f*real(phase[j])
        im=f*imag(phase[j])
        mag=sqrt(re*re+im*im)
        nu=s*mag
        x=(nu/(2sigma))^2
        a,b=scaled_bessel(x)
        k=sqrt(pi/2)
        r=sigma*k*((1+2x)*a+2x*b)-Y[i,j]
        dn=k*nu/(2sigma)*(a+b)
        proj=dn*s/max(mag,eps())
        J=SVector(dn*nu,proj*re*w*(1-f)*te[j]/t,
            fat ? proj*(re*(real(phase[j])-w)+im*imag(phase[j])) : 0.,k*sigma*a)
        H+=J*transpose(J)
        g+=J*r
        cost+=r*r
    end
    cost,H,g
end

# Eliminación sobre la matriz normal amortiguada definida positiva.
@inline function step(H,g,p,lo,hi,lambda,scale)
    active=((p .<= lo) .& (g .> 0)) .| ((p .>= hi) .& (g .< 0)) .| (lo .== hi)
    b=ifelse.(active,0.,g)
    maximum(abs,b)<=1e-11*scale && return p,true
    A=SMatrix{4,4}(ntuple(Val(16)) do k
        i,j=mod1(k,4),cld(k,4)
        active[i] || active[j] ? Float64(i==j) :
            i==j ? H[i,j]+lambda*max(H[i,j],eps()*scale) : H[i,j]
    end)
    @inbounds for k in 1:4
        c=A[:,k]/A[k,k]
        c=setindex(c,0.,k)
        b-=c*b[k]
        A-=c*transpose(A[k,:])
    end
    delta=SVector(b[1]/A[1,1],b[2]/A[2,2],b[3]/A[3,3],b[4]/A[4,4])
    clamp.(p-delta,lo,hi),false
end

function solve_kernel!(params,Y,te,phase,fat)
    i=(blockIdx().x-1)*blockDim().x+threadIdx().x
    i>size(Y,1) && return
    @inbounds begin
        isnan(params[i,1]) && return
        p=SVector(ntuple(j->params[i,j],Val(4)))
        lo=SVector(ntuple(j->params[i,j+4],Val(4)))
        hi=SVector(ntuple(j->params[i,j+8],Val(4)))
        scale=params[i,13]
        cost,H,g=normal_eq(p,i,Y,te,phase,fat)
        lambda=1e-3
        ok=false
        for iter in 1:250
            q,stop=step(H,g,p,lo,hi,lambda,scale)
            if stop
                ok=true
                break
            end
            trial,A,b=normal_eq(q,i,Y,te,phase,fat)
            small=maximum(abs,p-q)<1e-10
            if trial<cost
                ok=cost-trial<=1e-12*cost || small
                cost,H,g,p=trial,A,b,q
                lambda=max(lambda/3,1e-12)
                ok && break
            elseif small && lambda<1e6
                ok=true
                break
            else
                lambda*=10
                lambda>1e12 && break
            end
        end
        for j in 1:4
            params[i,j]=ok && isfinite(cost) ? p[j] : NaN
        end
    end
    return
end

function fit_cuda!(out,Y,te,noise,fat,phase,qc,shift=0.)
    n,N=size(Y)
    N==0 && return out
    buf=fill(NaN,N,13)
    seeds=Vector{Union{Nothing,NamedTuple}}(undef,N)
    Threads.@threads for i in 1:N
        y=view(Y,:,i)
        seed=initial(y,te,noise,fat,shift)
        seeds[i]=seed
        isnothing(seed) && continue
        for (j,v) in enumerate((seed.p,seed.lo,seed.hi))
            buf[i,4j-3:4j].=(v[1],v[2],fat ? v[3] : 0.,v[end])
        end
        buf[i,13]=sum(abs2,y)
    end
    params=CuArray(buf)
    @cuda threads=64 blocks=cld(N,64) solve_kernel!(params,CuArray(permutedims(Y)),CuArray(te),CuArray(phase),fat)
    copyto!(buf,params)
    Threads.@threads for i in 1:N
        isnan(buf[i,1]) && continue
        p=fat ? buf[i,1:4] : buf[i,[1,2,4]]
        J=Matrix{Float64}(undef,n,length(p))
        y=view(Y,:,i)
        cost=residual!(Vector{Float64}(undef,n),J,p,te,y,fat,phase)
        result=view(out,:,i)
        finish!(result,y,te,fat,p,J,cost,seeds[i],noise,qc)
        # En curvas casi planas la pseudoinversa amplifica el redondeo.
        # Usar la referencia completa si la incertidumbre supera diez veces T2.
        if result[2]>10result[1]
            fill!(result,NaN)
            pixel!(result,y,te,noise,fat,phase,qc)
        end
    end
    out
end

function pi_cuda(data)
    z=reshape(CuArray(data),2,:)
    a,b=view(z,1,:),view(z,2,:)
    Array(@. ifelse((a>0)&isfinite(a)&isfinite(b),100*b/a,NaN))
end

function separated_kernel!(out,pixels,te,spectrum)
    i=(blockIdx().x-1)*blockDim().x+threadIdx().x
    e=blockIdx().y
    @inbounds if i<=size(pixels,2)
        t=te[e]
        w=complex(pixels[1,i],pixels[2,i])
        f=complex(pixels[3,i],pixels[4,i])
        theta=2pixels[5,i]*t
        decay=exp(-pixels[6,i]*t)*complex(cospi(theta),sinpi(theta))
        a,b=w*decay,f*decay*spectrum[e]
        out[1,i,e]=real(a)
        out[2,i,e]=imag(a)
        out[3,i,e]=real(b)
        out[4,i,e]=imag(b)
    end
    return
end

function separated_cuda(pixels,te,freq,weights)
    spectrum=[sum(weights[j]*cispi(2freq[j]*t) for j in eachindex(freq)) for t in te]
    n=size(pixels,2)
    out=CuArray{Float64}(undef,4,n,length(te))
    if n>0 && !isempty(te)
        @cuda threads=128 blocks=(cld(n,128),length(te)) separated_kernel!(out,CuArray(pixels),CuArray(te),CuArray(spectrum))
    end
    Array(out)
end
