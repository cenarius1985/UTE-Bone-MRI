using FFTW

# ky descends to -Ny/2. Positive readouts come first. ADC samples are
# at dwell centers on the plateau, with Nx/nsample cycles per FOV.
function epi_reconstruct(raw, nx, ny, partial; iterations=24)
    lines, coils, samples, frames = size(raw)
    4 <= nx <= min(samples,512) && iseven(ny) && 2 <= ny <= 1024 ||
        error("epi_matrix")
    (partial ? ny÷2+2 <= lines < ny : lines == ny) || error("epi_lines")
    all(isfinite,raw) || error("epi_nonfinite")
    x = Float32.(0:nx-1) .- nx÷2
    k = (Float32.(0:samples-1) .+ 0.5f0 .- samples/2f0) ./ samples
    # Exact inverse along readout at the target FOV positions. No rounding
    # the possibly noninteger ADC oversampling ratio to a crop factor.
    basis = cispi.(2f0 .* k .* transpose(x)) ./ samples
    magnitude = zeros(Float32,ny,nx,frames)
    inverse(a) = fftshift(ifft(ifftshift(a,1),1),1)
    forward(a) = fftshift(fft(ifftshift(a,1),1),1)
    for frame in 1:frames, coil in 1:coils
        data = copy(@view raw[:,coil,:,frame])
        data[2:2:end,:] .= reverse(data[2:2:end,:];dims=2)
        measured = reverse(data;dims=1)*basis
        hybrid = zeros(ComplexF32,ny,nx)
        hybrid[1:lines,:] .= measured
        if partial
            # POCS: estimate phase from the symmetric central band.
            radius = lines-ny÷2-1
            window = [abs(j)<=radius ? cospi(0.5f0*j/(radius+1))^2 : 0f0
                      for j in -ny÷2:ny÷2-1]
            phase = cis.(angle.(inverse(hybrid .* window)))
            for _ in 1:iterations
                projected = phase .* real.(conj.(phase) .* inverse(hybrid))
                hybrid = forward(projected)
                hybrid[1:lines,:] .= measured
            end
        end
        magnitude[:,:,frame] .+= abs2.(inverse(hybrid))
    end
    return sqrt.(magnitude)
end
