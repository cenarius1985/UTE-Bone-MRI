function dixon_kernel!(z,y,t,spec,values,fixed,scanfield)
    k=(blockIdx().x-1)*blockDim().x+threadIdx().x
    if k<=length(z)
        i,j=divrem(k-1,length(values))
        @inbounds begin
            hz,r=scanfield ? (values[j+1],fixed[i+1]) : (fixed[i+1],values[j+1])
            z[k]=first(project_wf(y,t,spec,i+1,hz,r))
        end
    end
    return
end

function dixon_grid_cuda(y,t,spec,values,fixed,scanfield)
    out=Matrix{Float64}(undef,length(values),length(fixed))
    dt,ds,dv=CuArray(t),CuArray(spec),CuArray(values)
    for inds in Iterators.partition(eachindex(fixed),4096)
        z=CUDA.zeros(Float64,length(values),length(inds))
        dy,df=CuArray(y[:,inds]),CuArray(fixed[inds])
        @cuda threads=128 blocks=cld(length(z),128) dixon_kernel!(z,dy,dt,ds,dv,df,scanfield)
        out[:,inds]=Array(z)
    end
    out
end
