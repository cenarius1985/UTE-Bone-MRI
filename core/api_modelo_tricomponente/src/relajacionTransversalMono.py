from scipy.stats import pearsonr, spearmanr
import pandas as pd
import numpy as np
from t2_julia import fit, T2EngineError
from scipy.special import i0e, i1e
from typing import Optional, Dict
import warnings

from saturacion_tr import corregir_senal, descripcion as descripcion_saturacion
from priors import bounds_t2_mono, sigma_desde_std_fondo
from utils_relajacion import detectar_topes

warnings.filterwarnings('ignore')

# Nombres de los parámetros del ajuste mono, en el orden del vector y de bounds.
NOMBRES_MONO = ['S0', 'T2', 'sigma']


def _fiabilidad_mono(params, bounds_pares, stds):
    """
    Topes y fiabilidad de un ajuste mono-exponencial.

    Lo mismo que ya hacía el tricomponente, y que aquí faltaba por completo: el
    mono devolvía `converged: True` y nada más, así que en tejidos no corticales
    `fiable` viajaba como `None` hasta la UI — no porque el ajuste estuviera
    sano, sino porque nadie lo comprobaba.

    Sobre σ: se detecta su tope pero **no cuenta para `fiable`**. σ está acotado
    a ±un factor alrededor de la STD del fondo, y que el ajuste quiera salirse
    de ahí dice algo sobre el modelo de ruido, no sobre si T2* es una medida.
    Meterlo en `fiable` haría saltar el aviso en ajustes cuyo T2* está
    perfectamente determinado — y un aviso que salta de más deja de leerse, que
    es la forma habitual de matar una alarma útil.

    Returns:
        (topes, fiable, stds_corregidas). Los parámetros en tope pierden su ±:
        su valor es el borde del rango, no una medida, así que un ± ahí es
        precisión inventada.
    """
    topes = detectar_topes(params, bounds_pares, NOMBRES_MONO)
    fiable = not [t for t in topes if not t.startswith('sigma@')]

    limpias = list(stds)
    for i, nombre in enumerate(NOMBRES_MONO):
        if any(t.startswith(f'{nombre}@') for t in topes):
            limpias[i] = None
    return topes, fiable, limpias


