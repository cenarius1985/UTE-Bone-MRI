"""
Handlers de la API: orquestan el motor (Koma), el almacenamiento (Storage)
y construyen las respuestas.

FASE C: endpoint de plots de secuencia (diagrama temporal + k-space) en JSON Plotly.
FASE D: simulación ASÍNCRONA con log incremental para seguimiento casi en tiempo real.
  - POST /simulate lanza la simulación en una Task y devuelve { job_id, status:"running" }.
  - El stdout/stderr (incluida la barra de progreso de Koma) se captura a console.log,
    con flush periódico para que el polling vea el avance.
  - POST /jobs/log {job_id, offset} devuelve el trozo nuevo del log + estado.
  - Solo UNA simulación a la vez (un proceso Julia); se rechaza si hay otra en curso.
"""
module Handlers

using ..Config
using ..Storage
using ..Koma
using ..MRIrecoCore
using ..UTESeq

using JSON3, MAT, Dates
using Statistics
import PNGFiles

# Estado de simulaciones en vivo (job_id => Dict con status/logpath/result).
const LIVE = Dict{String,Dict{String,Any}}()
const RUNNING = Ref(false)
# Caché de señal cruda por job (para /reconstruct). Se pierde al reiniciar.
const RAW_CACHE = Dict{String,Any}()
# Caché de trayectoria k por muestra ADC (get_kspace(seq)[2]) del mismo job.
# FIX 18-11 (D): p.traj del raw llega a 0 en perfiles ADC de 1 muestra
# (ramp sampling) — la recon adjunta necesita esta trayectoria real.
const KTRAJ_CACHE = Dict{String,Any}()

# ── Endpoints simples ────────────────────────────────────────────────────────

health() = Dict(
    "status"        => "ok",
    "service"       => Config.SERVICE_NAME,
    "koma_version"  => Config.KOMA_VERSION,
    "gpu_available" => Koma.gpu_available(),
    "running"       => RUNNING[],
    "time"          => string(now()),
)

# Fantomas .h5 PREDEFINIDOS distribuidos con la API (en PHANTOMS_DIR, montado ro).
# A diferencia de Koma.PHANTOMS (funciones de KomaMRI), estos se leen de un archivo
# JEMRIS/Koma .h5. La clave es el `type` que envía la UI; el valor, el nombre del archivo.
const FILE_PHANTOMS = Dict{String,String}(
    "brainUTE2D" => "brain_UTE2D_T2star40us_FOV140mm.h5",
)

# Lista combinada: fantomas por función (KomaMRI) + fantomas de archivo predefinidos.
list_phantoms() = Dict(
    "phantoms" => sort(vcat(collect(keys(Koma.PHANTOMS)), collect(keys(FILE_PHANTOMS)))),
)

# ── FASE E: scanner por defecto ──────────────────────────────────────────────
scanner_default() = Koma.scanner_defaults()

# Resuelve specs de fantoma a algo que `Koma.get_phantom` entienda:
#   - type:"upload"     → path .h5 en _uploads/phantoms (subido por el usuario)
#   - type predefinido de archivo (FILE_PHANTOMS) → path .h5 en PHANTOMS_DIR
#   - cualquier otro (brain2D/brain3D/pelvis2D/path) → se pasa tal cual
function _resolve_phantomspec(spec)
    spec === nothing && return Dict("type" => "brain2D")
    t = String(get(spec, "type", ""))
    if t == "upload"
        return Dict(
            "type" => "path",
            "path" => joinpath(Config.RESULTS_DIR, "_uploads", "phantoms", String(spec["id"])),
        )
    end
    if haskey(FILE_PHANTOMS, t)
        return Dict(
            "type" => "path",
            "path" => joinpath(Config.PHANTOMS_DIR, FILE_PHANTOMS[t]),
        )
    end
    return spec
end

