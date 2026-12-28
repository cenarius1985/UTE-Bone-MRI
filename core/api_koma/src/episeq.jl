"""Multislice single-shot blipped EPI. SI units, except flip angle (degrees)."""
module EPISeq

using KomaMRI
using HDF5
const PD = PulseDesigner
const DT = 10e-6
scanner(smax) = Scanner(; limits=HardwareLimits(; B0=0.55, Gmax=0.018, Smax=smax,
    B1=20e-6, GR_Δt=DT, RF_Δt=1e-6, ADC_Δt=1e-7, DUR_Δt=DT,
    RF_dead_time=100e-6, RF_ring_down_time=20e-6, ADC_dead_time=10e-6))

const SYS = scanner(30.0)
const DEFAULTS = (Nx=128, Ny=392, fov=0.256, alpha=90.0, sliceThickness=0.003,
    sliceGap=0.0005, nSlices=10, nRepetitions=4, oversampleFactor=4,
    pe_enable=true, roDuration=0.00126, rfDuration=0.003, TI_ms=0.0,
    TE_ms=0.0, TR_ms=0.0, maxSlew=30.0, pfEighths=8)
const PREVIEW = Dict("Nx"=>32, "Ny"=>32, "nSlices"=>1, "nRepetitions"=>1)

function parameters(opts)
    opts isa AbstractDict || throw(ArgumentError("params"))
    all(k -> Symbol(k) in keys(DEFAULTS), keys(opts)) || throw(ArgumentError("params"))
    p = map(keys(DEFAULTS)) do k
        d = DEFAULTS[k]
        v = get(opts, String(k), d)
        valid = d isa Bool ? v isa Bool :
            v isa Real && !(v isa Bool) && isfinite(v) && (d isa Int ? isinteger(v) : true)
        valid || throw(ArgumentError(String(k)))
        convert(typeof(d), v)
    end
    p = NamedTuple{keys(DEFAULTS)}(p)
    for (k,lo,hi) in ((:Nx,4,512),(:Ny,2,1024),(:nSlices,1,64),(:nRepetitions,1,64),
        (:fov,0.04,1.0),(:alpha,1,180),(:sliceThickness,0.001,0.05),(:sliceGap,0,0.05),
        (:maxSlew,1.,SYS.limits.Smax),(:roDuration,0.0004,0.01),(:rfDuration,0.001,0.01))
        lo <= p[k] <= hi || throw(ArgumentError(String(k)))
    end
    iseven(p.Ny) || throw(ArgumentError("Ny"))
    p.pfEighths in 5:8 || throw(ArgumentError("pfEighths"))
    if p.pfEighths < 8
        lines = cld(p.Ny*p.pfEighths,8)
        p.pe_enable && p.Ny÷2+2 <= lines < p.Ny || throw(ArgumentError("pfEighths"))
    end
    0 <= p.TE_ms <= 10000 || throw(ArgumentError("TE_ms"))
    0 <= p.TR_ms <= 600000 || throw(ArgumentError("TR_ms"))
    (iszero(p.TI_ms) || (10 <= p.TI_ms <= 1000 &&
        isapprox(p.TI_ms*100,round(p.TI_ms*100)))) || throw(ArgumentError("TI_ms"))
    p.oversampleFactor in (1,2,4,5,10) || throw(ArgumentError("oversampleFactor"))
    p.Ny*p.nSlices*p.nRepetitions <= 32768 || throw(ArgumentError("matrix"))
    for k in (:roDuration,:rfDuration)
        isapprox(p[k]/DT, round(p[k]/DT)) || throw(ArgumentError(String(k)))
    end
    return p
end

