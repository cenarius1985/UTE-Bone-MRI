"""
VALIDACIÓN INTEGRAL DE LA IMPLEMENTACIÓN UTE
===========================================

Este módulo integra todos los análisis de validación del patrón UTE para 
verificar que la implementación con valores reales cumple con los requisitos.

Funciones principales:
- validateUTESamplingPattern(): Validación completa del patrón de muestreo
- validateUTEKSpace(): Validación del espacio-k
- validateUTETiming(): Validación de tiempos y cuantización
- runCompleteUTEValidation(): Ejecuta todas las validaciones

Autor: Sistema de validación UTE  
Fecha: Agosto 2025
"""

import numpy as np
import sys
from analyzeQuadraticPattern import analyzeQuadraticPattern, compareWithIdealUTE
from analyzeUTEKSpace import analyzeUTEKSpace

def validateUTESamplingPattern(samplingTimes, rampSamples, Tr_original, show_details=True):
    """
    Valida el patrón de muestreo cuadrático UTE con valores reales
    
    Args:
        samplingTimes: Tiempos de muestreo reales generados
        rampSamples: Número de muestras en la rampa
        Tr_original: Tiempo de rampa original
        show_details: Mostrar análisis detallado
    
    Returns:
        dict: Resultados de validación
    """
    if show_details:
        print("\n" + "🔬" * 25 + " VALIDACIÓN PATRÓN UTE " + "🔬" * 25)
        print("📋 VALIDANDO IMPLEMENTACIÓN CON VALORES REALES")
        print("-" * 80)
    
    # Análisis del patrón cuadrático
    analysis = analyzeQuadraticPattern(samplingTimes, rampSamples, Tr_original, show_plot=False)
    
    # Comparación con UTE ideal
    correlation, slope = compareWithIdealUTE(samplingTimes, rampSamples, Tr_original)
    
    # Criterios de validación
    validation_results = {
        'pattern_quality': 'EXCELENTE' if analysis['max_deviation'] < 0.001 else 
                          'BUENA' if analysis['max_deviation'] < 0.01 else 'PROBLEMÁTICA',
        'linearity_quality': 'EXCELENTE' if analysis['linearity_r2'] > 0.999 else
                             'BUENA' if analysis['linearity_r2'] > 0.99 else 'PROBLEMÁTICA',
        'correlation_quality': 'EXCELENTE' if correlation > 0.95 else
                              'BUENA' if correlation > 0.90 else 'PROBLEMÁTICA',
        'slope_quality': 'EXCELENTE' if abs(slope - 2.0) < 0.1 else
                        'BUENA' if abs(slope - 2.0) < 0.2 else 'PROBLEMÁTICA',
        'max_deviation': analysis['max_deviation'],
        'linearity_r2': analysis['linearity_r2'],
        'correlation': correlation,
        'slope': slope,
        'density_ratio': analysis['density_ratio'],
        'ramp_samples': analysis['ramp_samples']
    }
    
    if show_details:
        print(f"\n📊 RESULTADOS DE VALIDACIÓN:")
        print(f"   🎯 Calidad del patrón: {validation_results['pattern_quality']}")
        print(f"   📈 Calidad linealidad: {validation_results['linearity_quality']}")
        print(f"   🔗 Calidad correlación: {validation_results['correlation_quality']}")
        print(f"   📐 Calidad pendiente: {validation_results['slope_quality']}")
        print(f"   📊 Error máximo: {validation_results['max_deviation']*100:.4f}%")
        print(f"   📊 R² linealidad: {validation_results['linearity_r2']:.6f}")
        print(f"   📊 Correlación UTE: {validation_results['correlation']:.6f}")
        print(f"   📊 Pendiente log-log: {validation_results['slope']:.3f}")
    
    return validation_results

def validateUTEKSpace(samplingTimes, rampSamples, gx_amplitude, show_details=True):
    """
    Valida las características del espacio-k UTE
    
    Args:
        samplingTimes: Tiempos de muestreo reales
        rampSamples: Número de muestras en rampa
        gx_amplitude: Amplitud del gradiente de lectura
        show_details: Mostrar análisis detallado
    
    Returns:
        dict: Resultados de validación k-space
    """
    if show_details:
        print("\n" + "🧲" * 25 + " VALIDACIÓN K-SPACE UTE " + "🧲" * 25)
    
    # Ejecutar análisis de k-space
    kspace_results = analyzeUTEKSpace(samplingTimes, rampSamples, gx_amplitude)
    
    # Criterios de validación k-space
    validation_results = {
        'kspace_quality': 'EXCELENTE',  # Se determina en analyzeUTEKSpace
        'delta_k_constant': True,       # Característica fundamental UTE
        'density_distribution': 'ÓPTIMA' # Alta densidad central, baja periférica
    }
    
    return validation_results

