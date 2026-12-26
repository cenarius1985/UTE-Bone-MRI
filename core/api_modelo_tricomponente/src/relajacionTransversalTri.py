import numpy as np
from t2_julia import fit, T2EngineError
from typing import Optional, Dict
import warnings
from relajacionTransversalMono import RelajacionTransversalMono

# Import utils
from utils_relajacion import (
    rician_mean,
    media_magnitud,
    comprobar_decaimiento,
    modelo_sqrt_ruido,
    logpdf_rician,
    cargar_datos, 
    interpretar_resultados_clinicos, 
    analizar_modelos
)
from priors import (
    bounds_t2_bm,
    techo_pw_efectivo,
    validar_t2_bm_fijo_us,
    MODO_BANDAS_T2_DEFECTO,
    MODO_BANDAS_LIBRE,
    T2_LIBRE_SUELO_US_DEFECTO,
    T2_LIBRE_TECHO_US_DEFECTO,
)
warnings.filterwarnings('ignore')

# =============================================================================
# ANÁLISIS DE RELAJACIÓN TRANSVERSAL T2* CON MODELO RICIAN
# =============================================================================
#
# Pipeline para hueso cortical (UTE-MRI, 0.55T):
#
# 1. Carga de datos: TE (µs), Promedio (magnitud ROI), STD Ruido (ROI fondo)
# 2. Ajuste mono-exponencial Rician (LS):
#      min_{θ} Σ[Mᵢ - E_Rice(S₀·e^{-TEᵢ/T2*}, σ)]²
# 3. [Opcional] Ajuste MLE Rician (NLL con L-BFGS-B)
# 4. Ajuste Tri-exponencial + CS (Cortical):
#      min_{θ} Σ[Mᵢ - E_Rice(|S_bw·e^{-TEᵢ/T2_bw} + S_pw·e^{-TEᵢ/T2_pw} + S_bm·e^{-TEᵢ/T2_bm}·e^{j·2π·Δf·TE}|, σ)]²
# 5. Interpretación clínica y métricas (R², Pearson, Spearman, RMSE)
#
# Referencia principal:
#   Du et al., "Ultrashort echo time (UTE) MRI of the short T2 components
#   in the musculoskeletal system", NMR in Biomedicine, 2010.
# =============================================================================

def normalizar_escala(M, sigma):
    """
    Lleva la señal a magnitud unidad y arrastra sigma con ella.

    POR QUÉ
    -------
    El ajuste no puede depender de las UNIDADES de la señal. Los PNG 16-bit
    traen la magnitud en cuentas (0–65535); `numpy/complex` la trae en unidades
    físicas (~1e-6). Es la misma medida, seis órdenes de magnitud aparte.

    Sin normalizar, todo umbral absoluto del módulo se vuelve un umbral
    distinto según de dónde vengan los datos. Concretamente, los bounds de
    amplitud tenían un suelo absoluto de 1.0 pensado para cuentas: con la señal
    en ~1e-6 quedaban (1.0, 5.4e-06) — límite inferior POR ENCIMA del superior —
    y `differential_evolution` abortaba con "An upper bound is less than the
    corresponding lower bound". El except lo tragaba y el tricomponente salía
    vacío. Es el mismo patrón que ya se aplicó a CS en la reconstrucción:
    normalizar, resolver, devolver la escala física al final.

    POR QUÉ SIGMA TAMBIÉN
    ---------------------
    La corrección de ruido no es lineal en la señal, pero sí es HOMOGÉNEA: la
    media de una Rician (y de una chi no central) cumple

        E[|M|](f·ν, f·σ) = f · E[|M|](ν, σ)

    porque σ sólo entra como factor de escala de una función de ν/σ. Escalar M
    y σ por el mismo número deja el modelo de ruido EXACTAMENTE igual. Escalar
    sólo M lo rompería: cambiaría el SNR, que es justo lo que no debe cambiar.

    QUÉ ES INVARIANTE Y QUÉ NO
    --------------------------
    Invariantes (no hay que tocarlos al volver):  T2*, fracciones, R².
    Escalan con la señal (hay que devolverlos):   amplitudes S_*, sus std,
                                                  RMSE y RSS.

    Returns:
        (M_norm, sigma_norm, escala). `escala` es el factor por el que hay que
        multiplicar las magnitudes ajustadas para volver a las unidades de
        entrada. Devuelve escala=None si la señal no es utilizable.
    """
    M = np.asarray(M, dtype=float)
    escala = float(np.max(M)) if M.size else 0.0
    if not np.isfinite(escala) or escala <= 0.0:
        return M, sigma, None
    return M / escala, float(sigma) / escala, escala


