import numpy as np
from pypulseq.make_label import make_label
from pypulseq.make_delay import make_delay
from pypulseq.calc_duration import calc_duration
from copy import deepcopy


def analizar_distribucion_angular(angles, titulo="Distribución Angular"):
    """
    Analiza y muestra estadísticas de la distribución de ángulos para CS.
    """
    angles_deg = angles * 180 / np.pi
    print(f"\n📊 {titulo}")
    print(f"   Número de rayos: {len(angles)}")
    print(f"   Rango: {np.min(angles_deg):.1f}° - {np.max(angles_deg):.1f}°")
    print(f"   Media: {np.mean(angles_deg):.1f}°")
    print(f"   Desv. estándar: {np.std(angles_deg):.1f}°")
    
    # Calcular diferencias angulares mínimas para evaluar incoherencia
    sorted_angles = np.sort(angles_deg)
    diffs = np.diff(sorted_angles)
    print(f"   Diferencia angular mínima: {np.min(diffs):.1f}°")
    print(f"   Diferencia angular promedio: {np.mean(diffs):.1f}°")


def ejecutarSecuenciaRadial(seq, rf, gz, gx, adc,
                            spoiler_x, spoiler_y, spoil_duration_real,
                            Nr, Ndummy, TR, delta_theta, rfSpoilingInc,
                            minRF_to_ADC_time, mcm_raster_time,
                            random_sampling=True, random_seed=42, cs_undersampling_factor=1.0):
    """
    Ejecuta la secuencia UTE con adquisición radial, incluyendo dummy scans,
    spoiling de RF y opcionalmente muestreo aleatorio para Compressed Sensing.
    
    Parámetros adicionales para Compressed Sensing:
    - random_sampling: Si True, usa muestreo aleatorio para CS. Si False, usa muestreo secuencial.
    - random_seed: Semilla para reproducibilidad del muestreo aleatorio.
    - cs_undersampling_factor: Factor de submuestreo CS. Si = 1.0, fuerza muestreo Nyquist completo.
    """

    # Inicialización de las variables para spoiling de RF
    rf_phase = 0
    rf_inc = 0

    # Forzar muestreo Nyquist completo uniforme cuando factor = 1
    if cs_undersampling_factor == 1.0:
        print(f"🎯 MUESTREO NYQUIST COMPLETO: Factor = {cs_undersampling_factor}")
        print(f"   📐 Saltando Compressed Sensing - Usando muestreo secuencial uniforme")
        print(f"   🔢 Nr = {Nr} spokes (calculado con Nr = ceil(Nr_nyquist * {cs_undersampling_factor})*2)")
        random_sampling = False  # Forzar muestreo secuencial
        random_angles = None
    elif random_sampling:
        print(f"🎲 Iniciando muestreo aleatorio para Compressed Sensing (semilla: {random_seed})")
        print(f"   🎯 Factor submuestreo: {cs_undersampling_factor}")
        np.random.seed(random_seed)  # Para reproducibilidad
        # Generar ángulos aleatorios uniformemente distribuidos en [0, 2π)
        random_angles = np.random.uniform(0, 2 * np.pi, Nr)
        print(f"   Generados {Nr} ángulos aleatorios")
        print(f"   Rango angular: {np.min(random_angles)*180/np.pi:.1f}° - {np.max(random_angles)*180/np.pi:.1f}°")
        
        # Analizar distribución para validar criterios de CS
        analizar_distribucion_angular(random_angles, "Muestreo Aleatorio CS")
        
    else:
        print(f"📐 Usando muestreo secuencial con delta_theta = {delta_theta*180/np.pi:.2f}°")
        random_angles = None

    # Colocar marcador para dummy scans si es necesario
    if Ndummy > 0:
        label_dummy_on = make_label('AVG', 'SET', 1)
        seq.add_block(label_dummy_on)

    # Ciclo principal de adquisición
    for i in range(-Ndummy + 1, Nr + 1):
        # Marcar el final de los dummy scans
        if Ndummy > 0 and i == 1:
            label_dummy_off = make_label('AVG', 'SET', 0)
            seq.add_block(label_dummy_off)

        # Ciclo para alternar slices (2 slices por TR)
        for c in range(2):
            # RF spoiling: incremento de fase para RF y ADC
            rf.phase_offset = rf_phase / 180 * np.pi
            adc.phase_offset = rf_phase / 180 * np.pi
            rf_inc = (rf_inc + rfSpoilingInc) % 360.0
            rf_phase = (rf_phase + rf_inc) % 360.0

            # Alternar slice invirtiendo la amplitud del gradiente
            gz.amplitude = -gz.amplitude

            # Ángulo para trayectoria radial (aleatorio o secuencial)
            if random_sampling and i > 0:  # Solo para adquisiciones reales (no dummy)
                # Usar ángulo aleatorio para Compressed Sensing
                phi = random_angles[i - 1]  # i-1 porque i empieza en 1 para adquisiciones reales
                if i <= 10:  # Mostrar los primeros 10 ángulos para verificación
                    print(f"Adquisición {i}: φ = {phi*180/np.pi:.1f}°")
                elif i == Nr:  # Mostrar el último ángulo
                    print(f"Adquisición final {i}: φ = {phi*180/np.pi:.1f}°")
            else:
                # Muestreo secuencial tradicional (para dummy scans o modo secuencial)
                phi = delta_theta * (i - 1)

            # Rotar gradientes de lectura
            grc = deepcopy(gx)
            grs = deepcopy(gx)
            grc.amplitude = gx.amplitude * np.cos(phi)
            grs.amplitude = gx.amplitude * np.sin(phi)
            grs.channel = 'y'

            # Rotar gradientes de spoiler para seguir misma dirección
            spoiler_rot_x = deepcopy(spoiler_x)
            spoiler_rot_y = deepcopy(spoiler_y)
            spoiler_rot_x.amplitude = spoiler_x.amplitude * np.cos(phi)
            spoiler_rot_y.amplitude = spoiler_y.amplitude * np.sin(phi)
            spoiler_rot_y.channel = 'y'

            # Adquisición real o dummy scan
            if i > 0:
                eventos_lectura = (rf, gz, grc, grs, adc)
            else:
                eventos_lectura = (rf, gz, grc, grs)
            seq.add_block(*eventos_lectura)
            seq.add_block(spoiler_rot_x, spoiler_rot_y)

            # Delay TR para completar el tiempo de repetición.
            #
            # OJO: el tiempo gastado es la duración REAL de los bloques ya
            # añadidos, y dentro de un bloque los eventos van EN PARALELO. Su
            # duración es el MÁXIMO, no la suma — que es justo lo que devuelve
            # `calc_duration` cuando se le pasan varios eventos.
            #
            # La versión anterior sumaba `calc_duration(gz) + calc_duration(gx)
            # + rf.delay + rf.shape_dur + minRF_to_ADC_time`, y los cuatro van
            # en el MISMO `add_block`: se solapan. Además restaba el TE
            # (`minRF_to_ADC_time`) del relleno dando por hecho que alargaba el
            # bloque. Resultado medido sobre los 12 TE del protocolo:
            #
            #     TR real = 58.040 ms - TE      (en vez de los 60 ms pedidos)
            #
            # o sea de 58.0 ms a 33.0 ms según subía el TE. Confirmado por tres
            # vías independientes: `t_excitation` de los .mat, los
            # `mdh.TimeStamp` de los .dat ya adquiridos, y el `TotalDuration`
            # que el propio generador escribe en el .seq.
            #
            # Importa porque el TR gobierna la saturación T1: con alfa=30° y
            # T1=600 ms, el eco de 25 ms perdía un 31 % de señal sin que el T2*
            # interviniera, y el ajuste lo absorbía como decaimiento. Lo cubre
            # tests/test_tr_constante.py
            tiempo_usado = (calc_duration(*eventos_lectura)
                            + calc_duration(spoiler_rot_x, spoiler_rot_y))

            delayTR_adjusted = np.ceil((TR - tiempo_usado) / mcm_raster_time) * mcm_raster_time
            if delayTR_adjusted < 0:
                raise ValueError(
                    f"TR={TR*1e3:.2f} ms no alcanza: los bloques ya ocupan "
                    f"{tiempo_usado*1e3:.2f} ms (TE={minRF_to_ADC_time*1e3:.2f} ms). "
                    "Subir el TR o bajar el TE."
                )
            seq.add_block(make_delay(delayTR_adjusted))

    # Retornar el último valor de los gradientes rotados para diagnóstico
    magnitud_total = np.sqrt(grc.amplitude**2 + grs.amplitude**2)

    # Imprimir información de tiempos
    tiempo_efectivo = gx.flat_time + (gx.rise_time + gx.fall_time) / 2
    print(f'Tiempo efectivo usado en kmax: {tiempo_efectivo * 1e3:.3f} ms')

    # Verificar timing
    ok, error_report = seq.check_timing()
    if ok:
        print('✅ Timing check passed successfully')
    else:
        print('❌ Timing check failed! Error listing follows:')
        for err in error_report:
            print(err)
    
    # Información sobre Compressed Sensing
    if random_sampling:
        print('\n🔬 COMPRESSED SENSING HABILITADO')
        print('   ✅ Muestreo aleatorio implementado para incoherencia en k-space')
        print('   ✅ Distribución uniforme optimiza criterios de esparsidad')
        print('   ✅ Semilla fija garantiza reproducibilidad')
        print('   📈 Beneficios: Menor tiempo de adquisición, mejor SNR')
        print('   🔧 Para reconstrucción: Usar algoritmos CS (BART, iterative, etc.)')
    else:
        print('\n📐 MUESTREO SECUENCIAL TRADICIONAL')
        print('   ℹ️  Para activar CS: Cambiar random_sampling=True en main.py')
