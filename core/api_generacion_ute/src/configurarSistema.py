import pypulseq as pp


def configurarSistema(max_grad=18.0, max_slew=30.0,
                      rf_ringdown_time=20e-6, rf_dead_time=100e-6,
                      adc_dead_time=10e-6):
   """
   Configuración de los límites del sistema.

   Los defaults son el MODELO histórico del escáner. Desde S1 son editables
   (grupo B del runbook actualizacion-secuencia.md, src/parametros.py):
   cambiarlos simula otro hardware — el validador nativo de PyPulseq sigue
   corriendo contra lo que se ponga aquí.

   NO se exponen: adc_raster_time (ancla la compensación de raster del TE,
   runbook tiempos-eco-por-raster), gamma y B0 (física/hechos del escáner).
   """
   sys = pp.Opts(
       max_grad=max_grad, grad_unit='mT/m',
       max_slew=max_slew, slew_unit='T/m/s',
       rf_ringdown_time=rf_ringdown_time,
       rf_dead_time=rf_dead_time,
       adc_dead_time=adc_dead_time,
       adc_raster_time=1e-7,
       gamma=42.576e6, # hz/t
       B0=0.55
   )
   return sys