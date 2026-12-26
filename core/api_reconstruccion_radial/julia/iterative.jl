# GPU SENSE and TV-ADMM for the Siemens radial protocol.
using CUDA: CuArray, @cuda, blockIdx, blockDim, threadIdx
import CUDA.cuFFT
const C32=ComplexF32
const FFTD=(1,2)

forward(p,x)=hasproperty(p,:plan) ? p*vec(x) : p*x
backward(p,y,n)=hasproperty(p,:plan) ? reshape(adjoint(p)*vec(y),n,n) : adjoint(p)*y

function geometry(nodes,nc,N,cfg,iterative)
    nodes[nodes .== 0.5f0] .= -0.5f0
    plan(n)=cfg.engine=="mrireco" ?
        MRIReco.NFFTOp(C32;shape=(n,n),nodes,S=CUDA.CuVector{C32},
                       kernelSize=2,oversamplingFactor=2.0,cache=false) :
        NFFT.plan_nfft(CuArray,nodes,(n,n);m=2,σ=2.0,precompute=NFFT.FULL)
    p=plan(N)
    function density(steps)
        a = cfg.density == "pipe" ? NFFTTools.sdc(cfg.engine=="mrireco" ? p.plan : p;iters=Int(steps)) : CUDA.ones(Float32,size(nodes,2))
        all(isfinite,a) && real(sum(a))>0 || error("Densidad inválida")
        CuArray(C32.(a))
    end
    rss_w=density(cfg.rss_pipe_iterations)
    # La SDC de NFFTTools incluye una ganancia de mínimos cuadrados.
    # Fijamos la respuesta al impulso central al mismo N del adjunto SENSE.
    rss_gain=N/real(sum(rss_w))
    rss_w .*= rss_gain
    iterative || return (;p,rss_w,rss_gain)
    weights=density(cfg.pipe_iterations)
    w=weights ./ real(sum(weights))
    width=cfg.hann_width
    radius=sqrt.(sum(abs2,nodes;dims=1))[:]
    hann=CuArray(Float32[r<=0.5/width ? 0.5+0.5*cospi(2width*r) : 0 for r in radius])
    freq=[min(i,N-i)/(N/2) for i=0:N-1]
    corner=CuArray(Float32[0.5+atan(100*(1-hypot(i,j)))/pi for i in freq,j in freq])
    # F'WF is a convolution on the difference grid. Embed it in a 2N circulant.
    big=plan(2N)
    psf=Array(backward(big,w,2N))
    psf[1,:].=0; psf[:,1].=0
    spectrum=real.(cuFFT.fft(CuArray(circshift(psf,(N,N))),FFTD))
    buf=CUDA.zeros(C32,2N,2N,nc)
    fwd=cuFFT.plan_fft!(buf,FFTD)
    bwd=cuFFT.plan_bfft!(buf,FFTD)
    spectrum ./= (2N)^2
    # Validar la aproximación frente a la NUFFT directa.
    test=CuArray(randn(C32,N,N))
    ref=backward(p,w .* forward(p,test),N)
    @views buf[1:N,1:N,1].=test
    fwd*buf
    buf .*= spectrum
    bwd*buf
    err=norm(buf[1:N,1:N,1]-ref)/norm(ref)
    err<0.01 || error("Error relativo Toeplitz $err")
    (;p,w,rss_w,rss_gain,hann,corner,spectrum,buf,fwd,bwd,err)
end

# Dominant eigenvector of the local 5x5 coil covariance, via power iteration.
function power_kernel!(out,img,v,nc)
    q=(blockIdx().x-1)*blockDim().x+threadIdx().x
    nx,ny=size(img,1),size(img,2)
    q>nx*ny && return
    i=(q-1)%nx+1
    j=(q-1)÷nx+1
    @inbounds for c=1:nc
        out[i,j,c]=0
    end
    @inbounds for b=max(1,j-2):min(ny,j+2), a=max(1,i-2):min(nx,i+2)
        h=zero(C32)
        for c=1:nc
            h+=conj(img[a,b,c])*v[i,j,c]
        end
        for c=1:nc
            out[i,j,c]+=img[a,b,c]*h
        end
    end
    d=0f0
    @inbounds for c=1:nc
        d+=abs2(out[i,j,c])
    end
    s=inv(sqrt(max(d,1f-30)))
    @inbounds for c=1:nc
        out[i,j,c]*=s
    end
    return
