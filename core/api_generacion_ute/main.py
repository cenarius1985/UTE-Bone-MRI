# Secuencia básica UTE-2D con muestreo en rampa y llenado radial del espacio K,
# donde el k-space en la rampa crece cuadráticamente
method = 'Radial-Out'
import numpy as np
import matplotlib.pyplot as plt
from pypulseq.Sequence.sequence import Sequence
from pypulseq.calc_duration import calc_duration
import pypulseq as pp
import math
from configurarSistema import configurarSistema
from calculateSamplingTimes import calculateSamplingTimes
from calcularRasterTimeGlobal import calcularRasterTimeGlobal
from inicializarParametrosSecuencia import inicializarParametrosSecuencia
from ajustarParametros import ajustarParametros
from crearPulsoSeleccionCorte import crearPulsoSeleccionCorte
from crearGradienteLectura import crearGradienteLectura
from crearGradientesSpoiler import crearGradientesSpoiler
from checkSpoilerGradients2D import checkSpoilerGradients2D
from checkGradientDetails import checkGradientDetails
from calculateGradientMoments import calculateGradientMoments
from calculateSingleMoment import calculateSingleMoment
from analyzeSpoilingEffectiveness import analyzeSpoilingEffectiveness
from calcularYVerificarKMax import calcularYVerificarKMax
from ajustarTiemposARasterTime import ajustarTiemposARasterTime
from configurarADC import configurarADC
from plotGradientTrapezoid import plotGradientTrapezoid
from ejecutarSecuenciaRadial import ejecutarSecuenciaRadial
from guardarSecuencia import guardarSecuencia
from plotKSpaceTrajectory import plotKSpaceTrajectory
from analyzeQuadraticPattern import analyzeQuadraticPattern
from analyzeUTEKSpace import analyzeUTEKSpace
from validateUTEImplementation import runCompleteUTEValidation, printValidationSummary, generateOptimizationRecommendations


## Configuración de los límites del sistema
sys = configurarSistema()
## Creación de un Raster Time Global
mcm_raster_time = calcularRasterTimeGlobal(sys)
## Inicialización de la secuencia
[seq, fov, Nx, Nr, delta_theta, alpha, sliceThickness, TR, Ndummy,
    rf_duration, ro_duration, minRF_to_ADC_time, ro_discard, ro_spoil,
    rfSpoilingInc, Nx0, oversamplingRadial, cs_undersampling_factor] = inicializarParametrosSecuencia(sys)

## Creación del pulso de selección de corte de alpha grados y su gradiente
[rf, gz] = crearPulsoSeleccionCorte(alpha, rf_duration, sliceThickness, sys)

## Definición del gradiente de lectura (gx)
gx = crearGradienteLectura(fov, Nx, ro_duration, ro_spoil, sys)
adc_dur = gx.rise_time + gx.flat_time
## Ajuste de los gradientes de spoiler para optimizar la dispersión de fase
[spoiler_x, spoiler_y, spoil_duration_real] = crearGradientesSpoiler(gz, gx, rf, minRF_to_ADC_time, TR, sys, sliceThickness)

## 🧪 ANÁLISIS COMPLETO DE GRADIENTES SPOILER
print('\n' + '🎯' * 30 + ' INICIO ANÁLISIS SPOILER ' + '🎯' * 30)

## 1️⃣ Análisis inicial de spoilers creados
checkSpoilerGradients2D(spoiler_x, spoiler_y, sys, sliceThickness, 
                       event_name="ANÁLISIS INICIAL - SPOILERS CREADOS")

## 2️⃣ Cálculo de momentos para evaluación
mx, my = calculateGradientMoments(spoiler_x, spoiler_y, sys, 
                                 moment_name="MOMENTOS INICIALES")

## 3️⃣ Análisis de efectividad de spoiling
analyzeSpoilingEffectiveness(mx, my, sys, sliceThickness, 
                            analysis_name="EVALUACIÓN INICIAL DE EFECTIVIDAD")

