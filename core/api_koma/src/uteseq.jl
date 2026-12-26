"""
UTESeq — core Julia de generación de la secuencia UTE-2D radial (UTE2DCS).

Port 1:1 del pipeline científico de `core/api_generacion_ute/src/` (PyPulseq) a
KomaMRI.jl v0.15, con el objetivo que PyPulseq no puede cumplir: que los
TIEMPOS DE MUESTREO NO UNIFORMES del ramp sampling cuadrático (Δk constante,
denso al inicio de la rampa) viajen REALMENTE en el archivo .seq.

Codificación Pulseq del patrón cuadrático
-----------------------------------------
El formato Pulseq admite UN dwell uniforme por evento ADC. Los Δt del patrón
t² son todos distintos en la rampa, así que la única representación fiel es
ENCADENAR EVENTOS ADC: uno por muestra en la rampa + uno grande en la meseta
(Δt constante). Cada evento vive en su propio bloque junto al trozo de
gradiente de lectura rotado (cos φ, sin φ) que lo cubre; los bloques aterrazan
la rampa con fronteras en los tiempos de muestra (rejilla ADC de 100 ns).

Convención de tiempos: el bloque del run r empieza en `τ_r − Δt_r/2` y su
muestra k cae en `Δt_r/2 + k·Δt_r` desde el inicio del bloque (la convención
clásica de Pulseq) → el `delay` Pulseq escrito es 0. La cadena de lectura
arranca `Δt₁/2` antes del `adc_delay` para que la PRIMERA muestra caiga
EXACTAMENTE en `adc_delay` (ancla del TE). Verificado por round-trip.

Verificación: round-trip con KomaMRI (`read_seq` → `get_adc_sampling_times`)
contra los tiempos diseñados — no con pypulseq, cuyo lector 1.4.2 no acepta
las columnas extendidas de ADC que escribe KomaMRI 0.15.

Salidas (en `out_dir`):
  - `<nombre>.seq`         archivo Pulseq con ramp sampling real
  - `ktraj.h5`             trayectoria k exacta (analítica) + tiempos + ángulos
  - `generator_meta.json`  diagnóstico completo (equivale a console_log+metadata)
"""
module UTESeq

using KomaMRI
using HDF5
using JSON3
using Dates

export generate_ute, ute_defaults, numpy_uniform, sampling_times

# ── Constantes físicas y de raster (espejo de configurarSistema.py) ───────────
const ΓBAR   = 42.576e6   # γ/2π [Hz/T] (hidrógeno)
const B0     = 0.55       # T — Siemens Free.Max
const ADC_DT = 1e-7       # s — raster ADC Siemens (100 ns)
const GR_DT  = 1e-5       # s — raster de gradiente (10 µs)
const RF_DT  = 1e-6       # s — raster RF (1 µs)
const MCM_DT = 1e-5       # s — MCM(10µs, 1µs, 0.1µs) = 10 µs (calcularRasterTimeGlobal)

# ── Defaults del diseño (espejo de src/parametros.py — NO divergir) ──────────
const DEFAULTS = Dict{String,Float64}(
    "rf_duration"              => 0.5e-3,
    "ro_duration"              => 0.2e-3,
    "Ndummy"                   => 20,
    "rfSpoilingInc"            => 117.0,
    "ro_discard"               => 0,
    "ro_spoil"                 => 1,
    "random_seed"              => 42,
    "max_grad"                 => 18.0,   # mT/m
    "max_slew"                 => 30.0,   # T/m/s
    "rf_ringdown_time"         => 20e-6,
    "rf_dead_time"             => 100e-6,
    "adc_dead_time"            => 10e-6,
    "apodization"              => 0.5,
    "time_bw_product"          => 2,
    "spoil_amplitude_fraction" => 0.20,
    "spoil_duration_cap"       => 1e-3,
    "spoil_time_fraction"      => 0.3,
    # — request (SequenceRequest) —
    "fov"                     => 0.180,
    "Nx0"                     => 500,
    "oversamplingRadial"      => 1.0,
    "cs_undersampling_factor" => 1.0,
    "alpha"                   => 20.0,
    "sliceThickness"          => 10e-3,
    "TR"                      => 60e-3,
    "minRF_to_ADC_time"       => 12200e-6, # s (TE)
)

"Catálogo (clave => (min, max)) para validación en el borde — espejo de schemas."
const RANGOS = Dict{String,Tuple{Float64,Float64}}(
    "fov" => (0.140, 0.200), "Nx0" => (100, 600), "oversamplingRadial" => (0.01, 10),
    "cs_undersampling_factor" => (0.2, 1.0), "alpha" => (0.01, 90), "sliceThickness" => (1e-4, 0.1),
    "TR" => (1e-3, 10), "minRF_to_ADC_time" => (30e-6, 25e-3),
    "rf_duration" => (1e-4, 2e-3), "ro_duration" => (5e-5, 1e-3), "Ndummy" => (0, 100),
    "rfSpoilingInc" => (0, 359.9), "ro_discard" => (0, 50), "ro_spoil" => (1, 3),
    "random_seed" => (1, 99999), "max_grad" => (10, 35), "max_slew" => (10, 180),
    "rf_ringdown_time" => (5e-6, 1e-4), "rf_dead_time" => (1e-5, 5e-4),
    "adc_dead_time" => (1e-6, 5e-5), "apodization" => (0.1, 1.0),
    "spoil_amplitude_fraction" => (0.05, 0.5), "spoil_duration_cap" => (2e-4, 3e-3),
    "spoil_time_fraction" => (0.1, 0.5),
)
const TBW_OPCIONES = (1.0, 2.0, 4.0, 6.0)   # discretas, como parametros.py

ute_defaults() = copy(DEFAULTS)