# Gradient areas in cycles/m and amplitudes in Hz/m for PulseDesigner.
function readout(p,sys)
    dk = inv(p.fov)
    slew = sys.limits.Smax * γ
    half = ceil(sqrt(dk/slew)/DT)*DT
    # roDuration is the flat top. Only the plateau contributes sampled kx.
    flat = round(p.roDuration/DT)*DT
    amp = p.Nx*dk/flat
    amp <= sys.limits.Gmax*γ || throw(ArgumentError("roDuration"))
    r = max(half,ceil(amp/slew/DT)*DT)
    esp = flat + 2r
    gx = PD.make_trapezoid(; amplitude=amp, rise_time=r, flat_time=flat, sys=sys)
    dwell = DT/p.oversampleFactor
    n = round(Int,flat/dwell)
    n >= p.Nx || throw(ArgumentError("oversampleFactor"))
    n*p.Ny*p.nSlices*p.nRepetitions <= 12_000_000 || throw(ArgumentError("samples"))
    # Never truncate the ADC window to enforce the sample divisor.
    if n % 4 != 0
        throw(ArgumentError("roDuration"))
    end
    adc = PD.make_adc(n; dwell, delay=r, sys=sys)
    b = p.pe_enable ? -dk/half : 0.0
    blip(a,c) = PD.make_extended_trapezoid([0.,half,esp-half,esp], [a,0.,0.,c]; sys=sys)
    gy = p.pe_enable ? (blip(0.,b),blip(b,b),blip(b,0.)) : ntuple(_ -> Grad(0.,0.),3)
    # Prephase half the total trapezoid, including both unsampled ramps.
    return (;gx,gy,adc,esp,area=amp*(flat+r))
end