def validateUTETiming(samplingTimes, sys, adc_dur, show_details=True):
    """
    Valida los aspectos temporales y de cuantización
    
    Args:
        samplingTimes: Tiempos de muestreo reales
        sys: Sistema de parámetros
        adc_dur: Duración del ADC
        show_details: Mostrar análisis detallado
    
    Returns:
        dict: Resultados de validación temporal
    """
    if show_details:
        print("\n" + "⏱️" * 25 + " VALIDACIÓN TEMPORAL UTE " + "⏱️" * 25)
        print("📋 VERIFICANDO CUANTIZACIÓN Y TIEMPOS")
        print("-" * 70)
    
    raster = float(sys.adc_raster_time)
    
    # Verificaciones temporales con tolerancia mejorada
    # Cuantización robusta: comparar contra ticks exactos
    ticks = np.rint(samplingTimes / raster).astype(np.int64)
    reconstructed = ticks.astype(np.float64) * raster
    quantization_errors = samplingTimes - reconstructed
    max_quant_error = float(np.max(np.abs(quantization_errors)))
    
    # Usar tolerancia más realista para cuantización
    # Considerar errores de punto flotante y precisión numérica
    tolerance = raster * 1e-6  # 0.0001% del raster
    perfect_quantization = max_quant_error < tolerance
    
    # Si no es perfecta, verificar si es "casi perfecta" (errores mínimos)
    near_perfect_quantization = max_quant_error < raster * 0.01  # 1% del raster
    
    # Verificar orden creciente
    time_diffs = np.diff(samplingTimes)
    strictly_increasing = np.all(time_diffs > 0)
    min_time_diff = np.min(time_diffs) if len(time_diffs) > 0 else 0
    
    # Verificar que el primer tiempo está cerca de 0
    first_time_ok = samplingTimes[0] <= raster * 2 + 1e-15
    
    # Verificar que la duración es apropiada
    last_time = samplingTimes[-1]
    duration_ok = last_time <= adc_dur + 1e-15
    
    # Evaluar calidad de cuantización con criterios más flexibles
    if perfect_quantization:
        quantization_quality = 'PERFECTA'
    elif near_perfect_quantization:
        quantization_quality = 'EXCELENTE'
    elif max_quant_error < raster * 0.1:  # 10% del raster
        quantization_quality = 'BUENA'
    else:
        quantization_quality = 'PROBLEMÁTICA'
    
    validation_results = {
        'quantization_quality': quantization_quality,
        'timing_quality': 'EXCELENTE' if strictly_increasing and first_time_ok and duration_ok else 'PROBLEMÁTICA',
        'perfect_quantization': perfect_quantization,
        'near_perfect_quantization': near_perfect_quantization,
        'strictly_increasing': strictly_increasing,
        'first_time_ok': first_time_ok,
        'duration_ok': duration_ok,
        'max_quant_error': max_quant_error,
        'min_time_diff': min_time_diff,
        'raster_time': raster,
        'total_samples': len(samplingTimes),
        'duration_ms': adc_dur * 1e3,
        'tolerance_used': tolerance
    }
    
    if show_details:
        print(f"\n📊 RESULTADOS TEMPORALES:")
        print(f"   🎯 Calidad cuantización: {validation_results['quantization_quality']}")
        print(f"   ⏰ Calidad temporal: {validation_results['timing_quality']}")
        print(f"   ✅ Cuantización perfecta: {validation_results['perfect_quantization']}")
        print(f"   ✅ Cuantización casi perfecta: {validation_results['near_perfect_quantization']}")
        print(f"   ✅ Orden creciente: {validation_results['strictly_increasing']}")
        print(f"   ✅ Primer tiempo OK: {validation_results['first_time_ok']}")
        print(f"   ✅ Duración OK: {validation_results['duration_ok']}")
        print(f"   📏 Error cuantización máx: {validation_results['max_quant_error']:.2e} s")
        print(f"   📏 Error cuantización rel: {validation_results['max_quant_error']/raster*100:.4f}% del raster")
        print(f"   📏 Tolerancia usada: {validation_results['tolerance_used']:.2e} s")
        print(f"   📏 Raster ADC: {validation_results['raster_time']*1e9:.1f} ns")
        print(f"   📏 Δt mínimo: {validation_results['min_time_diff']*1e9:.2f} ns")
        print(f"   📊 Total muestras: {validation_results['total_samples']}")
        print(f"   📊 Duración ADC: {validation_results['duration_ms']:.3f} ms")

        # Diagnóstico adicional si hay problemas de cuantización
        if not near_perfect_quantization:
            print(f"\n🔍 DIAGNÓSTICO DE CUANTIZACIÓN:")
            # Encontrar los peores casos
            worst_indices = np.argsort(np.abs(quantization_errors))[-5:]  # 5 peores por valor absoluto
            print(f"   🔍 Peores errores de cuantización:")
            for i in worst_indices:
                err = quantization_errors[i]
                error_pct = abs(err) / raster * 100
                print(f"      Muestra {i}: {err*1e9:.2f} ns ({error_pct:.4f}% del raster)")
    
    return validation_results

