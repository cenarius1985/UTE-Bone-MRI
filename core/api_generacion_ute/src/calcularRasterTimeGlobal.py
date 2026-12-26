def calcularRasterTimeGlobal(sys):
   # Crea un Raster Time Global calculando el mínimo común múltiplo
   # de los raster times de los gradientes, RF y ADC
   
   #adc_raster_time = 1e-7  # 100ns (Siemens ADC raster)
   
   # Definir los raster times en nanosegundos (ns)
   grad_raster_time_ns = round(sys.grad_raster_time * 1e9)  # Gradiente: 10000 ns
   rf_raster_time_ns = round(sys.rf_raster_time * 1e9)      # RF: 1000 ns
   adc_raster_time_ns = round(sys.adc_raster_time * 1e9)        # ADC: 100 ns
   
   # Calcular el mínimo común múltiplo (MCM) de los raster times en nanosegundos
   # Usando la librería math de Python para lcm
   import math
   mcm_raster_time_ns = math.lcm(math.lcm(grad_raster_time_ns, rf_raster_time_ns), adc_raster_time_ns)
   
   # Convertir el MCM raster time de vuelta a segundos
   mcm_raster_time = mcm_raster_time_ns * 1e-9
   
   return mcm_raster_time