def intercambiar_pools_agua(p):
    """
    Intercambia los dos pools de agua en el vector del stick-breaking
    [a, T2_1, b, T2_2, S_0, T2_bm] → [a', T2_2, b', T2_1, S_0, T2_bm].

    En modo de bandas LIBRES ninguna banda fija cuál pool es el rápido, así
    que el óptimo puede llegar con las etiquetas cruzadas (label switching).
    El modelo es EXACTAMENTE invariante bajo este intercambio — misma señal,
    mismo coste — porque sólo renombra los pools; devolverlo ordenado
    (pool 1 = rápido) hace que fracciones, ± y topes sigan correspondiendo a
    lo que se reporta. En modo contiguo nunca hace falta: las bandas ya
    imponen T2_bw ≤ split ≤ T2_pw.

    El mapa del stick-breaking: pool1 = S_0·a, pool2 = S_0·(1-a)·b, así que
    tras el intercambio a' = (1-a)·b y b' = a/(1-a'). Con a=0 y b=1 (pool2
    se lo lleva todo) el denominador se anula: b' = 0 es la solución física
    (pool2' vacío).
    """
    a, t2_1, b, t2_2, s0 = float(p[0]), float(p[1]), float(p[2]), float(p[3]), float(p[4])
    resto = p[5:]
    a_n = (1.0 - a) * b
    denom = 1.0 - a_n
    b_n = a / denom if denom > 1e-12 else 0.0
    return np.concatenate([
        np.array([a_n, t2_2, float(np.clip(b_n, 0.0, 1.0)), t2_1, s0]),
        np.asarray(resto, dtype=float)])


#: Fase (rad) que recorre el término de médula antes de decaer a 1/e:
#: 2π·Δf·T2_bm. Por debajo de ~1 rad el componente desaparece antes de
#: completar un sexto de ciclo de la oscilación agua-grasa: el término es
#: NUMÉRICAMENTE indistinguible de un agua y su etiqueta es arbitraria.
#: Con Δf = 82 Hz eso son T2_bm < ~1,9 ms — una médula de verdad (decenas
#: de ms) nunca entra aquí.
FASE_OSCILACION_MUERTA_RAD: float = 1.0


def bm_usurpa_un_agua(p, delta_f: float) -> bool:
    """
    ¿El término de médula lleva un componente que NO oscila y que pesa más
    que el agua más liviana? (P7-bis, sólo modo libre.)

    Sin bandas, el óptimo global puede dejar el componente RÁPIDO en el slot
    de médula — como su oscilación está muerta, el ajuste es igual de bueno
    y no hay forma de distinguirlo desde el coste. Se detecta aquí para
    devolverlo a un pool de agua: la física no cambia, la lectura sí (una
    «médula» de 1,6 ms con el 13 % de la señal de una ROI cortical es agua
    ligada con la etiqueta equivocada — caso real del 25-08).
    """
    a, b, s0, t2_bm = float(p[0]), float(p[2]), float(p[4]), float(p[5])
    if 2.0 * np.pi * delta_f * (t2_bm / 1e6) >= FASE_OSCILACION_MUERTA_RAD:
        return False
    s1, s2 = s0 * a, s0 * (1.0 - a) * b
    s3 = s0 * (1.0 - a) * (1.0 - b)
    return s3 > min(s1, s2)


def intercambiar_bm_agua(p):
    """
    Devuelve el término de médula al pool de agua MÁS LIVIANO (P7-bis).

    Intercambia (amplitud, T2) entre el slot de médula y el agua con menos
    señal, en el vector del stick-breaking [a, T2_1, b, T2_2, S_0, T2_bm].
    Con el agua 2 el mapa es simétrico (b ↔ 1-b); con el agua 1 hay que
    rederivar el stick. NO es una invariancia exacta del modelo —el término
    de médula oscila y el de agua no— pero sólo se invoca cuando la
    oscilación está muerta (ver `bm_usurpa_un_agua`), donde la diferencia es
    un epsilon de ruido. SIN re-pulado a propósito: el repulido prefiere el
    etiquetado cruzado por ese mismo epsilon, y la convención es justamente
    lo que decide el empate.
    """
    a, t2_1, b, t2_2, s0 = float(p[0]), float(p[1]), float(p[2]), float(p[3]), float(p[4])
    resto = list(p[5:])
    t2_bm = float(resto[0])
    s1, s2 = s0 * a, s0 * (1.0 - a) * b
    s3 = s0 * (1.0 - a) * (1.0 - b)
    if s1 <= s2:   # intercambio con el agua 1: a' = s3/S_0, b' = s2/(s1+s2)
        a_n = s3 / s0 if s0 > 0 else 0.0
        denom = s1 + s2
        b_n = s2 / denom if denom > 0 else 0.0
        return np.concatenate([
            np.array([float(np.clip(a_n, 0.0, 1.0)), t2_bm,
                      float(np.clip(b_n, 0.0, 1.0)), t2_2, s0]),
            np.asarray([t2_1] + resto[1:], dtype=float)])
    # intercambio con el agua 2: b ↔ 1-b, T2_2 ↔ T2_bm
    return np.concatenate([
        np.array([a, t2_1, float(np.clip(1.0 - b, 0.0, 1.0)), t2_bm, s0]),
        np.asarray([t2_2] + resto[1:], dtype=float)])


