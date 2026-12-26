using CUDA

function histogram_kernel!(base,h,input,low,high)
    i=(blockIdx().x-1)*blockDim().x+threadIdx().x
    @inbounds if i<=length(base)
        b=floor(255*clamp((input[1,i]-low)/(high-low),0.,1.))
        base[i]=b
        if input[2,i]>0
            CUDA.@atomic h[unsafe_trunc(Int32,b)+1]+=Int32(1)
        end
    end
    return
end

function classify_kernel!(levels,base,x)
    i=(blockIdx().x-1)*blockDim().x+threadIdx().x
    @inbounds if i<=length(base)
        level=1
        for j in eachindex(x)
            level+=x[j]<base[i]
        end
        levels[i]=level
    end
    return
end

function labels_kernel!(labels,levels,input,top)
    i=(blockIdx().x-1)*blockDim().x+threadIdx().x
    @inbounds if i<=length(levels)
        if input[2,i]<=0
            levels[i]=0.
        end
        labels[i]=floor(levels[i]/top*255)
    end
    return
end

# Los 256 bins enteros evitan acumulaciones flotantes no deterministas.
# La búsqueda secuencial conserva el orden Xoshiro de la implementación CPU.
function segment_cuda(input,low,high,objective,op,n,epochs,d,seed,count)
    N=size(input,2)
    I=CuArray(input)
    base=CuVector{Float64}(undef,N)
    hist=CUDA.zeros(Int32,256)
    blocks=cld(N,256)
    @cuda threads=256 blocks=blocks histogram_kernel!(base,hist,I,low,high)
    h=prefixes(Float64.(Array(hist)),count)
    v,x,trace=search(h,objective,op,n,epochs,d,seed)
    levels=similar(base)
    labels=similar(base)
    @cuda threads=256 blocks=blocks classify_kernel!(levels,base,CuArray(x))
    @cuda threads=256 blocks=blocks labels_kernel!(labels,levels,I,maximum(levels))
    [low;high;v;x;trace;Array(base);Array(levels);Array(labels)]
end
