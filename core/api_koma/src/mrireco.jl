"""
Core de reconstrucción MRI con **MRIReco.jl**, conviviendo con KomaMRI en el
mismo contenedor/proceso Julia.

MRIReco 0.9 ya vive en el entorno (dependencia transitiva de KomaMRI 0.10);
este core lo promueve a dependencia DIRECTA con su propia ruta, para
reconstruir k-spaces cartesianos Siemens que el reconstruction-api le pasa
por un volumen compartido (PRD 00-arquitectura/08, vault MRI-US-DATACEF).

Flujo (Python orquesta, Julia computa):
    reconstruction-api parsea el .dat (twixtools) → escribe
    /mrireco_staging/<dir>/input.h5 (kspace_real/kspace_imag + attr enc2d)
    → POST /mrireco/reconstruct → acá se reconstruye con MRIReco →
    output.h5 (dataset "magnitude") → Python lo archiva como algoritmo
    `mrireco` con la misma estructura de salida que fft/sense.

Convención del staging (la de MRIBase.AcquisitionData):
    float32[x, y, z|slices, canales, ecos, reps]  (ecos=reps=1 acá)
    attr "enc2d" en kspace_real: true  → 3ª dim son SLICES 2D (localizer
        multi-stack; trayectoria 2D por slice)
        false → codificación 3D (MPRAGE; trayectoria 3D → la IFFT de
        MRIReco incluye kz: reconstrucción matemáticamente completa)

Partial Fourier: ZERO-FILL deliberado. El constructor conveniencia
`AcquisitionData(k6)` deriva subsampleIndices de las entradas no-cero, pero
la ruta subsampled de "direct" está rota en MRIReco 0.9.2 para 2D
multi-slice (`opRestriction` sin método) — se construye el AcquisitionData
MANUALMENTE con el k-space completo (las líneas ausentes viajan como ceros,
igual que en el algoritmo fft del servicio Python).
"""
module MRIrecoCore

using HDF5
using MRIReco

"""AcquisitionData cartesiano construido a mano (ver docstring del módulo).

Espeja los pasos internos del constructor `AcquisitionData(k6; enc2D)` de
MRIBase pero SIN detectar subsampling: kdata completo → Partial Fourier =
zero-fill (consistente con el baseline `fft` del servicio).
"""
function _acquisition_cartesiana(k6::Array{ComplexF32,6}, enc2d::Bool)
    sx, sy, sz, nch = size(k6)[1:4]
    T = Float32
    if enc2d || sz == 1
        tr = MRIBase.CartesianTrajectory(T, sy, sx; TE = T(0), AQ = T(0))
        kdata = Array{Matrix{ComplexF32},3}(undef, 1, sz, 1)
        for s in 1:sz
            kdata[1, s, 1] = reshape(k6[:, :, s, :, 1, 1], :, nch)
        end
        acq = AcquisitionData([tr], kdata; encodingSize = (0, 0))
        acq.encodingSize = (sx, sy)
        return acq
    else
        tr = MRIBase.CartesianTrajectory3D(T, sy, sx, numSlices = sz;
                                           TE = T(0), AQ = T(0))
        kdata = Array{Matrix{ComplexF32},3}(undef, 1, 1, 1)
        kdata[1, 1, 1] = reshape(k6, :, nch)
        acq = AcquisitionData([tr], kdata; encodingSize = (0, 0, 0))
        acq.encodingSize = (sx, sy, sz)
        return acq
    end
end

"Reconstruye desde el staging HDF5. Handler de POST /mrireco/reconstruct."
function reconstruct_from_staging(payload)::Dict{String,Any}
    dir = String(get(payload, "staging_dir", ""))
    isempty(dir) && return Dict{String,Any}("done" => false,
        "error" => "falta 'staging_dir' en el body")
    input = joinpath(dir, "input.h5")
    isfile(input) || return Dict{String,Any}("done" => false,
        "error" => "no existe $input (¿volumen compartido montado?)")
    reco = String(get(payload, "reco", ""))

    t0 = time()
    try
        local real_part, imag_part, enc2d
        h5open(input, "r") do f
            # El k-space viaja como REAL/IMAG float32 separados (el tipo
            # complejo de HDF5 no es portable entre HDF5.jl y h5py).
            real_part = read(f, "kspace_real")
            imag_part = read(f, "kspace_imag")
            enc2d = Bool(attrs(f["kspace_real"])["enc2d"])
        end
        kspace = ComplexF32.(real_part, imag_part)
        k6 = convert(Array{ComplexF32,6}, kspace)
        acq = _acquisition_cartesiana(k6, enc2d)

        # Reco por defecto: "direct" (IFFT + imágenes por bobina), el mismo
        # default de KomaMRI — multiCoil requiere sense maps explícitas.
        isempty(reco) && (reco = "direct")
        recParams = Dict{Symbol,Any}(:reco => reco, :verbose => false)
        rec = reconstruction(acq, recParams)

        # "direct" devuelve las imágenes POR BOBINA concatenadas en la 3ª
        # dim: [x, y, slices*coils]. Se combinan por SoS (sqrt de la suma
        # de cuadrados) → magnitud [x, y, slices] (igual convención que el
        # algoritmo fft del servicio Python).
        n_sl = size(k6, 3)
        n_ch = size(k6, 4)
        vol = reshape(rec, size(rec, 1), size(rec, 2), n_sl, n_ch)
        mag3 = convert(Array{Float32,3},
                       dropdims(sqrt.(sum(abs.(vol) .^ 2; dims = 4)); dims = 4))

        h5open(joinpath(dir, "output.h5"), "w") do f
            f["magnitude"] = mag3
            attrs(f["magnitude"])["shape"] = collect(size(mag3))
            attrs(f["magnitude"])["reco"] = reco
            attrs(f["magnitude"])["enc2d"] = enc2d
            attrs(f["magnitude"])["combinacion"] = "SoS"
        end

        return Dict{String,Any}(
            "done" => true,
            "reco" => reco,
            "shape" => collect(size(mag3)),
            "elapsed_s" => round(time() - t0, digits = 2),
        )
    catch e
        return Dict{String,Any}("done" => false,
            "error" => sprint(showerror, e))
    end
end

end # module
