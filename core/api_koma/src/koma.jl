"""
Envoltura del motor científico KomaMRI.

Aísla todas las llamadas a KomaMRI/CUDA en un único módulo, de modo que la
capa de la API (handlers) no dependa directamente de los nombres del paquete.

Flujo: Scanner → Phantom → Sequence (.seq) → simulate → reconstruction
"""
module Koma

using KomaMRI
using JSON3
import CUDA
include("episeq.jl")

export gpu_available, get_phantom, build_scanner, load_sequence,
       simulate_raw, reconstruct_image, sequence_plots_json,
       scanner_defaults, phantom_plot_json, adc_trajectory

# PlotlyBase es dependencia TRANSITIVA (vía KomaMRIPlots), no directa, así que no se
# puede `import` por nombre en este proyecto. Se accede al módulo ya cargado por su UUID
# para serializar las figuras Plotly a JSON (formato que consume react-plotly.js).
const _PLOTLYBASE = Base.loaded_modules[
    Base.PkgId(Base.UUID("a03496cd-edff-5a9b-9e67-9cda94a718b5"), "PlotlyBase")
]

# Fantomas predefinidos disponibles vía la API
const PHANTOMS = Dict{String,Function}(
    "brain2D"  => brain_phantom2D,
    "brain3D"  => brain_phantom3D,
    "pelvis2D" => pelvis_phantom2D,
)

"True si hay una GPU NVIDIA funcional (CUDA.jl); nunca lanza excepción."
function gpu_available()
    try
        return CUDA.functional()
    catch
        return false
    end
end

# Valores por defecto del equipo Siemens MAGNETOM Free.Max (low-field 0.55 T).
# Consistentes con la config del simulador UTE (configurarSistema.py):
#   B0 = 0.55 T, gradiente máx = 18 mT/m = 0.018 T/m, slew máx = 30 T/m/s.
const FREEMAX_B0   = 0.55    # T
const FREEMAX_GMAX = 0.018   # T/m  (18 mT/m)
const FREEMAX_SMAX = 30.0    # T/m/s

"Scanner base con los parámetros del Siemens Free.Max 0.55 T (el resto: defaults de KomaMRI).
KomaMRI ≥0.15 agrupa los límites en `sys.limits` (B0/Gmax/Smax/rasters/dead times)."
function freemax_scanner()
    sys = Scanner()
    sys.limits.B0   = FREEMAX_B0
    sys.limits.Gmax = FREEMAX_GMAX
    sys.limits.Smax = FREEMAX_SMAX
    return sys
end

"Devuelve los campos numéricos del Scanner por defecto (Free.Max 0.55 T: B0, Gmax, Smax, timings…)."
function scanner_defaults()
    sys = freemax_scanner()
    d = Dict{String,Any}()
    for p in propertynames(sys.limits)
        v = getproperty(sys.limits, p)
        v isa Number && (d[String(p)] = v)
    end
    return d
end

"Figura Plotly (JSON) del mapa de un fantoma (`spec` igual que get_phantom).
KomaMRI 0.15: plot_phantom_map devuelve la figura Plotly DIRECTO (sin .plot —
ese accessor era de 0.10 y su error dejaba el endpoint en null silencioso)."
function phantom_plot_json(spec; map::Symbol = :T1)
    obj = get_phantom(spec)
    return _plot_json(plot_phantom_map(obj, map))
end

"""
Devuelve el objeto Phantom según `spec`:
  - {"type" => "brain2D"|"brain3D"}        → fantoma predefinido
  - {"type" => "path", "path" => "x.h5"}   → fantoma JEMRIS .h5 (read_phantom_jemris)
"""
function get_phantom(spec)
    t = String(get(spec, "type", "brain2D"))
    if t == "path"
        p = String(spec["path"])
        isfile(p) || error("No existe el fantoma: $p")
        # Probar varios lectores .h5 (JEMRIS, nativo Koma, MRiLab) y usar el que funcione.
        errs = String[]
        for rd in (read_phantom_jemris, read_phantom, read_phantom_MRiLab)
            try
                return rd(p)
            catch e
                push!(errs, "$(nameof(rd)): $(sprint(showerror, e))")
            end
        end
        error("No se pudo leer el fantoma .h5 con ningún lector (JEMRIS/Koma/MRiLab):\n" *
              join(errs, "\n"))
    end
    haskey(PHANTOMS, t) || error(
        "Fantoma no soportado: '$t'. Disponibles: $(join(sort(collect(keys(PHANTOMS))), ", "))")
    return PHANTOMS[t]()