function build_epi(opts=Dict(); preview_limits=false)
    p = parameters(opts)
    sys = scanner(p.maxSlew)
    ro = readout(p,sys)
    trap(area) = PD.make_trapezoid(;area,sys=sys)
    px = trap(-ro.area/2)
    lines = cld(p.Ny*p.pfEighths,8)
    center_line = lines-p.Ny÷2
    py = p.pe_enable && center_line>1 ? trap((center_line-1)/p.fov) : Grad(0.,0.)
    pre = max(dur(px),dur(py))
    sr = ceil(0.9*sys.limits.Gmax/p.maxSlew/DT-1e-9)*DT
    spoil(a) = PD.make_trapezoid(;amplitude=a*sys.limits.Gmax*γ, rise_time=sr,
                                 flat_time=max(1e-3,3.2e-3-2sr),sys=sys)
    sx,sz = spoil(0.9),spoil(0.855)
    stir = p.TI_ms > 0
    n = (lines+4+(stir ? 2 : 0))*p.nSlices*p.nRepetitions
    gr = fill!(Matrix{Grad}(undef,3,n),Grad(0.,0.))
    rf = fill!(Matrix{RF}(undef,1,n),RF(0.,0.))
    adc = fill!(Vector{ADC}(undef,n),ADC(0,0,0,0,0))
    ext = [Extension[] for _ in 1:n]
    times = zeros(n)
    i = 0
    te = 0.
    minimum_te = 0.
    minimum_tr = 0.
    for rep in 1:p.nRepetitions, sl in 1:p.nSlices
        offset = (sl-(p.nSlices+1)/2)*(p.sliceThickness+p.sliceGap)
        freq = 4offset/(p.rfDuration*p.sliceThickness)
        pulse,gz,rz = PD.make_sinc_pulse(deg2rad(p.alpha); duration=p.rfDuration,
            slice_thickness=p.sliceThickness, apodization=0.42, time_bw_product=4.,
            freq_offset=freq, phase_offset=-π*freq*p.rfDuration, use=Excitation(),sys=sys)
        maximum(abs,pulse.A) <= sys.limits.B1 || throw(ArgumentError("alpha"))
        center = pulse.delay+pulse.center
        if stir
            # Match the excitation slice. TI runs between RF centers.
            ti = p.TI_ms*1e-3
            duration = 4e-3
            invfreq = 4offset/(duration*p.sliceThickness)
            inversion,gi,_ = PD.make_sinc_pulse(π; duration,
                slice_thickness=p.sliceThickness, apodization=0.42, time_bw_product=4.,
                freq_offset=invfreq, phase_offset=-π*invfreq*duration,
                use=Inversion(), sys=sys)
            wait = ti + inversion.delay + inversion.center - dur(gi) - center
            wait >= dur(sz) && isapprox(wait/DT,round(wait/DT)) ||
                throw(ArgumentError("TI_ms"))
            i += 1
            rf[1,i],gr[3,i],times[i] = inversion,gi,dur(gi)
            # Dephase residual transverse magnetization, then allow T1 recovery.
            i += 1
            gr[3,i],times[i] = sz,wait
        end
        i += 1
        rf[1,i],gr[3,i],times[i] = pulse,gz,dur(gz)
        push!(ext[i],PD.make_digital_output_pulse(:ext1;delay=center-160e-6,duration=100e-6,sys=sys))
        i += 1
        gr[3,i],times[i] = rz,dur(rz)
        i += 1
        # Omit positive ky lines first, keeping the negative edge fixed.
        minimum_te = dur(gz)-center+dur(rz)+pre+(center_line-0.5)*ro.esp
        if !preview_limits && 0 < p.TE_ms < minimum_te*1000-1e-8
            throw(ArgumentError("TE_ms"))
        end
        pad = max(0,ceil(Int,(p.TE_ms*1e-3-minimum_te)/DT-1e-8))*DT
        gr[1,i],gr[2,i],times[i] = px,py,pre+pad
        te = minimum_te+pad
        for line in 1:lines
            i += 1
            gr[1,i] = isodd(line) ? ro.gx : -ro.gx
            gr[2,i] = ro.gy[line==1 ? 1 : line==lines ? 3 : 2]
            adc[i],times[i] = ro.adc,ro.esp
        end
        i += 1
        shot = sum(@view times[i-lines-3-(stir ? 2 : 0):i-1])+dur(sx)
        minimum_tr = shot*p.nSlices
        if !preview_limits && 0 < p.TR_ms < minimum_tr*1000-1e-8
            throw(ArgumentError("TR_ms"))
        end
        # Idle time after the last spoiler preserves all within-volume offsets.
        tail = sl == p.nSlices ? max(0,ceil(Int,(p.TR_ms*1e-3-minimum_tr)/DT-1e-8))*DT : 0.
        gr[1,i],gr[3,i],times[i] = sx,sz,dur(sx)+tail
    end
    seq = Sequence(gr,rf,adc,round.(times;digits=9),ext,Sequence(sys).DEF)
    seq.DEF["TI_ms"] = p.TI_ms
    seq.DEF["AcquiredLines"] = lines
    seq.DEF["PFEighths"] = p.pfEighths
    seq.DEF["PhaseEncoding"] = Int(p.pe_enable)
    seq.DEF["MinTE_ms"] = 1000minimum_te
    seq.DEF["MinTR_ms"] = 1000minimum_tr
    merge!(seq.DEF,Dict{String,Any}("Name"=>"epi_blipped","Nx"=>p.Nx,"Ny"=>p.Ny,
        "Nz"=>p.nSlices,"FOV"=>[p.fov,p.fov,p.sliceThickness],"ADCSamples"=>ro.adc.N,
        "NumSlices"=>p.nSlices,"NumRepetitions"=>p.nRepetitions,"SliceGap_mm"=>1000p.sliceGap,
        "SliceThickness_mm"=>1000p.sliceThickness,"TeEffective_ms"=>1000te,
        "TrEffective_ms"=>1000sum(seq.DUR)/p.nRepetitions,"EchoSpacing_ms"=>1000ro.esp))
    check_timing(seq,sys)
    check_hw_limits(seq,sys)
    return seq
end

