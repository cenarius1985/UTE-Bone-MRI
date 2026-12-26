function resample!(out,img,dx,dy,wx,wy)
    x=(blockIdx().x-1)*blockDim().x+threadIdx().x
    y=(blockIdx().y-1)*blockDim().y+threadIdx().y
    if x<=size(img,1) && y<=size(img,2)
        @inbounds out[x,y]=interpolate(img,x,y,dx,dy,wx,wy)
    end
    return
end

function warp_gpu(img,dx,dy,wx,wy)
    device=CuArray(img)
    out=similar(device)
    blocks=(cld(size(img,1),32),cld(size(img,2),8))
    @cuda threads=(32,8) blocks=blocks resample!(out,device,dx,dy,wx,wy)
    Array(out)
end

# Reducción por bloque. Los enteros normalizados y las fracciones binarias
# del interpolador permiten acumular los momentos en Float64 sin atómicos.
const THREADS_ECC=128
const BLOCKS_ECC=64
function prepare_ecc(ref,a)
    CuArray(ref),CuArray(a),CuMatrix{Float64}(undef,14,BLOCKS_ECC)
end

function accumulate!(out,ref,a,x0,y0,width,n,dx,dy,wt)
    tmp=CuStaticSharedArray(Float64,(THREADS_ECC,14))
    lane=threadIdx().x
    block=blockIdx().x
    offset=(block-1)*THREADS_ECC+lane-1
    sums=ntuple(_->0.,Val(14))
    @inbounds for linear in offset:THREADS_ECC*BLOCKS_ECC:n-1
        j,i=divrem(linear,width)
        c=x0+i+dx+1
        r=y0+j+dy+1
        T=Float64(ref[x0+i,y0+j])
        I,X,Y=ntuple(Val(3)) do k
            @inbounds Float64(a[c,r,k]*wt[1]+a[c+1,r,k]*wt[2]+a[c,r+1,k]*wt[3]+a[c+1,r+1,k]*wt[4])
        end
        terms=(T,I,X,Y,T*T,I*I,T*I,X*X,X*Y,Y*Y,X*T,Y*T,X*I,Y*I)
        sums=map(+,sums,terms)
    end
    @inbounds for k in 1:14
        tmp[lane,k]=sums[k]
    end
    sync_threads()
    step=THREADS_ECC÷2
    while step>0
        if lane<=step
            @inbounds for k in 1:14
                tmp[lane,k]+=tmp[lane+step,k]
            end
        end
        sync_threads()
        step=step÷2
    end
    if lane<=14
        @inbounds out[lane,block]=tmp[1,lane]
    end
    return
end

function moments(ref,a,xs,ys,dx,dy,wt,work::CuMatrix)
    @cuda threads=THREADS_ECC blocks=BLOCKS_ECC accumulate!(work,ref,a,first(xs),first(ys),
        length(xs),length(xs)*length(ys),dx,dy,wt)
    vec(sum(Array(work);dims=2))
end