end

# Serializar figuras Plotly a JSON. PlotlyBase.json requiere el paquete JSON
# en scope (KomaMRI 0.10 lo cargaba; 0.15 no) → _json_lower + JSON3.
_plot_json(fig) = JSON3.write(_PLOTLYBASE._json_lower(fig))

"""
Construye el Scanner. Por defecto usa el escáner Siemens Free.Max 0.55 T
(`freemax_scanner()`); si `spec` trae campos numéricos (B0, B1, Gmax, Smax)
los sobreescribe de forma segura.
"""
function build_scanner(spec)
    sys = freemax_scanner()
    haskey(spec, "B0")   && (sys.limits.B0   = Float64(spec["B0"]))
    haskey(spec, "B1")   && (sys.limits.B1   = Float64(spec["B1"]))
    haskey(spec, "Gmax") && (sys.limits.Gmax = Float64(spec["Gmax"]))
    haskey(spec, "Smax") && (sys.limits.Smax = Float64(spec["Smax"]))
    return sys
end

"""
Resuelve la secuencia a simular.

`spec`:
  - {"source": "default"}                       → PulseDesigner.EPI_example()
  - {"source": "secuencias", "path": "rel.seq"} → read_seq(SEQUENCES_DIR/rel.seq)
  - {"source": "path", "path": "/abs.seq"}      → read_seq(/abs.seq)

Devuelve (nombre::String, seq::Sequence).
"""
function load_sequence(spec, seqdir::AbstractString)
    src = String(get(spec, "source", "default"))
    if src == "default"
        return ("EPI_example", PulseDesigner.EPI_example())
    elseif src == "epi_blipped"
        return ("epi_blipped", EPISeq.build_epi(get(spec, "params", EPISeq.PREVIEW)))
    elseif src == "secuencias"
        p = joinpath(seqdir, String(spec["path"]))
        isfile(p) || error("No existe la secuencia: $p")
        return (basename(p), read_seq(p))
    elseif src == "path"
        p = String(spec["path"])
        isfile(p) || error("No existe la secuencia: $p")
        return (basename(p), read_seq(p))
    else
        error("source de secuencia no soportado: '$src'")
    end
end

"""
Genera las figuras Plotly de una secuencia y las devuelve como STRINGS JSON
(figura completa con `data` + `layout`), listas para react-plotly.js.
Cada figura es best-effort: si una falla, se reporta su error sin romper la otra.
Devuelve un Dict con claves "seq" / "kspace" (JSON) y opcionalmente "*_error".
"""
function sequence_plots_json(seq)
    figs = Dict{String,String}()
    # KomaMRI 0.15: plot_seq/plot_kspace devuelven la figura Plotly directamente
    # (el `.plot` era el accessor de 0.10; en 0.15 lanza y el catch dejaba el
    # endpoint respondiendo seq:null — silentemente roto para TODAS las
    # secuencias desde la migración; detectado probando el flujo del
    # simulador con la .seq del motor Julia 18-11).
    # Diagrama temporal: secuencia completa = decenas de MB de JSON y
    # congela el navegador (KOMA Nx100: 93 MB medidos). Se recorta a una
    # VENTANA de los primeros TRs — representativa y legible; el k-space
    # sí va completo (scatter de las muestras ADC, ligero).
    dur_total = try KomaMRI.dur(seq) catch; 0.0 end
    win = min(dur_total, 5 * 0.041)          # ~5 TRs de la UTE (2 slices c/u)
    figs["window_s"] = string(round(win; digits = 3))
    try
        if dur_total > win
            # range= NO recorta los datos (93 MB igual) → rebanar por bloques
            cum = 0.0
            nb = length(seq.DUR)
            last = nb
            for i in 1:nb
                cum += seq.DUR[i]
                if cum >= win
                    last = i
                    break
                end
            end
            figs["seq"] = _plot_json(plot_seq(seq[1:last]))
        else
            figs["seq"] = _plot_json(plot_seq(seq))
        end
    catch e
        figs["seq_error"] = sprint(showerror, e)
    end
    try
        fks = plot_kspace(seq)
        # La traza "Trajectory" (línea continua a paso 5e-5 s) trae 663k
        # puntos = 44 MB de JSON. Se adelgaza 1/8; el scatter "ADC" (las
        # muestras reales, lo que importa en ramp sampling) va completo.
        for tr in fks.data
            if (get(tr, :name, nothing) == "Trajectory") && length(get(tr, :x, [])) > 50_000
                tr[:x] = tr.x[1:8:end]
                tr[:y] = tr.y[1:8:end]
                tr[:z] = haskey(tr, :z) ? tr.z[1:8:end] : tr.z
            end
        end
        figs["kspace"] = _plot_json(fks)
    catch e
        figs["kspace_error"] = sprint(showerror, e)
    end
    return figs
