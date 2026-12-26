"""
Reconstrucción cartesiana (2D multi-slice, multi-stack y 3D) desde .dat Siemens.

Adaptación de SIEMENSFile con operadores en Julia/CUDA.jl.

Qué trae del reference y qué cambia:
  - construir_kspace: mapeo Partial Fourier por CenterLin, interpolación de
    líneas impares (PF 1/2), centrado del readout por CenterCol, averages
    sumados. IDÉNTICO (ports de domain/kspace.py).
  - ifftnd + rms_comb: IFFT centrada ortho sobre (línea, columna) +
    combinación RMS de bobinas. IDÉNTICO (domain/strategies.py).
  - clave_slice: agrupación por posición SlicePos + contadores (cSli, cPar)
    — lo que separa sag/cor/tra del localizer y las particiones del 3D.
    IDÉNTICO (io/twix_reader.py).
  - Mejoras conscientes sobre el reference (documentadas en cada sitio):
    DICOM con PixelSpacing/SliceThickness/MagneticFieldStrength (el
    reference no los escribía), ImagePositionPatient apilada a lo largo de
    la normal en 3D, y PNG 16-bit con cv2 (el reference usaba matplotlib
    8-bit) para mantener la convención del pipeline radial.
"""