# ── FASE E: preview de fantoma (figura Plotly cruda) ─────────────────────────
function phantom_preview(payload)::String
    try
        payload === nothing && (payload = Dict("type" => "brain2D"))
        mapname = Symbol(String(get(payload, "map", "T1")))
        spec = _resolve_phantomspec(payload)
        fig = Koma.phantom_plot_json(spec; map = mapname)
        label = String(get(payload, "type", "brain2D"))
        return "{\"type\":$(JSON3.write(label)),\"map\":$(JSON3.write(String(mapname))),\"figure\":$fig}"
    catch e
        return "{\"error\":$(JSON3.write(sprint(showerror, e)))}"
    end
end

# ── FASE E: subida de fantoma JEMRIS .h5 ─────────────────────────────────────
function upload_phantom(files)
    (files === nothing || isempty(files)) && return Dict("error" => "no se recibió archivo")
    f = first(values(files))
    fname = String(f.name)
    endswith(lowercase(fname), ".h5") || return Dict("error" => "el fantoma debe ser formato JEMRIS .h5")
    updir = joinpath(Config.RESULTS_DIR, "_uploads", "phantoms")
    mkpath(updir)
    ts = Dates.format(now(), "yyyymmdd_HHMMSS")
    safe = replace(basename(fname), r"[^A-Za-z0-9._\-]+" => "_")
    stored = "$(ts)_$(safe)"
    open(joinpath(updir, stored), "w") do io
        write(io, f.data)
    end
    return Dict("type" => "upload", "id" => stored, "name" => fname)
end

# ── FASE E: subida de .seq ───────────────────────────────────────────────────
# Se guarda en RESULTS_DIR/_uploads (volumen rw); /secuencias es read-only.
function upload_sequence(files)
    (files === nothing || isempty(files)) && return Dict("error" => "no se recibió archivo")
    f = first(values(files))
    fname = String(f.name)
    endswith(lowercase(fname), ".seq") || return Dict("error" => "el archivo debe tener extensión .seq")
    updir = joinpath(Config.RESULTS_DIR, "_uploads")
    mkpath(updir)
    ts = Dates.format(now(), "yyyymmdd_HHMMSS")
    safe = replace(basename(fname), r"[^A-Za-z0-9._\-]+" => "_")
    stored = "$(ts)_$(safe)"
    open(joinpath(updir, stored), "w") do io
        write(io, f.data)
    end
    return Dict("source" => "upload", "path" => stored, "name" => fname)
end

# Resuelve specs de secuencia: convierte source:"upload" a un path absoluto en _uploads.
function _resolve_seqspec(spec)
    spec === nothing && return Dict("source" => "default")
    if String(get(spec, "source", "")) == "upload"
        return Dict(
            "source" => "path",
            "path" => joinpath(Config.RESULTS_DIR, "_uploads", String(spec["path"])),
        )
    end
    return spec
end

function list_sequences()
    dir = Config.SEQUENCES_DIR
    seqs = String[]
    if isdir(dir)
        for (root, _, files) in walkdir(dir)
            for f in files
                endswith(f, ".seq") && push!(seqs, relpath(joinpath(root, f), dir))
            end
        end
    end
    return Dict("base" => dir, "sequences" => sort(seqs))
end

# ── FASE C: plots de secuencia ───────────────────────────────────────────────

"""
Devuelve un STRING JSON crudo: {"sequence": "...", "seq": <figura>, "kspace": <figura>}.
Las figuras ya son JSON Plotly; se concatenan sin re-serializar (evita doble-encoding).
La ruta envía esto con Content-Type application/json.
"""
function sequence_plots(payload)::String
    try
        payload === nothing && (payload = Dict("source" => "default"))
        seqname, seq = Koma.load_sequence(_resolve_seqspec(payload), Config.SEQUENCES_DIR)
        figs = Koma.sequence_plots_json(seq)
        seqj = get(figs, "seq", "null")
        kj = get(figs, "kspace", "null")
        # Incluir los errores si los hubo: sin esto la UI no muestra nada
        # cuando una figura falla (figuras null silenciosas).
        sej = get(figs, "seq_error", "null")
        kej = get(figs, "kspace_error", "null")
        # Escapar el nombre por si trae comillas (poco probable)
        namej = JSON3.write(seqname)
        return "{\"sequence\":$namej,\"seq\":$seqj,\"kspace\":$kj," *
               "\"seq_error\":$(JSON3.write(sej)),\"kspace_error\":$(JSON3.write(kej))," *
               "\"window_s\":$(JSON3.write(get(figs, "window_s", nothing)))}"
    catch e
        return "{\"error\":$(JSON3.write(sprint(showerror, e)))}"
    end