"Valida y fusiona overrides sobre DEFAULTS; lanza error con campo y motivo."
function params_efectivos(overrides)
    p = copy(DEFAULTS)
    for (k, v) in pairs(overrides)
        v = Float64(v)
        haskey(DEFAULTS, k) || error("Parámetro no reconocido: $k. Disponibles: $(sort(collect(keys(DEFAULTS))))")
        if k == "time_bw_product"
            any(abs(v - o) < 1e-9 for o in TBW_OPCIONES) ||
                error("time_bw_product = $v inválido; opciones: $(collect(TBW_OPCIONES))")
        else
            lo, hi = RANGOS[k]
            (lo <= v <= hi) || error("$k = $v fuera del rango admitido [$lo, $hi] (unidades internas).")
        end
        p[k] = v
    end
    mod(Int(p["Nx0"]), 100) == 0 || error("Nx0 = $(Int(p["Nx0"])) debe ser múltiplo de 100.")
    return p
end

# ── MT19937 compatible con numpy legacy (np.random.seed / uniform) ────────────
# Misma semilla ⇒ mismo patrón de rayos que el motor PyPulseq (checklist PRD 16).
mutable struct NumpyMT
    mt::Vector{UInt32}
    mti::Int
    function NumpyMT(seed::Integer)
        mt = Vector{UInt32}(undef, 624)
        mt[1] = UInt32(seed)
        for i in 2:624
            prev = mt[i-1]
            mt[i] = 0x6c078965 * (prev ⊻ (prev >> 30)) + UInt32(i - 1)
        end
        new(mt, 625)
    end
end

function _u32!(r::NumpyMT)
    if r.mti > 624
        for i in 1:624
            y = (r.mt[i] & 0x80000000) | (r.mt[mod1(i + 1, 624)] & 0x7fffffff)
            nxt = r.mt[mod1(i + 397, 624)] ⊻ (y >> 1)
            r.mt[i] = nxt ⊻ (isodd(y) ? 0x9908b0df : 0x00000000)
        end
        r.mti = 0
    end
    r.mti += 1
    y = r.mt[r.mti]
    y ⊻= y >> 11
    y ⊻= (y << 7) & 0x9d2c5680
    y ⊻= (y << 15) & 0xefc60000
    y ⊻= y >> 18
    return y
end

"Equivalente a np.random.seed(seed); np.random.uniform(lo, hi, n)."
function numpy_uniform(seed::Integer, lo::Real, hi::Real, n::Integer)
    r = NumpyMT(seed)
    return [lo + (hi - lo) * ((Float64(_u32!(r) >> 5) * 67108864.0 + Float64(_u32!(r) >> 6)) *
                              1.0 / 9007199254740992.0) for _ in 1:n]
end

# ── Utilidades de tiempo ──────────────────────────────────────────────────────
ceil_raster(t, raster) = ceil(t / raster - 1e-9) * raster   # ceil tolerante a coma flotante
"Cuantiza al tick exacto del raster ADC: los productos punto flotante de ticks
vienen con residuos de ~1e-16 s y el ceil del export los convierte en saltos
de +100 ns; redondeando ANTES el valor ya vive en la grilla."
q_adc(t) = round(t / ADC_DT) * ADC_DT

# ── Pulso sinc + VERSE (port de crearPulsoSeleccionCorte.py + make_sinc_pulse) ─
"Sinc apodizado según make_sinc_pulse (center_pos = 1.0 como el pipeline original)."
function _sinc_base(alpha_deg, dur, apod, tbw)
    bandwidth = tbw / dur
    n = Int(round(dur / RF_DT))
    t = collect(0.0:(n - 1)) .* RF_DT               # grilla VERSE (rft_1 en el original)
    tt = t .- dur                                   # center_pos = 1.0
    x = π .* bandwidth .* tt
    w = @. 1 - apod + apod * cos(2π * tt / dur)
    s = @. w * sin(x) / x
    s[abs.(x) .< 1e-12] .= w[abs.(x) .< 1e-12]
    flip = sum(s) * RF_DT * 2π
    return t, s .* deg2rad(alpha_deg) ./ flip, bandwidth
end

"""
Gradiente de selección de corte del sinc (rama flat_area de make_trapezoid) y
delays de make_sinc_pulse → (A_Hz/m, rise, flat, fall, gz_delay, rf_delay).
"""
function _gz_trapezoid(bandwidth, slice_thickness, dur, rf_dead_time, max_grad_hz, max_slew_hz)
    A = bandwidth / slice_thickness
    rise = max(ceil_raster(abs(A) / max_slew_hz, GR_DT), GR_DT)
    gz_delay = rf_dead_time > rise ? ceil_raster(rf_dead_time - rise, GR_DT) : 0.0
    rf_delay = max(rf_dead_time, rise + gz_delay)
    return A, rise, dur, rise, gz_delay, rf_delay
end

"Nodos únicos con índices (np.unique(x, return_index=true))."
function _unique_keep(x::Vector{Float64})
    perm = sortperm(x)
    xs = x[perm]
    keep = [true; diff(xs) .!= 0]
    return xs[keep], perm[keep]
end

"Interpolación lineal acotada a los extremos (la forma del gradiente es lineal
por tramos; la señal acumulada es suave — diferencia cúbica vs Python documentada)."
function _interp_extrap(x, y, xq)
    xqc = clamp.(xq, x[1], x[end])
    idx = clamp.(searchsortedfirst.(Ref(x), xqc), 2, length(x))
    t = (xqc .- x[idx .- 1]) ./ (x[idx] .- x[idx .- 1])
    return y[idx .- 1] .* (1 .- t) .+ y[idx] .* t
end

