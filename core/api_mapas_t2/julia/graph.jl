# Directed column graph for ordered (irregularly spaced) field candidates.
# All capacities are integer; free vertices belong to source, like PyMaxflow.
const INF_GC=1_000_000_000
@inline hinge(a,b)=Float32(max(Float64(a)-Float64(b),0.)^2)
@inline cap_gc(v,s)=round(Int64,clamp(Float32(Float64(v)*s),0f0,1f9))
@inline function costs_gc(a,b,c,d,s)
    f=hinge(a,d)-hinge(b,d)-hinge(a,c)+hinge(b,c)
    g=hinge(c,b)-hinge(d,b)-hinge(c,a)+hinge(d,a)
    (cap_gc(f,s),cap_gc(g,s))
end

function network_gc(data,gpu)
    n,k,m=Int.(data[1:3])
    n>0 && 1<=k<=2048 && m>=0 || error("Invalid graph size")
    start=5+n
    counts=Int.(data[5:start-1])
    all(i->1<=i<=k,counts) || error("Invalid minima")
    ids=cumsum(counts).-counts
    cost=reshape(Float32.(data[start:start+n*k-1]),k,n)
    loc=reshape(Float32.(data[start+n*k:start+2n*k-1]),k,n)
    pairs=reshape(data[start+2n*k:end],3,m)
    # Each column starts at the source. Its cut selects one local minimum.
    N=sum(counts)
    source,sink=N+1,N+2
    arcs=NTuple{4,Int64}[]
    for u=1:n
        push!(arcs,(source,ids[u]+1,INF_GC,0))
        for j=1:counts[u]
            last=j==counts[u]
            i=ids[u]+j
            push!(arcs,(i,last ? sink : i+1,round(Int64,Float32(data[4])*cost[j,u]),last ? 0 : INF_GC))
        end
    end
    offsets=zeros(Int,m+1)
    for e=1:m
        u,v=Int(pairs[1,e]),Int(pairs[2,e])
        offsets[e+1]=offsets[e]+counts[u]*counts[v]
    end
    offsets[end]<=8_000_000 || error("Too many edges")
    weights=gpu && m>0 ? cuda_capacities(loc,counts,pairs,offsets) : nothing
    for e=1:m
        u,v,s=Int(pairs[1,e]),Int(pairs[2,e]),pairs[3,e]
        for (x,y) in ((u,v),(v,u)), i=1:counts[x]
            a=loc[i,x]
            b=i==1 ? 0f0 : loc[i-1,x]
            c=loc[counts[y],y]
            t=cap_gc(hinge(a,c)-hinge(b,c),s)
            t>0 && push!(arcs,(ids[x]+i,sink,t,0))
        end
        for j=1:counts[v],i=1:counts[u]
            a=loc[i,u]
            b=i==1 ? 0f0 : loc[i-1,u]
            c=loc[j,v]
            d=j==1 ? 0f0 : loc[j-1,v]
            f,g=if gpu
                idx=offsets[e]+(j-1)*counts[u]+i
                weights[1,idx],weights[2,idx]
            else
                costs_gc(a,b,c,d,s)
            end
            j==1 && (f=0)
            b<=0 && (g=0)
            c<=0 && continue
            f+g>0 && push!(arcs,(ids[u]+i,ids[v]+j,f,g))
        end
    end
    arcs,counts,ids,source,sink
end

@inline twin(j)=isodd(j) ? j+1 : j-1
function solve_gc(arcs,source,sink)
    adj=[Int[] for _=1:sink]
    dest=Int[]
    cap=Int64[]
    for (u,v,a,b) in arcs
        push!(dest,v,u)
        push!(cap,a,b)
        push!(adj[u],length(cap)-1)
        push!(adj[v],length(cap))
    end
    level=zeros(Int,sink)
    pos=ones(Int,sink)
    function flood(root,reverse)
        fill!(level,-1)
        level[root]=0
        q=[root]
        for x in q, j in adj[x]
            y=dest[j]
            if level[y]<0 && cap[reverse ? twin(j) : j]>0
                level[y]=level[x]+1
                push!(q,y)
            end
        end
    end
    function send(x,limit)
        x==sink && return limit
        while pos[x]<=length(adj[x])
            j=adj[x][pos[x]]
            y=dest[j]
            if level[y]==level[x]+1 && cap[j]>0
                sent=send(y,min(limit,cap[j]))
                if sent>0
                    cap[j]-=sent
                    cap[twin(j)]+=sent
                    return sent
                end
            end
            pos[x]+=1
        end
        0
    end
    total=0
    while true
        flood(source,false)
        level[sink]<0 && break
        fill!(pos,1)
        while true
            sent=send(source,typemax(Int64))
            sent==0 && break
            total+=sent
        end
    end
    flood(sink,true)
    total,level.<0
end

function multicut(data,gpu)
    arcs,counts,ids,src,sink=network_gc(data,gpu)
    flow,left=gpu ? solve_gc_cuda(arcs,src,sink) : solve_gc(arcs,src,sink)
    energy=sum(a*(left[u]&&!left[v])+b*(left[v]&&!left[u]) for (u,v,a,b) in arcs)
    flow==energy || error("Invalid cut certificate")
    labels=[count(view(left,ids[i]+1:ids[i]+counts[i]))-1 for i in eachindex(counts)]
    minimum(labels)>=0 || error("Empty column")
    Float64[flow;labels]
end
