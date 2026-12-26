# %% Función checkGradientDetails modificada
from pypulseq.convert import convert

def checkGradientDetails(axis, grad, sys, gradient_name=None):
    """
    Verificación detallada de un gradiente individual con conversiones de unidades correctas
    utilizando la función 'convert'.
    """
    # Constante giromagnética del sistema
    current_gamma = getattr(sys, 'gamma', 42.576e6)

    # Obtener valores del gradiente
    amp_Hz_per_m = grad.amplitude
    amp_mT_per_m = convert(from_value=amp_Hz_per_m, from_unit='Hz/m', to_unit='mT/m', gamma=current_gamma)
    
    # Tiempos en segundos
    rise_time_s = grad.rise_time
    flat_time_s = grad.flat_time
    fall_time_s = grad.fall_time
    total_duration_s = rise_time_s + flat_time_s + fall_time_s

    # Slew rate
    slew_rate_Hz_per_m_per_s = 0.0
    if grad.amplitude != 0 and rise_time_s > 1e-9:
        slew_rate_Hz_per_m_per_s = amp_Hz_per_m / rise_time_s
    elif grad.amplitude != 0:
        slew_rate_Hz_per_m_per_s = float('inf')
    
    slew_rate_T_per_m_per_s = convert(from_value=slew_rate_Hz_per_m_per_s, from_unit='Hz/m/s', to_unit='T/m/s', gamma=current_gamma)

    # Cálculos de porcentajes
    max_grad_mT_per_m = sys.max_grad
    max_slew_T_per_m_per_s = sys.max_slew
    
    percentage_amp = (100 * abs(amp_mT_per_m / max_grad_mT_per_m)) if max_grad_mT_per_m != 0 else float('inf')
    percentage_slew = (100 * abs(slew_rate_T_per_m_per_s / max_slew_T_per_m_per_s)) if max_slew_T_per_m_per_s != 0 and slew_rate_T_per_m_per_s != float('inf') else float('inf')

    # Reporte organizado
    print(f'   ▶ Amplitud:          {amp_mT_per_m:.2f} mT/m ({percentage_amp:.1f}% del máximo)')
    print(f'   ▶ Duración total:    {total_duration_s*1000:.2f} ms')
    print(f'     • Rise/Flat/Fall:  {rise_time_s*1000:.2f} / {flat_time_s*1000:.2f} / {fall_time_s*1000:.2f} ms')
    print(f'   ▶ Slew rate:         {slew_rate_T_per_m_per_s:.1f} T/m/s ({percentage_slew:.1f}% del máximo)')
    
    # Advertencias si es necesario
    if abs(rise_time_s - fall_time_s) > 1e-9:
        print(f'   ⚠️  Asimetría rampas: {abs(rise_time_s - fall_time_s)*1000:.3f} ms')
    
    if percentage_amp > 95:
        print(f'   ⚠️  Amplitud cerca del límite ({percentage_amp:.1f}%)')
    
    if percentage_slew > 95 and percentage_slew != float('inf'):
        print(f'   ⚠️  Slew rate cerca del límite ({percentage_slew:.1f}%)')