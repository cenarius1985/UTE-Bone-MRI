# ===== TEST ETAPA 2: funciones del core + SIMULACIÓN KomaMRI del .seq ========
#
# PRD 16 — etapa de testeo completa (corre en el contenedor):
#   docker cp core/api_koma/tests-code/test_uteseq_sim.jl koma-api-diia:/tmp/
#   docker exec koma-api-diia julia --project=/app /tmp/test_uteseq_sim.jl
#
# PARTE A — cada función del core, una por una (unit puro).
# PARTE B — simulación Bloch del .seq generado con el FANTOMA RÁPIDO
#           (brain_UTE2D_T2star40us_FOV140mm.h5) + reconstrucción radial NUFFT.
#
# El protocolo de simulación es CHICO a propósito (CS 20% → 64 spokes):
# la física es la misma que a Nx500 y la simulación tarda segundos.

include("/app/src/uteseq.jl")
include("/app/src/koma.jl")
using .UTESeq
using .Koma
using KomaMRI
using HDF5
using Statistics: cor, mean

passed, failed = String[], String[]
function check(name, cond, extra = "")
    if cond
        push!(passed, name)
        println("✅ $name")
    else
        push!(failed, name)
        println("❌ $name  $extra")
    end
end

Γ = UTESeq.ΓBAR

# ═══ PARTE A — UNIT POR FUNCIÓN ══════════════════════════════════════════════

# ── A1. ute_defaults ──────────────────────────────────────────────────────────
d = ute_defaults()
check("ute_defaults: 25 claves", length(d) == 25, "n=$(length(d))")
check("ute_defaults: espejo parametros.py",
      d["rf_duration"] == 0.5e-3 && d["ro_duration"] == 0.2e-3 &&
      d["rfSpoilingInc"] == 117.0 && d["max_grad"] == 18.0 &&
      d["minRF_to_ADC_time"] == 12200e-6 && d["Ndummy"] == 20.0)

# ── A2. params_efectivos ──────────────────────────────────────────────────────
p0 = UTESeq.params_efectivos(Dict{String,Any}())
check("params_efectivos: defaults sin overrides", p0 == ute_defaults())
err1 = try UTESeq.params_efectivos(Dict("fov" => 0.30)); nothing catch e; sprint(showerror, e) end
err2 = try UTESeq.params_efectivos(Dict("Nx0" => 250.0)); nothing catch e; sprint(showerror, e) end
err3 = try UTESeq.params_efectivos(Dict("time_bw_product" => 3.0)); nothing catch e; sprint(showerror, e) end
err4 = try UTESeq.params_efectivos(Dict("parametro_inventado" => 1.0)); nothing catch e; sprint(showerror, e) end
check("params_efectivos: fov fuera de rango → error con campo",
      err1 !== nothing && occursin("fov", err1))
check("params_efectivos: Nx0 no múltiplo de 100 → error",
      err2 !== nothing && occursin("múltiplo", err2))
check("params_efectivos: tbp discreto → error", err3 !== nothing && occursin("time_bw", err3))
check("params_efectivos: clave desconocida → error", err4 !== nothing && occursin("no reconocido", err4))
p1 = UTESeq.params_efectivos(Dict("Nx0" => 200.0, "alpha" => 15.0))
check("params_efectivos: override aplicado", p1["Nx0"] == 200.0 && p1["alpha"] == 15.0 &&
      p1["TR"] == d["TR"])

# ── A3. numpy_uniform (paridad MT19937) ───────────────────────────────────────
ref42 = [2.353304971691044, 5.9735141613602165, 4.599253580133889, 3.761482191925223,
         0.980294029274052, 0.9801424781769557, 0.3649500985631483, 5.442345232562516,
         3.776917009710014, 4.448951217224888]
check("numpy_uniform: idéntico a np.random (seed 42)",
      maximum(abs.(numpy_uniform(42, 0.0, 2π, 10) .- ref42)) < 1e-12)

