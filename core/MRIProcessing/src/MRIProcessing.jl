module MRIProcessing

"""Histogram with left-closed bins and a closed right endpoint in the final bin."""
function histogram(values, edges)
    issorted(edges) && length(edges)>1 || error("Invalid bins")
    bins=zeros(length(edges)-1)
    for v in values
        if edges[1]<=v<=edges[end]
            i=min(searchsortedlast(edges,v),length(bins))
            bins[i]+=1
        end
    end
    bins
end

function percentiles(values, levels)
    a=sort(values)
    isempty(a) && return fill(NaN,length(levels))
    any(isnan,a) && return fill(NaN,length(levels))
    map(levels) do p
        0<=p<=100 || error("Invalid percentile")
        pos=(p/100)*(length(a)-1)
        i=floor(Int,pos)
        w=pos-i
        x,y=a[i+1],a[min(i+2,length(a))]
        w<0.5 ? x+(y-x)*w : y-(y-x)*(1-w)
    end
end

function residuals(data)
    n=Int(data[1])
    y=reshape(view(data,2:length(data)),6,n,:)
    out=zeros(size(y,3))
    for i in axes(y,3)
        num=den=0.
        for j=1:n
            re,im,wr,wi,fr,fi=view(y,:,j,i)
            num+=(re-wr-fr)^2+(im-wi-fi)^2
            den+=re^2+im^2
        end
        out[i]=den>0 ? num/den : 0.
    end
    out
end

function statistic(op,data)
    if op=="snr"
        T=data[3]==4 ? Float32 : Float64
        return Float64.(T.(data[4:end])./T(max(data[1],1e-8)).>T(data[2]))
    end
    op=="residuals" && return residuals(data)
    n=Int(data[1])
    args=data[2:n+1]
    values=data[n+2:end]
    op=="histogram" && return histogram(values,args)
    op=="percentiles" && return percentiles(values,args)
    error("Unknown statistic")
end
end
