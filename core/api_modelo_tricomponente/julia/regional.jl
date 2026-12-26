# RESULTADOS-MAPAS-T2, analisis_mapas.geometria y orientaciones.
# Las coordenadas se conservan en píxeles, sin escala física ni rotación.
function clock_geometry(cortical,marrow)
    bone=Set{Tuple{Int,Int}}((Int(p[1]),Int(p[2])) for p in cortical)
    union!(bone,((Int(p[1]),Int(p[2])) for p in marrow))
    xmin,xmax=extrema(first.(collect(bone)))
    ymin,ymax=extrema(last.(collect(bone)))
    xmin-=1; xmax+=1; ymin-=1; ymax+=1
    (xmax-xmin+1)*(ymax-ymin+1)<=2_000_000 || error("Máscara demasiado grande")
    # Rellenar huecos con conectividad 4, como binary_fill_holes.
    outside=Set([(xmin,ymin)])
    todo=[(xmin,ymin)]
    while !isempty(todo)
        x,y=pop!(todo)
        for p in ((x+1,y),(x-1,y),(x,y+1),(x,y-1))
            if xmin<=p[1]<=xmax && ymin<=p[2]<=ymax && !(p in bone) && !(p in outside)
                push!(todo,p)
                push!(outside,p)
            end
        end
    end
    points=[(x,y) for y=ymin:ymax for x=xmin:xmax if !((x,y) in outside)]
    cx,cy=mean(first,points),mean(last,points)
    xy=hcat(first.(points).-cx,last.(points).-cy)
    ev=eigen(Symmetric(xy'*xy))
    ev.values[1]>0 || error("Máscara degenerada")
    v=ev.vectors[:,2]
    t=xy*v
    w=xy*[-v[2],v[1]]
    edges=range(minimum(t)-1e-9,maximum(t)+1e-9,length=21)
    bins=clamp.(searchsortedlast.(Ref(edges),t),1,20)
    function width(idx)
        widths=Float64[]
        for i in idx
            a=w[bins.==i]
            length(a)>1 && push!(widths,maximum(a)-minimum(a))
        end
        isempty(widths) && error("Punta sin soporte")
        mean(widths)
    end
    left,right=width(1:4),width(17:20)
    left<right && (v=-v)
    angle=round(mod(rad2deg(atan(v[2],v[1])),360);digits=1)
    elong=sqrt(ev.values[2]/ev.values[1])
    ratio=max(left,right)/max(eps(),min(left,right))
    warning=elong<1.3 ? "corte casi redondo, eje dudoso" :
            ratio<1.1 ? "punta y base casi iguales, lado dudoso" : ""
    sector(x,y)=floor(Int,mod(mod(rad2deg(atan(y-cy,x-cx)),360)-angle,360)/45)
    (;center=[cx,cy],offset=angle,elongation=round(elong;digits=2),
      ratio=round(ratio;digits=2),warning,ids=[sector(p[1],p[2]) for p in cortical])
end

function regional_clock(q)
    if !q.synthetic
        return clock_geometry(q.pixels,q.marrow_xy)
    end
    # Corte afilado hacia +x, simétrico respecto al eje horizontal.
    cort=Tuple{Int,Int}[]
    med=Tuple{Int,Int}[]
    for x in -22:22,y in -14:14
        w=round(Int,sqrt(max(0,1-(x/23)^2))*(10-.2x))
        abs(y)>w && continue
        push!(abs(y)<=w-4 && abs(x)<18 ? med : cort,(x,y))
    end
    clock_geometry(cort,med),cort,med
end
# Coordenadas de imagen: x crece a la derecha, y hacia abajo.
# Los ángulos positivos giran en sentido horario.
function regional(q)
    te=Vector{Float64}(q.te)
    n=length(te)
    usephase=get(q,:use_phase,false)
    z=(;te,signal=zeros(ComplexF64,n,9))
    usefield=get(q,:use_fieldmap,false)
    corrected=(;te,signal=zeros(ComplexF64,n,9))
    reference=zeros(9)
    function prepare_field(ids,fields,marrow_fields)
        for j=1:8
            reference[j]=median([fields[k] for k in eachindex(ids) if ids[k]==j-1])
        end
        reference[9]=median(collect(marrow_fields))
    end
    engine=get(q,:engine,nothing)
    pixels=[Tuple{Vector{ComplexF64},Float64}[] for _=1:9]
    function accumulate(j,samples,field)
        !isnothing(engine) && push!(pixels[j],(samples,field))
        phase_add!(z,j,samples)
        usefield && phase_add!(corrected,j,field_rotate(samples,te,field-reference[j]))
    end
    a=deg2rad(Float64(q.anterior_deg))
    side=q.lateral_clockwise ? 1 : -1
    labels=("anterior","posterior","medial","lateral")
    function sector(x,y)
        u=x*cos(a)+y*sin(a)
        v=side*(-x*sin(a)+y*cos(a))
        abs(abs(u)-abs(v))<1e-10 ? (side*u*v>=0 ? (v>=0 ? 4 : 3) : (u>=0 ? 1 : 2)) :
            abs(u)>abs(v) ? (u>=0 ? 1 : 2) : (v>=0 ? 4 : 3)
    end
    clock=q.mode=="clock8"
    if clock
        labels=ntuple(i->"S$(i-1)",8)
    end
    geometry=nothing
    curves=zeros(n,length(labels))
    counts=zeros(Int,length(labels))
    truth=nothing
    if q.synthetic
        bw=Vector{Float64}(q.bw)
        length(bw)==length(labels) && all(>(0),bw) || error("Tiempos BW inválidos")
        base=(;S_bw=100.,T2_bw=bw[1],S_pw=60.,T2_pw=6000.,S_bm=40.,T2_bm=60000.)
        pw_by_sector=Vector{Float64}(q.pw_by_sector)
        truth=(;bw,pw=all(==(base.T2_pw),pw_by_sector) ? base.T2_pw : nothing,
                pw_by_sector,bm=base.T2_bm)
        marrow=zeros(n)
        if clock
            geometry,cort,med=regional_clock(q)
            gradient=get(q,:sim_gradient_hz,0.)
            field(x,j)=q.sim_b0_hz+4cospi((j-1)/4)+gradient*x/22
            usefield && prepare_field(geometry.ids,[field(pt[1],1+geometry.ids[k]) for (k,pt) in enumerate(cort)],
                                      [field(pt[1],9) for pt in med])
            for (k,(x,y)) in enumerate(cort)
                # Assign the phantom and its reference times in the same
                # clock frame, including a rotated axis or rounded 360°.
                j=1+geometry.ids[k]
                v=merge(base,(;T2_bw=bw[j],T2_pw=pw_by_sector[j]))
                if usephase
                    sample=phase_sample(te,v,q,q.seed*10000+k,j)
                    gradient!=0 && (sample .*= cispi.((2gradient*x/22/1e6).*te))
                    accumulate(j,sample,field(x,j))
                    curves[:,j].+=abs.(sample)
                else
                    curves[:,j].+=magnitude!(phantom(te,v,q.hz),q.sigma,1,q.seed*10000+k)
                end
                counts[j]+=1
            end
            for k in eachindex(med)
                if usephase
                    sample=phase_sample(te,base,q,q.seed*10000+5000+k,9)
                    gradient!=0 && (sample .*= cispi.((2gradient*med[k][1]/22/1e6).*te))
                    accumulate(9,sample,field(med[k][1],9))
                    marrow .+= abs.(sample)
                else
                    marrow .+= magnitude!(phantom(te,base,q.hz,true),q.sigma,1,q.seed*10000+5000+k)
                end
            end
            marrow ./= length(med)
        else
        # Fantoma anular con ruido independiente por píxel y una médula común.
        for y in -10:10, x in -10:10
            r=hypot(x,y)
            r>10 && continue
            seed=q.seed*1000+(y+10)*21+x+10
            if r<7
                marrow .+= magnitude!(phantom(te,base,q.hz,true),q.sigma,1,seed)
            else
                # Etiqueta de verdad independiente del clasificador geométrico.
                angle=mod(rad2deg(atan(y,x))-q.anterior_deg+45,360)
                i=(side==1 ? (1,4,2,3) : (1,3,2,4))[1+floor(Int,angle/90)]
                v=merge(base,(;T2_bw=bw[i],T2_pw=pw_by_sector[i]))
                j=sector(x,y)
                curves[:,j].+=magnitude!(phantom(te,v,q.hz),q.sigma,1,seed)
                counts[j]+=1
            end
        end
        marrow ./= count(p->hypot(p...)<7,Iterators.product(-10:10,-10:10))
        end
    else
        clock && (geometry=regional_clock(q))
        usefield && prepare_field(geometry.ids,q.pixel_b0_hz,q.marrow_b0_hz)
        marrow=Vector{Float64}(q.marrow)
        if usephase
            med=q.marrow_xy
            for (k,row) in enumerate(q.marrow_complex)
                accumulate(9,complex.(row[1:n],row[n+1:end]),usefield ? q.marrow_b0_hz[k] : 0.)
            end
        end

        cx,cy=clock ? geometry.center : q.center
        seen=Set{Tuple{Float64,Float64}}()
        for (index,row) in enumerate(q.pixels)
            length(row)==n+2 && all(isfinite,row) || error("Píxel no válido")
            x,y=row[1],row[2]
            (x,y) in seen && error("Píxel cortical duplicado")
            push!(seen,(x,y))
            j=clock ? 1+geometry.ids[index] : sector((x-cx)*q.spacing[1],(y-cy)*q.spacing[2])
            if usephase
                xy=q.pixel_complex[index]
                accumulate(j,complex.(xy[1:n],xy[n+1:end]),usefield ? q.pixel_b0_hz[index] : 0.)
            end
            counts[j]+=1
            for k=1:n
                row[k+2]>=0 || error("Se esperan magnitudes")
                curves[k,j]+=row[k+2]
            end
        end
    end
    chosen=get(q,:selected,nothing)
    if chosen!==nothing && length(chosen)<8
        ids=Vector{Int}(chosen)
        all(>(0),counts[ids.+1]) || error("Hay sectores sin píxeles")
        unified=unified_fit(q,pixels[[ids.+1;9]];ids)
        total=vec(sum(curves[:,ids.+1],dims=2))/sum(counts[ids.+1])
        return (;unified,geometry,te,truth,mean=total,free=q.free,sectors=[],hierarchical=nothing,
                phase_result=nothing,field_result=nothing,whole=nothing,anterior_deg=q.anterior_deg,
                lateral_clockwise=q.lateral_clockwise)
    end
    all(>(0),counts) || error("Hay sectores sin píxeles")
    seeds=Vector{Float64}[]
    function analyze(v; save=false)
        joint_fit((;te,y=v,marrow,hz=q.hz,sigma=q.sigma,coils=q.coils,
            bands=(30.,1500.,40000.,30000.,120000.),free=q.free);seeds=save ? seeds : nothing)
    end
    total=vec(sum(curves,dims=2))/sum(counts)
    sectors=map(eachindex(counts)) do j
        y=curves[:,j]/counts[j]
        (;name=labels[j],count=counts[j],y,fit=analyze(y;save=true))
    end
    init=Float64[]
    hierarchical=clock && q.hierarchical ? spatial_fit(q,sectors,marrow,seeds;phase_seed=init) : nothing
    phase_result=usephase ? phase_fit(q,z,[counts;length(med)],init,hierarchical.sectors) : nothing
    field_result=if usefield
        fit=phase_fit(q,corrected,[counts;length(med)],init,hierarchical.sectors;reference)
        tail=sortperm(te)[end-2:end]
        coherence(s)=[sum(abs,s.signal[tail,j])/max(eps(),sum(curves[tail,j])) for j=1:8]
        merge(fit,(;reference_hz=reference,coherence_before=coherence(z),coherence_after=coherence(corrected)))
    end
    unified=isnothing(engine) ? nothing : unified_fit(q,pixels)
    (;sectors,hierarchical,phase_result,field_result,unified,geometry,whole=analyze(total),truth,te,mean=total,anterior_deg=q.anterior_deg,
        lateral_clockwise=q.lateral_clockwise,free=q.free)
end
