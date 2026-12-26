import numpy as np
import matplotlib.pyplot as plt


def plotKSpaceTrajectory(seq):
    """
    Genera un gráfico detallado de la trayectoria en el espacio k a partir de un objeto de secuencia PyPulseq.
    Guarda los datos relevantes en un archivo .mat y muestra una visualización detallada.
    """
    # === Cálculo de la trayectoria k ===
    ktraj_adc, ktraj, t_excitation, t_refocusing, t_adc = seq.calculate_kspace()

    # Separar coordenadas x e y
    ktraj_adc_x = ktraj_adc[0, :]
    ktraj_adc_y = ktraj_adc[1, :]
    ktraj_x = ktraj[0, :]
    ktraj_y = ktraj[1, :]

    # Guardar datos en archivo .npz (compatible con la reconstrucción)
    np.savez('ktraj_data.npz',
        ktraj_adc_x=ktraj_adc_x,
        ktraj_adc_y=ktraj_adc_y,
        ktraj_x=ktraj_x,
        ktraj_y=ktraj_y,
        t_adc=t_adc,
        t_ktraj=np.linspace(0, max(t_adc), ktraj.shape[1]),
        t_excitation=t_excitation,
        t_refocusing=t_refocusing
    )

    # === Visualización ===
    plt.figure(figsize=(8, 6))

    # Trazo completo
    plt.plot(ktraj_x, ktraj_y, 'b-', linewidth=1.5)
    plt.plot(ktraj_adc_x, ktraj_adc_y, 'r.', markersize=8)

    # Punto inicial y final
    plt.plot(ktraj_x[0], ktraj_y[0], 'go', markersize=10, markerfacecolor='g')
    plt.plot(ktraj_x[-1], ktraj_y[-1], 'mo', markersize=10, markerfacecolor='m')

    # Flechas de dirección
    dx = np.diff(ktraj_x)
    dy = np.diff(ktraj_y)
    plt.quiver(ktraj_x[:-1], ktraj_y[:-1], dx, dy, angles='xy', scale_units='xy', scale=1, color='b', width=0.002)

    # Configuración de los ejes
    plt.axis('square')
    plt.grid(True)
    plt.box(True)
    plt.title('Trayectoria en el espacio k', fontsize=16, fontweight='bold')
    plt.xlabel('k_x (1/m)', fontsize=14)
    plt.ylabel('k_y (1/m)', fontsize=14)

    # Cálculo de rayos
    num_rays = len(np.unique(np.round(np.angle(ktraj_adc_x + 1j * ktraj_adc_y), 6)))
    points_per_ray = int(len(t_adc) / num_rays) if num_rays != 0 else 0

    # Información adicional
    plt.text(0.02, 0.98, f'Tiempo total: {max(t_adc):.6f} s, Rayos: {num_rays}, Muestras por rayo: {points_per_ray}',
             transform=plt.gca().transAxes, verticalalignment='top', fontsize=10)
    plt.text(0.02, 0.94, f'Puntos de muestreo totales: {ktraj_adc.shape[1]}',
             transform=plt.gca().transAxes, verticalalignment='top', fontsize=10)

    # Barra de color para el tiempo
    scatter = plt.scatter(ktraj_x, ktraj_y, c=np.linspace(0, max(t_adc), ktraj.shape[1]), cmap='jet', s=10)
    cbar = plt.colorbar(scatter)
    cbar.set_label('Tiempo (s)', fontsize=12)

    # Ejes simétricos
    lims = max(np.max(np.abs(plt.xlim())), np.max(np.abs(plt.ylim())))
    plt.xlim(-lims, lims)
    plt.ylim(-lims, lims)

    plt.show()