end

function prepare(raw,g,N,steps)
    ns,nr,nc=size(raw)
    @assert ns*nr==length(g.w) && nc==size(g.buf,3)
    scale=max(maximum(abs,raw),1f-12)
    low=CUDA.zeros(C32,N,N,nc)
    data=similar(low)
    for c=1:nc
        y=CuArray(vec(view(raw,:,:,c))) .* g.w ./ scale
        @views data[:,:,c].=backward(g.p,y,N)
        @views low[:,:,c].=backward(g.p,y .* g.hann,N)
    end
    v=walsh(low,steps)
    rhs=dropdims(sum(conj.(v).*data;dims=3);dims=3).*N
    rhs,v,scale
end

function walsh(low,steps)
    nc=size(low,3)
    low ./= max(maximum(abs,low),1f-20)
    v=copy(low); tmp=similar(v)
    for _=1:steps
        @cuda threads=256 blocks=cld(length(low)÷nc,256) power_kernel!(tmp,low,v,nc)
        tmp,v=v,tmp
    end
    v
end

function normal(x,s,g)
    N=size(x,1)
    buf=g.buf
    fill!(buf,0)
    @views buf[1:N,1:N,:].=s.*x
    g.fwd*buf
    buf .*= g.spectrum
    g.bwd*buf
    @views dropdims(sum(conj.(s).*buf[1:N,1:N,:];dims=3);dims=3)
end

function grad(x)
    N=size(x,1)
    a=similar(x,N-1,N); b=similar(x,N,N-1)
    @views a.=x[2:end,:].-x[1:end-1,:]
    @views b.=x[:,2:end].-x[:,1:end-1]
    a,b
end
function gradH(ab)
    a,b=ab
    N=size(b,1)
    x=CUDA.zeros(C32,N,N)
    @views x[2:end,:].+=a
    @views x[1:end-1,:].-=a
    @views x[:,2:end].+=b
    @views x[:,1:end-1].-=b
    x
end
function cg(op,b,limit,tolerance)
    N=size(b,1)
    x=CUDA.zeros(C32,N,N)
    r=copy(b); d=copy(r)
    rr=real(dot(r,r)); tol=rr*Float32(tolerance)^2
    iszero(rr) && return x,0
    for i=1:limit
        q=op(d)
        denom=real(dot(d,q))
        @assert denom>0
        alpha=rr/denom
        x .+= alpha.*d
        r .-= alpha.*q
        next=real(dot(r,r))
        next<=tol && return x,i
        d .= r .+ (next/rr).*d
        rr=next
    end
    x,limit
end

function admm(A,b,cfg)
    N=size(b,1)
    TV=Float32(cfg.tv_scale)
    limit=Int(cfg.cs_max_iter)
    z=grad(CUDA.zeros(C32,N,N)); u=copy.(z)
    x=similar(b)
    primal=dual=Inf32
    for k=1:limit
        x,_=cg(v->A(v)+gradH(grad(v)),b+gradH(z.-u),Int(cfg.cs_cg_iterations),cfg.cg_tolerance)
        dx=grad(x)
        old=copy.(z)
        for i in 1:2
            u[i].+=dx[i]
            z[i].=u[i].*max.(0f0,1f0.-TV./max.(abs.(u[i]),1f-15))
            u[i].-=z[i]
        end
        primal=hypot(norm(dx[1]-z[1]),norm(dx[2]-z[2]))
        dual=norm(gradH(z.-old))
        ep=Float32(cfg.admm_tolerance)*(sqrt(2N*(N-1))+max(hypot(norm.(dx)...),hypot(norm.(z)...)))
        ed=Float32(cfg.admm_tolerance)*(N+norm(gradH(u)))
        if primal<=ep && dual<=ed
            return x,k,primal,dual
        end
    end
    x,limit,primal,dual
end
function filtered(x,g,scale)
    Array(cuFFT.ifft(cuFFT.fft(x,FFTD).*g.corner,FFTD)) .* scale
end