class RelajacionTransversalMono:
    """
    Clase para análisis de relajación transversal (T2*) mono-exponencial
    con modelo Rician de ruido.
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

        # ── Compensación del TR variable — TEMPORAL, se quita al cerrar estudio ──
        #
        # El protocolo en uso se adquirió con un generador que encogía el TR al
        # subir el TE (`TR = 58.040 ms − TE` en vez de 60 ms fijos), lo que mete
        # saturación T1 creciente con el eco: hasta un 32 % de pérdida en el
        # último sin que el T2* intervenga. El ajuste lo absorbe y devuelve un
        # T2* corto.
        #
        # Se corrige aquí porque `cargar_datos` es el único punto por el que
        # entran los datos, venga de Excel o de DataFrame, y lo comparten el
        # modelo mono y el tricomponente.
        #
        # La secuencia YA está arreglada (commit 192470b). En cuanto se adquiera
        # con ella hay que desactivar esto o pasará a inflar el T2* justo lo que
        # hoy lo desinfla. Ver `src/saturacion_tr.py`, "CÓMO DESHACERLO".
        if 'TE' in self.datos_originales.columns and 'Promedio' in self.datos_originales.columns:
            _te = self.datos_originales['TE'].astype(float).to_numpy()
            self.datos_originales['Promedio'] = corregir_senal(
                _te, self.datos_originales['Promedio'].astype(float).to_numpy()
            )
            if 'Promedio Medula' in self.datos_originales.columns:
                self.datos_originales['Promedio Medula'] = corregir_senal(
                    _te, self.datos_originales['Promedio Medula'].astype(float).to_numpy()
                )
            print(f"   ⏱️ {descripcion_saturacion()}")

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

            out = fit("mono", TE, M, list(zip(*bounds)), starts=[[initial_S0, initial_T2, sigma_inicial]])
            return out.result
        except T2EngineError:
            raise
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

    def ajustar_modelo_ls_mono(self, TE, M, factor_techo=None,
                               factor_suelo=None, techo_absoluto_us=None) -> Optional[Dict]:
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
            # El fondo de una imagen de magnitud es Rayleigh: su STD vale
            # 0.655*sigma, no sigma. Sin corregirlo, el sigma verdadero queda al
            # 76 % del techo y el ajuste empuja contra el limite. Ver priors.py.
            if 'STD Ruido' in self.datos_originales.columns:
                sigma_init = sigma_desde_std_fondo(
                    float(np.mean(self.datos_originales['STD Ruido'])))
                sigma_min = sigma_init * 0.5
                sigma_max = sigma_init * 2.0
            else:
                desv = np.array(self.datos_originales['Desviación Estándar'])
                sigma_init = float(np.mean(desv) * 0.5)
                sigma_min = max(1e-6, sigma_init * 0.1)
                sigma_max = float(M_v.max() * 0.3)

            # Limites de T2 derivados de la VENTANA de ecos, con un criterio
            # explicito (ver bounds_t2_mono). Antes eran TE[1]-TE[0] y
            # 20*TE[-1]: ni fisicos, ni robustos a un TE fuera de sitio, ni
            # correctos si los TE llegaban desordenados.
            t2_lo, t2_hi = bounds_t2_mono(
                TE_v, factor_techo=factor_techo, factor_suelo=factor_suelo,
                techo_absoluto_us=techo_absoluto_us)
            bounds = (
                [M_v.min() * 0.3, t2_lo, sigma_min],
                [M_v.max() * 3.0, t2_hi, sigma_max]
            )

            # --- Multi-start ---
            t2_candidates = self._estimar_t2_iniciales(TE_v, M_v)
            initial_S0 = float(np.max(M_v) * 1.1)

            out = fit("mono", TE, M, list(zip(*bounds)),
                      starts=[[initial_S0, t, sigma_init] for t in t2_candidates])
            return out.result
        except T2EngineError:
            raise
        except Exception as e:
            print(f"❌ Error en LS mono: {e}")
            return None

    def ajustar_modelo_mle_mono(self, TE, M, factor_techo=None,
                                factor_suelo=None, techo_absoluto_us=None) -> Optional[Dict]:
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
                # Corregido por Rayleigh, igual que en el LS: ver priors.py.
                sigma_inicial = sigma_desde_std_fondo(
                    float(np.mean(self.datos_originales['STD Ruido'])))
                sigma_min = sigma_inicial * 0.5
                sigma_max = sigma_inicial * 2.0
            else:
                sigma_inicial = float(np.median(M_valid) * 0.05)
                sigma_min = max(1e-6, sigma_inicial * 0.2)
                sigma_max = max(sigma_inicial * 5.0, sigma_min * 2.0)

            s0_min = M_valid[0] * 0.05
            s0_max = float(np.max(M_valid) * 3.0)
            t2_min, t2_max = bounds_t2_mono(
                TE_valid, factor_techo=factor_techo, factor_suelo=factor_suelo,
                techo_absoluto_us=techo_absoluto_us)

            bounds = [(s0_min, s0_max), (t2_min, t2_max), (sigma_min, sigma_max)]

            starts = [[float(M_valid.max()*1.1), t, sigma_inicial]
                      for t in self._estimar_t2_iniciales(TE_valid, M_valid)]
            best_res = fit("mono", TE_valid, M_valid, bounds, starts=starts, mle=True)

            # Para MLE solo entran valores positivos. El informe histórico
            # evalúa también las muestras excluidas cuando las hay.
            if not valid_mask.all():
                s, t, noise = best_res.x
                pred = self.rician_mean(s * np.exp(-TE / t), noise)
                best_res.result.update(self.calcular_r2_y_correlaciones(M, pred))
                best_res.result["RMSE"] = float(np.sqrt(np.mean((M-pred)**2)))
            return best_res.result
        except T2EngineError:
            raise
        except Exception as e:
            print(f"❌ Error en MLE mono-exponencial: {e}")
            return None
