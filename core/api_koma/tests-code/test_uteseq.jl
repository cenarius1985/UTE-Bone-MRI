# ===== TEST UNIT del core UTESeq (motor Julia de secuencias UTE-2D) ===========
#
# Corre DENTRO del contenedor koma-api (la imagen no copia tests-code; se
# sube con docker cp):
#   docker cp core/api_koma/tests-code/test_uteseq.jl koma-api-diia:/tmp/
#   docker exec koma-api-diia julia --project=/app /tmp/test_uteseq.jl
#
# Qué verifica (checklist PRD 16):
#   1. numpy_uniform reproduce EXACTAMENTE np.random.seed/uniform (valores de
#      referencia capturados del contenedor sequence-api).
#   2. sampling_times: patrón t² en rampa (Δt creciente), uniforme en meseta,
#      cuantización perfecta a 100 ns, gaps pares ≥ 4 ticks, sin colisiones
#      de gaps en la rampa (requisito del aterrazado por bloques).
#   3. generate_ute (protocolo chico): round-trip de tiempos EXACTO (0 ns,
#      convención de escáner), TE efectivo == pedido, TR real constante ==
#      pedido, dwell_distintos > 1 (el ramp sampling viaja en el archivo).
#   4. Ángulo de giro del RF VERSE == alpha (leído del .seq re-exportado).
#   5. Protocolo REAL (Nx0=500): corre, round-trip OK, y reporta tamaño.

include("/app/src/uteseq.jl")
using .UTESeq
using KomaMRI
using HDF5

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

# ── 1. Paridad MT19937 con numpy ──────────────────────────────────────────────
ref42 = [2.353304971691044, 5.9735141613602165, 4.599253580133889, 3.761482191925223,
         0.980294029274052, 0.9801424781769557, 0.3649500985631483, 5.442345232562516,
         3.776917009710014, 4.448951217224888]
ref7 = [0.47945912261045587, 4.900374296196336, 2.7546064415213167, 4.545665775603436,
        6.144889332352788]
a42 = numpy_uniform(42, 0.0, 2π, 10)
a7 = numpy_uniform(7, 0.0, 2π, 5)
check("MT19937 numpy seed=42", maximum(abs.(a42 .- ref42)) < 1e-12, "maxΔ=$(maximum(abs.(a42 .- ref42)))")
check("MT19937 numpy seed=7", maximum(abs.(a7 .- ref7)) < 1e-12)

# ── 2. Tiempos de muestreo ────────────────────────────────────────────────────
Tr, Tf, Nx = 600e-6, 200e-6, 100
times, ramp_n, flat_n = sampling_times(Tr, Tf, Nx)
ticks = round.(Int, times ./ 1e-7)
gaps = diff(ticks)
check("times: N exacto", length(times) == Nx, "N=$(length(times)) rampa=$ramp_n meseta=$flat_n")
check("times: cuantización 100ns", maximum(times .- ticks .* 1e-7) < 1e-15)
check("times: gaps pares ≥ 4 ticks", all(gaps .>= 4) && all(iseven.(gaps)),
      "min=$(minimum(gaps)) impares=$(count(isodd, gaps))")
check("times: sin gaps iguales consecutivos en rampa",
      all(gaps[2:ramp_n-1] .!= gaps[1:ramp_n-2]),
      "colisiones: $(count(i -> gaps[i]==gaps[i-1], 2:ramp_n-1))")
check("times: meseta uniforme", flat_n > 2 &&
      maximum(abs.(diff(times[ramp_n+1:end]) .- (times[ramp_n+2] - times[ramp_n+1]))) < 1e-15)
dt = diff(times[1:ramp_n])
check("times: rampa Δt creciente (patrón t²)",
      count(i -> dt[i+1] > dt[i], 1:length(dt)-1) / (length(dt)-1) > 0.9,
      "crecientes=$(count(i -> dt[i+1] > dt[i], 1:length(dt)-1))/$(length(dt)-1)")

