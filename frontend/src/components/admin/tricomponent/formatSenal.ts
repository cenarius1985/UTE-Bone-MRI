/**
 * Formateo de magnitudes de señal SIN asumir su escala.
 *
 * Por qué existe
 * --------------
 * La misma medida llega en dos escalas según de dónde salga:
 *   - PNG 16-bit      → cuentas (0–65535)
 *   - numpy/complex   → unidades físicas (~1e-6)
 *
 * Seis órdenes de magnitud. Un `toFixed(1)` fijo colapsa lo segundo a "0.0", y
 * eso es justo lo que se veía: la tabla de señal entera en ceros, σ ruido =
 * 0.00 y Noise Floor = 0.0, mientras la curva mostraba señal perfectamente.
 * Los datos estaban bien; se renderizaban mal.
 *
 * Estaba duplicado en cada componente que muestra señal, así que cada uno lo
 * arreglaba (o no) por su cuenta. Vive aquí para que haya UNA regla.
 *
 * OJO: esto es sólo para magnitudes de SEÑAL. Lo que no depende de la escala
 * —TE en µs, SNR en dB, razones, porcentajes, T2 en ms— se formatea normal;
 * pasarlo por aquí sólo lo haría más difícil de leer.
 */

/** Umbral por debajo del cual la notación decimal deja de decir nada. */
const MIN_DECIMAL = 1e-2;
/** Umbral por encima del cual los dígitos se vuelven ruido visual. */
const MAX_DECIMAL = 1e6;

export function fmtSenal(
  v: number | null | undefined,
  decimals = 1,
): string {
  if (v == null || !isFinite(v)) return '—';
  if (v === 0) return '0';
  const abs = Math.abs(v);
  if (abs < MIN_DECIMAL || abs >= MAX_DECIMAL) return v.toExponential(2);
  return v.toFixed(decimals);
}