print('\n' + '🎯' * 30 + ' FIN ANÁLISIS SPOILER ' + '🎯' * 30)

## Calcular kxmax y verificar los valores del gradiente
[gx, kxmax] = calcularYVerificarKMax(gx, fov, Nx)

## Ajuste de los tiempos y delays de los gradientes, RF y ADC al MCM raster time
[rf, gz, gx] = ajustarTiemposARasterTime(rf, gz, gx, mcm_raster_time)

## 🔧 ANÁLISIS POST-AJUSTE DE TIEMPOS
print('\n' + '⚙️' * 30 + ' ANÁLISIS POST-AJUSTE ' + '⚙️' * 30)

## Verificar si los spoilers fueron afectados por el ajuste de tiempos
checkSpoilerGradients2D(spoiler_x, spoiler_y, sys, sliceThickness, 
                       event_name="POST-AJUSTE DE RASTER TIME")

## Recalcular momentos después del ajuste
mx_post, my_post = calculateGradientMoments(spoiler_x, spoiler_y, sys, 
                                           moment_name="MOMENTOS POST-AJUSTE")

## Comparar efectividad
analyzeSpoilingEffectiveness(mx_post, my_post, sys, sliceThickness, 
                            analysis_name="EFECTIVIDAD POST-AJUSTE")

print('\n' + '⚙️' * 30 + ' FIN ANÁLISIS POST-AJUSTE ' + '⚙️' * 30)

## Cálculo del delay del ADC y ajuste del delay de gx
adc_delay = rf.delay + rf.shape_dur + minRF_to_ADC_time
adc_delay = math.ceil(adc_delay / mcm_raster_time) * mcm_raster_time
gx.delay = adc_delay

## Definición de los puntos de tiempo para el gradiente de lectura (gx) y el ADC
gxa = [0, 1, 1, 0]
gxt = np.cumsum([0, gx.rise_time, gx.flat_time, gx.fall_time])


## Funcion para calcular SamplingTimes con ramp samplig
samplingTimes, rampSamples, flatSamples, dwell, Ncap, T_adc = calculateSamplingTimes(gx, sys, Nx, fov, adc_dur)

## 🔍 VALIDACIÓN COMPLETA DE LA IMPLEMENTACIÓN UTE CON VALORES REALES
print('\n' + '🔬' * 35 + ' VALIDACIÓN UTE ' + '🔬' * 35)
print('🎯 VERIFICANDO IMPLEMENTACIÓN CON PARÁMETROS REALES DEL SISTEMA')

# Obtener parámetros necesarios para validación
Tr_original = float(getattr(gx, "rise_time", 0.0) or 0.0)
gx_amplitude = float(getattr(gx, "amplitude", 18e-3))

# Ejecutar validación completa
validation_results = runCompleteUTEValidation(
    samplingTimes=samplingTimes,
    rampSamples=rampSamples, 
    Tr_original=Tr_original,
    gx_amplitude=gx_amplitude,
    sys=sys,
    adc_dur=adc_dur
)

# Mostrar resumen ejecutivo
printValidationSummary(validation_results)

# Generar recomendaciones de optimización si es necesario
if validation_results['overall_quality'] in ['BUENA', 'PROBLEMÁTICA']:
    generateOptimizationRecommendations(validation_results)

print('\n' + '🔬' * 35 + ' FIN VALIDACIÓN ' + '🔬' * 35)

## 🔍 ANÁLISIS DETALLADO INDIVIDUAL (OPCIONAL - Para debugging)
if validation_results['overall_quality'] != 'EXCELENTE':
    print('\n' + '⚙️' * 25 + ' ANÁLISIS DETALLADO ADICIONAL ' + '⚙️' * 25)
    print('🔧 Ejecutando análisis detallado para identificar posibles mejoras...')
    
    # Análisis detallado del patrón cuadrático
    analyzeQuadraticPattern(samplingTimes, rampSamples, Tr_original)
    
    # Análisis detallado de K-space
    analyzeUTEKSpace(samplingTimes, rampSamples, gx_amplitude)
    
    print('\n' + '⚙️' * 25 + ' FIN ANÁLISIS DETALLADO ' + '⚙️' * 25)

