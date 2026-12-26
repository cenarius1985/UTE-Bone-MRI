from scipy.stats import pearsonr, spearmanr
import pandas as pd
import numpy as np
from scipy.optimize import curve_fit, minimize

from utils_relajacion import detectar_topes
from scipy.special import i0e, i1e
from typing import Optional, Dict
import warnings

warnings.filterwarnings('ignore')


# =============================================================================
# CONSTANTES FÍSICAS — Adquisición UTE multi-eco a 0.55 T
# =============================================================================
#
# Δf agua-grasa = γ · ΔB · B0   con ΔB ≈ -3.5 ppm  →  Δf ≈ 82 Hz a 0.55 T.
#
# Período de cancelación entre agua y grasa (modelo de un solo pico de grasa):
#   |S_w + S_f·e^{i·2π·Δf·TE}|² alcanza mínimo cuando cos(2π·Δf·TE) = -1, es decir
#   TE_out-of-phase = (2k+1) / (2·Δf)  → primer mínimo a TE ≈ 1/(2·82) ≈ 6.1 ms
#   y máximos (in-phase) en TE = k/Δf ≈ 12.2 ms, 24.4 ms, ...
#
# Estas constantes se exponen módulo-level para que cualquier servicio (pixel-wise
# o por ROI) las consuma sin duplicarlas. NO modificar sin re-calibrar el ajuste.
# =============================================================================
WATER_FAT_OFFSET_HZ_055T: float = 82.0
SIGNAL_CANCELLATION_FIRST_MS: float = 6.1   # primer TE out-of-phase a 0.55 T
SIGNAL_INPHASE_PERIOD_MS: float = 12.2      # período entre in-phase consecutivos
T2_FAT_MARROW_055T_US: float = 80_000.0     # T2* típico de grasa medular a 0.55 T


