import numpy as np
from pypulseq.convert import convert  # Asegúrate de que la función convert esté disponible

def calcularYVerificarKMax(gx, fov, Nx):
    """
    Calcula y verifica kxmax para el gradiente de lectura,
    ajustando la amplitud del gradiente para mantener la consistencia

    Entradas:
        gx - Gradiente de lectura
        fov - Field of View en metros
        Nx - Resolución en la dirección x

    Salidas:
        gx - Gradiente con la amplitud ajustada
        kxmax - Valor máximo de k calculado
    """
    # Calcular kxmax (amplitud en Hz/m → ya es mT/m, pero se asume equivalente para coherencia con MATLAB)
    tiempo_efectivo = gx.flat_time + (gx.rise_time + gx.fall_time) / 2
    kxmax = 2 * np.pi * gx.amplitude * tiempo_efectivo

    print(f'kmax: {kxmax:.2f} rad/m = {kxmax / (2 * np.pi):.2f} cycles/m')

    # Ajustar la amplitud del gradiente en base al valor de kxmax
    gx.amplitude = kxmax / (2 * np.pi * tiempo_efectivo)

    # Comprobar kmax teórico
    kxmax_teorico = np.pi / (fov / Nx)
    print(f'kmax teórico basado en FOV: {kxmax_teorico:.2f} rad/m')

    if kxmax > kxmax_teorico:
        print('⚠️ ADVERTENCIA: kmax calculado excede el límite teórico basado en FOV')

    gx_amplitude = convert(from_value=gx.amplitude, from_unit='Hz/m', to_unit='mT/m')
    print(f'Amplitud del gradiente ajustada: {gx_amplitude:.2f} mT/m')
    # Imprimir valores adicionales para verificación
    print(f'Amplitud del gradiente: {gx.amplitude:.2e} Hz/m')
    print(f'Tiempo efectivo del gradiente: {tiempo_efectivo:.2e} s')
    print(f'Ratio kmax calculado / kmax teórico: {kxmax / kxmax_teorico:.2f}')

    return gx, kxmax