# ── A4. sampling_times ────────────────────────────────────────────────────────
times, rn, fn = sampling_times(600e-6, 200e-6, 100)
gaps = diff(round.(Int, times ./ 1e-7))
check("sampling_times: N/rampa/meseta", length(times) == 100 && rn + fn == 100)
check("sampling_times: ticks pares ≥ 4, sin colisiones en rampa",
      all(gaps .>= 4) && all(iseven.(gaps)) &&
      all(gaps[2:rn-1] .!= gaps[1:rn-2]))
check("sampling_times: meseta uniforme",
      maximum(abs.(diff(times[rn+1:end]) .- (times[rn+2] - times[rn+1]))) < 1e-15)
# patrón t²: t_i ≈ Tr·(i/(rn−1))² con la tolerancia de cuantización COMPUESTA:
# par-ceil (+100 ns) + gap mínimo 4 ticks (+300 ns en las primeras muestras,
# ideal 1–3 ticks) + reapertura anti-colisión (+200 ns) → peor caso ~800 ns,
# concentrado al INICIO de la rampa (el patrón creciente queda intacto).
ideal = [600e-6 * (i / (rn - 1))^2 for i in 0:(rn - 1)]
check("sampling_times: fidelidad t² ≤ 800 ns (cuantización compuesta)",
      maximum(abs.(times[1:rn] .- ideal)) <= 8e-7,
      "máxΔ=$(round(maximum(abs.(times[1:rn] .- ideal)) * 1e9; digits = 1)) ns")

# ── A5. _runs ─────────────────────────────────────────────────────────────────
runs = UTESeq._runs(times)
multis = [r for r in runs if r[2] > 1]
check("_runs: cobertura total (Σlen == N)", sum(r[2] for r in runs) == 100)
check("_runs: rampa → runs unitarios", all(r[2] == 1 for r in runs[1:rn-1]))
check("_runs: meseta → 1 multi que la cubre (≥ 90%) con su Δt",
      length(multis) == 1 && multis[1][2] ≥ max(fn - 2, floor(0.9fn)) &&
      abs(multis[1][3] - (times[multis[1][1]+1] - times[multis[1][1]])) < 1e-15)

# ── A6. _single_adc ───────────────────────────────────────────────────────────
sa = UTESeq._single_adc(1.0e-6)
check("_single_adc: invariantes (delay ≥ 100 ns, natural == g_prev)",
      sa.delay ≥ 1e-7 && abs(sa.delay + sa.T - 1.0e-6) < 1e-15)
sa_min = UTESeq._single_adc(4e-7)                     # gap mínimo admisible
check("_single_adc: gap mínimo 400 ns → delay 200 ns",
      abs(sa_min.delay - 2e-7) < 1e-15 && sa_min.T == 2e-7)

# ── A7. _sinc_base ────────────────────────────────────────────────────────────
t, s, bw = UTESeq._sinc_base(30.0, 0.5e-3, 0.5, 2.0)
flip = rad2deg(2π * sum(s) * 1e-6)
check("_sinc_base: flip exacto (α=30°)", abs(flip - 30.0) < 1e-6, "flip=$flip")
check("_sinc_base: N raster 1 µs y bw = tbp/dur",
      length(t) == 500 && abs(bw - 2 / 0.5e-3) < 1.0)

# ── A8. _gz_trapezoid ─────────────────────────────────────────────────────────
A, rise, flat, fall, gzd, rfd = UTESeq._gz_trapezoid(4000.0, 0.010, 0.5e-3, 100e-6,
                                                     18e-3 * Γ, 30.0 * Γ)
check("_gz_trapezoid: A = bw/thickness", abs(A - 4000.0 / 0.010) < 1e-6)
check("_gz_trapezoid: rise por slew (ceil 10 µs)", abs(rise - 320e-6) < 1e-12)
check("_gz_trapezoid: rf_delay ≥ dead y ≥ rise+delay",
      rfd ≥ 100e-6 && rfd ≥ rise + gzd)

# ── A9. _verse_pulse ──────────────────────────────────────────────────────────
vp = UTESeq._verse_pulse(30.0, 0.5e-3, 0.010, 0.5, 2.0, 18e-3 * Γ, 30.0 * Γ, 100e-6)
flip_v = rad2deg(2π * sum(vp.rf_signal) * 1e-6)
check("_verse_pulse: flip preservado tras remape", abs(flip_v - 30.0) < 1e-4, "flip=$flip_v")
check("_verse_pulse: rf_delay en raster 1 µs (320 µs)",
      abs(vp.rf_delay - 320e-6) < 1e-12)
