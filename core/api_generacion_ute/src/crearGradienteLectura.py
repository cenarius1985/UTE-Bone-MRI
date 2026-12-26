from pypulseq.convert import convert
from checkGradientDetails import checkGradientDetails
def crearGradienteLectura(fov, Nx, ro_duration, ro_spoil, sys):
    """
    Define el gradiente de lectura (gx) para la secuencia UTE

    Entradas:
        fov - Field of View en metros
        Nx - Resolución en la dirección x
        ro_duration - Duración de la lectura en segundos
        ro_spoil - Factor para extender el tiempo de lectura para spoiling
        sys - Sistema con los límites de gradiente

    Salida:
        gx - Objeto gradiente de lectura configurado
    """
    import numpy as np
    from pypulseq.make_trapezoid import make_trapezoid
    from pypulseq.calc_duration import calc_duration

    # Calcular el espacio entre puntos k
    deltak = 1 / fov / 2
   
    # Crear el gradiente trapezoidal en el eje x con amplitud fija
    gx = make_trapezoid(channel='x', amplitude=sys.max_grad, flat_time=ro_duration, system=sys)

    # Extender la duración para lograr el spoiling si es necesario
    gx.flat_time *= ro_spoil
    print(f"\nPropiedades del objeto gradiente gx (amplitud fija 18 mT/m):")
    if gx:
        print('\n--- Análisis del Gradiente X ---')
        checkGradientDetails('X', gx, sys)


    return gx
