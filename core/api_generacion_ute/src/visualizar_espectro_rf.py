import numpy as np
import matplotlib.pyplot as plt

def visualizar_espectro_rf(rf_signal, rf_raster_time, pulso_nombre="Pulso RF"):
    """
    Calcula y visualiza el espectro de frecuencias de un pulso de RF.

    Entradas:
        rf_signal (np.array): La forma de onda del pulso de RF (amplitud en el tiempo).
        rf_raster_time (float): El tiempo de muestreo del pulso de RF (en segundos).
                                También conocido como dwell time del RF.
        pulso_nombre (str, opcional): Nombre del pulso para el título del gráfico.
    """
    if rf_signal is None or len(rf_signal) == 0:
        print("La señal de RF está vacía o no se proporcionó.")
        return

    n_puntos = len(rf_signal)

    # Calcular la Transformada Rápida de Fourier (FFT)
    # np.fft.fft realiza la FFT.
    # np.fft.fftshift centra el componente de frecuencia cero (DC) en el medio del espectro.
    fft_rf = np.fft.fftshift(np.fft.fft(rf_signal))

    # Calcular el espectro de magnitud (amplitud)
    # Se toma el valor absoluto y se normaliza opcionalmente.
    magnitud_fft_rf = np.abs(fft_rf)
    # magnitud_fft_rf = magnitud_fft_rf / np.max(magnitud_fft_rf) # Normalizar a 1 si se desea

    # Crear el eje de frecuencias
    # La frecuencia de muestreo es 1 / rf_raster_time.
    # El rango de frecuencias va de -fs/2 a fs/2.
    # np.fft.fftfreq genera las frecuencias correspondientes a la salida de fft.
    # np.fft.fftshift también se aplica aquí para centrar el eje de frecuencias.
    frecuencias = np.fft.fftshift(np.fft.fftfreq(n_puntos, d=rf_raster_time))

    # --- Visualización ---
    plt.figure(figsize=(10, 6))
    plt.plot(frecuencias / 1000, magnitud_fft_rf) # Frecuencias en kHz
    plt.title(f'Espectro de Frecuencias del {pulso_nombre}')
    plt.xlabel('Frecuencia (kHz)')
    plt.ylabel('Magnitud (unidades arbitrarias)')
    plt.grid(True)
    plt.margins(x=0.05) # Un pequeño margen para que no toque los bordes

    # Resaltar la frecuencia cero
    plt.axvline(0, color='r', linestyle='--', linewidth=0.8, label='Frecuencia Cero (0 Hz)')
    plt.legend()
    
    plt.show()

# --- Ejemplo de uso (asumiendo que tienes rf_pulse de crearPulsoSeleccionCorte) ---
# Necesitarías primero ejecutar tu función crearPulsoSeleccionCorte para obtener rf_pulse
# y el objeto sys_obj.

# if __name__ == '__main__':
#     # Este es un ejemplo hipotético. Necesitas tus propias definiciones.
#     from pypulseq import Opts
#     from pypulseq.make_sinc_pulse import make_sinc_pulse # O tu función crearPulsoSeleccionCorte

#     # 1. Definir el sistema (sys_obj)
#     sys_py_test = Opts(
#         max_grad=18, grad_unit='mT/m',
#         max_slew=30, slew_unit='T/m/s',
#         rf_ringdown_time=20e-6,
#         rf_dead_time=100e-6,
#         adc_dead_time=10e-6,
#         b0=0.55,
#         grad_raster_time=10e-6,
#         rf_raster_time=1e-6  # Tiempo de raster de RF = 1 µs
#     )

#     # 2. Crear un pulso de RF (puedes usar tu función crearPulsoSeleccionCorte aquí)
#     # Aquí, para un ejemplo simple, crearemos un pulso Sinc directamente.
#     # rf_test_pulse, _, _ = make_sinc_pulse(
#     #     flip_angle=np.deg2rad(10),
#     #     duration=0.5e-3, # 500 µs
#     #     slice_thickness=10e-3,
#     #     system=sys_py_test,
#     #     time_bw_product=2,
#     #     return_gz=False # No necesitamos el gradiente para este ejemplo
#     # )
#     # O, si usas tu función:
#     # from <nombre_de_tu_archivo> import crearPulsoSeleccionCorte
#     # rf_test_pulse, _ = crearPulsoSeleccionCorte(10, 0.5e-3, 10e-3, sys_py_test)


#     # 3. Simular una señal de RF para probar la función de espectro
#     # Por ejemplo, un pulso Gaussiano simple centrado en el tiempo
#     duracion_simulada = 1e-3 # 1 ms
#     num_puntos_simulados = int(duracion_simulada / sys_py_test.rf_raster_time)
#     tiempo_simulado = np.linspace(-duracion_simulada/2, duracion_simulada/2, num_puntos_simulados)
#     sigma_simulado = duracion_simulada / 6
#     rf_signal_simulada = np.exp(-0.5 * (tiempo_simulado / sigma_simulado)**2)
#     # Añadir una modulación para descentrarlo y ver el efecto:
#     # frecuencia_offset = 5000 # 5 kHz
#     # rf_signal_simulada = rf_signal_simulada * np.cos(2 * np.pi * frecuencia_offset * tiempo_simulado)


#     # 4. Visualizar su espectro
#     # visualizar_espectro_rf(rf_test_pulse.signal, sys_py_test.rf_raster_time, "Pulso Sinc de Prueba")
#     visualizar_espectro_rf(rf_signal_simulada, sys_py_test.rf_raster_time, "Pulso Gaussiano Simulado")

#     # Para usar con la salida de tu función:
#     # rf_generado, gz_generado = crearPulsoSeleccionCorte(alpha_deg, rf_duration_param, slice_thickness_param, sys_obj)
#     # visualizar_espectro_rf(rf_generado.signal, sys_obj.rf_raster_time, "Pulso RF de crearPulsoSeleccionCorte")

