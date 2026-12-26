# Coordenadas externas (x,y) desde cero. Orden C recibido como (ancho,alto).
function rays(data)
    w,h,len=Int.(data[1:3])
    mask=reshape(view(data,4:3+w*h),w,h)
    lines=reshape(view(data,4+w*h:length(data)),4,:)
    result=fill(NaN,6,size(lines,2))
    inside(x,y)=0<=x<w && 0<=y<h
    for j in axes(lines,2)
        cx,cy,dx,dy=lines[:,j]
        previous=inside(cx,cy) && mask[Int(cx)+1,Int(cy)+1]>0
        entered=false
        for i in 1:len
            x,y=round(Int,cx+dx*i),round(Int,cy+dy*i)
            inside(x,y) || break
            current=mask[x+1,y+1]>0
            if !entered && !previous && current
                result[1:3,j] .= (i,x,y)
                entered=true
            elseif entered && previous && !current
                result[4:6,j] .= (i,x,y)
                break
            end
            previous=current
        end
    end
    result
end

function fill_holes(data)
    w,h,keep=Int.(data[1:3])
    mask=reshape(copy(data[4:end]),w,h)
    seen=mask.>0
    marrow=zeros(w,h)
    queue=CartesianIndex{2}[]
    biggest=CartesianIndex{2}[]
    for idx in CartesianIndices(mask)
        seen[idx] && continue
        empty!(queue)
        push!(queue,idx)
        seen[idx]=true
        touches=false
        for cell in queue
            x,y=Tuple(cell)
            touches |= x==1 || y==1 || x==w || y==h
            for i in max(1,x-1):min(w,x+1), j in max(1,y-1):min(h,y+1)
                if !seen[i,j]
                    seen[i,j]=true
                    push!(queue,CartesianIndex(i,j))
                end
            end
        end
        if !touches
            mask[queue].=1
            if keep==1 && length(queue)>length(biggest)
                biggest=copy(queue)
            end
        end
    end
    mask[biggest].=0
    marrow[biggest].=1
    [vec(mask);vec(marrow)]
end

# Rectas tangentes a cada borde, en unidades de distancia física.
function tangents(data)
    win=Int(data[1])
    points=reshape(view(data,2:length(data)),3,:)
    function slope(ids)
        u,v=view(points,1,ids),view(points,2,ids)
        mu,mv=sum(u)/length(u),sum(v)/length(v)
        sum((u[j]-mu)*(v[j]-mv) for j in eachindex(u))/sum(x->(x-mu)^2,u)
    end
    n=size(points,2)
    global_slope=slope(1:n)
    slopes=fill(global_slope,n)
    for i in 1:n
        ids=[j for j in max(1,i-win):min(n,i+win) if iszero(points[3,j])]
        if length(ids)>=3 && points[1,first(ids)]!=points[1,last(ids)]
            slopes[i]=slope(ids)
        end
    end
    slopes
end