"""
Remuestreo VERSE-like del RF sobre la rampa del gz (port de
crearPulsoSeleccionCorte). Mismo dominio kz y mismas asignaciones de duraciones.
"""
function _verse_pulse(alpha_deg, rf_dur, slice_thickness, apod, tbw, max_grad_hz, max_slew_hz,
                      rf_dead_time)
    t0, sig0, bw = _sinc_base(alpha_deg, rf_dur, apod, tbw)
    A, rise, flat0, fall, gz_delay, rf_delay0 = _gz_trapezoid(bw, slice_thickness, rf_dur,
                                                              rf_dead_time, max_grad_hz,
                                                              max_slew_hz)
    corners = cumsum([0.0, rise, flat0, fall]) .+ gz_delay
    ut, idx = _unique_keep(corners)
    shape = [0.0, 1.0, 1.0, 0.0][idx]

    gzas_0 = _interp_extrap(ut, shape, t0 .+ rf_delay0)
    stop_t = max(rf_dur + 0.5fall, 0.0)
    n1 = max(Int(floor(stop_t / RF_DT)) + 1, 1)
    rft_1 = collect(0.0:(n1 - 1)) .* RF_DT
    gzas_1 = _interp_extrap(ut, shape, rft_1 .+ rf_delay0 .+ 0.5fall)

    kzs_0 = cumsum(gzas_0) .- maximum(cumsum(gzas_0))
    kzs_1 = cumsum(gzas_1) .- maximum(cumsum(gzas_1))
    uk, uidx = _unique_keep(kzs_0)
    rfs_1 = diff(vcat(0.0, _interp_extrap(uk, cumsum(sig0)[uidx], kzs_1)))
    length(rfs_1) < n1 && (rfs_1 = vcat(rfs_1, zeros(n1 - length(rfs_1))))
    rfs_1 = rfs_1[1:n1]

    flat_v = max(ceil_raster(flat0 - 0.5fall, GR_DT), 0.0)
    return (rf_t = rft_1, rf_signal = rfs_1,
            rf_delay = round(rf_delay0 / RF_DT) * RF_DT,
            shape_dur = flat_v + fall,
            gz_A = A, gz_rise = rise, gz_flat = flat_v, gz_fall = fall, gz_delay = gz_delay,
            bandwidth = bw)
end

# ── Tiempos de muestreo cuadráticos (port de calculateSamplingTimes.py) ───────
"""
→ (times, ramp_n, flat_n): t² en rampa (Δk const), uniforme en meseta.

Cuantización DOBLE propósito (calibrada contra el export de KomaMRI 0.15):
  · ticks PARES — el layout de bloques alinea los runs en `τ − Δt/2`
    (convención half-dwell de Pulseq); con Δt impar esa frontera cae a 50 ns
    de la grilla y el export la ceil-ea (deriva de 50 ns por bloque).
  · gaps DISTINTOS donde el diseño los tiene distintos — el ceil-a-par puede
    igualar dos gaps vecinos del patrón t², lo que fusionaría dos muestras en
    un solo evento multi y rompería la geometría del aterrazado (demostrado:
    un ADC de N≥2 abarca N dwells y no aterraza gaps crecientes). Se re-abre
    el gap con +2 ticks (distorsión ≤ 200 ns, sólo donde colisiona).
"""
function sampling_times(Tr, Tf, Nx)
    (Tr + Tf) > 0 || error("Duraciones inválidas del gradiente de lectura.")
    Nx = max(Int(Nx), 2)
    ramp_n = clamp(Int(round(Nx * Tr / (Tr + Tf))), 1, Nx - 1)
    flat_n = Nx - ramp_n

    ramp = [Tr * (i / (ramp_n - 1))^2 for i in 0:(ramp_n - 1)]
    flat = flat_n > 0 ? collect(range(Tr, Tr + Tf; length = flat_n + 1))[2:end] : Float64[]
    ideal = vcat(ramp, flat) ./ ADC_DT          # ticks ideales (Float64)
    n = length(ideal)

    ticks = zeros(Int, n)
    for i in 1:n
        e = 2 * Int(ceil(ideal[i] / 2 - 1e-9))  # par, redondeo hacia arriba
        # gap mínimo 4 ticks: el layout del ADC unitario necesita g_prev ≥ 300 ns
        i > 1 && e < ticks[i-1] + 4 && (e = ticks[i-1] + 4)
        # re-abrir gaps que el ceil igualó por accidente: si el gap cuantizado
        # (muestra i−1 → i) queda IGUAL al anterior (i−2 → i−1) pero el DISEÑO
        # los tenía distintos, +2 ticks (la meseta, igual por diseño, NO se toca)
        if i > 2
            g_new = e - ticks[i-1]
            g_prev = ticks[i-1] - ticks[i-2]
            ideal_dist = abs((ideal[i] - ideal[i-1]) - (ideal[i-1] - ideal[i-2])) > 1e-9
            g_new == g_prev && ideal_dist && (e += 2)
        end
        ticks[i] = e
    end
    times = Float64.(ticks) .* ADC_DT
    ramp_end_tick = 2 * Int(ceil(Tr / ADC_DT / 2))
    ramp_n = clamp(searchsortedfirst(ticks, ramp_end_tick + 1) - 1, 0, n)
    return times, ramp_n, n - ramp_n
end

"""
Particiona tiempos en runs de Δt constante. Con el patrón t² todos los Δt son
distintos → cada muestra es un run unitario (un evento ADC por muestra: la
única representación Pulseq fiel del ramp sampling; un ADC de N≥2 abarca N
dwell y no aterraza gaps crecientes). Los multis se forman SOLO con ≥2 gaps
iguales consecutivos (la meseta) y absorben hasta el final del vector.

Dwell asociado: run unitario i → gap PREVIO g_{i−1} (geometría exacta del
aterrazado, ver `_single_adc`); multi → su Δt.
"""
function _runs(times::Vector{Float64})
    n = length(times)
    g = diff(times)
    runs = Vector{Tuple{Int,Int,Float64}}()
    i = 1
    while i <= n
        if i <= n - 2 && abs(g[i+1] - g[i]) < 1e-15
            # multi: gaps iguales g_i..g_j → muestras i..j+1
            dt = g[i]
            j = i
            while j <= n - 2 && abs(g[j+1] - dt) < 1e-15
                j += 1
            end
            push!(runs, (i, j - i + 2, dt))
            i = j + 2
        else
            push!(runs, (i, 1, i > 1 ? g[i-1] : g[1]))
            i += 1
        end
    end
    return runs