check("_verse_pulse: shape_dur = flat_v + fall",
      abs(vp.shape_dur - (vp.gz_flat + vp.gz_fall)) < 1e-12)

# ── A10. _readout_grad ────────────────────────────────────────────────────────
gx = UTESeq._readout_grad(18e-3 * Γ, 30.0 * Γ, 0.2e-3, 1)
check("_readout_grad: amplitud max_grad y rise por slew",
      abs(gx.A - 18e-3 * Γ) < 1e-6 && abs(gx.rise - 600e-6) < 1e-12 &&
      gx.flat == 0.2e-3 && gx.fall == gx.rise)
gx3 = UTESeq._readout_grad(18e-3 * Γ, 30.0 * Γ, 0.2e-3, 3)
check("_readout_grad: ro_spoil extiende la meseta ×3", abs(gx3.flat - 0.6e-3) < 1e-12)

# ── A11. _spoiler_grad ────────────────────────────────────────────────────────
sp = UTESeq._spoiler_grad(980e-6, gx, 320e-6, 660e-6, 8e-3, 20e-3, 18e-3 * Γ, 30.0 * Γ,
                          0.20, 1e-3, 0.3)
check("_spoiler_grad: A = frac·max_grad", abs(sp.A - 0.2 * 18e-3 * Γ) < 1e-6)
check("_spoiler_grad: dur ≤ cap y flat ≥ 0",
      sp.rise + sp.flat + sp.fall ≤ 1e-3 + 1e-12 && sp.flat ≥ 0)

# ── A12. _moment (integral del trapezoide) ────────────────────────────────────
g = (A = 1.0e6, rise = 1e-3, flat = 2e-3, fall = 1e-3)
m_rise = UTESeq._moment(0.5e-3, g)
m_flat = UTESeq._moment(2.5e-3, g)
m_tot = UTESeq._moment(10e-3, g)
check("_moment: durante rise M = A·t²/(2·Tr)",
      abs(m_rise - 1e6 * (0.5e-3)^2 / 2e-3) < 1e-6)
check("_moment: en meseta M = A·(t − Tr/2)", abs(m_flat - 1e6 * 2e-3) < 1e-6)
check("_moment: total = A·(Tf + Tf_all/2)", abs(m_tot - 1e6 * 2.5e-3) < 1e-6)

# ── A13. _linear_piece ────────────────────────────────────────────────────────
piece = UTESeq._linear_piece(g, 0.3e-3, 1.7e-3)
ΣT = sum(piece.T)
check("_linear_piece: ΣT == b1−b0 exacto (ticks)",
      abs(ΣT - 1.4e-3) < 1e-15, "ΣT=$(ΣT) vs $(1.4e-3)")
check("_linear_piece: amplitudes = GRADIENTE G(t)/Γ (no el momento)",
      abs(piece.A[1] - UTESeq._grad_value(0.3e-3, g) / Γ) < 1e-12 &&
      abs(piece.A[end] - UTESeq._grad_value(1.7e-3, g) / Γ) < 1e-12 &&
      abs(maximum(piece.A) - 1.0e6 / Γ) < 1e-9,                # meseta = A
      "Amax=$(maximum(piece.A)) vs $(1.0e6 / Γ)")
check("_linear_piece: pasos ≤ 2 µs", maximum(piece.T) <= 2e-6 + 1e-15)

# ── A14. _export_scanner + _set_def_rasters! ──────────────────────────────────
pexp = UTESeq.params_efectivos(Dict{String,Any}())
sys_exp = UTESeq._export_scanner(pexp)
L = sys_exp.limits
check("_export_scanner: rasters 100 ns y B0/B1/Gmax",
      L.ADC_Δt == 1e-7 && L.DUR_Δt == 1e-7 && L.GR_Δt == 1e-7 && L.RF_Δt == 1e-7 &&
      L.B0 == 0.55 && L.B1 == 20e-6 && abs(L.Gmax - 0.018) < 1e-12)
