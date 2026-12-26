import numpy as np
# Asumiendo que la función 'convert' que proporcionaste está disponible
# from your_module import convert # o definirla aquí si es necesario
from pypulseq.convert import convert  # Asegúrate de que la función convert esté disponible

def calculateSingleMoment(grad, axis, sys):
    """
    Calcular el momento para un solo gradiente.
    """
    # Conversión de amplitud Hz/m → mT/m
    amp_Hz_m = grad.amplitude
    amp_mT_m = convert(from_value=amp_Hz_m, from_unit='Hz/m', to_unit='mT/m', gamma=sys.gamma)

    # Tiempo efectivo en ms
    t_eff_s = grad.flat_time + (grad.rise_time + grad.fall_time) / 2.0
    t_eff_ms = t_eff_s * 1000.0

    # Momento en mT·ms/m
    moment = amp_mT_m * t_eff_ms

    print(f'   ▶ Momento {axis}:        {moment:.3f} mT·ms/m (amp: {amp_mT_m:.1f} mT/m × {t_eff_ms:.2f} ms)')

    return moment