end

"""
Ejecuta la simulación de Bloch. `gpu=true` usa CUDA si está disponible.
`dt` fija el paso máximo de integración (sim_params["Δt"]): necesario con
spins de T2 ultracorto — el default de Koma (1 ms) es RÍGIDO-inestable para
T2 ≪ 1 ms (RK explícito: |λΔt| = Δt/T2 debe ser ≲ 1) y produce picos
numéricos gigantes en k=0.
"""
function simulate_raw(obj, seq, sys; gpu::Bool = false, dt = nothing)
    sim_params = Dict{String,Any}("gpu" => gpu, "return_type" => "raw")
    dt === nothing || (sim_params["Δt"] = dt)
    return simulate(obj, seq, sys; sim_params = sim_params)
end

"""
Trayectoria k por MUESTRA ADC calculada por el propio motor de KomaMRI
(`get_kspace(seq)[2]`: n_muestras×3). Es la fuente correcta cuando el raw
trae `p.traj` inservible (ver FIX D en reconstruct_image).
"""
adc_trajectory(seq) = get_kspace(seq)[2]

"""
Fusiona los perfiles del raw en perfiles planos de ≤`step` muestras (límite
uint16 del header ISMRMRD). La secuencia del motor Julia viaja con UN ADC
por muestra (dwell t² exacto del ramp sampling) → ~47 mil perfiles de 1
muestra; el pipeline nativo de reconstrucción prepara trayectoria y estima
densidad POR PERFIL, así que a Nx500 (>1,5 M muestras) la recon superó los
55 min con Julia a 1 hilo (medido 18-11). Aplanar recupera la velocidad del
caso pypulseq (pocos perfiles grandes) sin tocar señal ni trayectoria: la
misma muestra con el mismo k entra al MISMO pipeline de Koma (roles,
geometría, escala física, densidad y NUFFT corren igual).
"""
function _flat_profiles(raw; step = 65_500)
    ns = Int[length(p.data) for p in raw.profiles]
    keep = [i for (i, n) in enumerate(ns) if n > 0]
    total = sum(ns[keep])
    (total == 0 || length(keep) == 1) && return raw.profiles
    S = Vector{ComplexF32}(undef, total)
    nodes = Matrix{Float32}(undef, 3, total)
    head0 = nothing
    k = 0
    for i in keep
        p = raw.profiles[i]
        head0 === nothing && (head0 = deepcopy(p.head))
        n = ns[i]
        S[k+1:k+n] .= ComplexF32.(vec(p.data))
        nodes[:, k+1:k+n] .= p.traj
        k += n
    end
    head0.discard_pre = UInt16(0)
    head0.discard_post = UInt16(0)
    isfinite(head0.sample_time_us) || (head0.sample_time_us = Float32(2e-7))
    for f in fieldnames(typeof(head0))
        startswith(String(f), "flag_") && setproperty!(head0, f, false)
    end
    profs = Profile[]
    sizehint!(profs, ceil(Int, total / step))
    for k0 in 1:step:total
        rng = k0:min(k0 + step - 1, total)
        hk = deepcopy(head0)
        hk.number_of_samples = UInt16(length(rng))
        push!(profs, Profile(hk, nodes[:, rng], reshape(S[rng], :, 1)))
    end
    return profs
end