seqtmp = KomaMRI.Sequence()
UTESeq._set_def_rasters!(seqtmp)
check("_set_def_rasters!: las 4 DEFINITIONS a 100 ns",
      seqtmp.DEF["BlockDurationRaster"] == 1e-7 && seqtmp.DEF["GradientRasterTime"] == 1e-7 &&
      seqtmp.DEF["RadiofrequencyRasterTime"] == 1e-7 && seqtmp.DEF["AdcRasterTime"] == 1e-7)

# ── A15. _seq_filename ────────────────────────────────────────────────────────
fnm = UTESeq._seq_filename(UTESeq.params_efectivos(Dict("fov" => 0.140, "Nx0" => 100,
                                                        "alpha" => 30.0, "TR" => 20e-3,
                                                        "cs_undersampling_factor" => 0.5,
                                                        "ro_duration" => 0.2e-3)), 8000e-6)
check("_seq_filename: patrón canónico + marca KOMA",
      occursin(r"^UTE2DCS_.*_KOMA_FOV140mm_Nx100_a30deg_TR20ms_TE8000us_roDur200us_CS50pct_acc2\.0x\.seq$", fnm),
      fnm)

# ── A16. _verify_roundtrip ────────────────────────────────────────────────────
# (caso negativo: tiempos diseñados desplazados → debe FALLAR)
mktempdir() do dir
    meta = UTESeq.generate_ute(Dict{String,Any}("fov" => 0.140, "Nx0" => 100,
            "cs_undersampling_factor" => 0.2, "alpha" => 30.0, "TR" => 20e-3,
            "minRF_to_ADC_time" => 8e-3, "Ndummy" => 2), dir)
    ok, err, maxerr, n = UTESeq._verify_roundtrip(joinpath(dir, meta["seq_file"]),
                                                  [1e-3])       # diseñado absurdo
    check("_verify_roundtrip: detecta mismatch (n ≠)", ok == false && err !== nothing)
end