end

"""
Delay Koma (== posición de la muestra dentro del bloque, convención escáner)
y apertura T del ADC para un run unitario con gap previo `g_prev` (≥ 400 ns).

GEOMETRÍA EXACTA (demostrada y calibrada): con delay_k = g_prev − 200 ns y
T = 200 ns, el bloque del run r dura exactamente su duración natural
(delay_k + T = g_prev) y el aterrazado cierra con igualdad para gaps
crecientes cualesquiera. Restricciones: delay_p = delay_k − T/2 ≥ 0 ⟺
g_prev ≥ 300 ns; la muestra 1 usa delay_k = 100 ns (caso límite exacto).
"""
_single_adc(g_prev) = (delay = g_prev - 2ADC_DT, T = 2ADC_DT)

# ── Trapezoide de lectura y spoiler (port crearGradienteLectura/Spoiler) ──────
const ReadoutGrad = NamedTuple{(:A, :rise, :flat, :fall),Tuple{Float64,Float64,Float64,Float64}}

_readout_grad(max_grad_hz, max_slew_hz, ro_dur, ro_spoil) = ReadoutGrad((
    A = max_grad_hz,
    rise = max(ceil_raster(abs(max_grad_hz) / max_slew_hz, GR_DT), GR_DT),
    flat = ro_dur * Int(ro_spoil),
    fall = max(ceil_raster(abs(max_grad_hz) / max_slew_hz, GR_DT), GR_DT),
))

const SpoilerGrad = NamedTuple{(:A, :rise, :flat, :fall),Tuple{Float64,Float64,Float64,Float64}}

_spoiler_grad(gz_dur, gx, rf_delay, rf_shape_dur, TE, TR, max_grad_hz, max_slew_hz, frac, cap,
              tfrac) = begin
    used = gz_dur + (gx.rise + gx.flat + gx.fall) + (rf_delay + rf_shape_dur + TE)
    A = frac * max_grad_hz
    dur = min(cap, (TR - used) * tfrac)
    rise = ceil_raster(abs(A) / max_slew_hz, GR_DT)
    flat = dur - 2rise
    if flat < 0
        flat = GR_DT
        dur = 2rise + flat
    end
    SpoilerGrad((A = A, rise = rise, flat = flat, fall = rise))
end

"Momento ∫G dt [Hz·s/m] del trapezoide de lectura en t (0 = inicio del rise)."
function _moment(t, g)
    t = max(t, 0.0)
    t <= g.rise && return g.A * t^2 / (2g.rise)
    t <= g.rise + g.flat && return g.A * (t - g.rise / 2)
    t2 = t - g.rise - g.flat
    t2 >= g.fall && return g.A * (g.flat + g.fall / 2)
    return g.A * (g.flat + g.fall / 2 - (g.fall - t2)^2 / (2g.fall))
end

"""
Valor del GRADIENTE G(t) [Hz/m] del trapezoide de lectura en t (0 = rise).
Derivada por tramos del momento: lineal en la subida (A·t/Tr), constante A
en la meseta y lineal decreciente en la bajada.

⚠️ CORRECCIÓN 18-11: `_linear_piece` emitía el MOMENTO (∫G dt, la posición k)
como amplitud — el gradiente jugado crecía cuadrático hasta ~0,006 mT/m en
vez de la rampa lineal hasta max_grad·cosφ (~12 mT/m). Detectado en la etapa
de figuras: el usuario vio el readout "plano a amplitud casi nula". El error
sólo afectaba las AMPLITUDES de las piezas de lectura (Gx/Gy rotados); el
timing (round-trip 0 ns), gz, spoilers y ADC eran correctos. El ktraj.h5
analítico YA usaba el momento correcto, por lo que la trayectoria de recon
siempre fue la correcta.
"""
function _grad_value(t, g)
    t = max(t, 0.0)
    t <= g.rise && return g.A * t / g.rise
    t <= g.rise + g.flat && return g.A
    t2 = t - g.rise - g.flat
    t2 >= g.fall && return 0.0
    return g.A * (1 - t2 / g.fall)
end

"""
Trozo de gradiente [b0, b1] (relativo al inicio del rise) como TimeShapedGrad:
escalera ≤ 2 µs sobre el GRADIENTE lineal por tramos (error de momento de la
escalera < 3e-3 rad/m). Los tiempos se construyen en TICKS ENTEROS del raster
ADC: ΣT = b1−b0 queda exacto en la grilla y el quantize del export (paso
50 ns) es identidad — con floats crudos, el ceil por muestra infla el bloque
(medido: +2 µs en meseta).
"""
function _linear_piece(g, b0, b1)
    t0 = Int(round(b0 / ADC_DT))
    t1 = Int(round(b1 / ADC_DT))
    t1 <= t0 && (t1 = t0 + 1)
    n = max(Int(ceil((t1 - t0) * ADC_DT / 2e-6)), 1)
    ticks = round.(Int, range(t0, t1; length = n + 1))
    for i in 2:length(ticks)              # estrictamente creciente tras el round
        ticks[i] <= ticks[i-1] && (ticks[i] = ticks[i-1] + 1)
    end
    ts = Float64.(ticks) .* ADC_DT
    return Grad([_grad_value(t, g) / ΓBAR for t in ts], diff(ts))   # Hz/m → T/m
end

