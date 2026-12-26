import math
def ajustarParametros(fov, Nx0, oversamplingRadial, cs_undersampling_factor=1.0):
   # Ajustar Nx considerando el oversampling radial
   # En UTE radial, Nx es el número de puntos por spoke después del oversampling
   Nx = round(Nx0 * oversamplingRadial)
   
   # Calcular la resolución espacial real basada en FOV y Nx original
   resolucion_deseada = fov / Nx   
   # Calcular Nr usando el criterio de Nyquist para muestreo radial.
   # Nr >= π * Nx para evitar aliasing.
   # Se divide por 2 porque el bucle de adquisición principal (for c in range(2))
   # adquiere dos spokes por cada TR, duplicando efectivamente el número de proyecciones.
   Nr_nyquist = math.ceil(math.pi * Nx / 2)
   
   # Aplicar factor de submuestreo para Compressed Sensing
   Nr = math.ceil(Nr_nyquist * cs_undersampling_factor)*2
   
   # Calcular el incremento angular entre spokes
   delta_theta = 2 * math.pi / Nr
   
   # Mostrar los resultados
   print(f'\n--- Parámetros de Adquisición Ajustados ---')
   print(f'Nx (resolución base): {Nx0}')
   print(f'Oversampling Radial: {oversamplingRadial}x')
   print(f'Nx ajustado (puntos por spoke): {Nx}')
   print(f'📐 CRITERIO DE NYQUIST:')
   print(f'   Nr Nyquist requerido: {Nr_nyquist} spokes')
   print(f'🎯 COMPRESSED SENSING:')
   print(f'   Factor submuestreo: {cs_undersampling_factor*100:.1f}%')
   print(f'   Nr final (CS): {Nr} spokes')
   print(f'   Reducción de rayos: {(1-cs_undersampling_factor)*100:.1f}%')
   print(f'   Total adquirido: {Nr * 2} proyecciones')
   print(f'Resolución deseada: {resolucion_deseada * 1000:.3f} mm/pixel')
   print(f'Incremento Angular (delta): {delta_theta:.4f} radianes')
   
   if cs_undersampling_factor < 1.0:
       print(f'⚡ ACELERACIÓN CS: {1/cs_undersampling_factor:.1f}x más rápido')
       print(f'⏱️  Tiempo ahorrado: {(1-cs_undersampling_factor)*100:.1f}%')
   elif cs_undersampling_factor == 1.0:
       print(f'📊 MUESTREO COMPLETO: Sin aceleración CS')
   else:
       print(f'📈 SOBREMUESTREO: {cs_undersampling_factor:.1f}x del criterio Nyquist')
   
   return Nx, Nr, delta_theta