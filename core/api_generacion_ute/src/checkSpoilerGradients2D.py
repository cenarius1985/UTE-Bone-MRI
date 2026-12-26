from checkGradientDetails import checkGradientDetails
from calculateGradientMoments import calculateGradientMoments
from analyzeSpoilingEffectiveness import analyzeSpoilingEffectiveness

def checkSpoilerGradients2D(spoiler_x, spoiler_y, sys, sliceThickness, event_name="ANÁLISIS SPOILER"):
    """
    Verifica la implementación de gradientes de spoiler para secuencia 2D

    Inputs:
        spoiler_x, spoiler_y - Objetos de gradiente de spoiler
        sys - Objeto de sistema con límites del hardware
        sliceThickness - Grosor del voxel en metros (ej. 0.005 para 5 mm)
        event_name - Nombre del evento para identificación en consola
    """
    print('\n' + '='*60)
    print(f'🧲 {event_name.upper()}')
    print('='*60)
    
    print(f'\n📋 PARÁMETROS DEL SISTEMA:')
    print(f'   Gradiente máximo:    {sys.max_grad:.1f} mT/m')
    print(f'   Slew rate máximo:    {sys.max_slew:.1f} T/m/s')
    print(f'   Gamma:               {sys.gamma:.2e} Hz/T')
    print(f'   Grosor de corte:     {sliceThickness*1000:.1f} mm')

    # 1. Análisis detallado de gradientes individuales
    print(f'\n🔍 ANÁLISIS DETALLADO POR GRADIENTE:')
    print('-'*60)
    
    print(f'\n📊 SPOILER X (Gx):')
    checkGradientDetails('X', spoiler_x, sys)
    
    print(f'\n📊 SPOILER Y (Gy):')
    checkGradientDetails('Y', spoiler_y, sys)

    # 2. Cálculo de momentos
    print(f'\n📐 CÁLCULO DE MOMENTOS:')
    print('-'*40)
    mx, my = calculateGradientMoments(spoiler_x, spoiler_y, sys)

    # 3. Análisis final de efectividad
    print(f'\n🎯 EFECTIVIDAD DEL SPOILING:')
    print('-'*60)
    analyzeSpoilingEffectiveness(mx, my, sys, sliceThickness)
    
    print('='*60)
    print('✅ ANÁLISIS COMPLETADO')
    print('='*60)
