"""
PRUEBA RÁPIDA DE VALIDACIÓN UTE MEJORADA
=======================================

Script para probar rapidamente las mejoras en la validación UTE
sin ejecutar todo el flujo principal.
"""

import numpy as np
import sys
import os

# Agregar el directorio actual al path para importar módulos
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from calculateSamplingTimes import calculateSamplingTimes
from validateUTEImplementation import runCompleteUTEValidation, printValidationSummary, generateOptimizationRecommendations
from configurarSistema import configurarSistema
from crearGradienteLectura import crearGradienteLectura

def testUTEValidationImprovements():
    """Prueba las mejoras en la validación UTE"""
    print("🧪 PRUEBA DE MEJORAS EN VALIDACIÓN UTE")
    print("=" * 50)
    
    # Configurar sistema y parámetros básicos
    sys = configurarSistema()
    
    # Parámetros de prueba
    fov = 0.25  # 25 cm
    Nx = 585
    ro_duration = 2.0e-3  # 2 ms
    ro_spoil = 0.2e-3    # 0.2 ms
    
    # Crear gradiente de lectura
    gx = crearGradienteLectura(fov, Nx, ro_duration, ro_spoil, sys)
    adc_dur = gx.rise_time + gx.flat_time
    
    print(f"📊 Parámetros de prueba:")
    print(f"   • FOV: {fov*100} cm")
    print(f"   • Nx: {Nx}")
    print(f"   • Duración ADC: {adc_dur*1e3:.3f} ms")
    print(f"   • Raster ADC: {sys.adc_raster_time*1e9:.1f} ns")
    
    # Calcular tiempos de muestreo
    print(f"\n🔧 Calculando tiempos de muestreo...")
    samplingTimes, rampSamples, flatSamples, dwell, Ncap, T_adc = calculateSamplingTimes(
        gx, sys, Nx, fov, adc_dur
    )
    
    # Obtener parámetros para validación
    Tr_original = float(getattr(gx, "rise_time", 0.0) or 0.0)
    gx_amplitude = float(getattr(gx, "amplitude", 18e-3))
    
    print(f"\n🔍 Ejecutando validación completa...")
    
    # Ejecutar validación mejorada
    validation_results = runCompleteUTEValidation(
        samplingTimes=samplingTimes,
        rampSamples=rampSamples,
        Tr_original=Tr_original,
        gx_amplitude=gx_amplitude,
        sys=sys,
        adc_dur=adc_dur
    )
    
    # Mostrar resumen
    printValidationSummary(validation_results)
    
    # Generar recomendaciones si es necesario
    if validation_results['overall_quality'] in ['BUENA', 'PROBLEMÁTICA']:
        generateOptimizationRecommendations(validation_results)
    
    # Mostrar métricas específicas de cuantización
    timing_results = validation_results['timing_results']
    print(f"\n📏 MÉTRICAS DETALLADAS DE CUANTIZACIÓN:")
    print(f"   • Error máximo: {timing_results['max_quant_error']*1e12:.2f} ps")
    print(f"   • Error relativo: {timing_results['max_quant_error']/timing_results['raster_time']*100:.6f}% del raster")
    print(f"   • Tolerancia usada: {timing_results['tolerance_used']*1e12:.2f} ps")
    print(f"   • Cuantización perfecta: {timing_results['perfect_quantization']}")
    print(f"   • Cuantización casi perfecta: {timing_results['near_perfect_quantization']}")
    
    return validation_results

if __name__ == "__main__":
    results = testUTEValidationImprovements()
    
    print(f"\n🎯 RESULTADO FINAL:")
    if results['overall_quality'] == 'EXCELENTE':
        print(f"   🟢 ¡Validación EXCELENTE! Implementación óptima")
    elif results['overall_quality'] == 'BUENA':
        print(f"   🟡 Validación BUENA. Sistema funcional con posibles optimizaciones")
    else:
        print(f"   🔴 Validación PROBLEMÁTICA. Se requieren ajustes")
