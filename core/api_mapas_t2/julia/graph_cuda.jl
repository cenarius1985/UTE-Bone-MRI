function gc_edges_kernel!(w,loc,counts,pairs,offsets)
    e=(blockIdx().x-1)*blockDim().x+threadIdx().x
    if e<=size(pairs,2)
        @inbounds begin
            u,v,s=Int(pairs[1,e]),Int(pairs[2,e]),pairs[3,e]
            for j=1:counts[v],i=1:counts[u]
                a=loc[i,u]
                b=i==1 ? 0f0 : loc[i-1,u]
                c=loc[j,v]
                d=j==1 ? 0f0 : loc[j-1,v]
                idx=offsets[e]+(j-1)*counts[u]+i
                w[1,idx],w[2,idx]=costs_gc(a,b,c,d,s)
            end
        end
    end
    return
end
function cuda_capacities(loc,counts,pairs,offsets)
    w=CUDA.zeros(Int64,2,offsets[end])
    @cuda threads=128 blocks=cld(size(pairs,2),128) gc_edges_kernel!(w,CuArray(loc),CuArray(counts),CuArray(pairs),CuArray(offsets))
    Array(w)
end
# Single cooperative block per small 2-D graph. Each vertex owns its adjacency
# list. Only downhill arcs push, so an edge cannot be written from both ends
# during a sweep. Excess transferred in a sweep becomes available in the next.
function gc_flow_kernel!(ptr,to,rev,cap,height,nextheight,excess,active,done)
    lane=Int(threadIdx().x)
    stride=Int(blockDim().x)
    sink=length(height)
    src=sink-1
    @inbounds for step=1:100000
        work=false
        for u=lane:stride:src-1
            a=height[u]<sink ? excess[u] : 0
            active[u]=a
            work |= a>0
        end
        if sync_threads_or(work ? 1 : 0)==0
            lane==1 && (done[1]=1)
            break
        end
        for u=lane:stride:src-1
            amount=active[u]
            if amount>0
                for j=ptr[u]:ptr[u+1]-1
                    v=to[j]
                    if height[u]==height[v]+1
                        flow=min(amount,cap[j])
                        if flow>0
                            cap[j]-=flow
                            cap[rev[j]]+=flow
                            CUDA.@atomic excess[v]+=flow
                            amount-=flow
                            amount==0 && break
                        end
                    end
                end
                pushed=active[u]-amount
                CUDA.@atomic excess[u]-=pushed
            end
        end
        sync_threads()
        for u=lane:stride:src-1
            h=height[u]
            if excess[u]>0 && h<sink
                h=sink
                for j=ptr[u]:ptr[u+1]-1
                    cap[j]>0 && (h=min(h,height[to[j]]+1))
                end
            end
            nextheight[u]=h
        end
        sync_threads()
        for u=lane:stride:src-1
            height[u]=nextheight[u]
        end
        sync_threads()
    end
    return
end

function solve_gc_cuda(arcs,src,sink)
    degree=zeros(Int,sink)
    for (u,v,_,_) in arcs
        degree[u]+=1
        degree[v]+=1
    end
    ptr=cumsum([1;degree])
    pos=copy(ptr)
    to=zeros(Int,2length(arcs))
    rev=similar(to)
    cap=similar(to)
    excess=zeros(Int,sink)
    for (u,v,a,b) in arcs
        i,j=pos[u],pos[v]
        pos[u]+=1
        pos[v]+=1
        to[i],to[j]=v,u
        rev[i],rev[j]=j,i
        if u==src
            excess[v]+=a
            b+=a
            a=0
        end
        cap[i],cap[j]=a,b
    end
    height=zeros(Int,sink)
    height[src]=sink
    dc,dx=CuArray(cap),CuArray(excess)
    done=CUDA.zeros(Int,1)
    @cuda threads=256 blocks=1 gc_flow_kernel!(CuArray(ptr),CuArray(to),CuArray(rev),dc,
        CuArray(height),CUDA.zeros(Int,sink),dx,CUDA.zeros(Int,sink),done)
    only(Array(done))==1 || error("Graph CUDA iteration limit")
    copyto!(cap,dc)
    copyto!(excess,dx)
    # Maximal source set from the final preflow. Excess stranded on the source
    # side does not affect the minimum cut. Check the cut against sink flow.
    left=trues(sink)
    left[sink]=false
    q=[sink]
    for u in q, j=ptr[u]:ptr[u+1]-1
        v=to[j]
        if left[v] && cap[rev[j]]>0
            left[v]=false
            push!(q,v)
        end
    end
    left[src] && all(iszero,excess[.!left][1:end-1]) || error("Invalid residual graph")
    excess[sink],left
end
