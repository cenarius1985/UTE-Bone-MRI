import MRITwixTools

# MRITwixTools 0.1.1 exposes acquisition offsets and the bounded reader behind
# unsorted(). Keep scanner order, including repeated line counters in Pulseq.
function twix(file; expected=nothing, reader=get(ENV, "DIIA_TWIX_READER", "twix"))
    if reader == "native" && isnothing(expected)
        return native_twix(file)
    end
    reader == "twix" || throw(ArgumentError("DIIA_TWIX_READER=twix|native"))
    raids = MRITwixTools.read_twix(String(file); verbose=false, bReadHeader=false,
        disableReflect=true, removeOS=false, regrid=false, doAverage=false,
        averageReps=false, averageSets=false, ignoreROoffcenter=true)
    scans = raids isa AbstractVector ? raids : (raids,)
    if isnothing(expected)
        # Preserve the radial pipeline's last-measurement convention.
        image = last(scans).image
    else
        # Cartesian metadata and samples must refer to exactly the same MDHs.
        image = only(s.image for s in scans if hasproperty(s, :image) &&
                     s.image.meta.memPos == expected)
    end
    offsets = image.meta.memPos
    ns, nc = Int(image.meta.NCol), Int(image.meta.NCha)
    @assert !isempty(offsets) && ns > 0 && nc > 0
    @assert all(i -> offsets[i] > offsets[i-1], 2:length(offsets))
    stride = 32 + 8ns
    bytes = 192 + nc*stride
    @assert length(offsets) <= filesize(file) ÷ bytes
    ids = Vector{Int}(undef, nc)
    raw = Array{ComplexF32}(undef, ns, length(offsets), nc)
    open(file) do io
        for (j,pos) in enumerate(offsets)
            @assert 0 <= pos <= filesize(io)-bytes
            @assert (read(seek(io,pos),UInt32) & 0x01ffffff) == bytes
            seek(io,pos+48)
            @assert read(io,UInt16) == ns && read(io,UInt16) == nc
            for c in 1:nc
                id = Int(read(seek(io,pos+192+(c-1)*stride+24),UInt16))
                j == 1 && (ids[c] = id)
                @assert ids[c] == id
            end
        end
    end
    @assert allunique(ids)
    for r in Iterators.partition(eachindex(offsets), max(1, (32 << 20) ÷ bytes))
        block = MRITwixTools.readData(image, offsets[r])
        @assert size(block) == (ns,nc,length(r)) && all(isfinite,block)
        permutedims!(view(raw,:,r,:), block, (1,3,2))
    end
    raw, ids
end

# Adaptado de RESULTADOS-RECO-UTE/src/twix.jl
# Siemens VD/VE RAID. Read last measurement, preserving acquisition order.
function native_twix(file)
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
