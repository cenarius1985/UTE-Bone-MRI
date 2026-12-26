# ===== TEST UNIT del core MRIReco.jl (phantom sintético, sin .dat) =============
#
# Corre DENTRO del contenedor koma-api (la imagen no copia tests-code; se
# sube con docker cp):
#   docker cp core/api_koma/tests-code/test_mrireco.jl koma-api-diia:/tmp/
#   docker exec koma-api-diia julia --project=/app /tmp/test_mrireco.jl
#
# Qué verifica:
#   1. reconstruct_from_staging con un k-space cartesiano 2D multi-slice
#      sintético (enc2d=true) → done, shape [x, y, slices].
#   2. La energía por slice respeta la amplitud del k-space de entrada
#      (slice con más señal → más energía en la imagen).
#   3. enc2d=false (ruta 3D, un "volumen" de 4 particiones) también corre.
#
# Sin FFTW: el k-space sintético usa ruido suave con amplitudes distintas
# por slice — la propiedad amplitud→energía no depende de la transformada.

include("/app/src/mrireco.jl")
using .MRIrecoCore
using HDF5
using Random

function test_core_2d()
    N, L, S, C = 32, 32, 3, 4
    rng = MersenneTwister(7)
    ks = zeros(ComplexF32, N, L, S, C, 1, 1)  # [x, y, slices, ch, eco, rep]
    amp = [0.1, 1.0, 0.3]
    for s in 1:S, c in 1:C
        ks[:, :, s, c, 1, 1] .= (randn(rng, N, L) .+ im * randn(rng, N, L)) .* amp[s]
    end
    mktempdir() do dir
        h5open(joinpath(dir, "input.h5"), "w") do f
            f["kspace_real"] = real(ks)
            f["kspace_imag"] = imag(ks)
            attrs(f["kspace_real"])["enc2d"] = true
        end
        res = MRIrecoCore.reconstruct_from_staging(Dict{String,Any}("staging_dir" => dir))
        @assert res["done"] == true "core falló: $(get(res, "error", "?"))"
        @assert res["shape"][3] == S "shape $(res["shape"]) ≠ [x, y, $S]"
        mag = h5open(joinpath(dir, "output.h5"), "r") do f
            read(f, "magnitude")
        end
        @assert size(mag) == (N, L, S)
        @assert maximum(mag) > 0 "imagen vacía"
        e = [sum(mag[:, :, s] .^ 2) for s in 1:S]
        @assert e[2] > e[1] "el slice con 10× más señal debe tener más energía"
        println("PASS 2D multi-slice (multiCoil): shape $(size(mag)), energías ",
                round.(e ./ maximum(e); digits = 3))
    end
end

function test_core_3d()
    N, L, Z, C = 24, 24, 4, 3
    rng = MersenneTwister(11)
    ks = zeros(ComplexF32, N, L, Z, C, 1, 1)
    ks .= (randn(rng, N, L, Z, C) .+ im * randn(rng, N, L, Z, C)) .* 0.5
    mktempdir() do dir
        h5open(joinpath(dir, "input.h5"), "w") do f
            f["kspace_real"] = real(ks)
            f["kspace_imag"] = imag(ks)
            attrs(f["kspace_real"])["enc2d"] = false
        end
        res = MRIrecoCore.reconstruct_from_staging(Dict{String,Any}("staging_dir" => dir))
        @assert res["done"] == true "core 3D falló: $(get(res, "error", "?"))"
        @assert res["reco"] == "direct" "en 3D el default debe ser direct"
        @assert length(res["shape"]) == 3 && res["shape"][3] > 1
        println("PASS 3D (direct): shape $(res["shape"]) en $(res["elapsed_s"]) s")
    end
end

test_core_2d()
test_core_3d()
println("test_mrireco.jl: TODO OK")