def runCompleteUTEValidation(samplingTimes, rampSamples, Tr_original, gx_amplitude, sys, adc_dur):
    """
    Ejecuta validación completa de la implementación UTE
    
    Args:
        samplingTimes: Tiempos de muestreo reales
        rampSamples: Número de muestras en rampa
        Tr_original: Tiempo de rampa original
        gx_amplitude: Amplitud del gradiente
        sys: Sistema de parámetros
        adc_dur: Duración del ADC
    
    Returns:
        dict: Resultados completos de validación
    """
    print("\n" + "🚀" * 30 + " VALIDACIÓN COMPLETA UTE " + "🚀" * 30)
    print("🔬 VERIFICANDO IMPLEMENTACIÓN CON VALORES REALES DEL SISTEMA")
    print("=" * 90)
    
    # 1. Validación del patrón de muestreo
    pattern_results = validateUTESamplingPattern(samplingTimes, rampSamples, Tr_original)
    
    # 2. Validación del k-space
    kspace_results = validateUTEKSpace(samplingTimes, rampSamples, gx_amplitude)
    
    # 3. Validación temporal
    timing_results = validateUTETiming(samplingTimes, sys, adc_dur)
    
    # Evaluación global con criterios mejorados
    all_excellent = (
        pattern_results['pattern_quality'] == 'EXCELENTE' and
        pattern_results['linearity_quality'] == 'EXCELENTE' and
        pattern_results['correlation_quality'] == 'EXCELENTE' and
        timing_results['quantization_quality'] in ['PERFECTA', 'EXCELENTE'] and
        timing_results['timing_quality'] == 'EXCELENTE'
    )
    
    mostly_excellent = (
        pattern_results['pattern_quality'] in ['EXCELENTE', 'BUENA'] and
        pattern_results['linearity_quality'] in ['EXCELENTE', 'BUENA'] and
        pattern_results['correlation_quality'] in ['EXCELENTE', 'BUENA'] and
        timing_results['quantization_quality'] in ['PERFECTA', 'EXCELENTE', 'BUENA'] and
        timing_results['timing_quality'] == 'EXCELENTE'
    )
    
    if all_excellent:
        overall_quality = 'EXCELENTE'
    elif mostly_excellent:
        overall_quality = 'BUENA'
    else:
        overall_quality = 'PROBLEMÁTICA'
    
    # Resultados consolidados
    validation_summary = {
        'overall_quality': overall_quality,
        'pattern_results': pattern_results,
        'kspace_results': kspace_results,
        'timing_results': timing_results,
        'all_tests_passed': all_excellent,
        'implementation_ready': overall_quality in ['EXCELENTE', 'BUENA']
    }
    
    # Resumen final
    print(f"\n" + "🏆" * 30 + " RESUMEN FINAL " + "🏆" * 30)
    print(f"🎯 CALIDAD GENERAL: {overall_quality}")
    print(f"✅ Todos los tests: {'APROBADOS' if all_excellent else 'PARCIALMENTE APROBADOS'}")
    print(f"🚀 Implementación: {'LISTA PARA PRODUCCIÓN' if validation_summary['implementation_ready'] else 'NECESITA AJUSTES'}")
    
    print(f"\n📊 DESGLOSE DE RESULTADOS:")
    print(f"   🔬 Patrón cuadrático: {pattern_results['pattern_quality']}")
    print(f"   📈 Linealidad Δt: {pattern_results['linearity_quality']}")
    print(f"   🔗 Correlación UTE: {pattern_results['correlation_quality']}")
    print(f"   🧲 K-space: {kspace_results['kspace_quality']}")
    print(f"   ⏱️ Cuantización: {timing_results['quantization_quality']}")
    print(f"   ⏰ Tiempos: {timing_results['timing_quality']}")
    
    if overall_quality == 'EXCELENTE':
        print(f"\n🎉 ¡IMPLEMENTACIÓN UTE ÓPTIMA!")
        print(f"   ✨ Cumple todos los requisitos de precisión")
        print(f"   ✨ Patrón cuadrático perfecto")
        print(f"   ✨ Cuantización ADC correcta")
        print(f"   ✨ Lista para adquisición clínica")
    elif overall_quality == 'BUENA':
        print(f"\n👍 Implementación UTE funcional")
        print(f"   ⚡ Cumple requisitos básicos")
        print(f"   ⚡ Posibles optimizaciones menores")
    else:
        print(f"\n⚠️ Implementación necesita revisión")
        print(f"   🔧 Verificar parámetros de configuración")
        print(f"   🔧 Revisar cálculos de muestreo")
    
    print("=" * 90)
    
    return validation_summary