class RelajacionTransversalMono:
    """
    Clase para análisis de relajación transversal (T2*) mono-exponencial
    con modelo Rician de ruido.

    Modelos disponibles
    -------------------
      * ``ajustar_modelo_sqrt_ruido``       — mono Rician (3 params: S0, T2, σ)
      * ``ajustar_modelo_ls_mono``          — mono Rician LS con multi-start
      * ``ajustar_modelo_mle_mono``         — mono Rician MLE
      * ``ajustar_modelo_mono_grasa_rician`` — mono Rician + contaminación
        partial-volume grasa a 0.55 T (4 params: S0, T2_w, σ, fat_fraction)
    """

    def __init__(self, archivo_datos: str = None, tipo_tejido: str = None, configuracion_personalizada: Dict = None):
        self.archivo_datos = archivo_datos
        self.datos_originales = None
        self.resultados_modelos = {}
        self.tipo_tejido = tipo_tejido

        # Configuración por defecto
        self.configuracion = {
            'min_signal_threshold': 1e-6,
            'figura_tamaño': (15, 8),
            'dpi': 100
        }

        # Aplicar configuración específica por tipo de tejido
        if tipo_tejido:
            self._aplicar_configuracion_tejido(tipo_tejido)

        # Aplicar configuración personalizada si se proporciona
        if configuracion_personalizada:
            self.configuracion.update(configuracion_personalizada)
            print(f"🔧 Configuración personalizada aplicada: {configuracion_personalizada}")

        if archivo_datos:
            self.cargar_datos(archivo_datos)

    def _aplicar_configuracion_tejido(self, tipo_tejido: str) -> None:
        configuraciones_tejido = {
            'cortical': {
                'min_signal_threshold': 1e-8,
                'figura_tamaño': (16, 8),
                'dpi': 150,
                'descripcion': 'Hueso compacto - T2* muy corto (< 1ms)'
            },
            'medula': {
                'min_signal_threshold': 1e-6,
                'figura_tamaño': (15, 8),
                'dpi': 100,
                'descripcion': 'Hueso esponjoso - T2* intermedio (1-10ms)'
            },
            'tejido': {
                'min_signal_threshold': 1e-5,
                'figura_tamaño': (15, 8),
                'dpi': 100,
                'descripcion': 'Músculo/órganos - T2* largo (10-50ms)'
            },
            'grasa': {
                'min_signal_threshold': 1e-4,
                'figura_tamaño': (15, 8),
                'dpi': 100,
                'descripcion': 'Tejido adiposo - T2* muy largo (>50ms)'
            }
        }

        tipo_lower = tipo_tejido.lower()
        if tipo_lower in configuraciones_tejido:
            config = configuraciones_tejido[tipo_lower]
            self.configuracion.update(config)
            print(f"🧬 Configuración aplicada para {tipo_tejido}: {config['descripcion']}")
            print(f"   • min_signal_threshold: {config['min_signal_threshold']}")
            print(f"   • figura_tamaño: {config['figura_tamaño']}")
            print(f"   • dpi: {config['dpi']}")
        else:
            print(f"⚠️  Tipo de tejido '{tipo_tejido}' no reconocido. Usando configuración por defecto.")

    def cargar_datos(self, archivo_datos) -> None:
        """Carga datos desde archivo Excel o DataFrame."""
        if isinstance(archivo_datos, pd.DataFrame):
            self.datos_originales = archivo_datos.copy()
            self.archivo_datos = "DataFrame_Memoria"
        else:
            self.datos_originales = pd.read_excel(archivo_datos)
            self.archivo_datos = archivo_datos

        # Agregar columnas opcionales si no existen
        if 'Desviación Estándar' not in self.datos_originales.columns:
            if 'STD Tejido' in self.datos_originales.columns:
                self.datos_originales['Desviación Estándar'] = self.datos_originales['STD Tejido']
                print("📋 Usando columna 'STD Tejido' para barras de error")
            elif 'Desviacion_Std' in self.datos_originales.columns:
                self.datos_originales['Desviación Estándar'] = self.datos_originales['Desviacion_Std']
                print("📋 Usando columna 'Desviacion_Std' para barras de error")
            else:
                self.datos_originales['Desviación Estándar'] = np.std(self.datos_originales['Promedio']) * 0.1
                print("⚠️ Usando desviación estándar constante estimada (no se hallaron columnas de STD)")

        if 'SNR' not in self.datos_originales.columns:
            signal = self.datos_originales['Promedio']
            if 'STD Ruido' in self.datos_originales.columns:
                noise = self.datos_originales['STD Ruido']
                print("   ℹ️ Usando 'STD Ruido' para cálculo de SNR (dB).")
            else:
                noise = self.datos_originales['Desviación Estándar']
                print("   ℹ️ Usando 'Desviación Estándar' para cálculo de SNR (dB).")
            noise_safe = noise.replace(0, 1e-10)
            self.datos_originales['SNR'] = 20 * np.log10(signal / noise_safe + 1e-10)
            print("   ✅ SNR calculado en dB (20*log10(Señal/Ruido))")

    # =========================================================================
    # MODELOS ESTÁTICOS
    # =========================================================================

    @staticmethod
    def rician_mean(signal, sigma):
        """
        Esperanza (media) de la magnitud Rician para señal determinista 'signal' y ruido σ.
        """
        sigma = np.asarray(sigma)
        signal = np.asarray(signal)
        sigma_safe = np.where(sigma <= 0, np.finfo(float).eps, sigma)
        x = (signal**2) / (4.0 * sigma_safe**2)
        two_x = (signal**2) / (2.0 * sigma_safe**2)
        return sigma_safe * np.sqrt(np.pi / 2.0) * ((1.0 + two_x) * i0e(x) + two_x * i1e(x))

    @staticmethod
    def modelo_sqrt_ruido(TE, S0, T2s, sigma):
        """Modelo Rician mono-exponencial (media exacta de magnitud)."""
        signal = S0 * np.exp(-TE / T2s)
        return RelajacionTransversalMono.rician_mean(signal, sigma)

    @staticmethod
    def modelo_mono_grasa(
        TE,
        S0,
        T2_w,
        fat_fraction,
        sigma,
        T2_fat_us: float = T2_FAT_MARROW_055T_US,
        delta_f_hz: float = WATER_FAT_OFFSET_HZ_055T,
    ):
        """
        Mono-exponencial con contaminación partial-volume de grasa + Rician.

        Señal compleja (modelo de un solo pico de grasa a 0.55 T):

            S(TE) = S0 · [ (1-ff)·exp(-TE/T2_w)
                         + ff·exp(-TE/T2_f)·exp(i·2π·Δf·TE) ]

        Magnitud al cuadrado:

            |S|² = S0² · [ (1-ff)²·exp(-2·TE/T2_w)
                         + ff²·exp(-2·TE/T2_f)
                         + 2(1-ff)·ff·exp(-TE/T2_w − TE/T2_f)·cos(2π·Δf·TE) ]

        Predicción Rician: E[M] = rician_mean(|S|, σ).

        El término cos(2π·Δf·TE) modula la magnitud con cancelación cada
        SIGNAL_CANCELLATION_FIRST_MS (≈6.1 ms a 0.55 T) — por eso se necesita
        que los TEs cubran al menos un cruce out-of-phase para resolver `ff`.

        Args:
            TE:             vector de tiempos de eco (µs).
            S0:             amplitud total (u.a.).
            T2_w:           T2* del agua (µs) — parámetro de interés.
            fat_fraction:   fracción de grasa por volumen, ∈ [0, 1].
            sigma:          desviación del ruido gaussiano por canal (u.a.).
            T2_fat_us:      T2* de grasa, fijo a 80 ms para médula a 0.55 T.
            delta_f_hz:     desplazamiento químico agua-grasa, fijo a 82 Hz.

        Returns:
            E[M(TE)] (mismo shape que TE).
        """
        TE = np.asarray(TE, dtype=np.float64)
        # TE viene en µs → para la fase de chemical-shift necesitamos segundos.
        TE_s = TE * 1e-6
        phase = 2.0 * np.pi * delta_f_hz * TE_s

        ew = np.exp(-TE / T2_w)
        ef = np.exp(-TE / T2_fat_us)
        ff = float(np.clip(fat_fraction, 0.0, 1.0))
        one_minus_ff = 1.0 - ff

        mag_sq = (
            (one_minus_ff ** 2) * ew ** 2
            + (ff ** 2) * ef ** 2
            + 2.0 * one_minus_ff * ff * ew * ef * np.cos(phase)
        )
        # |S| = S0 · sqrt(mag_sq) — clamp por numérica (mag_sq nunca debería ser <0
        # pero el coseno + redondeo puede dar trazas negativas).
        magnitude = S0 * np.sqrt(np.maximum(mag_sq, 0.0))
        return RelajacionTransversalMono.rician_mean(magnitude, sigma)

    @staticmethod
    def logpdf_rician(M, s, sigma):
        """
        Log-PDF de la distribución Rician para magnitud M, señal determinista s y ruido σ.
        """
        M = np.asarray(M)
        s = np.asarray(s)
        sigma = np.asarray(sigma)
        eps = np.finfo(float).eps
        sigma_safe = np.where(sigma <= 0, eps, sigma)
        M_safe = np.where(M <= 0, eps, M)
        x = (M_safe * s) / (sigma_safe**2)
        logI0 = np.log(i0e(x)) + x
        return np.log(M_safe) - 2.0 * np.log(sigma_safe) - (M_safe**2 + s**2) / (2.0 * sigma_safe**2) + logI0

    # =========================================================================
    # UTILIDADES
    # =========================================================================

    def calcular_r2_y_correlaciones(self, y_real, y_pred):
        """Calcula R², correlación de Pearson y correlación de Spearman."""
        if len(y_real) != len(y_pred):
            return {'R2': 0.0, 'pearson_r': 0.0, 'pearson_p': 1.0,
                    'spearman_r': 0.0, 'spearman_p': 1.0}

        if np.any(np.isnan(y_real)) or np.any(np.isnan(y_pred)):
            return {'R2': 0.0, 'pearson_r': 0.0, 'pearson_p': 1.0,
                    'spearman_r': 0.0, 'spearman_p': 1.0}
        if np.any(np.isinf(y_real)) or np.any(np.isinf(y_pred)):
            return {'R2': 0.0, 'pearson_r': 0.0, 'pearson_p': 1.0,
                    'spearman_r': 0.0, 'spearman_p': 1.0}

        ss_res = np.sum((y_real - y_pred) ** 2)
        ss_tot = np.sum((y_real - np.mean(y_real)) ** 2)

        if ss_tot == 0:
            r2 = 0.0
        else:
            r2 = 1 - (ss_res / ss_tot)

        try:
            pearson_r, pearson_p = pearsonr(y_real, y_pred)
            if np.isnan(pearson_r):
                pearson_r, pearson_p = 0.0, 1.0
        except:
            pearson_r, pearson_p = 0.0, 1.0

        try:
            spearman_r, spearman_p = spearmanr(y_real, y_pred)
            if np.isnan(spearman_r):
                spearman_r, spearman_p = 0.0, 1.0
        except:
            spearman_r, spearman_p = 0.0, 1.0

        return {
            'R2': float(r2),
            'pearson_r': float(pearson_r),
            'pearson_p': float(pearson_p),
            'spearman_r': float(spearman_r),
            'spearman_p': float(spearman_p)
        }

    # =========================================================================
    # AJUSTES MONO-EXPONENCIALES
    # =========================================================================

    def ajustar_modelo_sqrt_ruido(self, TE, M, desviacion) -> Optional[Dict]:
        """Ajusta modelo Rician mono-exponencial con bounds adaptativos (requiere desviacion explícita)."""
        try:
            if len(TE) < 3:
                return None

            valid_mask = M > 0
            if np.sum(valid_mask) < 3:
                return None

            TE_valid, M_valid = TE[valid_mask], M[valid_mask]
            log_M = np.log(M_valid)

            coef = np.polyfit(TE_valid, log_M, 1)
            initial_T2 = -1.0 / coef[0] if coef[0] < 0 else 500.0
            initial_S0 = np.exp(coef[1])

            if 'STD Ruido' in self.datos_originales.columns:
                sigma_inicial = np.mean(self.datos_originales['STD Ruido'])
                print(f"🔧 Modelo Mono - Usando STD Ruido del dataset: σ={sigma_inicial:.2f}")
            else:
                sigma_inicial = np.mean(desviacion) * 0.5
                print(f"🔧 Modelo Mono - Usando estimación por desviación: σ={sigma_inicial:.2f}")

            print(f"🔧 Modelo Mono - Estimación inicial: S0={initial_S0:.1f}, T2={initial_T2:.1f}, σ={sigma_inicial:.2f}")

            if 'STD Ruido' in self.datos_originales.columns:
                std_ruido = np.mean(self.datos_originales['STD Ruido'])
                sigma_min = std_ruido * 0.5
                sigma_max = std_ruido * 2.0
            else:
                sigma_min = np.mean(desviacion) * 0.1
                sigma_max = M.max() * 0.5

            bounds = ([M.min() * 0.5, max(10.0, TE.min()), sigma_min],
                      [M.max() * 2.0, max(TE.max() * 10.0, initial_T2 * 2.0, 100000.0), sigma_max])

            print(f"🔧 Modelo Mono - Bounds:")
            print(f"   S0=[{M.min() * 0.5:.1f}, {M.max() * 2.0:.1f}]")
            print(f"   T2=[{max(10.0, TE.min()):.1f}, {max(TE.max() * 10.0, initial_T2 * 2.0, 100000.0):.1f}]")
            print(f"   σ=[{sigma_min:.2f}, {sigma_max:.2f}]")

            params, cov = curve_fit(self.modelo_sqrt_ruido, TE, M,
                                    p0=[initial_S0, initial_T2, sigma_inicial],
                                    bounds=bounds, maxfev=10000, ftol=1e-12, xtol=1e-12)

            S0_fit, T2_fit, sigma_fit = params
            if np.isnan(S0_fit) or np.isnan(T2_fit) or np.isnan(sigma_fit) or T2_fit <= 0:
                return None

            if 'STD Ruido' in self.datos_originales.columns:
                std_ruido_esperado = np.mean(self.datos_originales['STD Ruido'])
                ratio_sigma = sigma_fit / std_ruido_esperado
                if ratio_sigma < 0.3 or ratio_sigma > 3.0:
                    print(f"⚠️  Modelo Mono - Sigma ajustado ({sigma_fit:.2f}) difiere significativamente del STD Ruido esperado ({std_ruido_esperado:.2f})")
                    print(f"    Ratio: {ratio_sigma:.2f} (esperado entre 0.3-3.0)")

            y_pred = self.modelo_sqrt_ruido(TE, S0_fit, T2_fit, sigma_fit)

            metricas = self.calcular_r2_y_correlaciones(M, y_pred)
            rmse = np.sqrt(np.mean((M - y_pred)**2))

            print(f"🔧 Modelo Mono - R²={metricas['R2']:.4f}, Pearson r={metricas['pearson_r']:.4f}, Spearman ρ={metricas['spearman_r']:.4f}, RMSE={rmse:.2f}")

            S0_std = None
            T2_std = None
            sigma_std = None
            if cov is not None and np.all(np.isfinite(cov)):
                diag = np.diag(cov)
                if diag is not None and len(diag) == 3 and np.all(np.isfinite(diag)):
                    S0_std = float(np.sqrt(diag[0]))
                    T2_std = float(np.sqrt(diag[1]))
                    sigma_std = float(np.sqrt(diag[2]))
            # ── Fiabilidad del ajuste de ESTE pixel ──────────────────────
            # Un mapa T2* puede tener regiones enteras pegadas a un limite del
            # espacio de busqueda y se pintan del mismo color que las demas: el
            # mapa se ve igual de bonito y no hay forma de saber cuales son
            # medidas y cuales son el borde de la caja.
            #
            # Los BOUNDS no se tocan a proposito. Cambiarlos moveria los T2* por
            # pixel y con ellos la seleccion del P% de decaimiento mas rapido,
            # que esta en uso. Esto solo hace visible lo que ya pasaba.
            #
            # sigma queda FUERA de la fiabilidad, igual que en el tricomponente:
            # que el ajuste quiera mas o menos ruido dice algo del modelo de
            # ruido, no de si T2* es una medida. Contarlo marcaria tantos
            # pixeles que el mapa de fiabilidad no distinguiria nada.
            bounds_pares = list(zip(bounds[0], bounds[1]))
            topes = detectar_topes([S0_fit, T2_fit, sigma_fit], bounds_pares,
                                   ['S0', 'T2', 'sigma'])
            topes_relevantes = [t for t in topes if not t.startswith('sigma@')]
            if any(t.startswith('T2@') for t in topes):
                T2_std = None      # un valor que es el borde no lleva +-

            return {
                'S0': float(S0_fit), 'T2': float(T2_fit), 'sigma': float(sigma_fit),
                'S0_std': S0_std, 'T2_std': T2_std, 'sigma_std': sigma_std,
                'R2': metricas['R2'],
                'pearson_r': metricas['pearson_r'],
                'pearson_p': metricas['pearson_p'],
                'spearman_r': metricas['spearman_r'],
                'spearman_p': metricas['spearman_p'],
                'RMSE': float(rmse), 'converged': True,
                'fiable': not topes_relevantes,
                'params_en_tope': topes,
            }
        except Exception as e:
            print(f"❌ Error en modelo mono-exponencial: {str(e)}")
            return None

    def _estimar_t2_iniciales(self, TE, M):
        """Genera candidatos T2 para multi-start: ratio, envolvente, y prior (médula)."""
        candidates = []

        # 1. Ratio primer/último punto
        ratio = M[-1] / M[0]
        if 0 < ratio < 1:
            t2_ratio = -(TE[-1] - TE[0]) / np.log(ratio)
            t2_ratio = float(np.clip(t2_ratio, TE[1] - TE[0], TE[-1] * 20))
            candidates.append(t2_ratio)

        # 2. Envolvente (máximos locales) — robusta para señales con chemical shift
        is_max = np.zeros(len(M), dtype=bool)
        is_max[0] = True
        is_max[-1] = True
        for i in range(1, len(M) - 1):
            if M[i] >= M[i - 1] and M[i] >= M[i + 1]:
                is_max[i] = True
        if np.sum(is_max) >= 3:
            try:
                env_M = M[is_max]
                env_TE = TE[is_max]
                pos = env_M > 0
                if np.sum(pos) >= 2:
                    coef = np.polyfit(env_TE[pos], np.log(env_M[pos]), 1)
                    if coef[0] < 0:
                        t2_env = -1.0 / coef[0]
                        t2_env = float(np.clip(t2_env, TE[1] - TE[0], TE[-1] * 20))
                        candidates.append(t2_env)
            except Exception:
                pass

        # 3. Prior fisiológico para médula ósea (valor típico ~65 ms = 65000 µs)
        if self.tipo_tejido and self.tipo_tejido.lower() == 'medula':
            candidates.append(65000.0)

        # 4. Fallback: rango medio del TE
        if not candidates:
            candidates.append(float(TE[-1]))

        return candidates

    def ajustar_modelo_ls_mono(self, TE, M) -> Optional[Dict]:
        """Ajuste LS mono-exponencial con multi-start y manejo de chemical shift.

        Genera varios candidatos T2 (ratio, envolvente, prior) y ejecuta
        curve_fit desde cada uno, seleccionando el resultado con menor RMSE.
        σ se acota estrictamente usando STD Ruido cuando está disponible.
        """
        try:
            if len(TE) < 3:
                return None

            valid_mask = M > 0
            if np.sum(valid_mask) < 3:
                return None

            TE_v, M_v = TE[valid_mask], M[valid_mask]

            # --- σ bounds ---
            if 'STD Ruido' in self.datos_originales.columns:
                sigma_init = float(np.mean(self.datos_originales['STD Ruido']))
                sigma_min = sigma_init * 0.5
                sigma_max = sigma_init * 2.0
            else:
                desv = np.array(self.datos_originales['Desviación Estándar'])
                sigma_init = float(np.mean(desv) * 0.5)
                sigma_min = max(1e-6, sigma_init * 0.1)
                sigma_max = float(M_v.max() * 0.3)

            bounds = (
                [M_v.min() * 0.3, max(1.0, TE_v.min()), sigma_min],
                [M_v.max() * 3.0, TE_v[-1] * 20.0, sigma_max]
            )

            # --- Multi-start ---
            t2_candidates = self._estimar_t2_iniciales(TE_v, M_v)
            initial_S0 = float(np.max(M_v) * 1.1)

            print(f"🔧 LS Mono - σ bounds=[{sigma_min:.2f}, {sigma_max:.2f}], T2 candidatos={[f'{t/1000:.1f}ms' for t in t2_candidates]}")

            best_params = None
            best_cov = None
            best_rmse = np.inf

            for t2_init in t2_candidates:
                try:
                    p0 = [initial_S0, float(t2_init), sigma_init]
                    for i in range(3):
                        p0[i] = float(np.clip(p0[i], bounds[0][i], bounds[1][i]))

                    params, cov = curve_fit(
                        self.modelo_sqrt_ruido, TE, M,
                        p0=p0, bounds=bounds, maxfev=10000, ftol=1e-12, xtol=1e-12
                    )

                    S0_f, T2_f, sigma_f = params
                    if np.isnan(S0_f) or np.isnan(T2_f) or T2_f <= 0:
                        continue

                    y_pred = self.modelo_sqrt_ruido(TE, S0_f, T2_f, sigma_f)
                    rmse = float(np.sqrt(np.mean((M - y_pred) ** 2)))

                    if rmse < best_rmse:
                        best_rmse = rmse
                        best_params = params
                        best_cov = cov
                except Exception:
                    continue

            if best_params is None:
                return None

            S0_f, T2_f, sigma_f = best_params
            y_pred = self.modelo_sqrt_ruido(TE, S0_f, T2_f, sigma_f)
            metricas = self.calcular_r2_y_correlaciones(M, y_pred)
            rmse = float(np.sqrt(np.mean((M - y_pred) ** 2)))

            print(f"🔧 LS Mono - Resultado: S0={S0_f:.1f}, T2={T2_f:.1f}, σ={sigma_f:.2f}, R²={metricas['R2']:.4f}")

            S0_std = T2_std = sigma_std = None
            if best_cov is not None and np.all(np.isfinite(best_cov)):
                d = np.diag(best_cov)
                if len(d) == 3 and np.all(d >= 0):
                    S0_std, T2_std, sigma_std = [float(np.sqrt(x)) for x in d]

            return {
                'S0': float(S0_f), 'T2': float(T2_f), 'sigma': float(sigma_f),
                'S0_std': S0_std, 'T2_std': T2_std, 'sigma_std': sigma_std,
                'R2': metricas['R2'],
                'pearson_r': metricas['pearson_r'], 'pearson_p': metricas['pearson_p'],
                'spearman_r': metricas['spearman_r'], 'spearman_p': metricas['spearman_p'],
                'RMSE': rmse, 'converged': True
            }
        except Exception as e:
            print(f"❌ Error en LS mono: {e}")
            return None

    def ajustar_modelo_mle_mono(self, TE, M) -> Optional[Dict]:
        """Ajuste MLE mono-exponencial con multi-start y σ acotado por STD Ruido."""
        try:
            if len(TE) < 3:
                return None

            valid_mask = M > 0
            if np.sum(valid_mask) < 3:
                return None

            TE_valid, M_valid = TE[valid_mask], M[valid_mask]

            # --- σ bounds ---
            if 'STD Ruido' in self.datos_originales.columns:
                sigma_inicial = float(np.mean(self.datos_originales['STD Ruido']))
                sigma_min = sigma_inicial * 0.5
                sigma_max = sigma_inicial * 2.0
            else:
                sigma_inicial = float(np.median(M_valid) * 0.05)
                sigma_min = max(1e-6, sigma_inicial * 0.2)
                sigma_max = max(sigma_inicial * 5.0, sigma_min * 2.0)

            s0_min = M_valid[0] * 0.05
            s0_max = float(np.max(M_valid) * 3.0)
            t2_min = max(TE_valid[1] - TE_valid[0], 1e-6)
            t2_max = float(np.max(TE_valid) * 20.0)

            bounds = [(s0_min, s0_max), (t2_min, t2_max), (sigma_min, sigma_max)]

            def nll(params):
                S0, T2, sigma = params
                s = S0 * np.exp(-TE_valid / T2)
                ll = RelajacionTransversalMono.logpdf_rician(M_valid, s, sigma)
                return -np.sum(ll)

            # --- Multi-start ---
            t2_candidates = self._estimar_t2_iniciales(TE_valid, M_valid)
            initial_S0 = float(np.max(M_valid) * 1.1)

            print(f"🔧 MLE Mono - σ bounds=[{sigma_min:.2f}, {sigma_max:.2f}], T2 candidatos={[f'{t/1000:.1f}ms' for t in t2_candidates]}")

            best_res = None
            best_nll_val = np.inf

            for t2_init in t2_candidates:
                try:
                    p0 = np.array([initial_S0, float(t2_init), sigma_inicial], dtype=float)
                    for i in range(3):
                        p0[i] = float(np.clip(p0[i], bounds[i][0], bounds[i][1]))

                    res = minimize(nll, p0, method='L-BFGS-B', bounds=bounds,
                                   options={'maxiter': 5000})
                    if res.fun < best_nll_val:
                        best_nll_val = res.fun
                        best_res = res
                except Exception:
                    continue

            if best_res is None or not np.isfinite(best_nll_val):
                print("❌ MLE Mono: No convergió en ningún inicio")
                return None

            S0_fit, T2_fit, sigma_fit = best_res.x
            y_pred = RelajacionTransversalMono.rician_mean(
                S0_fit * np.exp(-TE / T2_fit), sigma_fit)

            metricas = self.calcular_r2_y_correlaciones(M, y_pred)
            rmse = float(np.sqrt(np.mean((M - y_pred) ** 2)))

            # Incertidumbre via Hessiana de la NLL (Información de Fisher observada)
            # Step relativo a la magnitud del parámetro para evitar derivadas malas
            # cuando S0 >> σ >> T2 escala (p.ej. T2=5e4, sigma=10).
            S0_std = T2_std = sigma_std = None
            std_method = "ninguno"
            try:
                from scipy.optimize import approx_fprime
                params_opt = best_res.x
                n = len(params_opt)
                eps_abs_floor = 1e-6
                steps = np.maximum(np.abs(params_opt) * 1e-4, eps_abs_floor)
                hess = np.zeros((n, n))
                for i in range(n):
                    def grad_i(p, _i=i):
                        return approx_fprime(p, nll, steps)[_i]
                    hess[i, :] = approx_fprime(params_opt, grad_i, steps)
                hess = 0.5 * (hess + hess.T)
                try:
                    cov = np.linalg.inv(hess)
                except np.linalg.LinAlgError:
                    # Fallback: pseudo-inversa si la matriz está mal condicionada
                    cov = np.linalg.pinv(hess, rcond=1e-8)
                diag = np.diag(cov)
                if np.all(np.isfinite(diag)):
                    diag = np.where(diag > 0, diag, np.abs(diag))
                    S0_std = float(np.sqrt(diag[0]))
                    T2_std = float(np.sqrt(diag[1]))
                    sigma_std = float(np.sqrt(diag[2]))
                    std_method = "Hessiana"
            except Exception:
                pass

            # Fallback bootstrap de residuos: si la Hessiana falló, hacemos ~30
            # ajustes sobre residuos resampleados para estimar la dispersión.
            if T2_std is None:
                try:
                    y_pred_mle = RelajacionTransversalMono.rician_mean(
                        S0_fit * np.exp(-TE_valid / T2_fit), sigma_fit)
                    residuals = M_valid - y_pred_mle
                    boot_params = []
                    rng = np.random.default_rng(42)
                    for _ in range(30):
                        idx = rng.integers(0, len(residuals), len(residuals))
                        M_boot = y_pred_mle + residuals[idx]
                        def nll_boot(params, M_b=M_boot):
                            S0, T2, sig = params
                            s = S0 * np.exp(-TE_valid / T2)
                            ll = RelajacionTransversalMono.logpdf_rician(M_b, s, sig)
                            return -np.sum(ll)
                        try:
                            res_b = minimize(nll_boot, best_res.x.copy(),
                                             method='L-BFGS-B', bounds=bounds,
                                             options={'maxiter': 500})
                            if res_b.success:
                                boot_params.append(res_b.x)
                        except Exception:
                            continue
                    if len(boot_params) >= 5:
                        boot_arr = np.array(boot_params)
                        std_arr = boot_arr.std(axis=0, ddof=1)
                        S0_std    = float(std_arr[0])
                        T2_std    = float(std_arr[1])
                        sigma_std = float(std_arr[2])
                        std_method = f"Bootstrap (n={len(boot_params)})"
                except Exception:
                    pass

            print(f"🔧 MLE Mono - Resultado: S0={S0_fit:.1f}, T2={T2_fit:.1f}, σ={sigma_fit:.2f}, R²={metricas['R2']:.4f}, std vía {std_method}")

            return {
                'S0': float(S0_fit), 'T2': float(T2_fit), 'sigma': float(sigma_fit),
                'S0_std': S0_std, 'T2_std': T2_std, 'sigma_std': sigma_std,
                'R2': metricas['R2'], 'pearson_r': metricas['pearson_r'], 'pearson_p': metricas['pearson_p'],
                'spearman_r': metricas['spearman_r'], 'spearman_p': metricas['spearman_p'],
                'RMSE': rmse, 'converged': True
            }
        except Exception as e:
            print(f"❌ Error en MLE mono-exponencial: {e}")
            return None

    # =========================================================================
    # AJUSTE MONO + CONTAMINACIÓN PARTIAL-VOLUME GRASA (Rician, 0.55 T)
    # =========================================================================

    def ajustar_modelo_mono_grasa_rician(
        self,
        TE,
        M,
        desviacion,
        delta_f_hz: float = WATER_FAT_OFFSET_HZ_055T,
        T2_fat_us: float = T2_FAT_MARROW_055T_US,
    ) -> Optional[Dict]:
        """
        Ajuste mono Rician con contaminación partial-volume de grasa.

        Cuatro parámetros libres: ``S0, T2_w, sigma, fat_fraction``.

        Parámetros físicos fijos:
          * T2_fat = 80 ms — T2* típico de grasa medular a 0.55 T.
          * Δf = 82 Hz   — desfase agua-grasa a 0.55 T.

        Pre-condiciones de identificabilidad:
          * Se requieren ≥4 TEs (el ajuste tiene 4 parámetros libres).
          * Para que ``ff`` sea identificable la grilla de TEs debe cubrir
            al menos un cruce out-of-phase (TE ≈ 6.1 ms a 0.55 T). Si todos
            los TEs son sub-6.1 ms (régimen UTE puro <1 ms) ``ff`` quedará
            casi degenerada con ``S0`` — se reporta como advertencia pero
            no se aborta el ajuste.

        Returns:
            Dict con ``S0, T2 (=T2_w), sigma, fat_fraction, T2_fat_fixed_us,
            delta_f_hz, R2, RMSE, converged`` y sus desviaciones (cuando
            están disponibles desde la covarianza).
        """
        try:
            if len(TE) < 4:
                print("⚠️ Mono+Grasa requiere ≥4 TEs (4 parámetros libres).")
                return None

            valid_mask = M > 0
            if np.sum(valid_mask) < 4:
                return None

            TE_v, M_v = TE[valid_mask], M[valid_mask]

            # --- σ inicial: prioridad a STD Ruido del fondo ----------------------
            if (self.datos_originales is not None
                    and 'STD Ruido' in self.datos_originales.columns):
                sigma_init = float(np.mean(self.datos_originales['STD Ruido']))
                sigma_min = sigma_init * 0.5
                sigma_max = sigma_init * 2.0
            else:
                sigma_init = float(np.mean(desviacion) * 0.5)
                sigma_min = max(1e-6, sigma_init * 0.1)
                sigma_max = float(M_v.max() * 0.5)

            # --- T2_w inicial: pendiente log-lineal sobre la envolvente --------
            log_M = np.log(M_v)
            coef = np.polyfit(TE_v, log_M, 1)
            T2_init = -1.0 / coef[0] if coef[0] < 0 else 500.0
            S0_init = float(np.exp(coef[1]))
            ff_init = 0.05  # arranque conservador (cortical: poca grasa)

            bounds = (
                [M_v.min() * 0.3, max(10.0, TE_v.min()), 1e-4, sigma_min],
                [M_v.max() * 3.0, max(TE_v[-1] * 20.0, T2_init * 5.0, 1e5),
                 0.5, sigma_max],
            )

            # --- Identificabilidad de ff ---------------------------------------
            TE_max_ms = float(TE_v.max()) / 1000.0
            if TE_max_ms < SIGNAL_CANCELLATION_FIRST_MS:
                print(
                    f"⚠️ Mono+Grasa: TE_max={TE_max_ms:.2f} ms < cruce "
                    f"out-of-phase ({SIGNAL_CANCELLATION_FIRST_MS} ms). "
                    "fat_fraction puede quedar poco identificable."
                )

            def _pred(TE_arg, S0, T2_w, ff, sigma):
                return RelajacionTransversalMono.modelo_mono_grasa(
                    TE_arg, S0, T2_w, ff, sigma,
                    T2_fat_us=T2_fat_us, delta_f_hz=delta_f_hz,
                )

            p0 = [
                float(np.clip(S0_init, bounds[0][0], bounds[1][0])),
                float(np.clip(T2_init, bounds[0][1], bounds[1][1])),
                ff_init,
                float(np.clip(sigma_init, bounds[0][3], bounds[1][3])),
            ]

            params, cov = curve_fit(
                _pred, TE, M,
                p0=p0, bounds=bounds,
                maxfev=20000, ftol=1e-12, xtol=1e-12,
            )

            S0_fit, T2_w_fit, ff_fit, sigma_fit = params
            if (np.isnan(S0_fit) or np.isnan(T2_w_fit)
                    or np.isnan(ff_fit) or T2_w_fit <= 0):
                return None

            y_pred = _pred(TE, S0_fit, T2_w_fit, ff_fit, sigma_fit)
            metricas = self.calcular_r2_y_correlaciones(M, y_pred)
            rmse = float(np.sqrt(np.mean((M - y_pred) ** 2)))

            S0_std = T2_std = ff_std = sigma_std = None
            if cov is not None and np.all(np.isfinite(cov)):
                d = np.diag(cov)
                if len(d) == 4 and np.all(d >= 0):
                    S0_std, T2_std, ff_std, sigma_std = [
                        float(np.sqrt(x)) for x in d
                    ]

            print(
                f"🔧 Mono+Grasa (0.55 T, Δf={delta_f_hz:.1f} Hz, "
                f"T2_fat={T2_fat_us/1000:.0f} ms): "
                f"S0={S0_fit:.1f}, T2_w={T2_w_fit/1000:.3f} ms, "
                f"ff={ff_fit*100:.1f}%, σ={sigma_fit:.2f}, R²={metricas['R2']:.4f}"
            )

            return {
                'S0': float(S0_fit),
                'T2': float(T2_w_fit),               # T2* del agua (mapeable)
                'T2_water': float(T2_w_fit),         # alias explícito
                'sigma': float(sigma_fit),
                'fat_fraction': float(ff_fit),
                'T2_fat_fixed_us': float(T2_fat_us),
                'delta_f_hz': float(delta_f_hz),
                'S0_std': S0_std,
                'T2_std': T2_std,
                'fat_fraction_std': ff_std,
                'sigma_std': sigma_std,
                'R2': metricas['R2'],
                'pearson_r': metricas['pearson_r'],
                'pearson_p': metricas['pearson_p'],
                'spearman_r': metricas['spearman_r'],
                'spearman_p': metricas['spearman_p'],
                'RMSE': rmse,
                'converged': True,
            }
        except Exception as e:
            print(f"❌ Error en Mono+Grasa Rician: {e}")
            return None