# Only trapezoids and piecewise-linear phase blips are used in this sequence.
function peak_slew(g)
    g.A isa AbstractVector && return maximum(abs,diff(g.A)./g.T)
    return max(g.rise > 0 ? abs(g.A-g.first)/g.rise : 0.,
               g.fall > 0 ? abs(g.last-g.A)/g.fall : 0.)
end

function diagnostics(seq)
    return (; minTE_ms=seq.DEF["MinTE_ms"], minTR_ms=seq.DEF["MinTR_ms"],
            TE_ms=seq.DEF["TeEffective_ms"], TR_ms=seq.DEF["TrEffective_ms"],
            spacing_ms=seq.DEF["EchoSpacing_ms"], samples=seq.DEF["ADCSamples"],
            lines=seq.DEF["AcquiredLines"],
            slew=[maximum(peak_slew,axis) for axis in eachrow(seq.GR)],
            limit=seq.DEF["MaxSlew"], readout_slew=peak_slew(seq.GR[1,findfirst(a->a.N>0,seq.ADC)]))
end

"""Derive the ADC trajectory directly from the native KomaMRI sequence."""
function generate_epi(opts, dir)
    seq = build_epi(opts)
    write_seq(seq,joinpath(dir,"epi_blipped.seq"); sys=scanner(seq.DEF["MaxSlew"]), verbose=false)
    t = get_adc_sampling_times(seq)
    ny = seq.DEF["AcquiredLines"]
    shots = seq.DEF["NumSlices"]*seq.DEF["NumRepetitions"]
    # Each excitation resets k. Integrate just one train to bound memory.
    stride = length(seq) ÷ shots
    train = seq[1:stride-1] # omit the spoiler and optional volume delay
    k = get_kspace(train)[2]
    size(k,1)*shots == length(t) || error("epi_sample_count")
    starts = KomaMRI.get_block_start_times(seq)
    excitation = [starts[i]+seq.RF[1,i].delay+seq.RF[1,i].center
                  for i in (stride-ny-3):stride:length(seq)]
    h5open(joinpath(dir,"ktraj.h5"),"w") do h
        h["t_adc"] = t
        h["t_excitation"] = excitation
        if seq.DEF["TI_ms"] > 0
            h["t_inversion"] = excitation .- seq.DEF["TI_ms"]*1e-3
        end
        h["ktraj_adc_x"] = repeat(2π .* k[:,1],shots)
        h["ktraj_adc_y"] = repeat(2π .* k[:,2],shots)
        attrs(h)["units"] = "rad/m"
    end
    return Dict{String,Any}("sequence_type"=>"epi_blipped","params"=>parameters(opts),
        "diagnostics"=>diagnostics(seq),
        "TI_ms"=>seq.DEF["TI_ms"],"TE_ms"=>seq.DEF["TeEffective_ms"],"TR_ms"=>seq.DEF["TrEffective_ms"],
        "adc_samples"=>seq.DEF["ADCSamples"],"timing_ok"=>true,"hardware_ok"=>true)
end

"""Portable raw ADC order for the free reconstruction module (single receiver)."""
function save_signal(path,seq,signal)
    d = seq.DEF
    shape = Tuple(Int(d[k]) for k in ("ADCSamples","AcquiredLines","NumSlices","NumRepetitions"))
    length(signal)==prod(shape) || error("epi_signal_shape")
    samples = reshape(ComplexF32.(signal),shape)
    h5open(path,"w") do h
        h["epi_real"] = real(samples)
        h["epi_imag"] = imag(samples)
        attrs(h)["format"] = "epi_blipped_v1"
        attrs(h)["fov_mm"] = 1000first(d["FOV"])
        for key in ("Nx","Ny","ADCSamples","AcquiredLines","NumSlices","NumRepetitions",
                    "SliceThickness_mm","SliceGap_mm","TeEffective_ms","TrEffective_ms",
                    "TI_ms","PhaseEncoding","PFEighths")
            attrs(h)[key] = d[key]
        end
    end
end

end
