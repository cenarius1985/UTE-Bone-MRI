# Variable projection: solve the two complex amplitudes for a fixed B0 and R2*.
@inline function project_wf(y,t,spec,i,hz,r)
    aa=bb=energy=0.0
    ab=ay=by=0.0+0.0im
    @inbounds for k in eachindex(t)
        a=exp(-r*t[k])*cis(-2pi*hz*t[k])
        w=abs2(a)
        v=a*y[k,i]
        aa+=w
        bb+=w*abs2(spec[k])
        ab+=w*spec[k]
        ay+=v
        by+=conj(spec[k])*v
        energy+=abs2(y[k,i])
    end
    det=aa*bb-abs2(ab)
    det>eps(Float64)*aa*bb || return (Inf,0.0im,0.0im)
    water=(bb*ay-ab*by)/det
    fat=(aa*by-conj(ab)*ay)/det
    loss=max(0.,energy-real(conj(water)*ay+conj(fat)*by))/max(energy,eps(Float64))
    (loss,water,fat)
end

# Dinic residual network. The source side retains the current label.
function cut_labels(keep,change,edges)
    n=length(keep)
    src,sink=n+1,n+2
    adj=[Int[] for _=1:sink]
    to=Int[]
    cap=Float64[]
    function edge(u,v,c,d)
        push!(to,v,u)
        push!(cap,c,d)
        push!(adj[u],length(to)-1)
        push!(adj[v],length(to))
    end
    for (u,v,c) in edges
        edge(u,v,c,c)
    end
    for i=1:n
        edge(src,i,max(0.,change[i]-keep[i]),0.)
        edge(i,sink,max(0.,keep[i]-change[i]),0.)
    end
    level=zeros(Int,sink)
    pos=ones(Int,sink)
    function augment(u,flow)
        u==sink && return flow
        while pos[u]<=length(adj[u])
            j=adj[u][pos[u]]
            v=to[j]
            if cap[j]>1e-13 && level[v]==level[u]+1
                f=augment(v,min(flow,cap[j]))
                if f>1e-13
                    cap[j]-=f
                    cap[isodd(j) ? j+1 : j-1]+=f
                    return f
                end
            end
            pos[u]+=1
        end
        0.
    end
    while true
        fill!(level,-1)
        level[src]=0
        queue=[src]
        for u in queue, j in adj[u]
            v=to[j]
            if cap[j]>1e-13 && level[v]<0
                level[v]=level[u]+1
                push!(queue,v)
            end
        end
        level[sink]<0 && return level[1:n].<0
        fill!(pos,1)
        while augment(src,Inf)>1e-13 end
    end
end

function smooth_field(cost,coords,lambda)
    labels=[argmin(col) for col in eachcol(cost)]
    lambda==0 && return labels
    index=Dict(Tuple(p)=>i for (i,p) in enumerate(eachcol(coords)))
    neighbors=Tuple{Int,Int}[]
    for ((y,x),i) in index, p in ((y+1,x),(y,x+1))
        haskey(index,p) && push!(neighbors,(i,index[p]))
    end
    sort!(neighbors)
    # Alpha expansion on observed minima with truncated linear distance.
    dist(a,b)=lambda*min(abs(a-b)/10,1.)
    for pass=1:3
        before=copy(labels)
        for a in sort(unique(labels))
            keep=[cost[l,i] for (i,l) in enumerate(labels)]
            change=copy(cost[a,:])
            edges=Tuple{Int,Int,Float64}[]
            for (i,j) in neighbors
                u,v=labels[i],labels[j]
                z=dist(u,v)
                c=max(0.,(dist(u,a)+dist(a,v)-z)/2)
                change[i]+=dist(a,v)-z-c
                change[j]+=dist(u,a)-z-c
                c>0 && push!(edges,(i,j,c))
            end
            labels[cut_labels(keep,change,edges)].=a
        end
        labels==before && break
    end
    labels
end

function dixon(data,gpu)
    n,m=Int.(data[1:2])
    lambda,correct=data[3:4]
    t=data[5:4+n]
    spec=collect(reinterpret(ComplexF64,data[5+n:4+3n]))
    coords=reshape(Int.(data[5+3n:4+3n+2m]),2,m)
    y=reshape(collect(reinterpret(ComplexF64,data[5+3n+2m:end])),n,m)
    n>=4 && m>0 && all(isfinite,y) && all(isfinite,t) || error("Invalid echoes")
    field=collect(-150.:2.:150.)
    decay=collect(0.:2.:500.)
    function grid(values,fixed,scanfield)
        gpu && return dixon_grid_cuda(y,t,spec,values,fixed,scanfield)
        z=Matrix{Float64}(undef,length(values),m)
        Threads.@threads for i=1:m
            for (j,v) in enumerate(values)
                local hz,r=scanfield ? (v,fixed[i]) : (fixed[i],v)
                z[j,i]=first(project_wf(y,t,spec,i,hz,r))
            end
        end
        z
    end
    r=zeros(m)
    hz=zeros(m)
    for pass=1:(correct==1 ? 2 : 1)
        cost=grid(field,r,true)
        all(isfinite,cost) || error("Degenerate fat spectrum")
        hz=field[smooth_field(cost,coords,lambda)]
        loss=grid(decay,hz,false)
        r=[decay[argmin(c)] for c in eachcol(loss)]
    end
    out=zeros(7,m)
    corrected=y .* exp.(t .* transpose(r))
    for i=1:m
        _,wc,fc=project_wf(corrected,t,spec,i,hz[i],0.)
        _,w,f=project_wf(correct==1 ? corrected : y,t,spec,i,hz[i],0.)
        denom=abs(wc+fc)
        wr=denom>0 ? abs(wc)/denom : 0.
        fr=denom>0 ? abs(fc)/denom : 0.
        pdff=100*(0<abs(fc)<=abs(wc) ? 1-wr : fr)
        out[:,i].=(real(w),imag(w),real(f),imag(f),hz[i],r[i],pdff)
    end
    vec(out)
end
