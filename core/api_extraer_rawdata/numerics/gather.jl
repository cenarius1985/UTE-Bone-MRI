function unpack!(out,src,offsets,ns)
    k=(blockIdx().x-1)*blockDim().x+threadIdx().x-1
    if k<length(out)
        j,r=divrem(k,ns)
        @inbounds out[k+1]=src[offsets[j+1]+r+1]
    end
    return
end

function gather_gpu(samples,offsets,ns)
    # Acotar la memoria del dispositivo aun con adquisiciones grandes.
    out=Vector{ComplexF32}(undef,ns*length(offsets))
    batch=max(1,div(64*1024^2,8ns+32))
    for lo in 1:batch:length(offsets)
        hi=min(length(offsets),lo+batch-1)
        base=offsets[lo]
        src=CuArray(view(samples,base+1:offsets[hi]+ns))
        idx=CuArray(offsets[lo:hi].-base)
        dst=CuVector{ComplexF32}(undef,ns*(hi-lo+1))
        @cuda threads=256 blocks=cld(length(dst),256) unpack!(dst,src,idx,ns)
        copyto!(out,(lo-1)*ns+1,dst,1,length(dst))
        CUDA.unsafe_free!(src)
        CUDA.unsafe_free!(idx)
        CUDA.unsafe_free!(dst)
    end
    out
end