end

# ── Helpers de salida ────────────────────────────────────────────────────────

function _to_uint8(img)
    # Ventana ROBUSTA (percentil 99,5): un único pixel caliente (p. ej. pico
    # numérico en k=0) no debe aplastar el rango dinámico y dejar la imagen
    # negra. Equivalente al windowing estándar de visualización MRI.
    # FIX 19-11 (CRÍTICO): `quantile!(vec(v), …)` re-ordenaba IN-PLACE la
    # VISTA de v (vec comparte memoria) — los píxeles de la imagen quedaban
    # MEZCLADOS en el PNG mientras el .mat (escrito antes) salía intacto:
    # correlación PNG↔mat = 0, "manchas negras" y bordes brillantes falsos
    # desde b8847d9. La versión NO mutante (quantile) ordena una copia.
    v = Float64.(collect(img))
    hi = try
        quantile(vec(v), 0.995)
    catch
        maximum(v)
    end
    hi = min(max(hi, eps()), maximum(v))
    mn = minimum(v)
    rng = hi - mn
    rng <= 0 && return zeros(UInt8, size(v))
    norm = (v .- mn) ./ rng
    return round.(UInt8, clamp.(norm, 0.0, 1.0) .* 255)
end

function _save_recon(raw, dir, recspec, ktraj = nothing)
    try
        rs = nothing
        if recspec !== nothing && haskey(recspec, "reconSize")
            v = recspec["reconSize"]
            rs = (Int(v[1]), Int(v[2]))
        end
        img = Koma.reconstruct_image(raw; reconSize = rs, ktraj = ktraj)
        matwrite(joinpath(dir, "image.mat"), Dict("image" => img))
        PNGFiles.save(joinpath(dir, "image_magnitude.png"), _to_uint8(img))
        return Dict{String,Any}(
            "done" => true,
            "files" => ["image.mat", "image_magnitude.png"],
            "reconSize" => collect(size(img)),
        )
    catch e
        return Dict{String,Any}("done" => false, "error" => sprint(showerror, e))
    end
end

# ── FASE D: simulación asíncrona ─────────────────────────────────────────────

