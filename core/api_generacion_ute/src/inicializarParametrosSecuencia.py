import pypulseq as pp
from ajustarParametros import ajustarParametros
from parametros import parametros_efectivos

def inicializarParametrosSecuencia(sys, overrides=None):
   # Inicializa los parámetros básicos de la secuencia UTE
   #
   # Los parámetros avanzados (rf_duration, ro_duration, Ndummy, spoiling…)
   # vienen de src/parametros.py — FUENTE ÚNICA compartida con la API (S1 del
   # runbook actualizacion-secuencia.md). Antes estaban duplicados aquí y en
   # app/services/generation.py.

   # Crear un nuevo objeto de secuencia
   seq = pp.Sequence(sys)

   # Parámetros de adquisición
   fov = 180e-3                    # FOV en metros 160-180 fov comun
   Nx0 = 500                       # Muestras/rayo objetivo (conteo EXACTO tras fix unión rampa/meseta)
   oversamplingRadial = 1         # Sobremuestreo Radial

   # 🎯 PARÁMETROS COMPRESSED SENSING 🎯
   # Factor de submuestreo: porcentaje de rayos a usar del criterio Nyquist
   # Ejemplos comunes:
   # cs_undersampling_factor = 1.0   # 100% - Sin aceleración (muestreo completo)
   # cs_undersampling_factor = 0.8   #  80% - Aceleración 1.25x
   # cs_undersampling_factor = 0.5   #  50% - Aceleración 2x
   # cs_undersampling_factor = 0.3   #  30% - Aceleración 3.33x
   # cs_undersampling_factor = 0.2   #  20% - Aceleración 5x
   cs_undersampling_factor = 1    # 🔧 CAMBIAR AQUÍ EL PORCENTAJE DESEADO

   [Nx, Nr, delta_theta] = ajustarParametros(fov, Nx0, oversamplingRadial, cs_undersampling_factor)

   # Parámetros avanzados: defaults validados de parametros.py (fuente única)
   p = parametros_efectivos(overrides)

   # Parámetros de pulso y adquisición
   alpha = 20                      # Ángulo de inversión
   sliceThickness = 10e-3          # Grosor de la rebanada
   TR = 60e-3                      # TR
   Ndummy = p['Ndummy']            # Número de exploraciones ficticias
   rf_duration = p['rf_duration']  # Duración del pulso de excitación
   ro_duration = p['ro_duration']  # Tiempo de lectura: controla el ancho de banda de RO y el desenfoque T2
   minRF_to_ADC_time = 20e-6       # Parámetro que define TE junto con ro_discard
   ro_discard = p['ro_discard']    # Muestras de ADC ficticias para descartar (debido al filtro ADC)
   ro_spoil = p['ro_spoil']        # Extender RO para lograr el spoiling
   rfSpoilingInc = p['rfSpoilingInc']  # Incremento de spoiling de RF

   return seq, fov, Nx, Nr, delta_theta, alpha, sliceThickness, TR, Ndummy, rf_duration, ro_duration, minRF_to_ADC_time, ro_discard, ro_spoil, rfSpoilingInc, Nx0, oversamplingRadial, cs_undersampling_factor