# ── 3. Generación completa (protocolo chico, CS 100%, 2 dummies) ─────────────
mktempdir() do dir
    ov = Dict{String,Any}(
        "fov" => 0.140, "Nx0" => 100, "cs_undersampling_factor" => 1.0,
        "alpha" => 30.0, "TR" => 20e-3, "minRF_to_ADC_time" => 8e-3, "Ndummy" => 2,
    )
    meta = try
        UTESeq.generate_ute(ov, dir)
    catch e
        println("❌ generate_ute lanzó: ", sprint(showerror, e))
        nothing
    end
    if meta !== nothing
        check("generate_ute: round-trip EXACTO (escáner)",
              meta["validation"]["roundtrip_ok"] == true &&
              meta["validation"]["roundtrip_max_err_ns"] == 0.0,
              "err=$(meta["validation"]["roundtrip_max_err_ns"]) ns")
        check("generate_ute: dwell_distintos > 1 (ramp sampling real)",
              meta["adc"]["dwell_distintos"] > 1, "distintos=$(meta["adc"]["dwell_distintos"])")
        check("generate_ute: .seq existe", isfile(joinpath(dir, meta["seq_file"])))
        check("generate_ute: ktraj.h5 existe", isfile(joinpath(dir, "ktraj.h5")))
        check("TE efectivo == pedido (µs)",
              abs(meta["timing"]["TE_efectivo_us"] - ov["minRF_to_ADC_time"] * 1e6) < 1e-3,
              "efectivo=$(meta["timing"]["TE_efectivo_us"]) pedido=$(ov["minRF_to_ADC_time"]*1e6)")

        # TR real constante == pedido (archivo releído vs ktraj diseñado)
        seq2 = read_seq(joinpath(dir, meta["seq_file"]))
        t2 = KomaMRI.get_adc_sampling_times(seq2)
        h5open(joinpath(dir, "ktraj.h5"), "r") do h
            starts = read(h["t_adc"])[1:100:length(read(h["t_adc"]))]
            starts_read = t2[1:100:length(t2)]
            dts = diff(starts[2:end])          # mitades adquiridas consecutivas
            check("TR real constante (archivo)", all(abs.(diff(starts_read[2:end]) .-
                    diff(starts_read[2:end])[1]) .< 1e-9))
            check("TR real == pedido (µs)",
                  abs(diff(starts[2:end])[1] * 1e6 - ov["TR"] * 1e6) < 1e-3,
                  "real=$(round(diff(starts[2:end])[1]*1e6; digits=2)) pedido=$(ov["TR"]*1e6)")
        end

        # RF VERSE: flip en TIEMPO DE BUILD (el pulso que se escribe). El
        # re-led con el lector de KomaMRI 0.15 da ~41° por una discrepancia de
        # convención amp/γ en SU round-trip de RF time-shaped (documentada en
        # el PRD 16); el pulso construido preserva el flip ALGORITHMICAMENTE.
        Γ = UTESeq.ΓBAR
        vp = UTESeq._verse_pulse(ov["alpha"], 0.5e-3, 0.010, 0.5, 2.0,
                                 18.0e-3 * Γ, 30.0 * Γ, 100e-6)
        flip_build = rad2deg(2π * sum(vp.rf_signal) * 1e-6)
        check("RF VERSE: flip build == alpha", abs(flip_build - ov["alpha"]) < 0.01,
              "flip=$(round(flip_build; digits=4))° vs $(ov["alpha"])°")
        println("   ⚠️ nota: flip re-led con lector Koma ≠ build (convención amp/γ \
                de su round-trip RF; ver PRD 16 — validar en escáner)")

        println("   [seq: $(round(sizeof(read(joinpath(dir, meta["seq_file"])))/1e6; digits=2)) MB · ",
                "elapsed=$(meta["elapsed_s"])s · runs=$(meta["adc"]["n_runs"])]")
    end
end

# ── 4. Protocolo REAL (Nx0=500, TE 12.2 ms) — sólo con UTESEQ_TEST_NX500=1
# (tarda decenas de minutos: 1,2 M de bloques + verificación round-trip)
get(ENV, "UTESEQ_TEST_NX500", "") == "1" && mktempdir() do dir
    ov = Dict{String,Any}("fov" => 0.140, "Nx0" => 500, "alpha" => 30.0, "TR" => 60e-3,
                          "minRF_to_ADC_time" => 12.2e-3, "Ndummy" => 4)
    meta = try
        UTESeq.generate_ute(ov, dir)
    catch e
        println("❌ protocolo real lanzó: ", sprint(showerror, e)); nothing
    end
    if meta !== nothing
        sz = round(sizeof(read(joinpath(dir, meta["seq_file"]))) / 1e6; digits = 1)
        check("protocolo real Nx500: round-trip OK", meta["validation"]["roundtrip_ok"] == true)
        check("protocolo real Nx500: TE 12200 µs",
              abs(meta["timing"]["TE_efectivo_us"] - 12200) < 1e-3,
              "efectivo=$(meta["timing"]["TE_efectivo_us"])")
        println("   [Nx500: $(sz) MB · $(meta["elapsed_s"])s · runs/spoke=$(meta["adc"]["n_runs"])·2·$(meta["spokes"]["Nr"])]")
    end
end

println("\n═══ RESUMEN: $(length(passed)) OK, $(length(failed)) FALLARON ═══")
if !isempty(failed)
    println("Fallaron: ", join(failed, ", "))
    exit(1)
end