function run_simulation(payload)
    payload === nothing && (payload = Dict{String,Any}())

    if RUNNING[]
        return Dict("error" => "Ya hay una simulación en curso. Espera a que termine.")
    end

    name = String(get(payload, "name", "koma_sim"))
    seqspec = get(payload, "sequence", Dict("source" => "default"))
    phspec = get(payload, "phantom", Dict("type" => "brain2D"))
    simspec = get(payload, "sim_params", Dict{String,Any}())
    gpuflag = Bool(get(simspec, "gpu", false)) && Koma.gpu_available()
    auto_recon = Bool(get(payload, "auto_reconstruct", true))
    recspec = get(payload, "recon", nothing)
    ptype = String(get(phspec, "type", "brain2D"))

    # Construir entradas (puede lanzar → error inmediato, sin job)
    local sys, obj, seqname, seq, dt_sim
    try
        sys = Koma.build_scanner(get(payload, "scanner", Dict{String,Any}()))
        obj = Koma.get_phantom(_resolve_phantomspec(phspec))
        seqname, seq = Koma.load_sequence(_resolve_seqspec(seqspec), Config.SEQUENCES_DIR)
    catch e
        return Dict("error" => sprint(showerror, e))
    end

    # Paso de integración ADAPTATIVO al T2 mínimo del fantoma: el default de
    # Koma (Δt máx 1 ms) es rígido-inestable con T2 ultracorto (RK explícito
    # requiere Δt ≲ T2) y genera picos numéricos en k=0 que arruinan la
    # reconstrucción. Sólo penaliza a los fantomas que lo necesitan.
    dt_sim = nothing
    t2min = try
        minimum(min.(obj.T2, replace(obj.T2s, Inf => typemax(Float64))))
    catch
        Inf
    end
    if t2min < 2e-3
        dt_sim = max(2e-6, t2min / 2)
    end

    out = Storage.new_job_dir(Config.RESULTS_DIR, name)
    job_id = "$(replace(out.date, "-" => ""))_$(out.folder)"
    logpath = joinpath(out.dir, "console.log")
    pub_dir = "/resultados/koma/$(out.date)/$(out.folder)"

    try
        mkpath(joinpath(out.dir, "inputs"))
        open(joinpath(out.dir, "inputs", "request.json"), "w") do io
            JSON3.pretty(io, payload)
        end
    catch
    end

    # Registrar como "running"
    LIVE[job_id] = Dict{String,Any}(
        "job_id" => job_id, "status" => "running", "name" => name,
        "sequence" => seqname, "phantom" => ptype, "gpu_used" => gpuflag,
        "created_at" => string(now()), "output_dir" => pub_dir,
        "logpath" => logpath, "files" => String[], "elapsed_s" => 0.0,
        "koma_version" => Config.KOMA_VERSION,
    )
    RUNNING[] = true

    # Lanzar simulación en background
    @async begin
        t0 = time()
        raw = nothing
        simerr = nothing
        done = Ref(false)
        try
            open(logpath, "w") do io
                # Flusher: vuelca el buffer cada 0.4 s para que el polling vea el avance
                flusher = @async begin
                    while !done[]
                        try; flush(io); catch; end
                        sleep(0.4)
                    end
                end
                    try
                        redirect_stdout(io) do
                            redirect_stderr(io) do
                                println("[koma-api] Simulación '$name' (gpu=$gpuflag, seq=$seqname, phantom=$ptype)")
                                if dt_sim !== nothing
                                    println("[koma-api] Δt adaptativo = $(dt_sim * 1e6) µs (T2 mínimo del fantoma = $(round(t2min * 1e6; digits=1)) µs)")
                                end
                                raw = Koma.simulate_raw(obj, seq, sys; gpu = gpuflag, dt = dt_sim)
                                println("[koma-api] Simulación finalizada OK.")
                            end
                        end
                catch e
                    simerr = sprint(showerror, e)
                    try; println(io, "[koma-api] ERROR: ", simerr); catch; end
                finally
                    done[] = true
                    try; flush(io); catch; end
                    wait(flusher)
                end
            end
        catch e
            simerr = simerr === nothing ? sprint(showerror, e) : simerr
        end
        elapsed = round(time() - t0, digits = 2)

        meta = Dict{String,Any}(
            "job_id" => job_id, "name" => name, "sequence" => seqname,
            "phantom" => ptype, "gpu_used" => gpuflag, "elapsed_s" => elapsed,
            "koma_version" => Config.KOMA_VERSION, "created_at" => string(now()),
            "output_dir" => pub_dir,
        )

        if simerr !== nothing
            meta["status"] = "failed"
            meta["error"] = simerr
            meta["files"] = String[]
        else
            RAW_CACHE[job_id] = raw
            # Trayectoria k REAL por muestra ADC (p.traj del raw no sirve con
            # ramp sampling — FIX D). Best-effort: si falla, la recon usa p.traj.
            ktraj = nothing
            try
                ktraj = Koma.adc_trajectory(seq)
            catch e
                try
                    open(logpath, "a") do f
                        println(f, "[koma-api] WARN: get_kspace falló (",
                                sprint(showerror, e)[1:min(end, 60)], ")")
                    end
                catch
                end
            end
            KTRAJ_CACHE[job_id] = ktraj
            files = String[]
            try
                sig = reduce(hcat, [p.data for p in raw.profiles])
                if get(seq.DEF,"Name","") == "epi_blipped" && haskey(seq.DEF,"AcquiredLines")
                    Koma.EPISeq.save_signal(joinpath(out.dir,"epi_signal.h5"),seq,sig)
                    push!(files,"epi_signal.h5")
                end
                matwrite(joinpath(out.dir, "signal.mat"), Dict("signal" => sig))
                push!(files, "signal.mat")
            catch err
                @warn "signal_export_failed" exception=(err,catch_backtrace())
                meta["signal_error"] = "signal_export_failed"
            end
            recon = Dict{String,Any}("done" => false)
            if auto_recon
                recon = _save_recon(raw, out.dir, recspec, ktraj)
                get(recon, "done", false) && append!(files, recon["files"])
            end
            meta["status"] = "completed"
            meta["files"] = files
            meta["recon"] = recon
        end

        Storage.write_metadata(out.dir, meta)
        LIVE[job_id] = meta
        RUNNING[] = false
    end

    return Dict(
        "job_id" => job_id, "status" => "running",
        "output_dir" => pub_dir, "name" => name,
    )
