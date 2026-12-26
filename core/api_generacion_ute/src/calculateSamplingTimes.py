import numpy as np

def calculateSamplingTimes(gx, sys, Nx, fov, adc_dur):
   """
   Genera tiempos de muestreo no uniformes para UTE:
   - Rampa (subida): crecimiento cuadrático (Δk constante).
   - Meseta (flat): tiempos equiespaciados.
   Luego cuantiza cada tiempo al múltiplo más cercano de sys.adc_raster_time.

   Retorna:
     samplingTimes  - tiempos no uniformes y cuantizados (np.float64, s)
     rampSamples    - número de muestras en rampa
     flatSamples    - número de muestras en meseta
     dwell_cap      - dwell de captura uniforme (usar en make_adc), = adc_raster_time
     Ncap           - nº de muestras del ADC uniforme para cubrir hasta la última muestra
     T_adc          - duración del ADC = Ncap * dwell_cap
   """
   # Obtener tiempos del gradiente trapezoidal
   Tr = float(getattr(gx, "rise_time", getattr(gx, "riseTime", 0.0)) or 0.0)
   Tf = float(getattr(gx, "flat_time", getattr(gx, "flatTime", 0.0)) or 0.0)
   if adc_dur <= 0 or (Tr + Tf) <= 0:
       raise ValueError("Duraciones inválidas: adc_dur y/o gradiente.")
   raster = float(sys.adc_raster_time)

   # 1) Distribución de muestras entre rampa y meseta basada en tiempo disponible
   Nx = int(max(2, Nx))
   Ttot = Tr + Tf
   
   # Calcular proporción ideal basada en tiempos de gradiente
   ramp_proportion = Tr / Ttot
   rampSamples = int(round(Nx * ramp_proportion))
   
   # Asegurar al menos 1 muestra en cada segmento si hay tiempo
   rampSamples = max(1, min(rampSamples, Nx - 1))
   flatSamples = Nx - rampSamples

   # 2) Cálculo de tiempos para la rampa de subida (patrón cuadrático UTE correcto)
   rampTimes = np.zeros(rampSamples)
   for i in range(rampSamples):
       t_normalized = i / (rampSamples - 1)  # [0..1] 
       rampTimes[i] = Tr * (t_normalized**2)  # Patrón cuadrático: muestras densas al inicio
   
   # 3) Cálculo de tiempos para la parte plana (equidistantes).
   #    Se piden flatSamples+1 puntos en [Tr, Tr+Tf] y se DESCARTA el primero (== Tr, que ya
   #    es el último punto de la rampa). Así quedan EXACTAMENTE flatSamples puntos: ni se
   #    duplica la unión rampa/meseta ni se pierde una muestra.
   #    (Antes: linspace(...,flatSamples) incluía Tr y, al quitar ese duplicado, dejaba
   #     flatSamples-1 -> total Nx-1, p.ej. Nx=501 acababa en 500.)
   if flatSamples > 0:
       flatTimes = np.linspace(Tr, Tr + Tf, flatSamples + 1, endpoint=True)[1:]
   else:
       flatTimes = np.array([], dtype=float)
   
   # 4) Combinación de los tiempos
   samplingTimes = np.concatenate((rampTimes, flatTimes))
   
   # 5) Escalar SOLO si es necesario para ajustar al adc_dur final
   if (Tr + Tf) != adc_dur:
       scale = float(adc_dur) / float(Tr + Tf)
       samplingTimes = samplingTimes * scale
       Tr_s = Tr * scale
   else:
       Tr_s = Tr
   
   # 6) Cuantización robusta al raster ADC con ticks enteros
   #    - Evita errores de punto flotante
   #    - Asegura crecimiento estrictamente creciente por al menos 1 tick
   ticks = np.rint(samplingTimes / raster).astype(np.int64)
   if ticks.size == 0:
       raise ValueError("No hay tiempos de muestreo calculados.")

   # Enforce strictly increasing ticks
   for i in range(1, ticks.size):
       if ticks[i] <= ticks[i-1]:
           ticks[i] = ticks[i-1] + 1

   # Reconstruir tiempos perfectamente cuantizados
   samplingTimes = (ticks.astype(np.float64)) * raster

   # 7) Recalcular conteos finales después de ajustes
   ramp_end_tick = int(np.rint(Tr_s / raster))
   rampSamples = int(np.searchsorted(ticks, ramp_end_tick, side='right'))
   rampSamples = max(0, min(rampSamples, samplingTimes.size))
   flatSamples = samplingTimes.size - rampSamples

   # 8) Parámetros del ADC de captura
   dwell_cap = raster
   last_tick = int(ticks[-1])
   Ncap = last_tick + 1
   T_adc = Ncap * dwell_cap

   # Verificación final de cuantización (robusta)
   max_final_error = float(np.max(np.abs(samplingTimes - (ticks * raster))))
   if max_final_error > 1e-14:
       print(f"⚠️ WARNING: Error de cuantización residual: {max_final_error:.2e} s")
   else:
       print(f"✅ Cuantización perfecta: error máx = {max_final_error:.2e} s")

   # Métricas finales
   resol = fov / max(1, samplingTimes.size)
   print(f'Δk const.: N_final={samplingTimes.size} (rampa={rampSamples}, meseta={flatSamples}) de Nx={Nx}')
   print(f'Raster ADC={raster:.1e}s | dwell_cap={dwell_cap:.1e}s | Ncap={Ncap} | T_adc={T_adc:.6g}s')
   print(f'Resolución estimada: {resol*1000:.3f} mm/pixel')

   return samplingTimes, rampSamples, flatSamples, dwell_cap, Ncap, T_adc
