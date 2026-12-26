using CUDA
function batch_kernel!(out,t,z,p)
    k=(blockIdx().x-1)*blockDim().x+threadIdx().x
    if k<=length(out)
        j,e=divrem(k-1,length(t))
        @inbounds begin
            v=ntuple(i->p[i,j+1],Val(6))
            out[k]=response_at(t[e+1],z[e+1],v)
        end
    end
    return
end

function bank_cuda(t,z,p)
    out=CUDA.zeros(Float64,length(t),size(p,2))
    @cuda threads=128 blocks=cld(length(out),128) batch_kernel!(out,CuArray(t),CuArray(z),CuArray(p))
    Array(out)
end

function noise_kernel!(out,c,noise,sigma)
    k=(blockIdx().x-1)*blockDim().x+threadIdx().x
    if k<=length(out)
        j,e=divrem(k-1,size(out,1))
        @inbounds out[k]=sample_rss(c,noise,sigma,e+1,j+1)
    end
    return
end

function noise_cuda(clean,noise,sigma)
    out=CUDA.zeros(Float64,size(noise,1),size(noise,2))
    @cuda threads=128 blocks=cld(length(out),128) noise_kernel!(out,CuArray(clean),CuArray(noise),sigma)
    Array(out)
end

function rank_cuda(bank,y)
    a,b=CuArray(bank),CuArray(y)
    Array(transpose(sum(abs2,a;dims=1)).-2 .* (a'*b))
end
