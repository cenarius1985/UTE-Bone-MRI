from checkSpoilerGradients2D import checkSpoilerGradients2D
from checkGradientDetails import checkGradientDetails
from pypulseq.convert import convert

def crearGradientesSpoiler(gz, gx, rf, minRF_to_ADC_time, TR, sys, sliceThickness,
                           spoil_amplitude_fraction=0.20, spoil_duration_cap=1e-3,
                           spoil_time_fraction=0.3):
    """
    Crea y ajusta los gradientes de spoiler para optimizar la dispersión de fase

    Los tres parámetros nuevos (grupo D, src/parametros.py) son editables
    desde S1; sus defaults son los valores históricos.
    """
    import numpy as np
    from pypulseq.make_trapezoid import make_trapezoid
    from pypulseq.calc_duration import calc_duration

    # Calcular tiempo disponible en el TR
    tiempo_usado = calc_duration(gz) + calc_duration(gx) + (rf.delay + rf.shape_dur + minRF_to_ADC_time)
    tiempo_disponible = TR - tiempo_usado

    print('Análisis de tiempos:')
    print(f'Tiempo total (TR): {TR * 1e3:.3f} ms')
    print(f'Tiempo usado por gz+gx+rf: {tiempo_usado * 1e3:.3f} ms')
    print(f'Tiempo disponible: {tiempo_disponible * 1e3:.3f} ms')

    # Amplitud del spoiler como fracción editable del máximo
    spoil_amplitude = spoil_amplitude_fraction * sys.max_grad

    spoil_duration = min(spoil_duration_cap, tiempo_disponible * spoil_time_fraction)

    # Calcular el tiempo de rise/fall mínimo según slew rate
    min_rise_time = abs(spoil_amplitude) / sys.max_slew
    rise_time = np.ceil(min_rise_time / sys.grad_raster_time) * sys.grad_raster_time

    # Ajustar flat_time manteniendo la duración total
    flat_time = spoil_duration - (2 * rise_time)
    if flat_time < 0:
        print('Advertencia: El spoil_duration es demasiado corto para el rise_time requerido')
        flat_time = sys.grad_raster_time
        spoil_duration = 2 * rise_time + flat_time

    # Crear el gradiente de spoiler ajustado para el eje X
    spoiler_x = make_trapezoid(
        channel='x',
        amplitude=spoil_amplitude,
        rise_time=rise_time,
        flat_time=flat_time,
        fall_time=rise_time,
        system=sys
    )

    # Crear el gradiente de spoiler ajustado para el eje Y
    spoiler_y = make_trapezoid(
        channel='y',
        amplitude=spoil_amplitude,
        rise_time=rise_time,
        flat_time=flat_time,
        fall_time=rise_time,
        system=sys
    )

    # Verificar la duración real del spoiler
    spoil_duration_real = calc_duration(spoiler_x)

    # Verificar los gradientes ajustados (función auxiliar externa)
    checkSpoilerGradients2D(spoiler_x, spoiler_y, sys, sliceThickness)

    return spoiler_x, spoiler_y, spoil_duration_real
