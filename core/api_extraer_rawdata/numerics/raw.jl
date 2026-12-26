# Lector VD/VE basado en api_reconstruccion_radial/julia/twix.jl.
using Base64
const GPU = ENV["RAWDATA_BACKEND"]=="cuda"
if GPU
    using CUDA
    CUDA.functional() || error("CUDA no disponible")
    include("gather.jl")
end

function layout(bytes)
    io=IOBuffer(bytes)
    read(io,UInt32)==0 || error("Se requiere RAID VD/VE")
    n=Int(read(io,UInt32))
    1<=n<=64 || error("Número de mediciones inválido")
    seek(io,16+152*(n-1))
    start=Int(read(io,UInt64))
    len=Int(read(io,UInt64))
    0<start<length(bytes) && 0<len<=length(bytes)-start || error("RAID truncado")
    stop=start+len
    seek(io,start)
    pos=start+Int(read(io,UInt32))
    start<pos<stop || error("Cabecera inválida")
    ids=Int[]
    offsets=Int[]
    ns=0
    ended=false
    while pos+192<=stop
        seek(io,pos)
        dma=Int(read(io,UInt32)&0x01ffffff)
        seek(io,pos+40)
        mask=read(io,UInt64)
        if isodd(mask)
            ended=true
            break
        end
        192<=dma<=stop-pos || error("DMA incompleto")
        if mask & 0x20 == 0
            samples,channels=Int(read(io,UInt16)),Int(read(io,UInt16))
            samples>0 && channels>0 && dma==192+channels*(32+8samples) || error("Forma DMA no admitida")
            first=isempty(offsets)
            first && (ns=samples)
            ns==samples && (first || channels==length(ids)) || error("Forma cambiante")
            for c in 1:channels
                base=pos+192+(c-1)*(32+8ns)
                seek(io,base+24)
                id=Int(read(io,UInt16))
                first && push!(ids,id)
                ids[c]==id || error("Orden de canales cambiante")
                base%8==0 || error("Desalineación de muestras")
                push!(offsets,(base+32)÷8)
            end
        end
        pos+=dma
    end
    ended && !isempty(ids) && allunique(ids) || error("Falta ACQEND, datos o canales únicos")
    ns,ids,offsets
end

function extract(src,dest)
    bytes=read(src)
    ns,ids,offsets=layout(bytes)
    nc=length(ids)
    shape=(ns,nc,length(offsets)÷nc)
    # NPY contiguo Fortran, igual que transpose(stack, (2,1,0)).
    samples=reinterpret(ComplexF32,view(bytes,1:8*(length(bytes)÷8)))
    if GPU
        raw=gather_gpu(samples,offsets,ns)
    else
        raw=Vector{ComplexF32}(undef,prod(shape))
        Threads.@threads for j in eachindex(offsets)
            copyto!(raw,(j-1)*ns+1,samples,offsets[j]+1,ns)
        end
    end
    all(isfinite,raw) || error("Muestra no finita")
    header="{'descr': '<c8', 'fortran_order': True, 'shape': $shape, }"
    header*=" "^mod(-11-length(header),64)*"\n"
    open(dest,"w") do io
        write(io,"\x93NUMPY\x01\x00",UInt16(length(header)),header,raw)
    end
    join(shape,",")*" "*join(ids,",")
end
for line in eachline(stdin)
    try
        paths=[String(base64decode(x)) for x in split(line)]
        println("OK ",extract(paths...))
    catch e
        println("ERR ",replace(sprint(showerror,e),'\n'=>' '))
    end
    flush(stdout)
end
