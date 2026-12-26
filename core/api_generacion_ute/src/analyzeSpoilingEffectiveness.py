import numpy as np

def analyzeSpoilingEffectiveness(mx, my, sys, sliceThickness, analysis_name="EFECTIVIDAD SPOILING"):
    """
    Análisis correcto de la efectividad del spoiling (usando momentos ya integrados en mT·ms/m).

    Parámetros:
        mx, my: Momentos en mT·ms/m
        sys: Objeto del sistema (con sys.gamma en Hz/T)
        sliceThickness: Espesor del corte en metros
        analysis_name: Nombre del análisis para identificación
    """

    gamma_hz = sys.gamma
    
    print(f'\n📊 {analysis_name.upper()}')
    print('═' * 60)
    
    # 📐 Conversión de unidades
    mx_Ts_per_m = mx * 1e-6
    my_Ts_per_m = my * 1e-6
    
    total_moment_per_m = np.sqrt(mx_Ts_per_m**2 + my_Ts_per_m**2)
    total_moment_slice = total_moment_per_m * sliceThickness
    
    print(f'🎯 Momentos de entrada: Mx={mx:.3f}, My={my:.3f} mT·ms/m')
    print(f'📏 Espesor de corte:    {sliceThickness*1e3:.2f} mm')
    
    # 🎭 Cálculo del desfase
    phase_cycles = gamma_hz * total_moment_slice
    phase_rad = phase_cycles * 2 * np.pi
    
    print(f'\n🌀 Desfase resultante:')
    print(f'   ▶ {phase_rad:.2f} radianes ({phase_rad/np.pi:.2f}π)')
    print(f'   ▶ {phase_cycles:.2f} rotaciones completas')
    
    # 🎯 Evaluación
    if phase_rad < 2 * np.pi:
        estado = '🔴 INSUFICIENTE'
        mensaje = 'Desfase < 2π. Aumentar momentos spoiler.'
    elif phase_rad > 4 * np.pi:
        estado = '🟡 EXCESIVO'
        mensaje = 'Desfase > 4π. Considerar reducir momentos.'
    else:
        estado = '🟢 ÓPTIMO'
        mensaje = 'Desfase adecuado para destruir coherencia.'
    
    print(f'\n📈 Evaluación: {estado}')
    print(f'   → {mensaje}')
    print('═' * 60)