## Configuración del ADC y cálculo de sus parámetros
adc, adc_delay, T_adc, Ncap, dwell = configurarADC(
    rf, gx, samplingTimes, minRF_to_ADC_time, mcm_raster_time, sys
)

## 🔍 VALIDACIÓN POST-CONFIGURACIÓN ADC
print('\n' + '⚙️' * 25 + ' VALIDACIÓN POST-ADC ' + '⚙️' * 25)
print('🔧 Verificando que la configuración ADC mantiene la integridad UTE...')

# Verificar que samplingTimes no fue modificado durante configurarADC
if hasattr(adc, 'sampling_time'):
    adc_sampling_times = adc.sampling_time
    sampling_preserved = np.array_equal(samplingTimes, adc_sampling_times)
    
    print(f"✅ Tiempos de muestreo preservados: {'SÍ' if sampling_preserved else 'NO'}")
    
    if not sampling_preserved:
        print("⚠️ WARNING: Los tiempos de muestreo fueron modificados durante configurarADC")
        print("🔧 Usando tiempos del ADC para validación final...")
        final_sampling_times = adc_sampling_times
    else:
        final_sampling_times = samplingTimes
        print("✅ Usando tiempos originales para validación final")
else:
    print("⚠️ ADC no tiene sampling_time adjunto, usando tiempos originales")
    final_sampling_times = samplingTimes

# Validación rápida post-ADC
print(f"📊 Muestras ADC: {getattr(adc, 'num_samples', Ncap)}")
print(f"📊 Duración ADC: {T_adc*1e3:.3f} ms")
print(f"📊 Dwell ADC: {dwell*1e6:.3f} µs")
print(f"📊 Delay ADC: {getattr(adc, 'delay', adc_delay)*1e3:.3f} ms")

print('✅ Configuración ADC completada exitosamente')
print('\n' + '⚙️' * 25 + ' FIN VALIDACIÓN POST-ADC ' + '⚙️' * 25)

## Visualizar el muestreo
plotGradientTrapezoid(
    gx,
    sys,
    adc=adc,
    rampSamples=rampSamples,
    flatSamples=flatSamples,
    show_kspace=True,
    show=True,
    quality_mode="time"  # evaluar Δt en rampa (denso al inicio)
)


## Cálculo del tiempo de Eco
TE = math.ceil((minRF_to_ADC_time + adc.dwell * ro_discard) / seq.grad_raster_time) * seq.grad_raster_time

## El delayTR lo calcula ejecutarSecuenciaRadial, que es quien conoce la
## duración real de los bloques. Aquí había una copia que no se usaba y que
## sumaba duraciones de eventos concurrentes (gz, gx y rf van en el mismo
## bloque) además de restar el TE: esa fórmula daba TR = 58.040 ms - TE en vez
## de los 60 ms pedidos. Se elimina para que nadie la reutilice.

## Ejecutar la secuencia radial con los parámetros configurados
# Parámetros para Compressed Sensing
# Usar muestreo secuencial (Nyquist completo) cuando factor = 1, aleatorio cuando factor != 1
if cs_undersampling_factor == 1.0:
    random_sampling = False  # Muestreo secuencial uniforme (Nyquist completo)
    print(f'\n🎯 MUESTREO NYQUIST COMPLETO: Factor = {cs_undersampling_factor}')
    print(f'   📐 Saltando Compressed Sensing - Usando muestreo secuencial uniforme')
    print(f'   📊 Nr calculado: {Nr} spokes (fórmula: Nr = ceil(Nr_nyquist * {cs_undersampling_factor})*2)')
else:
    random_sampling = True   # Muestreo aleatorio para CS
    print(f'\n🎲 COMPRESSED SENSING ACTIVADO: Factor = {cs_undersampling_factor}')
    print(f'   🎯 Usando muestreo aleatorio para submuestreo')
    print(f'   📊 Nr calculado: {Nr} spokes (fórmula: Nr = ceil(Nr_nyquist * {cs_undersampling_factor})*2)')

