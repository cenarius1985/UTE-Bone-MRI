# Adaptado de RESULTADOS-RECO-UTE/src/twix.jl
# Siemens VD/VE RAID. Read last measurement, preserving acquisition order.
function twix(file)
    bytes = read(file)
    io = IOBuffer(bytes)
    @assert read(io,UInt32)==0
    n = Int(read(io,UInt32))
    @assert 1<=n<=64
    seek(io,16+152*(n-1))
    start = Int(read(io,UInt64))
    stop = start + Int(read(io,UInt64))
    @assert 0<start<stop<=length(bytes)
    seek(io,start)
    pos = start + Int(read(io,UInt32))
    dims = (0,0)
    offsets = Int[]
    while pos+192<=stop
        seek(io,pos)
        dma = Int(read(io,UInt32) & 0x01ffffff)
        seek(io,pos+40)
        mask = read(io,UInt64)
        isodd(mask) && break
        @assert dma>=192 && pos+dma<=stop
        samples,channels = Int(read(io,UInt16)),Int(read(io,UInt16))
        if mask & 0x20 == 0
            @assert samples>0 && channels>0
            isempty(offsets) && (dims=(samples,channels))
            @assert dims==(samples,channels) && dma==192+channels*(32+8samples)
            push!(offsets,pos+192)
        end
        pos+=dma
    end
    @assert !isempty(offsets)
    ns,nc = dims
    raw = Array{ComplexF32}(undef,ns,length(offsets),nc)
    channelids = zeros(Int,nc)
    for (j,base) in enumerate(offsets), c=1:nc
        seek(io,base+(c-1)*(32+8ns)+24)
        id = Int(read(io,UInt16))
        j==1 && (channelids[c]=id)
        @assert id==channelids[c]
        skip(io,6)
        read!(io,view(raw,:,j,c))
    end
    @assert allunique(channelids) && all(isfinite,raw)
    raw, channelids
end
