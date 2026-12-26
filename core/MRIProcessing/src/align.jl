using Statistics
const GPU=ENV["ALIGN_BACKEND"]=="cuda"
if GPU
    using CUDA
    CUDA.functional() || error("CUDA no disponible")
    include("resample.jl")
end

function normalize!(img)
    lo,hi=quantile(vec(img),[.01,.99])
    if hi>lo
        # NumPy 1.26 convierte los escalares percentiles a Float32 antes
        # de cada operación. Un cambio de un nivel altera la celda ECC.
        lower,upper,span=Float32(lo),Float32(hi),Float32(hi-lo)
        @. img=trunc(255f0*((clamp(img,lower,upper)-lower)/span))
    else
        scale=255/(maximum(img)+1e-10)
        @. img=trunc(img*scale)
    end
end

# Imágenes indexadas (x,y) para intercambiar directamente los buffers C.
function gradient_image(img)
    w,h=size(img)
    a=zeros(Float32,w+2,h+2,3)
    @inbounds for j in 1:h,i in 1:w
        a[i+1,j+1,1]=img[i,j]
        if 1<i<w
            a[i+1,j+1,2]=.5f0*(img[i+1,j]-img[i-1,j])
        end
        if 1<j<h
            a[i+1,j+1,3]=.5f0*(img[i,j+1]-img[i,j-1])
        end
    end
    a
end

# Cada celda de la cuadrícula de interpolación produce un único paso ECC.
function moments(ref,a,xs,ys,dx,dy,wt,work)
    t=i=x=y=tt=ii=ti=xx=xy=yy=xt=yt=xi=yi=0.
    @inbounds for row in ys
        r=row+dy+1
        @simd for col in xs
            c=col+dx+1
            T=Float64(ref[col,row])
            I,X,Y=ntuple(Val(3)) do k
                @inbounds Float64(a[c,r,k]*wt[1]+a[c+1,r,k]*wt[2]+a[c,r+1,k]*wt[3]+a[c+1,r+1,k]*wt[4])
            end
            t+=T; i+=I; x+=X; y+=Y
            tt+=T*T; ii+=I*I; ti+=T*I
            xx+=X*X; xy+=X*Y; yy+=Y*Y
            xt+=X*T; yt+=Y*T; xi+=X*I; yi+=Y*I
        end
    end
    (t,i,x,y,tt,ii,ti,xx,xy,yy,xt,yt,xi,yi)
end

function update_ecc(ref,a,work,qx,qy,sx,sy)
    w,h=size(ref)
    dx,dy=fld(qx,32),fld(qy,32)
    u,v=mod(qx,32)/32f0,mod(qy,32)/32f0
    wt=((1-u)*(1-v),u*(1-v),(1-u)*v,u*v)
    xs=max(1,1-sx):min(w,w-sx)
    ys=max(1,1-sy):min(h,h-sy)
    n=length(xs)*length(ys)
    n>3 || return (0.,0.,NaN)
    t,i,x,y,tt,ii,ti,xx,xy,yy,xt,yt,xi,yi=moments(ref,a,xs,ys,dx,dy,wt,work)
    tt-=t*t/n; ii-=i*i/n; ti-=t*i/n
    xt-=x*t/n; yt-=y*t/n; xi-=x*i/n; yi-=y*i/n
    det=xx*yy-xy*xy
    det>0 && tt>0 && ii>0 || return (0.,0.,NaN)
    hx=(yy*xi-xy*yi)/det
    hy=(xx*yi-xy*xi)/det
    den=ti-xt*hx-yt*hy
    den>0 || return (0.,0.,NaN)
    lambda=(ii-xi*hx-yi*hy)/den
    rx=lambda*xt-xi; ry=lambda*yt-yi
    ((yy*rx-xy*ry)/det,(xx*ry-xy*rx)/det,ti/sqrt(tt*ii))
end

quant(x)=fld(round(Int,x*1024)+16,32)
nearest(x)=fld(round(Int,x*1024)+512,1024)
function estimate(ref,img,limit,tol)
    a=gradient_image(img)
    if GPU
        ref,a,work=prepare_ecc(ref,a)
    else
        work=nothing
    end
    cache=Dict{NTuple{4,Int},NTuple{3,Float64}}()
    x=y=0f0
    last=-1.
    for iter in 1:limit
        if !(abs(x)<size(img,1) && abs(y)<size(img,2))
            return (0.,0.,0.,0.)
        end
        key=(quant(x),quant(y),nearest(x),nearest(y))
        dx,dy,cc=get!(cache,key) do
            update_ecc(ref,a,work,key...)
        end
        isfinite(cc) || return (0.,0.,0.,0.)
        x+=Float32(dx); y+=Float32(dy)
        if abs(cc-last)<tol || iter==limit
            return (x,y,cc,iter)
        end
        last=cc
    end
    (0.,0.,0.,0.)
end

@inline function cubic(q)
    x=Float32(q)/32f0
    a=-.75f0
    s=x+1f0
    p=((a*s-5a)*s+8a)*s-4a
    b=((a+2)*x-(a+3))*x*x+1
    u=1f0-x
    c=((a+2)*u-(a+3))*u*u+1
    (p,b,c,1f0-p-b-c)
end

@inline function interpolate(img,col,row,dx,dy,wx,wy)
    w,h=size(img)
    z=0.0
    @inbounds for j in 1:4,i in 1:4
        x=col+dx+i-2
        y=row+dy+j-2
        if 1<=x<=w && 1<=y<=h
            z+=Float64(img[x,y])*Float64(wx[i]*wy[j])
        end
    end
    z
end

function warp(img,x,y)
    qx,qy=quant(x),quant(y)
    dx,dy=fld(qx,32),fld(qy,32)
    wx,wy=cubic(mod(qx,32)),cubic(mod(qy,32))
    GPU && return warp_gpu(img,dx,dy,wx,wy)
    out=similar(img)
    Threads.@threads for row in axes(img,2)
        for col in axes(img,1)
            out[col,row]=interpolate(img,col,row,dx,dy,wx,wy)
        end
    end
    out
end

function dispatch(op,img,params)
    op=="warp" && return warp(img,params...)
    idx,limit=Int.(params[1:2])
    1<=idx<=size(img,3) && 1<=limit<=100000 || error("Parámetros ECC")
    ref=view(img,:,:,idx)
    normalize!(ref)
    result=zeros(Float32,4,size(img,3))
    Threads.@threads for k in axes(img,3)
        if k!=idx
            mov=view(img,:,:,k)
            normalize!(mov)
            result[:,k].=estimate(ref,mov,limit,params[3])
        end
    end
    result
end

for header in eachline(stdin)
    op,w,h,n=split(header)
    params=read!(stdin,zeros(Float64,op=="warp" ? 2 : 3))
    shape=op=="warp" ? (parse(Int,w),parse(Int,h)) : (parse(Int,w),parse(Int,h),parse(Int,n))
    img=read!(stdin,Array{Float32}(undef,shape))
    try
        out=dispatch(op,img,params)
        println("OK ",length(out))
        write(stdout,out)
    catch e
        showerror(stderr,e,catch_backtrace())
        println("ERR ",replace(sprint(showerror,e),'\n'=>' '))
    end
    flush(stdout)
end