end

# ── Reconstrucción de un job existente (desde caché en memoria) ───────────────

function run_reconstruction(payload)
    payload === nothing && (payload = Dict{String,Any}())
    job_id = String(get(payload, "job_id", ""))
    isempty(job_id) && return Dict("error" => "falta 'job_id' en el body")
    haskey(RAW_CACHE, job_id) || return Dict(
        "error" => "señal cruda no disponible en memoria para '$job_id'. Re-ejecuta /simulate.")
    job = get_job(job_id)
    haskey(job, "output_dir") || return Dict("error" => "job '$job_id' no encontrado")
    parts = splitpath(String(job["output_dir"]))
    dir = joinpath(Config.RESULTS_DIR, parts[end-1], parts[end])
    mkpath(dir)
    recon = _save_recon(RAW_CACHE[job_id], dir, get(payload, "recon", nothing),
                        get(KTRAJ_CACHE, job_id, nothing))
    return Dict("job_id" => job_id, "recon" => recon)
end

# ── FASE D: log incremental ──────────────────────────────────────────────────

function _logpath_for(id::AbstractString)
    live = get(LIVE, id, nothing)
    if live !== nothing && haskey(live, "logpath")
        return String(live["logpath"])
    end
    # Derivar de disco: id = YYYYMMDD_HHMMSS_nombre
    if length(id) >= 15
        date = "$(id[1:4])-$(id[5:6])-$(id[7:8])"
        folder = id[10:end]
        return joinpath(Config.RESULTS_DIR, date, folder, "console.log")
    end
    return nothing
end

function job_log(payload)
    payload === nothing && (payload = Dict{String,Any}())
    id = String(get(payload, "job_id", ""))
    offset = Int(get(payload, "offset", 0))
    isempty(id) && return Dict("error" => "falta 'job_id'")

    live = get(LIVE, id, nothing)
    status = live !== nothing ? String(get(live, "status", "completed")) : "completed"
    logpath = _logpath_for(id)

    if logpath === nothing || !isfile(logpath)
        return Dict("offset" => offset, "chunk" => "", "status" => status,
                    "done" => status != "running")
    end

    data = read(logpath)
    total = length(data)
    off = clamp(offset, 0, total)
    chunk = off < total ? String(data[(off+1):total]) : ""
    return Dict("offset" => total, "chunk" => chunk, "status" => status,
                "done" => status != "running")
end

# ── Listado / consulta de jobs ───────────────────────────────────────────────

function _disk_jobs()
    base = Config.RESULTS_DIR
    jobs = Dict{String,Any}[]
    isdir(base) || return jobs
    for date in sort(readdir(base); rev = true)
        dpath = joinpath(base, date)
        isdir(dpath) || continue
        for folder in sort(readdir(dpath); rev = true)
            mp = joinpath(dpath, folder, "metadata.json")
            isfile(mp) || continue
            try
                push!(jobs, JSON3.read(read(mp, String), Dict{String,Any}))
            catch
            end
        end
    end
    return jobs