"""
Reconstrucción 2D a partir de la señal cruda, con el PROPIO motor de
KomaMRI/MRIReco (NUFFT + density weighting).

Vía principal: `KomaMRI.reconstruct_with_labels` — el MISMO pipeline que
corre el botón "Reconstruct" del simulador (KomaMRI 0.15 Recon.jl: roles
por flags, ejes de encoding reales, SEG=combine, escala física de la
trayectoria, density weighting). Requiere [DEFINITIONS] Nx/Ny/FOV en el
.seq (ambos generadores — Julia `uteseq.jl` y pypulseq `guardarSecuencia.py`
— ya las escriben; para .seq viejos sin DEF lanza ArgumentError). En
half-pulse 2D los rayos alternan kz=±c y el pipeline se niega (encoding 3D
con Nz=1): se reintenta declarando 2D y con z≡0 — el offset vive en la fase
de la señal, no en la posición de muestreo (ver comentario en el código).

Fallback (seq sin DEF): se re-empaqueta la señal en un
`RawAcquisitionData` de perfiles planos con la trayectoria REAL por muestra
(`ktraj`, de `adc_trajectory(seq)`) y `head.trajectory_dimensions = 2`
(esa línea decide el D del conversor de MRIBase) → `AcquisitionData{_,2}`
→ `reconstruction` (NUFFT, density weighting). Emergencia final: adjunta
DFT con la misma trayectoria.

`reconSize`: tupla (Nx, Ny) opcional — SOLO para el fallback (la vía nativa
toma la matriz del .seq); si no se da, se toma de raw.params (si es
diminuto —[26,2,1] deduce Koma para esta secuencia segmentada— cae a 128).
`ktraj`: matriz n×3 por muestra ADC (de `adc_trajectory(seq)`), opcional.
Devuelve la imagen de magnitud 2D (Matrix{Float64}).
"""
function reconstruct_image(raw; reconSize = nothing, ktraj = nothing)
    # FIX 18-11 (A): eventos ADC de 1 muestra llegan con sample_time_us = Inf
    # (dwell = T/(N−1) = 2e-7/0) → trajectory() de MRIReco lanza
    # InexactError Int64(NaN). Sanean a dt finito.
    for p in raw.profiles
        if !isfinite(p.head.sample_time_us)
            p.head.sample_time_us = 2e-7
        end
    end

    # FIX 19-11: .seq pypulseq SIN DEF Nx (históricos) → Koma 0.15 infiere
    # matrices ANISOTRÓPICAS ([500, 118] medido en FOV140 Nx500 CS50) y la
    # imagen sale aplastada. En adquisición radial el FOV es cuadrado y la
    # grilla de recon debe serlo también (la 0.10, que reconstruía bien
    # estos .seq, infería cuadrado). Se cuadran las dims inferidas antes de
    # cualquier camino de reconstrucción (nativa Y fallback), JUNTO con las
    # escalas de trayectoria (KomaTrajectoryScaleX/Y = reconSize./FOV, ya
    # horneadas por simulate con la inferencia vieja): si no, los nodos
    # quedan fuera de ±0.5 y el re-escalamiento de Koma desplaza la imagen
    # (DC al borde — medido: columna derecha 117/255 con el resto negro).
    # Solo si ambas dims ≥64; las degeneradas ([26,2] de seqs KOMA viejas)
    # siguen su camino al fallback de 128.
    try
        rs = raw.params["reconSize"]
        if length(rs) >= 2 && rs[1] != rs[2] && minimum(rs[1:2]) >= 64
            m = max(Int(rs[1]), Int(rs[2]))
            raw.params["reconSize"] = [m, m, length(rs) >= 3 ? Int(rs[3]) : 1]
            raw.params["encodedSize"] = [m, m, 1]
            up = get(raw.params, "userParameters", nothing)
            if up !== nothing && haskey(up, "KomaTrajectoryScaleX") &&
               haskey(up, "KomaTrajectoryScaleY")
                s = max(up["KomaTrajectoryScaleX"], up["KomaTrajectoryScaleY"])
                up["KomaTrajectoryScaleX"] = up["KomaTrajectoryScaleY"] = s
            end
            @info "reconSize inferida anisotrópica ($rs) → cuadrada $((m, m)) (radial, escalas homogeneizadas)"
        end
    catch
    end

    # ── Vía principal: pipeline NATIVO del simulador (Recon.jl) ────────────
    # `KomaMRI.reconstruct_with_labels` es EXACTAMENTE lo que corre el botón
    # "Reconstruct" del simulador: filtra roles por flags, detecta los ejes
    # de encoding reales desde la trayectoria, combina los perfiles
    # segmentados (SEG=:combine), normaliza la trayectoria física
    # (KomaTrajectoryScale) y reconstruye NUFFT + density weighting. La
    # matriz sale de las [DEFINITIONS] del .seq (Nx/Ny/FOV — ambos
    # generadores ya las escriben); con .seq VIEJOS sin DEF lanza
    # ArgumentError y cae al fallback de abajo. `reconSize`/`ktraj` SOLO
    # los consume el fallback.
    #
    # Half-pulse 2D: los rayos alternan kz = ±c (half-pulses ±Gz) → Koma
    # ve variación en z con Nz=1 y se niega ("Cannot determine the
    # reconstruction size"). En 2D proyección ese offset vive en la FASE
    # de la señal (se combina entre el par de rayos ±Gz), no en la
    # posición de muestreo que debe asumir la recon → reintento con z≡0:
    # la PROPIA geometría de Koma detecta que z dejó de variar y
    # re-empaqueta a 2D (incluye reorder de encodedSize/reconSize/FOV).
    # Solo cuando encodedSize[3]==1 (una adquisición 3D real, con Nz>1,
    # nunca entra aquí).
    #
    # ROUTER 19-11: la nativa SOLO para .seq con matriz DECLARADA ([DEFINITIONS]
    # Nx/Ny — motor Julia y pypulseq nuevos). Los .seq HISTÓRICOS sin DEF
    # (pypulseq) llegan con matriz INFERIDA (KomaInferredMatrix en
    # userParameters) y sus escalas de trayectoria horneadas contra esa
    # inferencia: la nativa los reconstruye mal (DC al borde, medido
    # [500,118]→cuadrada con escalas homogeneizadas y SIGUE malo). Esos van
    # DIRECTO al empaquetado custom (ktraj físico de get_kspace +
    # normalización propia) — el camino que siempre les dio buenas imágenes.
    inferred_matrix = try
        String(get(raw.params["userParameters"], "KomaInferredMatrix", ""))
    catch
        ""
    end
    if isempty(inferred_matrix)
        try
            result = try
                KomaMRI.reconstruct_with_labels(raw)
            catch e_asis
                if occursin("Cannot determine the reconstruction size",
                            sprint(showerror, e_asis)) &&
                   raw.params["encodedSize"][3] <= 1
                    raw2 = deepcopy(raw)
                    for p in raw2.profiles
                        p.traj[3, :] .= Float32(0)
                    end
                    raw2 = RawAcquisitionData(raw2.params, _flat_profiles(raw2))
                    @info "half-pulse 2D: z neutralizada + perfiles aplanados para recon nativa"
                    KomaMRI.reconstruct_with_labels(raw2)
                else
                    rethrow()
                end
            end
            e = first(result.images)
            img = abs.(Array(e.image.data))          # AxisArray 6D → Array
            @info "recon NATIVA Koma (simulador) OK: batches=$(length(result.images)) " *
                  "tamaño=$(size(img)[1:2])×$(size(img)[4])coil"
            return img[:, :, 1, 1, 1, 1]
        catch e_nat
            @warn "recon nativa Koma falló ($(sprint(showerror, e_nat)[1:min(end, 120)])); " *
                  "usando empaquetado custom (seq sin [DEFINITIONS] Nx/Ny/FOV)"
        end
    else
        @info "matriz INFERIDA del .seq ($(inferred_matrix)) — sin DEF Nx/Ny: recon por empaquetado custom"
    end

    # FIX 18-11 (C): el reconSize que Koma deduce para la UTE segmentada es
    # [26, 2, 1] (26 = muestras del run multi de meseta) — no representa la
    # matriz codificada. Si viene diminuto, default 128.
    if reconSize === nothing
        if haskey(raw.params, "reconSize") &&
           minimum(raw.params["reconSize"][1:2]) >= 64
            Nx, Ny = Int(raw.params["reconSize"][1]), Int(raw.params["reconSize"][2])
        else
            Nx = Ny = 128
        end
    else
        Nx, Ny = Int(reconSize[1]), Int(reconSize[2])
    end

    S = ComplexF32[]
    for p in raw.profiles, s in 1:length(p.data)
        push!(S, ComplexF32(p.data[s]))
    end
    nsamp = length(S)

    # ── Vía principal: NUFFT de MRIReco con la trayectoria real ────────────
    # (calibrada 18-11: pico/mean 3.87 y SIN blob central, vs adjunta 2.72
    # con punto blanco de DC por falta de compensación de densidad).
    if ktraj !== nothing && size(ktraj, 1) == nsamp
        try
            kx = Float64.(ktraj[:, 1]); ky = Float64.(ktraj[:, 2])
            C = 2 * max(maximum(abs.(kx)), maximum(abs.(ky)))
            nodes = Matrix{Float32}(vcat(reshape(kx ./ C, 1, :),
                                         reshape(ky ./ C, 1, :)))    # 2×n
            head = deepcopy(raw.profiles[1].head)
            head.sample_time_us = Float32(2e-7)
            head.trajectory_dimensions = UInt8(2)   # D del AcquisitionData
            head.discard_pre = UInt16(0)            # FIX: los discard del head
            head.discard_post = UInt16(0)           # original truncaban los
            # perfiles troceados dentro del conversor de MRIBase
            # (traj[:, discard_pre+1 : numSamp-discard_post]) → BoundsError
            for f in fieldnames(typeof(head))
                startswith(String(f), "flag_") && setproperty!(head, f, false)
            end
            # Empaquetado: PERFIL POR PERFIL cuando los perfiles originales
            # son chicos (≤65500 — caso pypulseq: ~632 perfiles de ≤500
            # muestras, como el flujo original que siempre les dio buena
            # imagen). El troceo en chunks uniformes de 65500 confundía al
            # conversor de MRIBase con el ÚLTIMO chunk chico (BoundsError
            # 2×13500 vs 65500, medido 19-11) y su adjunta de emergencia
            # pedía ~10 GB (reinicios silenciosos del contenedor).
            # Solo se trocea si algún perfil original excede el uint16.
            lens = Int[length(p.data) for p in raw.profiles]
            profiles = Profile[]
            if maximum(lens) <= 65_500
                off = 0
                for (i, n) in enumerate(lens)
                    n == 0 && continue
                    hk = deepcopy(raw.profiles[i].head)
                    hk.sample_time_us = Float32(2e-7)
                    hk.trajectory_dimensions = UInt8(2)
                    hk.discard_pre = UInt16(0)
                    hk.discard_post = UInt16(0)
                    hk.number_of_samples = UInt16(n)
                    for f in fieldnames(typeof(hk))
                        startswith(String(f), "flag_") && setproperty!(hk, f, false)
                    end
                    rng = off .+ (1:n)
                    push!(profiles, Profile(hk, nodes[:, rng], reshape(S[rng], :, 1)))
                    off += n
                end
            else
                step = 65_500
                for k0 in 1:step:nsamp
                    rng = k0:min(k0 + step - 1, nsamp)
                    hk = deepcopy(head)
                    hk.number_of_samples = UInt16(length(rng))
                    push!(profiles, Profile(hk, nodes[:, rng], reshape(S[rng], :, 1)))
                end
            end
            raw2 = RawAcquisitionData(raw.params, profiles)
            acq = AcquisitionData(raw2)
            rec = reconstruction(acq, Dict{Symbol,Any}(
                :reconSize => (Nx, Ny), :densityWeighting => true))
            img = abs.(reshape(rec.data, Nx, Ny, :)[:, :, 1])
            @info "recon NUFFT MRIReco OK ($(nsamp) muestras, $(length(profiles)) perfiles)"
            return img
        catch e_nufft
            @warn "NUFFT MRIReco falló ($(sprint(showerror, e_nufft)[1:min(end,100)])); usando adjunta"
        end
    end

    # ── Fallback de emergencia: adjunta DFT (back-projection) ─────────────
    # FIX 18-11 (D): p.traj del raw NO sirve con ADC segmentado (llega a 0
    # en perfiles de 1 muestra) — sin ktraj real la imagen sale plana.
    if ktraj !== nothing && size(ktraj, 1) == nsamp
        kx = Float64.(ktraj[:, 1]); ky = Float64.(ktraj[:, 2])
        m = max(maximum(abs.(kx)), maximum(abs.(ky)))
        kx ./= 2m; ky ./= 2m
        src = "ktraj get_kspace"
    else
        kx = Float64[]; ky = Float64[]
        for p in raw.profiles, s in 1:length(p.data)
            push!(kx, Float64(p.traj[1, s]))
            push!(ky, Float64(p.traj[2, s]))
        end
        src = "p.traj (ktraj no disponible — puede salir plana)"
        @warn "recon adjunta SIN ktraj real"
    end
    Npx = max(Nx, Ny)
    xs = collect(0.0:Npx-1) .- (Npx - 1) / 2          # píxeles centrados
    S64 = ComplexF64.(S)
    Ex = exp.(2im .* π .* reshape(kx, :, 1) .* reshape(xs, 1, :))
    Ey = exp.(2im .* π .* reshape(ky, :, 1) .* reshape(xs, 1, :))
    img = abs.(Ex' * (S64 .* Ey))                      # adjunta (matmul)
    @info "recon adjunta con $src"
    return img ./ maximum(img) .* Npx
end
end