# ── Escáner de exportación (rasters de la plataforma; ADC sin dead-padding) ───
# Calibración en contenedor (cuantización de prepare_pulseq_write):
#   · quantize_adc! ajusta el DELAY del ADC a la grilla del raster RF
#   · quantize_grad! ajusta los tiempos de las piezas al raster de gradiente
#   · el DUR de bloque a BlockDurationRaster
# Con los rasters "estándar" (1/10 µs) la rampa cuadrática queda destruida al
# exportar; TODO el formato se declara a 100 ns (raster ADC Siemens), grilla
# exacta del diseño. Los rasters viajan en las [DEFINITIONS] del archivo.
# RF_ring_down/dead = 0: el TE por protocolo (≥ 30 µs tras el fin del RF) YA
# respeta el hardware y el export no debe inflar la línea de tiempo.
_export_scanner(p) = Scanner(; limits = HardwareLimits(;
    B0 = B0,
    B1 = 20e-6,               # el VERSE concentra amplitud (pico ~11 µT con α=30°):
                              # margen del cuerpo de RF del Free.Max, no el default 10 µT
    Gmax = p["max_grad"] * 1e-3,
    Smax = p["max_slew"],
    ADC_Δt = ADC_DT,
    DUR_Δt = ADC_DT,
    GR_Δt = ADC_DT,
    RF_Δt = ADC_DT,
    RF_dead_time = 0.0,
    RF_ring_down_time = 0.0,
    ADC_dead_time = 0.0,      # sin padding de dead-time en el layout de bloques
))

"Graba en seq.DEF los rasters del formato (el writer los lee de aquí cuando
no se pasa Scanner; se fijan igual en ambos por coherencia)."
function _set_def_rasters!(seq::KomaMRI.Sequence)
    seq.DEF["BlockDurationRaster"] = ADC_DT
    seq.DEF["GradientRasterTime"] = ADC_DT
    seq.DEF["RadiofrequencyRasterTime"] = ADC_DT
    seq.DEF["AdcRasterTime"] = ADC_DT
    return seq
end

"""
Geometría de reconstrucción en seq.DEF (Nx/Ny/Nz + FOV en m — convención
KomaMRI/Pulseq; el writer emite el vector space-separated y el reader lo
devuelve como Vector{Float64}). Sin estas claves el simulador infiere la
matriz desde los ADC — degenerada en la UTE segmentada ([26,2,1]) — y el
pipeline de reconstrucción NATIVO de Koma (`reconstruct_with_labels`, el
del botón Reconstruct del simulador) se niega:
"Cannot determine the reconstruction size. Add Nx/Ny/Nz to the .seq".

Ny = Nx (grid cuadrada): en radial los rayos NO son líneas de phase-encode;
la matriz declarada es la grilla de salida del NUFFT y el FOV es cuadrado.
Idéntico DEF se setea en el generador pypulseq (Python) — NO divergir.
"""
function _set_def_geometry!(seq::KomaMRI.Sequence, Nx::Int, fov::Float64)
    seq.DEF["Nx"] = Nx
    seq.DEF["Ny"] = Nx
    seq.DEF["Nz"] = 1
    seq.DEF["FOV"] = [fov, fov, 1e-3]   # m; z = slice fino
    return seq
end

