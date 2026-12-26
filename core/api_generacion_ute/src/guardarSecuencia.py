import os
from datetime import datetime
from pypulseq.Sequence.sequence import Sequence
from pypulseq.convert import convert

def guardarSecuencia(seq, fov, Nx, alpha, TR, minRF_to_ADC_time,
                     ro_duration, sys, sliceThickness, cs_undersampling_factor=1.0):
    """
    Exporta una secuencia UTE‑2D y la guarda con un nombre único que codifica
    los parámetros principales, el factor de Compressed Sensing y la fecha‑hora.
    """

    # ─── Definiciones de cabecera ───────────────────────────────────────
    seq.set_definition('FOV', [fov, fov, sliceThickness])  # [m]
    # Matriz de reconstrucción (convención KomaMRI/Pulseq): sin Nx/Ny/Nz el
    # pipeline de recon NATIVO de Koma (reconstruct_with_labels, el del botón
    # Reconstruct del simulador) infiere la matriz desde los ADC y puede
    # salir degenerada ("Cannot determine the reconstruction size. Add
    # Nx/Ny/Nz..."). Grid cuadrada en radial: los rayos NO son líneas de
    # phase-encode; Nx = muestras del readout. Idéntico DEF en el generador
    # Julia (uteseq.jl _set_def_geometry!) — NO divergir.
    seq.set_definition('Nx', int(Nx))
    seq.set_definition('Ny', int(Nx))
    seq.set_definition('Nz', 1)
    seq.set_definition('systemVendor', 'Siemens')
    seq.set_definition('systemFieldStrength', 0.55)        # [T]
    seq.set_definition('pulseSequenceType', 'UTE2D rampSampled with Compressed Sensing')
    seq.set_definition('flipAngle', alpha)                 # [deg]
    seq.set_definition('TR', TR)                           # [s]
    seq.set_definition('TE', minRF_to_ADC_time)            # [s]
    seq.set_definition('readoutDuration', ro_duration)     # [s]
    seq.set_definition('numberOfSlices', 1)
    # Parámetros de Compressed Sensing
    seq.set_definition('CS_undersamplingFactor', cs_undersampling_factor)
    seq.set_definition('CS_acceleration', 1/cs_undersampling_factor)
    seq.set_definition('readoutDuration', ro_duration)     # [s]
    seq.set_definition('numberOfSlices', 1)

    # ─── Información de límites del sistema (log) ───────────────────────
    grad_mT_per_m = convert(from_value=sys.max_grad, from_unit='Hz/m', to_unit='mT/m')
    slew_T_per_m_per_s = convert(from_value=sys.max_slew, from_unit='Hz/m/s', to_unit='T/m/s')

    print(f'Gradiente max.: {sys.max_grad:.2f} Hz/m  ({grad_mT_per_m:.2f} mT/m)')
    print(f'Slew rate max.: {sys.max_slew:.2f} Hz/m/s  ({slew_T_per_m_per_s:.2f} T/m/s)')

    # ─── Preparar carpeta de salida ─────────────────────────────────────
    output_folder = os.path.join(os.getcwd(), 'Secuencias')
    os.makedirs(output_folder, exist_ok=True)

    # ─── Sello de tiempo y nombre de archivo ────────────────────────────
    ts = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')

    # Incluir información de Compressed Sensing en el nombre del archivo
    cs_percentage = int(round(cs_undersampling_factor * 100))
    acceleration_factor = round(1/cs_undersampling_factor, 1)
    
    file_name = f"UTE2DCS_{ts}_FOV{int(round(fov*1e3))}mm_Nx{Nx}_" \
                f"a{int(round(alpha))}deg_TR{int(round(TR*1e3))}ms_" \
                f"TE{int(round(minRF_to_ADC_time*1e6))}us_" \
                f"roDur{int(round(ro_duration*1e6))}us_" \
                f"CS{cs_percentage}pct_acc{acceleration_factor}x.seq"

    full_file_path = os.path.join(output_folder, file_name)

    # ─── Etiqueta Name interna (opcional, útil en scanners) ─────────────
    seq.set_definition('Name', file_name.replace('.seq', ''))

    # ─── Guardar y verificar ────────────────────────────────────────────
    seq.write(full_file_path)

    # Lectura rápida de control
    verify_ok = True
    verify_error = None
    try:
        seq_verify = Sequence()
        seq_verify.read(full_file_path)
        print(f'✅  Secuencia guardada como {full_file_path}')
    except Exception as e:
        verify_ok = False
        verify_error = str(e)
        print(f'❌  No se pudo verificar el archivo: {e}')

    return {
        'grad_mT_per_m': round(grad_mT_per_m, 2),
        'slew_T_per_m_per_s': round(slew_T_per_m_per_s, 2),
        'grad_Hz_per_m': round(sys.max_grad, 2),
        'slew_Hz_per_m_per_s': round(sys.max_slew, 2),
        'file_path': full_file_path,
        'verify_ok': verify_ok,
        'verify_error': verify_error,
    }
