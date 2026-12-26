import numpy as np
import matplotlib.pyplot as plt

def analyzeUTEKSpace(samplingTimes, rampSamples, gx_amplitude, gamma=4.257e7):
    """
    Analiza si el muestreo UTE produce el patrón correcto para reconstrucción radial
    
    Args:
        samplingTimes: tiempos de muestreo
        rampSamples: número de muestras en rampa
        gx_amplitude: amplitud del gradiente (T/m)
        gamma: constante giromagnética (Hz/T)
    """
    
    print(f"\n🧲 ANÁLISIS DE K-SPACE UTE")
    print(f"═══════════════════════════════════════════════════")
    
    # Extraer solo las muestras de rampa
    ramp_times = samplingTimes[:rampSamples]
    
    # Calcular k-space para cada muestra en la rampa
    # k(t) = gamma * integral(G(tau), 0, t) 
    # Para gradiente trapezoidal: G(t) = G_max * (t/Tr) durante rampa
    
    k_values = np.zeros(rampSamples)
    Tr = ramp_times[-1]  # tiempo de rampa
    
    for i, t in enumerate(ramp_times):
        # Durante la rampa: G(tau) = G_max * (tau/Tr)
        # Integral de 0 a t: G_max * t²/(2*Tr)
        k_values[i] = gamma * gx_amplitude * (t**2) / (2 * Tr)
    
    # ANÁLISIS CORRECTO PARA UTE:
    # En lugar de Δk entre muestras consecutivas, analizar la uniformidad del llenado de k-space
    
    print(f"📊 ESTADÍSTICAS DEL PATRÓN UTE:")
    print(f"   ▶ Muestras en rampa: {rampSamples}")
    print(f"   ▶ Rango temporal: {ramp_times[0]*1e6:.1f} - {ramp_times[-1]*1e6:.1f} µs")
    print(f"   ▶ k_max alcanzado: {k_values[-1]:.2f} rad/m")
    
    # Verificar patrón temporal t²
    t_teorico = np.zeros(rampSamples)
    for i in range(rampSamples):
        t_norm = i / (rampSamples - 1)
        t_teorico[i] = Tr * (t_norm**2)
    
    error_temporal = np.abs(ramp_times - t_teorico)
    max_error_temp = np.max(error_temporal)
    rms_error_temp = np.sqrt(np.mean(error_temporal**2))
    
    print(f"\n� VERIFICACIÓN DEL PATRÓN TEMPORAL t²:")
    print(f"   ▶ Error temporal máximo: {max_error_temp*1e9:.2f} ns")
    print(f"   ▶ RMS error temporal: {rms_error_temp*1e9:.2f} ns")
    
    if max_error_temp < 1e-9:  # 1 ns
        print(f"   ✅ Patrón temporal EXCELENTE")
        temporal_grade = "EXCELENTE"
    elif max_error_temp < 10e-9:  # 10 ns
        print(f"   🟡 Patrón temporal BUENO") 
        temporal_grade = "BUENO"
    else:
        print(f"   🟠 Patrón temporal ACEPTABLE")
        temporal_grade = "ACEPTABLE"
    
    # Análisis del espaciado temporal (debe crecer cuadráticamente)
    delta_t = np.diff(ramp_times)
    
    print(f"\n⏱️ ANÁLISIS DEL ESPACIADO TEMPORAL:")
    print(f"   ▶ Δt inicial: {delta_t[0]*1e9:.2f} ns")
    print(f"   ▶ Δt final: {delta_t[-1]*1e9:.2f} ns")
    ratio_expansion = delta_t[-1] / delta_t[0]
    print(f"   ▶ Ratio expansión: {ratio_expansion:.2f}x")
    
    # Verificar crecimiento del espaciado temporal
    if ratio_expansion > 10:
        print(f"   ✅ Expansión temporal EXCELENTE (>10x)")
        spacing_grade = "EXCELENTE"
    elif ratio_expansion > 5:
        print(f"   🟡 Expansión temporal BUENA (>5x)")
        spacing_grade = "BUENA"
    elif ratio_expansion > 2:
        print(f"   🟠 Expansión temporal ACEPTABLE (>2x)")
        spacing_grade = "ACEPTABLE"
    else:
        print(f"   🔴 Expansión temporal INSUFICIENTE (<2x)")
        spacing_grade = "INSUFICIENTE"
    
    # Análisis de k-space: verificar que sigue k = k_max * (t/Tr)²
    k_teorico = k_values[-1] * (ramp_times / Tr)**2
    error_k = np.abs(k_values - k_teorico)
    max_error_k = np.max(error_k)
    rms_error_k = np.sqrt(np.mean(error_k**2))
    
    print(f"\n🌀 VERIFICACIÓN DE K-SPACE (k ∝ t²):")
    print(f"   ▶ Error k-space máximo: {max_error_k:.2f} rad/m")
    print(f"   ▶ RMS error k-space: {rms_error_k:.2f} rad/m")
    
    error_k_rel = (max_error_k / k_values[-1]) * 100
    print(f"   ▶ Error relativo máximo: {error_k_rel:.3f}%")
    
    if error_k_rel < 1:
        print(f"   ✅ K-space EXCELENTE (<1% error)")
        kspace_grade = "EXCELENTE"
    elif error_k_rel < 5:
        print(f"   🟡 K-space BUENO (<5% error)")
        kspace_grade = "BUENO"
    else:
        print(f"   🔴 K-space PROBLEMÁTICO (>5% error)")
        kspace_grade = "PROBLEMÁTICO"
    
    # Evaluación general UTE
    print(f"\n🎯 EVALUACIÓN GENERAL UTE:")
    
    grades = [temporal_grade, spacing_grade, kspace_grade]
    if all(g in ["EXCELENTE"] for g in grades):
        print(f"   🟢 PATRÓN UTE PERFECTO")
        print(f"   → Excelente para reconstrucción radial")
    elif all(g in ["EXCELENTE", "BUENO", "BUENA"] for g in grades):
        print(f"   🟡 PATRÓN UTE BUENO")
        print(f"   → Adecuado para reconstrucción radial")
    elif all(g in ["EXCELENTE", "BUENO", "BUENA", "ACEPTABLE"] for g in grades):
        print(f"   🟠 PATRÓN UTE ACEPTABLE")
        print(f"   → Funcional para reconstrucción radial")
    else:
        print(f"   🔴 PATRÓN UTE PROBLEMÁTICO")
        print(f"   → Puede afectar calidad de reconstrucción")
    
    print(f"═══════════════════════════════════════════════════")
    
    return {
        'k_values': k_values,
        'temporal_error': max_error_temp,
        'expansion_ratio': ratio_expansion,
        'kspace_error': error_k_rel,
        'overall_grade': grades
    }

if __name__ == "__main__":
    # Test con patrón sintético
    print("🧪 PRUEBA CON PATRÓN UTE SINTÉTICO")
    
    n_samples = 140
    Tr = 0.6e-3
    gx_amp = 18e-3  # 18 mT/m
    
    # Crear patrón cuadrático perfecto
    indices = np.arange(n_samples)
    t_norm = (indices / (n_samples - 1))**2
    synthetic_times = Tr * t_norm
    
    result = analyzeUTEKSpace(synthetic_times, n_samples, gx_amp)