class RelajacionTransversal:
    """
    Analizador de relajación transversal T2* con modelo de ruido Rician.

    Modelos implementados:
      - Mono-exponencial Rician (LS): M(TE) = E_Rice[S₀·exp(-TE/T2*), σ]
      - Mono-exponencial Rician (MLE): maximiza log-PDF Rician
      - 3-Componentes + Chemical Shift (cortical):
          |S_bw·e^(-TE/T2_bw) + S_pw·e^(-TE/T2_pw) + S_bm·e^(-TE/T2_bm)·e^(j·2π·Δf·TE)|
          Separa bound water, pore water y contaminación de médula.

    Para hueso cortical (tipo_tejido='cortical'):
      El modelo 3-Comp-CS separa tres pools:
      - Bound water (BW): colágeno, T2* ~ 50-500 µs
      - Pore water (PW): canales Haversianos, T2* ~ 1-50 ms
      - Bone marrow (BM): contaminación por volumen parcial, T2* ~ 30-80 ms
      Incluye indicador de calidad de ROI por nivel de contaminación de médula.

    Unidades: TE y T2* en microsegundos (µs). Para convertir a ms: valor/1000.
    """

    def __init__(self, archivo_datos: str = None, tipo_tejido: str = None, configuracion_personalizada: Dict = None, mostrar_mle: bool = True):
        """
        Inicializa el analizador de relajación transversal
        
        Args:
            archivo_datos: Ruta al archivo Excel con datos
            tipo_tejido: Tipo de tejido ('cortical', 'medula', 'tejido', 'grasa')
            configuracion_personalizada: Diccionario con configuración personalizada
            mostrar_mle: Si True, incluye los modelos MLE en la visualización y
                         la interpretación clínica. Si False, los modelos MLE se
                         calculan igualmente pero no se muestran en gráficos ni
                         en el resumen clínico. Útil para resultados finales donde
                         solo se desea mostrar el modelo LS+Prior.
        """
        self.archivo_datos = archivo_datos
        self.datos_originales = None
        self.resultados_modelos = {}
        self.tipo_tejido = tipo_tejido
        self.mostrar_mle = mostrar_mle
        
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

    # --- Delegated Methods ---
    # NOTA: graficar_t2_y_snr eliminado — la visualización migró a Plotly en el
    # frontend (ver T2StarPlotlyChart.tsx). La API entrega plot_data (JSON) en
    # vez del PNG matplotlib.

    def cargar_datos(self, archivo_datos: str) -> None:
        """Carga datos desde archivo Excel (Delegado)"""
        cargar_datos(self, archivo_datos)

    def interpretar_resultados_clinicos(self, resultados_modelos: Dict) -> None:
        """Proporciona interpretación clínica (Delegado)"""
        interpretar_resultados_clinicos(self, resultados_modelos)

    def analizar_modelos(self) -> None:
        """Ejecuta análisis de todos los modelos (Delegado)"""
        analizar_modelos(self, tipo_tejido=self.tipo_tejido)

    def _aplicar_configuracion_tejido(self, tipo_tejido: str) -> None:
        """
        Aplica configuración específica según el tipo de tejido
        
        Args:
            tipo_tejido: Tipo de tejido a analizar
        """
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

    def ajustar_modelo_ls_mono(self, TE, M,
                               factor_techo=None, factor_suelo=None,
                               techo_absoluto_us=None) -> Optional[Dict]:
        """Ajuste mono-exponencial LS Rician — delegado a RelajacionTransversalMono.
        Los factores de bounds son priors editables (2026-08-15); sin valores,
        los defectos históricos."""
        mono = RelajacionTransversalMono(tipo_tejido=self.tipo_tejido)
        mono.datos_originales = self.datos_originales
        return mono.ajustar_modelo_ls_mono(
            TE, M, factor_techo=factor_techo, factor_suelo=factor_suelo,
            techo_absoluto_us=techo_absoluto_us)

    def ajustar_modelo_mle_mono(self, TE, M,
                                factor_techo=None, factor_suelo=None,
                                techo_absoluto_us=None) -> Optional[Dict]:
        """Ajuste mono-exponencial MLE Rician — delegado a RelajacionTransversalMono."""
        mono = RelajacionTransversalMono(tipo_tejido=self.tipo_tejido)
        mono.datos_originales = self.datos_originales
        return mono.ajustar_modelo_mle_mono(
            TE, M, factor_techo=factor_techo, factor_suelo=factor_suelo,
            techo_absoluto_us=techo_absoluto_us)






    def ajustar_modelo_triexponencial_cs(self, TE, M, sigma: float,
                                          delta_f=82.0,
                                          t2_bm_ref=None,
                                          n_coils: float = 1.0,
                                          t2_bw_pw_split: float = 1500.0,
                                          t2_bm_fijo_us=None,
                                          t2_bw_suelo_us: float = 20.0,
                                          t2_pw_techo_factor: float = 2.0,
                                          t2_pw_techo_us: float = 0.0,
                                          t2_bm_rango_fisiologico_us=None,
                                          ventana_prior_relativa=None,
                                          modo_bandas_t2: str = MODO_BANDAS_T2_DEFECTO,
                                          t2_libre_suelo_us: float = T2_LIBRE_SUELO_US_DEFECTO,
                                          t2_libre_techo_us: float = T2_LIBRE_TECHO_US_DEFECTO) -> Optional[Dict]:
        """
        Modelo 3-componentes con chemical shift explícito.

        Señal (fracciones de señal en TE=0, restricción f_bw+f_pw+f_bm = 1):
          ν(TE) = S_0 · | f_bw·e^(-TE/T2_bw) + f_pw·e^(-TE/T2_pw)
                          + f_bm·e^(-TE/T2_bm)·e^(j·2π·Δf·TE) |

        Las amplitudes por tejido en TE=0 son S_0·f_tejido ("magnitudes
        diferenciadas por tejido"). El ajuste worka sobre las fracciones,
        no sobre amplitudes sueltas: mis grados de libertad (2 fracciones +
        S_0 frente a 3 amplitudes), pero las fracciones —y su ±— salen del
        propio ajuste en lugar de derivarse a posteriori.

        Parámetros ajustados: f_bw, T2_bw, f_pw, T2_pw, S_0 (+ T2_bm si no
        está anclado). Conocidos: Δf = 82 Hz a 0.55T, σ (ROI de aire).

        Usa differential_evolution (global) para evitar mínimos locales
        causados por la fase oscilatoria.

        La función de costo usa media_magnitud(pred, sigma, n_coils) en vez de la señal
        determinista directamente, eliminando el bias del piso de ruido Rician
        a bajos SNR (TEs largos).

        Args:
            TE:        Tiempos de eco (µs)
            M:         Magnitud promedio de ROI cortical
            sigma:     STD del ruido. Requerido para corrección Rician en LSQ.
            delta_f:   Chemical shift en Hz
            t2_bm_ref: T2* de médula de referencia (µs), para restringir T2_bm
            t2_bm_fijo_us: Si se da, T2_bm se CONGELA en ese valor y el ajuste
                       pasa a tener 5 parámetros libres. Tiene prioridad sobre
                       `t2_bm_ref`. Ver `priors.py` para el porqué.

        Returns:
            Dict con parámetros ajustados o None
        """


        print(f"   🧬 Ajustando modelo 3-componentes + chemical shift (Δf={delta_f} Hz)...")

        # Ajustar en magnitud unidad: ver normalizar_escala() para el porqué.
        # Las amplitudes vuelven a las unidades de entrada al final.
        M, sigma, escala = normalizar_escala(M, sigma)
        if escala is None:
            print("      ❌ Señal no positiva o no finita: no hay nada que ajustar.")
            return None

        # Antes de ajustar: ¿esto es siquiera un decaimiento? Si la señal sube,
        # ningún modelo puede ajustarla con sentido y el optimizador se limitará
        # a empujar parámetros contra las paredes. Detecta un caso que ni los
        # topes ni el R² ven (medido en banco virtual: T2_bw al doble, R²=0.955,
        # sin ningún parámetro en tope).
        chequeo = comprobar_decaimiento(TE, M, sigma=sigma, delta_f=delta_f)
        if not chequeo['monotona']:
            print(f"      ⚠️  {chequeo['aviso']}")

        M_max = float(np.max(M))
        TE_ms = TE / 1000.0
        TE_s  = TE / 1e6

        # ── Modo de bandas (P7) ─────────────────────────────────────────
        # `libre`: los TRES T2* buscan en [t2_libre_suelo_us,
        # t2_libre_techo_us] y todo el andamiaje de bandas/priors de médula
        # queda anulado — T2_bm es SIEMPRE el sexto parámetro libre. Es la
        # referencia diagnóstica contra la que se prueban las bandas: si
        # libre y contiguo dan lo mismo, los priors no están decidiendo.
        bandas_libres = (modo_bandas_t2 == MODO_BANDAS_LIBRE)

        # ── Origen de T2_bm: congelado o acotado ─────────────────────────
        # En modo `fijo` T2_bm NO es un parámetro: es un ancla declarada. Se
        # congela y el ajuste queda con 5 libres en vez de 6, lo que estabiliza
        # T2_bw y T2_pw — que son los que de verdad se quieren medir. La médula
        # es un parámetro de estorbo (absorbe la grasa para que no contamine),
        # no un objetivo de medida.
        #
        # Sigue definiéndose el rango [t2_bm_min, t2_bm_max] aunque esté
        # congelado, porque el techo de T2_pw se apoya en el suelo de BM para
        # que el eje T2* quede cubierto sin saltos (ver abajo).
        # Congelar TAMBIÉN en bandas libres (decisión del usuario 30-08: la
        # "opción 3 sin límites"): el T2_bm medido por el bi-comp congela el
        # término que oscila y los DOS pools de agua buscan libremente en el
        # rango único. El bm congelado no participa del rango libre — no es
        # parámetro, se reinserta vía _libre_a_completo como en contiguo.
        congelar_t2_bm = (t2_bm_fijo_us is not None)
        if congelar_t2_bm:
            if (bandas_libres and self.configuracion.get("modelo_prior_medula")=="bi-comp"
                    and t2_bm_fijo_us==self.configuracion.get("t2_medula_medido")
                    and t2_libre_suelo_us<=t2_bm_fijo_us<=t2_libre_techo_us):
                t2_bm_congelado=float(t2_bm_fijo_us)
            else:
                t2_bm_congelado = validar_t2_bm_fijo_us(t2_bm_fijo_us)
            t2_bm_min = t2_bm_max = t2_bm_congelado
        elif bandas_libres:
            t2_bm_min = t2_bm_max = None   # el bound real es el rango libre
        else:
            t2_bm_min, t2_bm_max = bounds_t2_bm(
                t2_bm_ref, rango_fisiologico_us=t2_bm_rango_fisiologico_us,
                ventana_relativa=ventana_prior_relativa)

        # ── Bandas CONTIGUAS, sin zonas prohibidas ───────────────────────
        # Antes las bandas dejaban dos huecos donde ningun parametro podia
        # caer, y si el valor real estaba ahi el optimizador tenia que elegir
        # una pared:
        #     T2_bw 0.02–1 ms | HUECO 1–3 ms | T2_pw 3–20 ms | HUECO 20–30 ms
        # Eso producia justo el patron observado: unos ajustes clavados en 1 ms
        # y otros en 3 ms o en 20 ms. El sujeto 00167 se pegaba a T2_pw=20 ms
        # queriendo subir al hueco de 20–30.
        #
        # Ahora la frontera BW/PW es un unico valor (t2_bw_pw_split) y el techo
        # de PW coincide con el suelo de BM, de modo que el eje T2* queda
        # cubierto sin saltos entre 0.02 ms y t2_bm_max.
        # El suelo de las amplitudes es 0, no un valor absoluto: una componente
        # ausente (S=0) es un resultado físicamente legítimo, y con la señal ya
        # normalizada cualquier constante en cuentas no significaría nada. Que el
        # ajuste caiga en 0 no pasa inadvertido — detectar_topes usa una
        # tolerancia relativa al RANGO, así que lo marca igual.
        #
        # P6: el tope explícito (t2_pw_techo_us) entra como ingrediente más del
        # max(): sólo puede LEVANTAR el techo, jamás abrir un hueco. 0 = inactivo.
        #
        # P7: en modo LIBRE no hay bandas ni techo derivado — los tres T2*
        # comparten el rango único editable y el eje se cubre por construcción.
        if bandas_libres:
            bounds_t2_agua = (max(1e-6, t2_libre_suelo_us), t2_libre_techo_us)
            t2_pw_max = t2_libre_techo_us
        else:
            bounds_t2_agua = None
            t2_pw_max = techo_pw_efectivo(t2_bm_min, t2_bw_pw_split,
                                          t2_pw_techo_factor, t2_pw_techo_us)

        # ── Restricción de fracciones de señal: S_bw+S_pw+S_bm = S_0 ────
        # Las tres amplitudes dejan de ser parámetros independientes: entran
        # al modelo como fracciones de la señal total en TE=0,
        #     ν(TE) = S_0·|f_bw·e^(-TE/T2_bw) + f_pw·e^(-TE/T2_pw)
        #                     + f_bm·e^(-TE/T2_bm)·e^(j·2π·Δf·TE)|
        # con f_bw+f_pw+f_bm = 1 EXACTO por construcción (stick-breaking):
        #     f_bw = a;   f_pw = (1-a)·b;   f_bm = (1-a)·(1-b);   a,b ∈ [0,1]
        # así el optimizador de caja (differential_evolution) recorre el
        # símplex completo sin regiones prohibidas y sin fracciones negativas.
        # Los grados de libertad no cambian (2 fracciones + S_0 en vez de 3
        # amplitudes); lo que cambia es que las fracciones —y su ±— salen del
        # ajuste, y que S_0·f_tejido es la magnitud por tejido en TE=0.
        # S_0 ∈ [0, 3·M_max]: por desigualdad triangular ν(TE) ≤ S_0 siempre
        # (en TE=0 los tres fasores están alineados), así que S_0 ≥ M_max en
        # la práctica; el techo cubre el caso extremo T2_bw = 20 µs puro.
        bounds = [
            (0.0, 1.0),                        # f_bw — fracción de señal en TE=0
            bounds_t2_agua if bandas_libres else (t2_bw_suelo_us, t2_bw_pw_split),  # T2_bw
            (0.0, 1.0),                        # f_pw — fracción del resto (stick)
            bounds_t2_agua if bandas_libres else (t2_bw_pw_split, t2_pw_max),  # T2_pw
            (0.0, M_max * 3.0),                # S_0  — señal total en TE=0
            bounds_t2_agua if bandas_libres else (t2_bm_min, t2_bm_max),      # T2_bm
        ]
        # En contiguo: T2_bw = suelo(prior)–frontera; T2_pw = frontera–techo
        # derivado; T2_bm = su ventana (o el ancla). En libre: los tres T2*
        # en el rango único — ver arriba.

        # ── Espacio LIBRE del optimizador ────────────────────────────────
        # T2_bm es el ÚLTIMO del vector, así que congelarlo es quedarse con el
        # prefijo. `_libre_a_completo` reinserta el ancla para evaluar el
        # modelo y deshace el stick-breaking hacia amplitudes físicas; todo
        # lo que viene después (topes, Hessiana, bootstrap, AICc) trabaja en
        # el espacio libre, que es donde están los grados de libertad de
        # verdad.
        bounds_libres = bounds[:-1] if congelar_t2_bm else bounds
        full = [0.] * 5 + [t2_bm_congelado if congelar_t2_bm else 0.]
        try:
            res = fit("tri", TE, M, bounds_libres, sigma=sigma, coils=n_coils,
                      hz=delta_f, scale=escala, full=full, unbounded=bandas_libres)
            result = res.result
            result.update(
                origen_t2_bm="libre" if bandas_libres else "fijo" if congelar_t2_bm else "roi_medula",
                t2_bm_ancla_us=t2_bm_congelado if congelar_t2_bm else None,
                t2_bm_congelado=bool(congelar_t2_bm),
                pool_podado=res.pools, serie_monotona=chequeo["monotona"],
                aviso_decaimiento=chequeo["aviso"])
            result["fiable"] = result["fiable"] and chequeo["monotona"]
            if np.var(M) < 1e-6 * np.mean(M)**2:
                result["R2"] = float("nan")
            return result
        except T2EngineError:
            raise
        except Exception as e:
            print(f"      ❌ Error en modelo 3-comp: {e}")
            return None

    def ajustar_modelo_biexponencial_cs(self, TE, M, sigma: float,
                                         delta_f=82.0, t2_bm_ref=None,
                                         n_coils: float = 1.0,
                                         t2_bw_suelo_us: float = 20.0,
                                         t2_bm_rango_fisiologico_us=None,
                                         ventana_prior_relativa=None,
                                         modo_bandas_t2: str = MODO_BANDAS_T2_DEFECTO,
                                         t2_libre_suelo_us: float = T2_LIBRE_SUELO_US_DEFECTO,
                                         t2_libre_techo_us: float = T2_LIBRE_TECHO_US_DEFECTO,
                                         contexto: str = "") -> Optional[Dict]:
        """
        Modelo de DOS componentes: un solo pool de agua + médula con chemical shift.

          |S_w·e^(-TE/T2_w) + S_bm·e^(-TE/T2_bm)·e^(j·2π·Δf·TE)|

        Existe para poder responder, con un criterio estadístico y no por
        impresión, si los datos soportan de verdad tres pools separados.

        El modelo de 3 componentes SIEMPRE dará un R² mayor o igual que este,
        porque tiene dos parámetros libres más. Esa es exactamente la razón por
        la que el R² no sirve para decidir entre ellos y hay que usar AIC/BIC,
        que penalizan la libertad extra.

        4 parámetros: S_w, T2_w, S_bm, T2_bm (frente a los 6 del tricomponente).

        `contexto`: etiqueta para los logs cuando el ajuste NO es la referencia
        del AICc sobre la ROI cortical — hoy, el ancla de la ROI de médula
        (modo roi_medula), que corre este mismo modelo en bandas libres.

        Returns:
            Dict con parámetros, R², RMSE, AIC/BIC y params_en_tope, o None.
        """


        _sufijo = f" · {contexto}" if contexto else ""
        print(f"   🧬 Ajustando modelo 2-componentes + chemical shift"
              f"({'referencia' if not contexto else contexto})...")

        # Misma normalizacion que el 3-comp, y por el mismo motivo. Ademas TIENE
        # que ser la misma: los dos AICc se comparan entre si, asi que ambos
        # modelos deben ajustarse sobre la misma escala.
        M, sigma, escala = normalizar_escala(M, sigma)
        if escala is None:
            print("      ❌ Señal no positiva o no finita: no hay nada que ajustar.")
            return None

        M_max = float(np.max(M))
        TE_s = TE / 1e6

        if t2_bm_ref is not None:
            t2_bm_min, t2_bm_max = t2_bm_ref * 0.5, t2_bm_ref * 1.5
        else:
            t2_bm_min, t2_bm_max = 30000.0, 120000.0

        # Banda de agua ancha a propósito: aquí NO se pretende separar bound de
        # pore water, sino dejar que un único pool encuentre su mejor sitio.
        # Suelo de amplitud en 0: ver el 3-comp para el porqué.
        #
        # P7: en modo libre, sus DOS T2* en el mismo rango único que el
        # 3-comp — la comparación por AICc tiene que ser bajo reglas iguales
        # o el grado de libertad extra no decide nada honesto.
        bandas_libres = (modo_bandas_t2 == MODO_BANDAS_LIBRE)
        bounds_t2 = ((max(1e-6, t2_libre_suelo_us), t2_libre_techo_us) if bandas_libres
                     else None)
        bounds = [
            (0.0, M_max * 2.0),          # S_w
            bounds_t2 or (t2_bw_suelo_us, t2_bm_min),  # T2_w — suelo (prior) hasta el suelo de BM
            (0.0, M_max * 3.0),          # S_bm
            bounds_t2 or (t2_bm_min, t2_bm_max),      # T2_bm
        ]

        try:
            res = fit("bi", TE, M, bounds, sigma=sigma, coils=n_coils, hz=delta_f, scale=escala)
            return res.result
        except T2EngineError:
            raise
        except Exception as e:
            print(f"      ❌ Error en modelo 2-comp: {e}")
            return None

    def ajustar_modelo_mle_triexponencial_cs(self, TE, M, sigma: float, res_lsq: Dict,
                                              delta_f=82.0, t2_bm_ref=None,
                                              n_coils: float = 1.0,
                                              t2_bw_pw_split: float = 1500.0,
                                              t2_bm_fijo_us=None,
                                              t2_bw_suelo_us: float = 20.0,
                                              t2_pw_techo_factor: float = 2.0,
                                              t2_pw_techo_us: float = 0.0,
                                              t2_bm_rango_fisiologico_us=None,
                                              ventana_prior_relativa=None,
                                              modo_bandas_t2: str = MODO_BANDAS_T2_DEFECTO,
                                              t2_libre_suelo_us: float = T2_LIBRE_SUELO_US_DEFECTO,
                                              t2_libre_techo_us: float = T2_LIBRE_TECHO_US_DEFECTO) -> Optional[Dict]:
        """
        Ajusta el modelo 3-componentes con Chemical Shift utilizando
        Maximum Likelihood Estimation (MLE) bajo la distribución Rician.
        
        Para evitar mínimos locales causados por la oscilación de la fase,
        requiere los resultados previos del ajuste LSQ como iteración inicial (x0).
        
        Args:
            TE: Tiempos de eco (µs)
            M: Magnitud promedio de ROI cortical
            sigma: STD del ruido 
            res_lsq: Diccionario de resultados del LSQ previo 
            delta_f: Chemical shift (Hz)
            t2_bm_ref: T2* de médula (prior)
            
        Returns:
            Dict con parámetros ajustados o None
        """
        if res_lsq is None or not res_lsq.get('converged', False):
            print("   ⚠️ No se puede ejecutar MLE 3-Comp sin convergencia previa de LSQ.")
            return None
            
        if sigma <= 0:
            print("   ⚠️ MLE 3-Comp abortado: sigma inválido o 0.")
            return None
            
        print(f"   🧬 Ajustando MLE 3-componentes + chemical shift (Ruido Riciano, σ={sigma:.2f})...")
        
        # Misma normalizacion que el LSQ (ver normalizar_escala).
        M, sigma, escala = normalizar_escala(M, sigma)
        if escala is None:
            print("   ⚠️ MLE 3-Comp abortado: señal no positiva o no finita.")
            return None

        # 1. Parámetros iniciales (del modelo LSQ previo)
        #    OJO: el LSQ devuelve sus amplitudes en unidades FISICAS, y aqui se
        #    trabaja normalizado y en FRACCIONES (stick-breaking). Hay que
        #    convertir: S_0 = S_bw+S_pw+S_bm, a = f_bw, b = f_pw/(f_pw+f_bm).
        #    Los T2 no se tocan: son invariantes de escala.
        s_bw_n = float(res_lsq['S_bw']) / escala
        s_pw_n = float(res_lsq['S_pw']) / escala
        s_bm_n = float(res_lsq['S_bm']) / escala
        s0_n = s_bw_n + s_pw_n + s_bm_n
        if s0_n <= 0:
            print("   ⚠️ MLE 3-Comp abortado: el LSQ no dejó señal total positiva.")
            return None
        a0 = float(np.clip(s_bw_n / s0_n, 0.0, 1.0))
        resto_n = s_pw_n + s_bm_n
        b0 = float(np.clip(s_pw_n / resto_n, 0.0, 1.0)) if resto_n > 0 else 0.5
        x0_full = np.array([a0, res_lsq['T2_bw'],
                            b0, res_lsq['T2_pw'],
                            s0_n, res_lsq['T2_bm']])

        M_max = float(np.max(M))

        # 2. Límites (Bounds) - igual que en LSQ: fracciones + S_0
        # P7 + ancla congelado: el congelado TAMBIÉN aplica en libre (misma
        # regla que el LSQ — "opción 3 sin límites"); sin ancla, los tres T2*
        # comparten el rango único.
        bandas_libres = (modo_bandas_t2 == MODO_BANDAS_LIBRE)
        congelar_t2_bm = (t2_bm_fijo_us is not None)
        if congelar_t2_bm:
            if (bandas_libres and self.configuracion.get("modelo_prior_medula")=="bi-comp"
                    and t2_bm_fijo_us==self.configuracion.get("t2_medula_medido")
                    and t2_libre_suelo_us<=t2_bm_fijo_us<=t2_libre_techo_us):
                t2_bm_congelado=float(t2_bm_fijo_us)
            else:
                t2_bm_congelado = validar_t2_bm_fijo_us(t2_bm_fijo_us)
            t2_bm_min = t2_bm_max = t2_bm_congelado
        elif bandas_libres:
            t2_bm_min = t2_bm_max = None
        else:
            t2_bm_min, t2_bm_max = bounds_t2_bm(
                t2_bm_ref, rango_fisiologico_us=t2_bm_rango_fisiologico_us,
                ventana_relativa=ventana_prior_relativa)

        # Mismas bandas CONTIGUAS y misma restricción de fracciones que el
        # LSQ (ver alli el porque). Deben coincidir: el MLE arranca del
        # optimo del LSQ, y si sus bounds fueran distintos el x0 podria
        # caer fuera del dominio. Incluye el tope explícito de P6 y el
        # rango único de P7.
        if bandas_libres:
            bounds_t2_agua = (max(1e-6, t2_libre_suelo_us), t2_libre_techo_us)
        else:
            bounds_t2_agua = None
            t2_pw_max = techo_pw_efectivo(t2_bm_min, t2_bw_pw_split,
                                          t2_pw_techo_factor, t2_pw_techo_us)
        bounds = [
            (0.0, 1.0),                        # 0: f_bw — fracción de señal en TE=0
            bounds_t2_agua if bandas_libres else (t2_bw_suelo_us, t2_bw_pw_split),  # 1: T2_bw
            (0.0, 1.0),                        # 2: f_pw — fracción del resto (stick)
            bounds_t2_agua if bandas_libres else (t2_bw_pw_split, t2_pw_max),  # 3: T2_pw
            (0.0, M_max * 3.0),                # 4: S_0  — señal total en TE=0
            bounds_t2_agua if bandas_libres else (t2_bm_min, t2_bm_max),      # 5: T2_bm
        ]

        # ── Poda heredada del LSQ ─────────────────────────────────────────
        # Si el LSQ podó un pool por AICc (fracción anclada a cero/uno), el
        # MLE refina el modelo ADOPTADO: no vuelve a soltar la fracción, o
        # el pool fantasma que la parsimonia quitó reaparece con un 5-10 %
        # de ruido y sin marca alguna — el "modelo que engaña".
        _PIN_POR_POOL = {'BW': (0, 0.0), 'PW': (2, 0.0), 'BM': (2, 1.0)}
        pins = {slot: val
                for pool in (res_lsq.get('pool_podado') or [])
                if pool in _PIN_POR_POOL
                for slot, val in [_PIN_POR_POOL[pool]]}
        for _s, _v in pins.items():
            x0_full[_s] = _v

        # ── Espacio libre: sin T2_bm congelado ni fracciones podadas ──────
        slots_libres = [i for i in range(6)
                        if not (congelar_t2_bm and i == 5) and i not in pins]
        bounds_libres = [bounds[i] for i in slots_libres]
        x0 = np.clip(np.array([x0_full[i] for i in slots_libres]),
                     [b[0] for b in bounds_libres],
                     [b[1] for b in bounds_libres])

        try:
            if congelar_t2_bm:
                x0_full[5] = t2_bm_congelado
            # La ventana sigue siendo un límite duro. Solo una medición
            # independiente aceptada, sin recorte ni poda, aporta información.
            cfg = self.configuracion
            prior = cfg.get("priors_usados") or {}
            anchor = width = 0.
            if (not bandas_libres and not congelar_t2_bm and not pins
                    and prior.get("origen_t2_bm") == "roi_medula"
                    and cfg.get("modelo_prior_medula") == "bi-comp"
                    and not cfg.get("t2_prior_recortado") and t2_bm_ref):
                anchor = float(t2_bm_ref)
                width = anchor * prior.get("sigma_prior_bm_relativa", 0.)
            res = fit("tri", TE, M, bounds_libres, sigma=sigma, coils=n_coils, scale=escala,
                      anchor=anchor, width=width, roi_mean=prior.get("media_roi", False),
                      hz=delta_f, starts=[x0], slots=slots_libres, full=x0_full, mle=True,
                      unbounded=bandas_libres)
            result = res.result
            result.update(
                origen_t2_bm="libre" if bandas_libres else "fijo" if congelar_t2_bm else "roi_medula",
                t2_bm_ancla_us=t2_bm_congelado if congelar_t2_bm else None,
                t2_bm_congelado=bool(congelar_t2_bm),
                pool_podado=list(res_lsq.get("pool_podado") or []))
            return result
        except T2EngineError:
            raise
        except Exception as e:
            print(f"      ❌ Error optimizando MLE 3-comp: {e}")
            return None

def analizar_t2_rapido(archivo_datos: str, tipo_tejido: str, configuracion_personalizada: Dict = None, guardar_figura: bool = True, mostrar_mle: bool = True):
    """
    Función helper para realizar un análisis rápido completo
    
    Args:
        mostrar_mle: Si True, incluye modelos MLE en gráficos e interpretación.
                     Si False, los MLE se calculan pero no se visualizan.
    """
    print(f"\n🚀 Iniciando análisis rápido para: {tipo_tejido}")
    if not mostrar_mle:
        print(f"   ℹ️ Visualización MLE desactivada (mostrar_mle=False)")
    
    analizador = RelajacionTransversal(
        archivo_datos=archivo_datos,
        tipo_tejido=tipo_tejido,
        configuracion_personalizada=configuracion_personalizada,
        mostrar_mle=mostrar_mle
    )
    
    # Ejecutar análisis
    analizador.analizar_modelos()

    # Visualización migrada a Plotly en el frontend (el parámetro guardar_figura
    # queda por compatibilidad con el código CLI/notebook, pero la API no lo usa).
    _ = guardar_figura

    return analizador