end

function list_jobs()
    disk = _disk_jobs()
    seen = Set(String(get(j, "job_id", "")) for j in disk)
    # Añadir jobs en vivo que aún no tienen metadata.json en disco
    extra = [v for (k, v) in LIVE if !(k in seen)]
    all = vcat(extra, disk)
    sort!(all; by = j -> String(get(j, "created_at", "")), rev = true)
    return Dict("jobs" => all)
end

function get_job(id)
    live = get(LIVE, id, nothing)
    if live !== nothing
        # No exponer logpath interno
        return Dict(k => v for (k, v) in live if k != "logpath")
    end
    for j in _disk_jobs()
        String(get(j, "job_id", "")) == id && return j
    end
    return Dict("error" => "job no encontrado", "job_id" => id)
end

# ── Core MRIReco.jl (recon cartesiana desde staging compartido) ────────────────
# Síncrono v1: corre en el ÚNICO proceso Julia (misma serialización que las
# simulaciones — un MPRAGE bloquea la cola; documentado en el runbook).
function run_mrireco(payload)
    payload === nothing && (payload = Dict{String,Any}())
    return MRIrecoCore.reconstruct_from_staging(payload)
end

# ── PRD 16: generación de la secuencia UTE-2D en Julia (motor komamri) ───────
# Síncrono: construir la secuencia y escribir el .seq tarda segundos (la
# simulación/recon siguen siendo los jobs largos). Los archivos se dejan en el
# staging compartido y el response sólo lleva el diagnóstico + la subcarpeta:
# sequence-api los mueve a resultados/secuencias/ y arma el metadata final.
function generate_ute_sequence(payload)
    payload === nothing && (payload = Dict{String,Any}())
    name = String(get(payload, "name", "ute_koma"))
    overrides = try
        get(payload, "params", Dict{String,Any}())
    catch
        Dict{String,Any}()
    end
    out = Storage.new_job_dir(Config.SEQ_STAGING_DIR, name)
    try
        meta = UTESeq.generate_ute(overrides, out.dir)
        meta["staging_subdir"] = out.folder
        meta["staging_date"] = out.date
        return meta
    catch e
        return Dict{String,Any}(
            "error" => sprint(showerror, e),
            "staging_subdir" => out.folder,
            "staging_date" => out.date,
        )
    end
end

function check_epi_sequence(payload)
    try
        seq = Koma.EPISeq.build_epi(payload; preview_limits=true)
        return Koma.EPISeq.diagnostics(seq)
    catch err
        return Dict("error"=>err isa ArgumentError ? err.msg : "epi_limits")
    end
end

function generate_epi_sequence(payload)
    payload isa AbstractDict && all(k->k in ("params","stage"), keys(payload)) ||
        return Dict("error"=>"epi_invalid_request")
    stage = get(payload,"stage",false) === true
    base = mkpath(stage ? Config.SEQ_STAGING_DIR : joinpath(Config.RESULTS_DIR, "_epi"))
    dir = mktempdir(base; prefix="epi_", cleanup=false)
    try
        meta = Koma.EPISeq.generate_epi(get(payload,"params",Dict()),dir)
        if stage
            meta["staging_subdir"] = basename(dir)
            return meta
        end
        url = "/resultados/koma/_epi/" * basename(dir) * "/"
        meta["seq_url"] = url * "epi_blipped.seq"
        meta["trajectory_url"] = url * "ktraj.h5"
        meta["metadata_url"] = url * "protocol.json"
        open(joinpath(dir,"protocol.json"),"w") do io
            JSON3.pretty(io,meta)
        end
        return meta
    catch err
        rm(dir; recursive=true, force=true)
        err isa ArgumentError && return Dict("error"=>"epi_invalid_parameter","field"=>err.msg)
        @error "epi_generation_failed" exception=(err,catch_backtrace())
        return Dict("error"=>"epi_generation_failed")
    end
end

end
