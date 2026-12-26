import numpy as np
import matplotlib.pyplot as plt
from pypulseq.convert import convert  # ← usar convert de PyPulseq

def plotGradientTrapezoid(
    gx,
    sys,
    samplingTimes=None,
    rampSamples=None,
    flatSamples=None,
    adc=None,
    show_kspace=True,
    show=True,
    quality_mode="k"  # 'k' = uniformidad en k-space (actual), 'time' = linealidad Δt en rampa
):
    """
    Visualiza:
      - Gradiente trapezoidal y puntos de muestreo reales.
      - k(t) físico (ciclos/m) y los puntos muestreados.
      - Distribución en k-space para verificar uniformidad del muestreo.

    Prioridad de tiempos:
      1) adc.sampling_time (si se pasa adc)
      2) samplingTimes (los devueltos por calculateSamplingTimes)
    """
    # 1) Tiempos reales (no se crean tiempos nuevos de muestreo)
    if adc is not None and hasattr(adc, "sampling_time") and adc.sampling_time is not None:
        st = np.asarray(adc.sampling_time, dtype=float)
    else:
        if samplingTimes is None:
            raise ValueError("No se recibieron tiempos de muestreo ni ADC.")
        st = np.asarray(samplingTimes, dtype=float)
    st = np.unique(st)

    # 2) Parámetros del gradiente y del sistema (convertir unidades con convert)
    A_native = float(getattr(gx, "amplitude", 0.0) or 0.0)  # amplitud tal como fue creada
    Tr = float(getattr(gx, "rise_time", 0.0) or 0.0)
    Tf = float(getattr(gx, "flat_time", 0.0) or 0.0)
    Ttot = Tr + Tf
    if Ttot <= 0:
        raise ValueError("Gradiente inválido: rise_time + flat_time <= 0")

    gamma_hz_per_T = float(getattr(sys, "gamma", 42.576e6))  # Hz/T
    from_unit = str(getattr(sys, "grad_unit", "Hz/m"))  # 'Hz/m', 'mT/m', etc.

    # Convertir a las dos vistas necesarias:
    # - A_Hzpm: para k(t) en ciclos/m (Hz = ciclos/seg)
    # - A_mTpm: para mostrar amplitud en el panel del gradiente
    try:
        A_Hzpm = float(convert(A_native, from_unit=from_unit, to_unit='Hz/m', gamma=gamma_hz_per_T))
    except Exception:
        A_Hzpm = float(A_native) if from_unit == 'Hz/m' else float(convert(A_native, from_unit='mT/m', to_unit='Hz/m', gamma=gamma_hz_per_T))
    try:
        A_mTpm = float(convert(A_native, from_unit=from_unit, to_unit='mT/m', gamma=gamma_hz_per_T))
    except Exception:
        A_mTpm = float(A_native) if from_unit == 'mT/m' else float(convert(A_native, from_unit='Hz/m', to_unit='mT/m', gamma=gamma_hz_per_T))

    # Función k(t) en ciclos/m usando A en Hz/m:
    # t <= Tr: k(t) = A * t^2 / (2*Tr)
    # t >  Tr: k(t) = A * (t - Tr/2)
    def k_cyc_per_m(t):
        t = np.asarray(t, dtype=float)
        if Tr > 0:
            return np.where(t <= Tr, A_Hzpm * (t**2) / (2.0 * Tr), A_Hzpm * (t - Tr / 2.0))
        else:
            return A_Hzpm * t

    # 3) Figura
    if show_kspace:
        fig = plt.figure(num="UTE: Gradiente, k(t) y Δk", figsize=(15, 4))
        gs = fig.add_gridspec(1, 3, width_ratios=[1.1, 1.1, 0.8])
        ax_g = fig.add_subplot(gs[0, 0])
        ax_k = fig.add_subplot(gs[0, 1])
        ax_dk = fig.add_subplot(gs[0, 2])
    else:
        fig = plt.figure(num="UTE: Gradiente ADC", figsize=(6, 4))
        ax_g = fig.add_subplot(1, 1, 1)

    # 4) Panel 1: gradiente + puntos (amplitud en mT/m)
    t_grad = np.array([0.0, Tr, Tr + Tf]) * 1e6
    g_grad = np.array([0.0, A_mTpm, A_mTpm])
    ax_g.plot(t_grad, g_grad, 'b-', linewidth=2, label='Gradiente (ADC)')
    ax_g.axvline(x=Tr * 1e6, color='k', linestyle='--', alpha=0.7, label='Fin de rampa')

    # Determinar r y f solo para anotación/color (si no vienen)
    N = len(st)
    r = int(rampSamples) if rampSamples is not None else (int(np.sum(st <= Tr + 1e-12)) if Tr > 0 else 0)
    r = max(0, min(r, N))
    f = int(flatSamples) if flatSamples is not None else (N - r)
    if r + f > N:
        f = N - r

    # Recorte visible y máscaras
    vis_mask = (st >= 0) & (st <= Ttot)
    st_vis = st[vis_mask]
    t_us = st_vis * 1e6

    ramp_mask = np.zeros_like(st_vis, dtype=bool); ramp_mask[:min(r, st_vis.size)] = True
    flat_mask = np.zeros_like(st_vis, dtype=bool); 
    if st_vis.size > 0:
        flat_mask[min(r, st_vis.size):min(r+f, st_vis.size)] = True

    # Amplitud en cada muestra (mT/m)
    if Tr > 0:
        g_st = np.where(st_vis <= Tr, A_mTpm * (st_vis / Tr), A_mTpm)
    else:
        g_st = np.full_like(st_vis, A_mTpm)

    if np.any(ramp_mask):
        ax_g.scatter(t_us[ramp_mask], g_st[ramp_mask], s=22, c='tab:orange', label='Muestras rampa')
    if np.any(flat_mask):
        ax_g.scatter(t_us[flat_mask], g_st[flat_mask], s=22, c='tab:green', label='Muestras meseta')

    # Conteos reales sobre la ventana visible [0, Tr+Tf]
    N_total_vis = int(st_vis.size)
    N_rampa_vis = int(np.sum(st_vis <= Tr + 1e-12))
    N_plano_vis = N_total_vis - N_rampa_vis

    ax_g.set_title(f'Gradiente durante ADC  |  N total: {N_total_vis}  |  Rampa: {N_rampa_vis}  |  Plano: {N_plano_vis}')
    ax_g.set_xlabel('Tiempo (µs)')
    ax_g.set_ylabel('Amplitud (mT/m)')
    ax_g.grid(True, alpha=0.3)
    ax_g.set_xlim([0, (Tr + Tf) * 1e6])
    ax_g.legend(loc='best')

    # 5) Panel 2: k(t) físico + puntos muestreados (ciclos/m)
    if show_kspace:
        # Curva continua solo para referencia visual (no altera los puntos reales)
        t_dense = np.linspace(0, Ttot, 600)
        ax_k.plot(t_dense * 1e6, k_cyc_per_m(t_dense), 'm-', linewidth=2, label='k(t)')

        if st_vis.size:
            k_st = k_cyc_per_m(st_vis)
            ax_k.scatter(t_us, k_st, s=20, c='m', edgecolor='k', linewidths=0.3, label='k en muestras')

            # Mostrar k_max en el título secundario
            k_max = k_st[-1]
            ax_k.set_title(f'k(t) (ciclos/m)   k_max={k_max:,.3f}', fontsize=10)

        ax_k.axvline(x=Tr * 1e6, color='k', linestyle='--', alpha=0.7)
        ax_k.set_xlabel('Tiempo (µs)')
        ax_k.set_ylabel('k (ciclos/m)')
        ax_k.grid(True, alpha=0.3)
        ax_k.set_xlim([0, (Tr + Tf) * 1e6])
        ax_k.legend(loc='best')

        # 6) Panel 3: Distribución/calidad
        if st_vis.size >= 2:
            # Calcular posiciones en k-space
            k_positions = k_cyc_per_m(st_vis)
            
            if quality_mode == "time":
                # Calidad temporal: Δt de rampa debería crecer casi linealmente (patrón cuadrático)
                st_ramp = st_vis[st_vis <= (Tr + 1e-12)]
                if st_ramp.size >= 3:
                    dt = np.diff(st_ramp)
                    x = np.arange(dt.size, dtype=float)
                    mx, my = np.mean(x), np.mean(dt)
                    denom = np.sum((x - mx)**2)
                    if denom > 0:
                        a = np.sum((x - mx) * (dt - my)) / denom
                        b = my - a * mx
                        ss_res = np.sum((dt - (a*x + b))**2)
                        ss_tot = np.sum((dt - my)**2)
                        r2 = 1 - (ss_res / ss_tot) if ss_tot > 0 else 1.0
                    else:
                        a, b, r2 = 0.0, float(dt[0]), 0.0
                    growth = float(dt[-1] / max(dt[0], 1e-30))
                    if r2 >= 0.995 and growth >= 1.5:
                        quality = 'Excelente'
                    elif r2 >= 0.99 and growth >= 1.3:
                        quality = 'Bueno'
                    elif r2 >= 0.95 and growth >= 1.1:
                        quality = 'Aceptable'
                    else:
                        quality = 'Deficiente'
                    ax_dk.set_title(f'Δt en rampa — {quality} (R²={r2:.3f}, x{growth:.2f})', fontsize=10)
                    try:
                        ax_dk.plot(t_us[1:len(dt)+1], dt*1e9, 'o-', color='tab:purple', label='Δt (ns)')
                        ax_dk.set_xlabel('Tiempo (µs)')
                        ax_dk.set_ylabel('Δt (ns)')
                        ax_dk.legend(loc='best')
                    except Exception:
                        pass
                else:
                    ax_dk.set_title('Δt en rampa — muestras insuficientes', fontsize=10)
                    ax_dk.axis('off')
            else:
                # Crear histograma de densidad en k-space (modo por defecto)
                n_bins = min(20, len(k_positions)//3)  # Número adaptativo de bins
                if n_bins > 1:
                    counts, bin_edges = np.histogram(k_positions, bins=n_bins)
                    bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2
                    ax_dk.bar(bin_centers, counts, width=np.diff(bin_edges)[0]*0.8, 
                              color='tab:green', alpha=0.7, label='Densidad de muestras')
                    ideal_density = len(k_positions) / n_bins
                    ax_dk.axhline(ideal_density, color='red', linestyle='--', 
                                  linewidth=2, label=f'Ideal uniforme ({ideal_density:.1f})')
                    uniformity = 1 - (np.std(counts) / np.mean(counts)) if np.mean(counts) > 0 else 0
                    ax_dk.set_title(f'Distribución k-space (Uniformidad: {uniformity:.2f})', fontsize=10)
                else:
                    # Si hay pocas muestras, mostrar posiciones directamente
                    ax_dk.scatter(k_positions, np.ones_like(k_positions), 
                                  c='tab:green', s=50, alpha=0.7, label='Posiciones k')
                    ax_dk.set_title('Posiciones en k-space', fontsize=10)
                    ax_dk.set_ylim(0.5, 1.5)
            
            ax_dk.set_xlabel('k (ciclos/m)')
            ax_dk.set_ylabel('Número de muestras')
            ax_dk.grid(True, alpha=0.3)
            ax_dk.legend(loc='best')
        else:
            ax_dk.axis('off')

    plt.tight_layout()
    if show:
        plt.show()

    return (fig, (ax_g, ax_k, ax_dk)) if show_kspace else (fig, ax_g)