# ── Generación principal ──────────────────────────────────────────────────────
"""
    generate_ute(overrides, out_dir) → Dict de diagnóstico

Construye la secuencia completa, escribe `.seq` + `ktraj.h5` + `generator_meta.json`
en `out_dir` y verifica el round-trip de tiempos contra el diseño.
"""
function generate_ute(overrides, out_dir::AbstractString)
    t0 = time()
    p = params_efectivos(overrides)
    mkpath(out_dir)
    log = String[]

    γ = 2π * ΓBAR
    max_grad_hz = p["max_grad"] * 1e-3 * ΓBAR      # Hz/m (unidades internas de Pulseq)
    max_slew_hz = p["max_slew"] * ΓBAR             # Hz/(m·s)

    # 1) Pulso RF VERSE + gz — redondeo MCM (ajustarTiemposARasterTime)
    vp = _verse_pulse(p["alpha"], p["rf_duration"], p["sliceThickness"], p["apodization"],
                      p["time_bw_product"], max_grad_hz, max_slew_hz, p["rf_dead_time"])
    rf_delay = ceil_raster(vp.rf_delay, MCM_DT)
    rf_shape_dur = ceil_raster(vp.shape_dur, MCM_DT)
    gz = (A = vp.gz_A,
          rise = ceil_raster(vp.gz_rise, MCM_DT),
          flat = ceil_raster(vp.gz_flat, MCM_DT),
          fall = ceil_raster(vp.gz_fall, MCM_DT),
          delay = ceil_raster(vp.gz_delay, MCM_DT))
    t_rf_end = rf_delay + rf_shape_dur
    push!(log, "RF VERSE: delay=$(round(rf_delay * 1e6; digits = 1))µs shape_dur=$(round(rf_shape_dur * 1e6; digits = 1))µs N=$(length(vp.rf_signal))")

    # 2) Gradiente de lectura + kmax (port calcularYVerificarKMax)
    Nx = Int(round(p["Nx0"] * p["oversamplingRadial"]))
    gx = _readout_grad(max_grad_hz, max_slew_hz, p["ro_duration"], p["ro_spoil"])
    gx = ReadoutGrad((A = gx.A, rise = ceil_raster(gx.rise, MCM_DT),
                     flat = ceil_raster(gx.flat, MCM_DT), fall = ceil_raster(gx.fall, MCM_DT)))
    t_eff = gx.flat + (gx.rise + gx.fall) / 2
    kxmax = 2π * gx.A * t_eff
    kxmax_teorico = π / (p["fov"] / Nx)
    kxmax > kxmax_teorico && push!(log, "⚠️ kmax $(round(kxmax; digits=1)) rad/m excede el teórico $(round(kxmax_teorico; digits=1))")

    # 3) TE con compensación de raster (fin de RF → primera muestra)
    adc_delay = ceil_raster(t_rf_end + p["minRF_to_ADC_time"], MCM_DT)
    te_efectivo = adc_delay - t_rf_end

    # 4) Tiempos cuadráticos + runs
    times, ramp_n, flat_n = sampling_times(gx.rise, gx.flat, Nx)
    runs = _runs(times)
    push!(log, "Muestras: N=$(length(times)) (rampa=$ramp_n, meseta=$flat_n), runs ADC=$(length(runs))")

    # 5) Spokes y ángulos (criterio Nr idéntico a ajustarParametros.py)
    Nr = Int(ceil(Int(ceil(π * Nx / 2)) * p["cs_undersampling_factor"])) * 2
    delta_theta = 2π / Nr
    random_sampling = p["cs_undersampling_factor"] != 1.0
    random_angles = random_sampling ? numpy_uniform(Int(p["random_seed"]), 0.0, 2π, Nr) : Float64[]

    # 6) Spoilers (duración total cuantizada a 100 ns: el export ceil-ea los
    #    tiempos a la grilla del raster y un flat sub-raster derivaría el TR)
    gz_dur = gz.delay + gz.rise + gz.flat + gz.fall
    sp = _spoiler_grad(gz_dur, gx, rf_delay, rf_shape_dur, p["minRF_to_ADC_time"], p["TR"],
                       max_grad_hz, max_slew_hz, p["spoil_amplitude_fraction"],
                       p["spoil_duration_cap"], p["spoil_time_fraction"])
    sp_dur = ceil_raster(sp.rise + sp.flat + sp.fall, ADC_DT)
    sp = SpoilerGrad((A = sp.A, rise = sp.rise, flat = sp_dur - 2sp.rise, fall = sp.fall))
    push!(log, "Spoiler: A=$(round(sp.A / ΓBAR * 1e3; digits = 2))mT/m dur=$(round((sp.rise + sp.flat + sp.fall) * 1e6; digits = 1))µs")

    # 7) Layout de bloques (geometría calibrada y demostrada exacta):
    #    · Bloque A dura delay_p_rf + N_rf·dwell_rf (el ADC/RF de Pulseq arrastra
    #      media muestra de delay y una completa de cola — su dur natural).
    #    · Run unitario i: dwell = gap previo g_{i−1}; delay_k = posición de la
    #      muestra en el bloque; el aterrazado cumple D_r ≥ natural+100ns SIEMPRE.
    #    · Run multi (meseta): delay_k = Δt/2, muestras en Δt/2 + k·Δt.
    #    La primera muestra cae EXACTO en adc_delay (ancla del TE).
    n_rf = length(vp.rf_signal)
    blockA_dur = (rf_delay - RF_DT / 2) + n_rf * RF_DT
    head = _single_adc(runs[1][3]).delay          # lo que el bloque 1 "se adelanta"
    bounds = Float64[]
    for (s, len, dt) in runs
        if len == 1
            dw = s > 1 ? times[s] - times[s-1] : runs[1][3]
            push!(bounds, times[s] - _single_adc(dw).delay)
        else
            push!(bounds, times[s] - dt / 2)
        end
    end
    push!(bounds, gx.rise + gx.flat + gx.fall)    # fin del fall (coords lectura)

    gap_after_rf = adc_delay - head - blockA_dur
    gap_after_rf < 0 && error("TE insuficiente para el layout del ADC (gap $(gap_after_rf*1e6) µs).")

    # ── Construcción de la secuencia ──────────────────────────────────────────
    # El relleno de TR y los tiempos absolutos del ktraj salen de un CURSOR que
    # acumula las duraciones EXACTAS de los bloques añadidos (las mismas que
    # viajan al archivo): así el TR real es constante pase lo que pase con los
    # redondeos internos de cada bloque.
    sp_dur = sp.rise + sp.flat + sp.fall
    readout_dur = bounds[end] - bounds[1]        # cadena de lectura completa
    fixed_half = blockA_dur + max(gap_after_rf, 0.0) + readout_dur + sp_dur
    tr_delay = ceil_raster(p["TR"] - fixed_half, MCM_DT)
    tr_delay < 0 && error("TR=$(p["TR"] * 1e3)ms no alcanza: la mitad-TR ya ocupa $(fixed_half * 1e3)ms. Subir TR o bajar TE.")
    half_dur = fixed_half + tr_delay

    # ── Construcción de la secuencia (vía RÁPIDA pre-asignada) ────────────────
    # El addblock! de Koma 0.15 añade cada columna de GR/RF con hcat → copia
    # completa de la matriz → O(n²) total: medido 390 s a 200k bloques ⇒ Nx500
    # (1,26 M bloques) ~5-7 HORAS. El número de bloques es determinista por
    # mitad-TR, así que se pre-asignan las matrices del tamaño EXACTO y se
    # llenan columnas sin copias (misma estructura que produce addblock!:
    # GR 3×N con Grad() en ejes ausentes, RF 1×N, ADC/DUR vectores).
    Ndummy = Int(p["Ndummy"])
    per_half = 1 + (gap_after_rf > 0 ? 1 : 0) + length(runs) + 2   # blockA + gap + runs + spoiler + delay TR
    nblk = 2 * (Nr + Ndummy) * per_half
    # OJO: tipos ABSTRACTOS (Matrix{Grad}) como la propia Sequence — si se
    # declara con el tipo concreto del vacío (Grad{Float64,Float64}), los
    # eventos con A::Vector no entran (MethodError de convert).
    seq_GR = Matrix{Grad}(undef, 3, nblk)
    seq_RF = Matrix{RF}(undef, 1, nblk)
    seq_ADC = Vector{ADC}(undef, nblk)
    fill!(seq_GR, Grad(0.0, 0.0))              # Grad/RF/ADC vacío idiomático
    fill!(seq_RF, RF(0.0, 0.0))
    fill!(seq_ADC, ADC(0, 0, 0, 0, 0))
    seq_DUR = Vector{Float64}(undef, nblk)
    seq_EXT = [Extension[] for _ in 1:nblk]
    bi = 0

    rf_phase = 0.0
    rf_inc = 0.0
    gz_sign = 1.0
    t_cursor = 0.0             # inicio absoluto de la mitad-TR en curso
    ktraj_k = Float64[]        # |k| analítico por muestra (rad/m)
    ktraj_ang = Float64[]      # φ por muestra
    ktraj_t = Float64[]        # tiempo absoluto de cada muestra
    spoke_angles = Float64[]
    te_list = Float64[]

    for i in (-Ndummy + 1):Nr
        for c in 1:2
            ϕrf = deg2rad(rf_phase)
            rf_inc = mod(rf_inc + p["rfSpoilingInc"], 360.0)
            rf_phase = mod(rf_phase + rf_inc, 360.0)
            gz_sign = -gz_sign

            phi = (random_sampling && i > 0) ? random_angles[i] : delta_theta * (i - 1)
            (i == 1 && c == 1) && push!(spoke_angles, phi)
            cosφ, sinφ = cos(phi), sin(phi)

            # Bloque A: gz (z) + RF — ambos terminan juntos (diseño half-pulse
            # VERSE). Duration con la duración NATURAL del evento RF en Pulseq
            # (media muestra de delay + N·dwell): cuantiza exacto, sin saltos.
            # Unidades Koma 0.15: gradiente en T/m y RF en T (B1).
            gz_e = Grad(gz_sign * gz.A / ΓBAR, gz.flat, gz.rise, gz.fall, gz.delay)  # (A, T, rise, fall, delay)
            rf_e = RF(vp.rf_signal ./ ΓBAR, (length(vp.rf_signal) - 1) * RF_DT, 0.0, rf_delay)
            rf_e.ϕ = ϕrf
            rf_e.use = KomaMRI.Excitation()
            bi += 1
            seq_RF[1, bi] = rf_e
            seq_GR[3, bi] = gz_e
            seq_DUR[bi] = q_adc(blockA_dur)
            push!(te_list, t_cursor + t_rf_end)

            if gap_after_rf > 0
                bi += 1
                seq_DUR[bi] = q_adc(gap_after_rf)
            end

            # Lectura aterrazada: un bloque por run con su ADC (salvo dummies).
            # bounds están en coords de lectura (inicio del rise = 0).
            for (r, (start_i, len, dt)) in enumerate(runs)
                piece = _linear_piece(gx, bounds[r], bounds[r+1])
                gx_e = Grad(piece.A .* cosφ, piece.T)
                gy_e = Grad(piece.A .* sinφ, piece.T)
                dur_r = bounds[r+1] - bounds[r]
                bi += 1
                seq_GR[1, bi] = gx_e
                seq_GR[2, bi] = gy_e
                if i > 0
                    if len == 1
                        dw = start_i > 1 ? times[start_i] - times[start_i-1] : runs[1][3]
                        sa = _single_adc(dw)
                        seq_ADC[bi] = ADC(1, q_adc(sa.T), q_adc(sa.delay), 0.0, ϕrf)
                    else
                        seq_ADC[bi] = ADC(len, q_adc((len - 1) * dt), q_adc(dt / 2), 0.0, ϕrf)
                    end
                    for k in 0:(len - 1)
                        τ = times[start_i+k]
                        push!(ktraj_k, γ * _moment(τ, gx))
                        push!(ktraj_ang, phi)
                        push!(ktraj_t, t_cursor + adc_delay + τ)
                    end
                end
                seq_DUR[bi] = q_adc(dur_r)
            end

            # Spoilers rotados (paralelos x/y, mismo bloque; Duration explícito
            # — sin él, el recompute del export infla el bloque un rise entero)
            spx = Grad(sp.A / ΓBAR * cosφ, sp.flat, sp.rise, sp.fall, 0.0)
            spy = Grad(sp.A / ΓBAR * sinφ, sp.flat, sp.rise, sp.fall, 0.0)
            bi += 1
            seq_GR[1, bi] = spx
            seq_GR[2, bi] = spy
            seq_DUR[bi] = q_adc(sp_dur)

            bi += 1                       # Delay TR (siempre, como el original)
            seq_DUR[bi] = tr_delay
            t_cursor += half_dur
        end
    end
    @assert bi == nblk "recuento de bloques: llenados $bi, esperados $nblk"
    seq = Sequence(seq_GR, seq_RF, seq_ADC, seq_DUR, seq_EXT)

    # Debug opcional (UTESEQ_DEBUG=1): volcar bounds propios y DUR pre-write
    if get(ENV, "UTESEQ_DEBUG", "") == "1"
        open(joinpath(out_dir, "debug_layout.csv"), "w") do io
            println(io, "run,start,len,dt_us,bound0_us,bound1_us,my_dur_us")
            for (r, (s, len, dt)) in enumerate(runs)
                println(io, r, ",", s, ",", len, ",", dt * 1e6, ",", bounds[r] * 1e6, ",",
                        bounds[r+1] * 1e6, ",", (bounds[r+1] - bounds[r]) * 1e6)
            end
            println(io, "block,dur_us")
            for (bi, dv) in enumerate(seq.DUR)
                println(io, "D,", bi, ",", dv * 1e6)
            end
        end
    end

    # ── Export Pulseq + round-trip ────────────────────────────────────────────
    # check_hw_limits=false: el check de Koma exige N PAR de muestras por evento
    # ADC (convención de pares de Siemens). El ramp sampling cuadrático REQUIERE
    # eventos de 1 muestra (con N=2 el evento abarca 2 dwells y es geométrica-
    # mente imposible aterrazar gaps consecutivos distintos). Los límites reales
    # de gradiente/slew se validan aparte (por construcción y asertados abajo).
    # RIESGO documentado en el PRD: el intérprete Siemens puede rechazar ADCs de
    # N impar — a validar en escáner por el físico; la simulación Koma es exacta.
    @assert abs(gx.A) <= max_grad_hz * (1 + 1e-9) "gradiente de lectura excede max_grad"
    @assert abs(sp.A) <= max_grad_hz * (1 + 1e-9) "spoiler excede max_grad"
    @assert abs(gz.A) <= max_grad_hz * (1 + 1e-9) "gz excede max_grad"
    @assert abs(gx.A) / gx.rise <= max_slew_hz * (1 + 1e-9) "slew de lectura excede max_slew"
    @assert abs(sp.A) / sp.rise <= max_slew_hz * (1 + 1e-9) "slew del spoiler excede max_slew"
    seq_name = _seq_filename(p, te_efectivo)
    seq_path = joinpath(out_dir, seq_name)
    _set_def_rasters!(seq)
    _set_def_geometry!(seq, Int(round(p["Nx0"] * p["oversamplingRadial"])), Float64(p["fov"]))
    write_seq(seq, seq_path; sys = _export_scanner(p), check_timing = false,
              check_hw_limits = false, verbose = false)

    rt_ok, rt_err, rt_maxerr, rt_n = _verify_roundtrip(seq_path, ktraj_t)
    push!(log, "Round-trip: $(rt_ok ? "OK" : "FALLÓ") (N=$rt_n, máx |Δt| = $(round(rt_maxerr * 1e9; digits = 3)) ns)")

    # ── ktraj.h5 ──────────────────────────────────────────────────────────────
    kx = ktraj_k .* cos.(ktraj_ang)
    ky = ktraj_k .* sin.(ktraj_ang)
    h5path = joinpath(out_dir, "ktraj.h5")
    h5open(h5path, "w") do h
        h["ktraj_adc_x"] = kx
        h["ktraj_adc_y"] = ky
        h["ktraj_adc_abs"] = ktraj_k
        h["t_adc"] = ktraj_t
        h["spoke_angles"] = spoke_angles
        h["sampling_times"] = times
        h["t_excitation"] = te_list
        attrs(h)["units"] = "rad/m"
        attrs(h)["note"] = "trayectoria analítica de la forma de onda exportada"
    end

    # ── generator_meta.json ───────────────────────────────────────────────────
    dwells = [r[3] for r in runs]
    meta = Dict{String,Any}(
        "motor" => "komamri",
        "koma_version" => "0.15",
        "generated_at" => string(now()),
        "sequence_type" => "UTE-2D rampSampled RadialOut (Julia/KomaMRI)",
        "seq_file" => seq_name,
        "params" => p,
        "timing" => Dict(
            "TE_efectivo_us" => round(te_efectivo * 1e6; digits = 3),
            "TR_us" => round(p["TR"] * 1e6; digits = 1),
            "TR_relleno_us" => round(tr_delay * 1e6; digits = 1),
            "adc_delay_us" => round(adc_delay * 1e6; digits = 3),
            "rf_end_us" => round(t_rf_end * 1e6; digits = 3),
        ),
        "adc" => Dict(
            "N_total" => length(times),
            "ramp_samples" => ramp_n,
            "flat_samples" => flat_n,
            "n_runs" => length(runs),
            "dwell_min_ns" => round(minimum(dwells) * 1e9; digits = 3),
            "dwell_max_ns" => round(maximum(dwells) * 1e9; digits = 3),
            "dwell_distintos" => length(unique(round.(dwells; digits = 12))),
        ),
        "kmax" => Dict("calculado_rad_m" => round(kxmax; digits = 2),
                       "teorico_rad_m" => round(kxmax_teorico; digits = 2)),
        "spokes" => Dict("Nr" => Nr, "delta_theta_rad" => round(delta_theta; digits = 8),
                         "random" => random_sampling, "seed" => Int(p["random_seed"])),
        "validation" => Dict("roundtrip_ok" => rt_ok,
                             "roundtrip_max_err_ns" => rt_maxerr === Inf ? nothing : round(rt_maxerr * 1e9; digits = 3),
                             "roundtrip_error" => rt_err),
        "console_log" => join(log, "\n"),
        "elapsed_s" => round(time() - t0; digits = 2),
    )
    open(joinpath(out_dir, "generator_meta.json"), "w") do io
        JSON3.pretty(io, meta)
    end
    return meta