random_seed = 42        # Semilla para reproducibilidad

print(f'\n🚀 CONFIGURACIÓN FINAL:')
print(f'   📊 Submuestreo: {cs_undersampling_factor*100:.1f}% de rayos Nyquist')
print(f'   🎲 Muestreo aleatorio: {"ACTIVADO" if random_sampling else "DESACTIVADO"}')
print(f'   ⚡ Aceleración total: {1/cs_undersampling_factor:.1f}x')

ejecutarSecuenciaRadial(seq, rf, gz, gx, adc, spoiler_x, spoiler_y, spoil_duration_real,
                       Nr, Ndummy, TR, delta_theta, rfSpoilingInc, minRF_to_ADC_time, mcm_raster_time,
                       random_sampling, random_seed, cs_undersampling_factor)

## 🏁 ANÁLISIS FINAL DE SPOILERS EN SECUENCIA
print('\n' + '🚀' * 30 + ' ANÁLISIS FINAL ' + '🚀' * 30)

## Análisis final de los spoilers en la secuencia completa
checkSpoilerGradients2D(spoiler_x, spoiler_y, sys, sliceThickness, 
                       event_name="ESTADO FINAL EN SECUENCIA")

## Momentos finales
mx_final, my_final = calculateGradientMoments(spoiler_x, spoiler_y, sys, 
                                             moment_name="MOMENTOS FINALES")

## Efectividad final del spoiling
analyzeSpoilingEffectiveness(mx_final, my_final, sys, sliceThickness, 
                            analysis_name="EFECTIVIDAD FINAL DE SPOILING")

print('\n' + '🚀' * 30 + ' SPOILING ANALYSIS COMPLETE ' + '🚀' * 30)

## Guardar la secuencia en un archivo
Nx = len(samplingTimes)
guardarSecuencia(seq, fov, Nx, alpha, TR, minRF_to_ADC_time, ro_duration, sys, sliceThickness, cs_undersampling_factor)

## 🏁 VALIDACIÓN FINAL DE LA SECUENCIA COMPLETA
print('\n' + '🏁' * 30 + ' VALIDACIÓN FINAL ' + '🏁' * 30)
print('🎯 VERIFICACIÓN FINAL DE INTEGRIDAD UTE EN SECUENCIA COMPLETA')

# Validación final simplificada
final_validation = runCompleteUTEValidation(
    samplingTimes=final_sampling_times,
    rampSamples=rampSamples,
    Tr_original=Tr_original, 
    gx_amplitude=gx_amplitude,
    sys=sys,
    adc_dur=T_adc
)

# Verificar que la secuencia final mantiene calidad UTE
if final_validation['overall_quality'] == 'EXCELENTE':
    print('🎉 ¡SECUENCIA UTE COMPLETA Y VALIDADA!')
    print('✨ Lista para adquisición de imágenes UTE de alta calidad')
elif final_validation['overall_quality'] == 'BUENA':
    print('👍 Secuencia UTE funcional y lista')
    print('⚡ Rendimiento adecuado para adquisición clínica')
else:
    print('⚠️ ADVERTENCIA: Problemas detectados en la secuencia final')
    print('🔧 Revisar configuración antes de usar en producción')

print('\n' + '🏁' * 30 + ' SECUENCIA LISTA ' + '🏁' * 30)

## plot gradients to check for gaps and optimality of the timing
gw = seq.waveforms_and_times()
plt.figure()
plt.plot(gw[0][0], gw[0][1], gw[1][0], gw[1][1], gw[2][0], gw[2][1])  # plot the entire gradient shape
plt.title('gradient waveforms')

## k-space trajectory calculation y acumulacion de fase
plotKSpaceTrajectory(seq)
#plotFaseGradientes(gx, Nr, delta_theta)

## very optional slow step, but useful for testing during development e.g. for the real TE, TR or for staying within slewrate limits  
rep = seq.test_report()
print(''.join(rep))