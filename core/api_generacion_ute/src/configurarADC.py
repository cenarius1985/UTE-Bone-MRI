import numpy as np
from pypulseq.make_adc import make_adc

def configurarADC(rf, gx, samplingTimes, minRF_to_ADC_time, mcm_raster_time, sys):
    """
    Crea un ADC con:
      - num_samples = Nxo (len(samplingTimes))
      - duration = Nxo * (m * adc_raster_time), con m elegido para cubrir la última muestra
    
    NOTA: samplingTimes debe venir ya cuantizado al raster ADC desde calculateSamplingTimes
    
    VALIDACIÓN: Incluye verificación de integridad del patrón UTE
    """
    print(f'\n🔧 CONFIGURANDO ADC CON PATRÓN UTE')
    print(f'📊 Muestras de entrada: {len(samplingTimes)}')
    
    # Delay del ADC (alineado al raster global)
    adc_delay = rf.delay + rf.shape_dur + minRF_to_ADC_time
    adc_delay = np.ceil(adc_delay / mcm_raster_time) * mcm_raster_time
    gx.delay = adc_delay

    # Usar tiempos tal como vienen (ya cuantizados desde calculateSamplingTimes)
    raster = float(sys.adc_raster_time)
    st = np.asarray(samplingTimes, dtype=float)
    
    # 🔍 VALIDACIÓN DE ENTRADA
    print(f'🔍 Validando tiempos de entrada...')
    
    # Verificar que están correctamente cuantizados
    ticks = np.round(st / raster).astype(int)
    if ticks.size == 0:
        raise ValueError("samplingTimes vacío.")
    
    # Verificación de cuantización
    quantization_errors = st % raster
    max_quant_error = np.max(quantization_errors)
    perfect_quantization = max_quant_error < 1e-12
    
    print(f'   ✅ Cuantización: {"PERFECTA" if perfect_quantization else "PROBLEMÁTICA"}')
    print(f'   📏 Error máx cuantización: {max_quant_error:.2e} s')
    
    # Verificar orden creciente
    strictly_increasing = np.all(np.diff(st) > 0)
    print(f'   ✅ Orden creciente: {"SÍ" if strictly_increasing else "NO"}')
    
    if not strictly_increasing:
        print(f'   ⚠️ WARNING: Tiempos no están en orden estrictamente creciente')
    
    Nxo = int(st.size)
    last_tick = int(ticks[-1])

    # Elegir m para que (Nxo-1)*m >= last_tick  -> cubrir la última muestra
    denom = max(1, Nxo - 1)
    m = max(1, int(np.ceil(last_tick / denom)))
    dwell = m * raster
    adc_dur = Nxo * dwell  # duration alineada -> dwell múltiplo exacto del raster

    # Crear el ADC (modo num_samples + duration)
    adc = make_adc(num_samples=Nxo, duration=adc_dur, delay=adc_delay, system=sys)

    # Adjuntar los tiempos no uniformes (tal como vienen de calculateSamplingTimes)
    adc.sampling_time = st
    
    # 🔍 VALIDACIÓN DE SALIDA
    print(f'🔍 Validando configuración ADC...')
    print(f'   📊 Muestras ADC: {getattr(adc, "num_samples", Nxo)}')
    
    # Usar adc_dur calculada en lugar de adc.duration que podría no existir
    print(f'   ⏱️ Duración ADC: {adc_dur*1e3:.3f} ms')
    print(f'   📏 Dwell uniforme: {dwell*1e6:.2f} µs')
    print(f'   🎯 Factor m: {m}')
    
    # Verificar que el último tiempo cabe en la duración
    time_fits = st[-1] <= adc_dur
    print(f'   ✅ Último tiempo cabe: {"SÍ" if time_fits else "NO"}')
    
    if not time_fits:
        print(f'   ⚠️ WARNING: Último tiempo ({st[-1]*1e6:.2f} µs) > duración ADC ({adc_dur*1e6:.2f} µs)')

    print(f'ADC -> modo duration | Nxo: {Nxo}, dwell: {dwell*1e6:.2f} µs, duration: {adc_dur*1e3:.3f} ms, m={m}')
    if Nxo >= 2:
        print(f'Δt(0-1) objetivo: {(st[1]-st[0])*1e6:.2f} µs')
    
    # Verificación final del patrón UTE
    if len(st) > 10:  # Solo si hay suficientes muestras
        # Verificar si los primeros tiempos siguen patrón cuadrático
        first_10 = st[:10]
        indices = np.arange(10)
        
        # Normalizar y verificar patrón t²
        if first_10[-1] > 0:
            t_norm = first_10 / first_10[-1]
            t_expected = (indices / 9)**2
            max_dev = np.max(np.abs(t_norm - t_expected))
            
            pattern_ok = max_dev < 0.1  # Tolerancia del 10%
            print(f'   ✅ Patrón UTE detectado: {"SÍ" if pattern_ok else "PROBLEMÁTICO"}')
            if not pattern_ok:
                print(f'   ⚠️ Desviación máxima del patrón t²: {max_dev*100:.2f}%')
    
    print(f'✅ ADC configurado exitosamente con patrón UTE')

    # Para compatibilidad con retornos previos
    T_adc = adc_dur
    Ncap = Nxo
    dwell_cap = dwell
    return adc, adc_delay, T_adc, Ncap, dwell_cap