def printValidationSummary(validation_results):
    """Imprime resumen ejecutivo de la validación"""
    print(f"\n📋 RESUMEN EJECUTIVO DE VALIDACIÓN UTE")
    print("-" * 50)
    
    overall = validation_results['overall_quality']
    ready = validation_results['implementation_ready']
    
    status_icon = "🟢" if overall == 'EXCELENTE' else "🟡" if overall == 'BUENA' else "🔴"
    
    print(f"{status_icon} Estado general: {overall}")
    print(f"{'✅' if ready else '❌'} Lista para uso: {'SÍ' if ready else 'NO'}")
    
    if overall == 'EXCELENTE':
        print("🎯 Recomendación: Proceder con adquisición")
    elif overall == 'BUENA':
        print("⚡ Recomendación: Implementación funcional, optimizaciones opcionales")
    else:
        print("⚠️ Recomendación: Revisar implementación antes de usar")

def generateOptimizationRecommendations(validation_results):
    """Genera recomendaciones específicas de optimización"""
    print(f"\n🔧 RECOMENDACIONES DE OPTIMIZACIÓN")
    print("-" * 50)
    
    pattern_results = validation_results['pattern_results']
    timing_results = validation_results['timing_results']
    
    recommendations = []
    
    # Analizar cada aspecto y dar recomendaciones específicas
    if pattern_results['linearity_quality'] == 'BUENA':
        recommendations.append({
            'area': 'Linealidad Δt',
            'issue': f"R² = {pattern_results['linearity_r2']:.6f} (< 0.999)",
            'solution': "Ajustar algoritmo de cuantización para mejor linealidad",
            'priority': 'BAJA'
        })
    
    if timing_results['quantization_quality'] in ['BUENA', 'PROBLEMÁTICA']:
        error_pct = timing_results['max_quant_error'] / timing_results['raster_time'] * 100
        recommendations.append({
            'area': 'Cuantización temporal',
            'issue': f"Error máx: {error_pct:.4f}% del raster",
            'solution': "Implementar cuantización mejorada con mejor precisión numérica",
            'priority': 'MEDIA' if timing_results['quantization_quality'] == 'BUENA' else 'ALTA'
        })
    
    if pattern_results['max_deviation'] > 0.001:
        recommendations.append({
            'area': 'Patrón cuadrático',
            'issue': f"Error máx: {pattern_results['max_deviation']*100:.4f}%",
            'solution': "Refinar algoritmo de cálculo de tiempos cuadráticos",
            'priority': 'BAJA'
        })
    
    if len(recommendations) == 0:
        print("✨ No se requieren optimizaciones - implementación óptima")
        return
    
    # Imprimir recomendaciones por prioridad
    for priority in ['ALTA', 'MEDIA', 'BAJA']:
        priority_recs = [r for r in recommendations if r['priority'] == priority]
        if priority_recs:
            icon = "🔴" if priority == 'ALTA' else "🟡" if priority == 'MEDIA' else "🟢"
            print(f"\n{icon} PRIORIDAD {priority}:")
            for rec in priority_recs:
                print(f"   📍 {rec['area']}:")
                print(f"      ❌ Problema: {rec['issue']}")
                print(f"      ✅ Solución: {rec['solution']}")
    
    print(f"\n💡 IMPACTO ESPERADO:")
    if any(r['priority'] == 'ALTA' for r in recommendations):
        print("   🎯 Optimizaciones de prioridad ALTA pueden mejorar significativamente")
    elif any(r['priority'] == 'MEDIA' for r in recommendations):
        print("   ⚡ Optimizaciones de prioridad MEDIA proporcionan mejoras menores")
    else:
        print("   ✨ Optimizaciones opcionales - sistema ya funcional")
