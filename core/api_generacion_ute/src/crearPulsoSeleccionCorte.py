import numpy as np
from scipy.interpolate import interp1d
from pypulseq.make_sinc_pulse import make_sinc_pulse
from visualizar_espectro_rf import visualizar_espectro_rf
# from pypulseq import Opts # Para pruebas si es necesario

def crearPulsoSeleccionCorte(alpha_deg, rf_duration_param, slice_thickness_param, sys_obj,
                             apodization=0.5, time_bw_product=2):
    """
    Crea el pulso de selección de corte de alpha grados y su gradiente
    con remuestreo del pulso RF a la rampa (VERSE-like), replicando
    la lógica de asignación de duraciones de MATLAB.

    Entradas:
        alpha_deg (float): Ángulo de flip en grados.
        rf_duration_param (float): Duración nominal del pulso RF Sinc original (segundos).
        slice_thickness_param (float): Grosor de corte (metros).
        sys_obj (SystemEvents): Objeto de sistema PyPulseq.
        apodization (float): Ventana del sinc (grupo C, src/parametros.py).
        time_bw_product (int): Producto tiempo-banda del RF (grupo C).

    Salidas:
        rf (Pulse): Objeto RF modificado.
        gz (Gradient): Objeto gradiente Gz modificado.
    """

    # ==============================
    # Creación del pulso sinc y gradiente originales
    # ==============================
    rf, gz, _ = make_sinc_pulse(
        flip_angle=np.deg2rad(alpha_deg),
        duration=rf_duration_param,
        slice_thickness=slice_thickness_param,
        apodization=apodization,
        time_bw_product=time_bw_product,
        center_pos=1.0,  # Como en tu código original
        system=sys_obj,
        return_gz=True
    )

    # Guardar valores originales que se usan para recalcular o como base
    original_gz_rise_time = gz.rise_time
    original_gz_flat_time_from_makesinc = gz.flat_time # Este es el flat_time del Gz que acompaña al Sinc
    original_gz_fall_time = gz.fall_time
    original_gz_delay = gz.delay # Delay del Gz original

    original_rf_t = rf.t.copy() # rf.t del Sinc original
    original_rf_signal = rf.signal.copy() # rf.signal del Sinc original
    original_rf_delay = rf.delay # rf.delay del Sinc original (usualmente == gz.rise_time)

    # ==============================
    # Remuestreo del pulso de RF a la rampa (VERSE-like)
    # ==============================
    gza_shape = np.array([0, 1, 1, 0]) # Forma normalizada del gradiente trapezoidal
    # Tiempos de esquina del gradiente original que acompaña al Sinc
    gzt_corners = np.cumsum([0, original_gz_rise_time, original_gz_flat_time_from_makesinc, original_gz_fall_time])

    # Interpolar la forma del gradiente original (gza_shape) en los puntos de tiempo absolutos
    # (gzt_corners + original_gz_delay)
    # Asegurar puntos únicos para interp1d
    abs_gzt_corners_unique, unique_indices = np.unique(gzt_corners + original_gz_delay, return_index=True)
    
    if len(abs_gzt_corners_unique) < 2: # Necesita al menos 2 puntos para interpolar
        if len(abs_gzt_corners_unique) == 1: # Interpolar como constante
            interp_func_gza = lambda x_new: np.full_like(x_new, gza_shape[unique_indices[0]], dtype=float)
        else: # No se puede interpolar, podría ser mejor un error o una forma por defecto
            interp_func_gza = lambda x_new: np.zeros_like(x_new, dtype=float)
    else:
        interp_func_gza = interp1d(
            abs_gzt_corners_unique, 
            gza_shape[unique_indices], 
            kind='cubic', # 'spline' en MATLAB es a menudo cúbico
            fill_value='extrapolate'
        )
    
    # gzas_0: Forma del gradiente muestreada en los tiempos del RF Sinc original
    gzas_0 = interp_func_gza(original_rf_t + original_rf_delay)
    gzas_0[~np.isfinite(gzas_0)] = 0

    # rft_1: Nuevo vector de tiempo para el RF remuestreado.
    stop_time_rft_1 = rf_duration_param + 0.5 * original_gz_fall_time
    if stop_time_rft_1 < 0: stop_time_rft_1 = 0
    
    if sys_obj.rf_raster_time <= 1e-9: 
        num_points_rft_1 = 1 if stop_time_rft_1 >= -1e-9 else 0
    else:
        num_points_rft_1 = int(np.floor(stop_time_rft_1 / sys_obj.rf_raster_time)) + 1

    if num_points_rft_1 <= 0: num_points_rft_1 = 1
    
    rft_1 = np.linspace(0, (num_points_rft_1 - 1) * sys_obj.rf_raster_time, num_points_rft_1)
    if len(rft_1) == 0 and num_points_rft_1 == 1 and stop_time_rft_1 < sys_obj.rf_raster_time : 
        rft_1 = np.array([0.0])

    # gzas_1: Forma del gradiente muestreada en los nuevos tiempos (rft_1) con el offset VERSE
    gzas_1 = interp_func_gza(rft_1 + original_rf_delay + original_gz_fall_time * 0.5)
    gzas_1[~np.isfinite(gzas_1)] = 0

    kzs_0 = np.cumsum(gzas_0) - np.max(np.cumsum(gzas_0))
    kzs_1 = np.cumsum(gzas_1) - np.max(np.cumsum(gzas_1))

    unique_kzs_0, unique_kzs_indices = np.unique(kzs_0, return_index=True)
    cumulative_original_rf_sig = np.cumsum(original_rf_signal)
    
    if len(unique_kzs_0) < 2:
        if len(unique_kzs_0) == 1:
            interp_func_rf_signal = lambda k_new: np.full_like(k_new, cumulative_original_rf_sig[unique_kzs_indices[0]], dtype=float)
        else: 
            interp_func_rf_signal = lambda k_new: np.zeros_like(k_new, dtype=float)
    else:
        interp_func_rf_signal = interp1d(
            unique_kzs_0,
            cumulative_original_rf_sig[unique_kzs_indices],
            kind='cubic', 
            fill_value='extrapolate'
        )
    
    rfs_1_interpolated_cumulative = interp_func_rf_signal(kzs_1)
    rfs_1 = np.diff(np.insert(rfs_1_interpolated_cumulative, 0, 0.0))

    if len(rfs_1) != len(rft_1):
        if len(rfs_1) < len(rft_1):
            rfs_1 = np.pad(rfs_1, (0, len(rft_1) - len(rfs_1)), 'constant', constant_values=(0.0,))
        else:
            rfs_1 = rfs_1[:len(rft_1)]
    
    # ==============================
    # Actualización de los parámetros del pulso RF y gradiente
    # (siguiendo la estructura del snippet del usuario)
    # ==============================
    rf.t = rft_1

    # Primera asignación a rf.shape_dur (como en el snippet del usuario)
    rf.shape_dur = len(rfs_1) * sys_obj.rf_raster_time

    # Modificar gz.flat_time
    # Se usa original_gz_flat_time_from_makesinc y original_gz_fall_time para el cálculo
    # para asegurar que se usan los valores de make_sinc_pulse antes de cualquier modificación.
    gz_flat_time_calculado = np.ceil(
        (original_gz_flat_time_from_makesinc - original_gz_fall_time * 0.5) / sys_obj.grad_raster_time
    ) * sys_obj.grad_raster_time
    if gz_flat_time_calculado < 0:
        gz_flat_time_calculado = 0
    gz.flat_time = gz_flat_time_calculado # Actualizar el flat_time del objeto Gz

    # Segunda asignación a rf.shape_dur (como en el snippet del usuario)
    # Se usa el gz.flat_time recién modificado y el original_gz_fall_time.
    rf.shape_dur = gz.flat_time + original_gz_fall_time

    # Cuantizar el delay del RF
    # Se usa original_rf_delay.
    rf.delay = np.round(original_rf_delay / sys_obj.rf_raster_time) * sys_obj.rf_raster_time
    
    # Asignar la señal RF remuestreada
    rf.signal = rfs_1

    # --- Información de Depuración (comentada por defecto) ---
    # natural_duration_rfs_1 = len(rfs_1) * sys_obj.rf_raster_time 
    # print(f"\nDebug Interno crearPulsoSeleccionCorte:")
    # print(f"  sys.rfRasterTime: {sys_obj.rf_raster_time*1e6:.2f} us, sys.gradRasterTime: {sys_obj.grad_raster_time*1e6:.2f} us")
    # print(f"  rf_duration_param (entrada): {rf_duration_param*1e6:.2f} us")
    # print(f"  original_gz_flat_time_from_makesinc: {original_gz_flat_time_from_makesinc*1e6:.2f} us")
    # print(f"  original_gz_fall_time: {original_gz_fall_time*1e6:.2f} us")
    # print(f"  stop_time_rft_1 (para rft_1): {stop_time_rft_1*1e6:.2f} us")
    # print(f"  num_points_rft_1: {num_points_rft_1}, len(rft_1): {len(rft_1)}")
    # print(f"  len(rfs_1): {len(rfs_1)}")
    # print(f"  Duración natural de rfs_1 (len(rfs_1)*rf_raster): {natural_duration_rfs_1*1e6:.3f} us")
    # print(f"  (Línea 2 snippet) rf.shape_dur después de asignación len*raster: {rf.shape_dur*1e6:.3f} us")
    # print(f"  gz_flat_time_calculado (ceil al grad_raster): {gz_flat_time_calculado*1e6:.3f} us")
    # print(f"  (Línea 3 snippet) gz.flat_time asignado: {gz.flat_time*1e6:.3f} us")
    # target_rf_duration_from_gz = gz.flat_time + original_gz_fall_time
    # print(f"  (Línea 4 snippet) rf.shape_dur después de asignación gz.flat+gz.fall: {target_rf_duration_from_gz*1e6:.3f} us")
    # print(f"  Discrepancia FORZADA (target_rf_dur - natural_rfs_1_dur): {(target_rf_duration_from_gz - natural_duration_rfs_1)*1e6:.3f} us")
    # print(f"  RF FINAL: shape_dur={rf.shape_dur*1e6:.3f} us, delay={rf.delay*1e6:.2f} us, num_samples={len(rf.signal)}")
    # print(f"  GZ FINAL: rise={gz.rise_time*1e6:.2f} us, flat={gz.flat_time*1e6:.2f} us, fall={gz.fall_time*1e6:.2f} us, delay={gz.delay*1e6:.2f} us")
    # print(f"  Duración activa GZ (flat+fall): {(gz.flat_time + gz.fall_time)*1e6:.2f} us (Debería coincidir con rf.shape_dur final)")
    print("Visualizando espectro del pulso RF generado en crearPulsoSeleccionCorte...")
    visualizar_espectro_rf(rf.signal, sys_obj.rf_raster_time, 
                           f"Pulso RF VERSE (alpha={alpha_deg}deg, dur={rf_duration_param*1e3:.1f}ms)")
    return rf, gz