end

"Nombre canónico UTE2DCS (patrón de guardarSecuencia.py + marca de motor KOMA)."
function _seq_filename(p, te)
    ts = Dates.format(now(), "yyyy-mm-dd_HH-MM-SS")
    cs = Int(round(p["cs_undersampling_factor"] * 100))
    acc = round(1 / p["cs_undersampling_factor"]; digits = 1)
    return "UTE2DCS_$(ts)_KOMA_FOV$(Int(round(p["fov"] * 1e3)))mm_Nx$(Int(p["Nx0"]))_" *
           "a$(Int(round(p["alpha"])))deg_TR$(Int(round(p["TR"] * 1e3)))ms_" *
           "TE$(Int(round(te * 1e6)))us_roDur$(Int(round(p["ro_duration"] * 1e6)))us_" *
           "CS$(cs)pct_acc$(acc)x.seq"
end

"""
Round-trip vs el diseño, en la CONVENCIÓN DEL ESCÁNER (Pulseq): muestra k en
`delay_pulseq + (k+½)·dwell`. El lector de Koma coincide con ella en N≥2 pero
para N=1 devuelve `delay_pulseq + dwell` (+½ dwell): se corrige aquí. Es la
convención bajo la que Siemens dispara el ADC, que es la que debe coincidir.
"""
function _verify_roundtrip(seq_path, designed_t)
    try
        seq2 = read_seq(seq_path)
        t0 = KomaMRI.get_block_start_times(seq2)
        t2 = Float64[]
        for (i, adc) in enumerate(seq2.ADC)
            KomaMRI.is_ADC_on(adc) || continue
            if adc.N == 1
                push!(t2, t0[i] + adc.delay)                 # delay = 1ª muestra (Pulseq)
            else
                append!(t2, [t0[i] + adc.delay + k * adc.T / (adc.N - 1)
                             for k in 0:(adc.N - 1)])
            end
        end
        length(t2) != length(designed_t) &&
            error("número de muestras distinto: $(length(t2)) vs $(length(designed_t))")
        err = maximum(abs.(t2 .- designed_t))
        return (err <= 1e-9, nothing, err, length(t2))
    catch e
        return (false, sprint(showerror, e), Inf, 0)
    end
end

end