# ═══ PARTE B — SIMULACIÓN KomaMRI DEL .seq GENERADO ══════════════════════════
# Protocolo chico (CS 20% → 64 spokes): física idéntica, simulación de segundos.
mktempdir() do dir
    global metaB = UTESeq.generate_ute(Dict{String,Any}(
        "fov" => 0.140, "Nx0" => 100, "cs_undersampling_factor" => 0.2,
        "alpha" => 30.0, "TR" => 20e-3, "minRF_to_ADC_time" => 8e-3, "Ndummy" => 2), dir)
    global seqB_path = joinpath(dir, metaB["seq_file"])
    check("sim: .seq chico generado + round-trip OK",
          metaB["validation"]["roundtrip_ok"] == true)

    # Releer el ARCHIVO (no el objeto en memoria): lo que simularía el escáner
    seq2 = read_seq(seqB_path)
    n_muestras = sum(a.N for a in seq2.ADC if KomaMRI.is_ADC_on(a))
    check("sim: muestras releídas == esperadas",
          n_muestras == metaB["adc"]["N_total"] * metaB["spokes"]["Nr"] * 2,
          "n=$n_muestras")

    # Fantoma RÁPIDO brainUTE2D (T2* 40 µs, FOV 140 mm — coincide con fov 0.140)
    obj = Koma.get_phantom(Dict("type" => "path",
                                "path" => "/phantoms/brain_UTE2D_T2star40us_FOV140mm.h5"))
    check("sim: fantoma brainUTE2D cargado", length(obj.x) > 0,
          "voxels=$(length(obj.x))")

    sys_sim = Scanner()
    sys_sim.limits.B0 = 0.55
    sys_sim.limits.Gmax = 0.018
    sys_sim.limits.Smax = 30.0
    t0 = time()
    raw = Koma.simulate_raw(obj, seq2, sys_sim; gpu = false)
    t_sim = round(time() - t0; digits = 1)
    n_esp = Int(metaB["adc"]["N_total"]) * Int(metaB["spokes"]["Nr"]) * 2
    # Koma 0.15: un PERFIL por EVENTO ADC (1 muestra en runs unitarios, N en el
    # multi de la meseta) — el ramp sampling multiplica los perfiles
    n_prof = length(raw.profiles)
    n_eventos = count(KomaMRI.is_ADC_on, seq2.ADC)
    n_muestras_sim = sum(length(pp.data) for pp in raw.profiles)
    energia = sum(sum(abs.(pp.data)) for pp in raw.profiles)
    check("sim: perfiles == eventos ADC (ramp sampling)",
          n_prof == n_eventos, "perfiles=$n_prof eventos=$n_eventos")
    check("sim: muestras totales == esperadas", n_muestras_sim == n_esp,
          "sim=$n_muestras_sim esperadas=$n_esp")
    check("sim: señal con energía (>0)", energia > 0, "normS=$energia t=$(t_sim)s")

    # Trayectoria de Koma sobre la secuencia releída vs ktraj diseñado.
    # NOTA (hallazgo documentado): MRIReco/MRIBase `AcquisitionData(raw)`
    # revienta con Int64(NaN) al reconstruir la trayectoria desde el raw
    # cuando hay muestras con G≈0 (inicio de la rampa, k=0): su paso de
    # trayectoria divide por la amplitud del gradiente. La trayectoria EXACTA
    # viaja en ktraj.h5/npz — la reconstrucción de producción la toma de ahí.
    kx = h5open(joinpath(dir, "ktraj.h5"), "r") do h; read(h["ktraj_adc_x"]); end
    ky = h5open(joinpath(dir, "ktraj.h5"), "r") do h; read(h["ktraj_adc_y"]); end
    # |k| del ktraj diseñado: estrictamente creciente a lo largo del spoke
    # (Δk constante por construcción: muestras cuadráticas sobre rampa lineal)
    nk = sqrt.(kx .^ 2 .+ ky .^ 2)
    npp = div(length(nk), 128)
    kmat = reshape(nk[1:npp*128], npp, 128)
    mono = all(all(diff(kmat[:, c]) .> 0) for c in 1:128)
    check("sim: |k| monótono por spoke (Δk constante)", mono)

    # Reconstrucción adjunta (back-projection) desde la SEÑAL SIMULADA con la
    # trayectoria diseñada — independiente de AcquisitionData/MRIBase
    S = reduce(vcat, [vec(pp.data) for pp in raw.profiles])
    nn = min(length(S), length(kx), length(ky))
    S, kx_u, ky_u = S[1:nn], kx[1:nn], ky[1:nn]
    Npx = 80
    xs = (collect(0:Npx-1) .- (Npx - 1) / 2) ./ Npx .* 0.140   # metros (FOV)
    img = zeros(ComplexF64, Npx, Npx)
    dk2 = (1 / 0.140)^2                                        # (Δk en ciclos/m)² — ktraj está en rad/m
    for a in 1:Npx, b in 1:Npx
        acc = 0.0im
        for j in eachindex(S)
            acc += S[j] * exp(1im * (kx_u[j] * xs[a] + ky_u[j] * xs[b]))
        end
        img[a, b] = acc * dk2 / nn
    end
    imgm = abs.(img)
    e_img = sum(imgm)
    centro = mean(imgm[25:55, 25:55])
    borde = mean(imgm[vcat(1:8, 73:80), vcat(1:8, 73:80)])
    check("sim: recon back-projection con energía y sin NaN",
          e_img > 0 && !any(isnan, imgm), "E=$(round(e_img; digits=2))")
    # Coherencia física de la reconstrucción adjunta: la suma coherente de las
    # fases verdaderas concentra el pico (max/mean alto); señal incoherente
    # daría un plano ~uniforme (ratio ≈ 1, régimen de Rayleigh)
    ratio = maximum(imgm) / mean(imgm)
    check("sim: recon coherente (pico/mean > 1.5)", ratio > 1.5,
          "pico/mean=$(round(ratio; digits=2))")
    println("   [sim: phantom=$(length(obj.x)) voxels · t_sim=$(t_sim)s · img $(size(imgm)) · E=$(round(e_img; digits=2))]")
end

println("\n═══ RESUMEN: $(length(passed)) OK, $(length(failed)) FALLARON ═══")
if !isempty(failed)
    println("Fallaron: ", join(failed, ", "))
    exit(1)
end
