/**
 * Piezas con las que se dibujan las gráficas de distribución T2* (histograma,
 * escala logarítmica, acumulada y señal media por eco).
 *
 * LO QUE AQUÍ SE PROTEGE
 * ----------------------
 * · Escalas lineal y logarítmica de datos a píxeles, sin depender de React.
 * · Ejes con marcas «redondas» (1, 2, 2.5, 5 × 10ⁿ) y con los decimales justos
 *   para que se vea el paso entre una marca y la siguiente.
 * · Los mismos números que el informe PDF: sin notación científica.
 * · Escaleras (histograma, acumulada) que arrancan y terminan donde deben.
 *
 * Todas las funciones son puras: se pueden probar sin navegador.
 */

export type Escala = (v: number) => number;

/** Lineal: d0 → p0 y d1 → p1. */
export function escalaLineal(d0: number, d1: number, p0: number, p1: number): Escala {
  const span = d1 - d0 || 1;
  return (v) => p0 + ((v - d0) / span) * (p1 - p0);
}

/** Logarítmica en base 10: d0 → p0 y d1 → p1 (d0 > 0). Con v ≤ 0, NaN. */
export function escalaLog(d0: number, d1: number, p0: number, p1: number): Escala {
  const l0 = Math.log10(d0);
  const span = Math.log10(d1) - l0 || 1;
  return (v) => (v > 0 ? p0 + ((Math.log10(v) - l0) / span) * (p1 - p0) : NaN);
}

/** El paso «redondo» (1, 2, 2.5, 5 × 10ⁿ) más pequeño que no baje de `pasoBruto`. */
export function pasoDe(pasoBruto: number): number {
  if (!(pasoBruto > 0) || !Number.isFinite(pasoBruto)) return 1;
  const k = Math.pow(10, Math.floor(Math.log10(pasoBruto) + 1e-12));
  for (const m of [1, 2, 2.5, 5, 10]) {
    if (m * k >= pasoBruto * (1 - 1e-12)) return m * k;
  }
  return 10 * k;
}

/** El techo «redondo» más cercano que no baje de `v` (para el eje y). */
export function techoRedondo(v: number): number {
  if (!(v > 0) || !Number.isFinite(v)) return 1;
  const k = Math.pow(10, Math.floor(Math.log10(v * (1 - 1e-12))));
  for (const m of [1, 2, 2.5, 5, 10]) {
    if (m * k >= v * (1 - 1e-12)) return m * k;
  }
  return 10 * k;
}

/** Marcas 1/2/2.5/5 × 10ⁿ entre min y max (los extremos sólo si caen justo). */
export function ticksLineales(min: number, max: number, maxTicks: number = 6): number[] {
  if (!(max > min) || !Number.isFinite(min) || !Number.isFinite(max)) return [min];
  const paso = pasoDe((max - min) / Math.max(1, maxTicks - 1));
  const out: number[] = [];
  for (let i = Math.ceil(min / paso - 1e-9); i * paso <= max + paso * 1e-9 && out.length <= 60; i++) {
    out.push(Number((i * paso).toPrecision(12)));
  }
  return out;
}

/** Decimales con los que se ve el paso entero: paso 5000 → 0, paso 2.5 → 1. */
export function decimalesDe(paso: number): number {
  if (!(paso > 0) || !Number.isFinite(paso)) return 0;
  let d = Math.max(0, -Math.floor(Math.log10(paso) + 1e-9));
  // 2.5 × 10ⁿ necesita un decimal más que la década en la que vive.
  const escalado = paso * Math.pow(10, d);
  if (Math.abs(Math.round(escalado) - escalado) > 1e-9) d += 1;
  return Math.min(d, 6);
}

/** Los m × 10ⁿ (m en `mantisas`) que caen entre min y max, de menor a mayor. */
function mantisasEntre(mantisas: number[], k0: number, k1: number, min: number, max: number): number[] {
  const out: number[] = [];
  for (let k = k0 - 1; k <= k1 + 1 && out.length <= 40; k++) {
    for (const m of mantisas) {
      const v = m * Math.pow(10, k);
      if (v >= min * (1 - 1e-9) && v <= max * (1 + 1e-9)) out.push(v);
    }
  }
  return out;
}

/** Marcas de un eje logarítmico: 1, 2 y 5 × 10ⁿ cuando caben y hay pocas
 *  décadas; si no, 1 y 3 × 10ⁿ; si tampoco, sólo las potencias de 10 (una sí
 *  y otra no si hacen falta muchas). El eje nunca queda sin números. */
export function ticksLog(min: number, max: number, maxTicks: number = 8): number[] {
  if (!(max > min) || !(min > 0) || !Number.isFinite(min) || !Number.isFinite(max)) return [min];
  const k0 = Math.ceil(Math.log10(min) - 1e-9);
  const k1 = Math.floor(Math.log10(max) + 1e-9);
  for (const mantisas of [[1, 2, 5], [1, 3], [1]]) {
    const out = mantisasEntre(mantisas, k0, k1, min, max);
    if (out.length <= maxTicks) return out;
  }
  const potencias = mantisasEntre([1], k0, k1, min, max);
  for (let cada = 2; cada <= 64; cada++) {
    const out = potencias.filter((_, i) => i % cada === 0 || i === potencias.length - 1);
    if (out.length <= maxTicks) return out;
  }
  return potencias.length ? [potencias[0]] : [min];
}

/** Número como en el informe: miles con separador y coma decimal (12.756,9). */
export function formatoNumero(v: number, decimales: number = 0): string {
  if (!Number.isFinite(v)) return '—';
  return v.toLocaleString('es-CL', {
    minimumFractionDigits: decimales, maximumFractionDigits: decimales,
  });
}

/** El paso entre marcas consecutivas de un eje (para sus decimales). */
export function pasoEntre(ticks: number[]): number {
  if (ticks.length < 2) return ticks[0] || 1;
  return Math.min(...ticks.slice(1).map((t, i) => t - ticks[i]));
}

/** El siguiente paso «redondo» después de `paso` (1 → 2 → 2.5 → 5 → 10…). */
function siguientePaso(paso: number): number {
  const k = Math.pow(10, Math.floor(Math.log10(paso) + 1e-12));
  for (const m of [2, 2.5, 5, 10]) {
    if (m * k > paso * (1 + 1e-9)) return m * k;
  }
  return 10 * k;
}

/** Si el techo se reparte en un número entero (2 o más) de pasos. */
function reparteJusto(techo: number, paso: number): boolean {
  const n = techo / paso;
  return Number.isFinite(n) && n >= 2 && Math.abs(Math.round(n) - n) < 1e-9;
}

/** Marcas del eje y desde 0 hasta un techo, sin pasarse de `maxTicks`+1
 *  números y —cuando el techo es un número redondo— cayendo justo en él
 *  (0 · 25 · 50). Si ningún paso redondo reparte el techo (p. ej. 7), van
 *  marcas redondas hasta donde quepan. */
export function ticksDeEjeY(techo: number, maxTicks: number = 5): number[] {
  if (!(techo > 0) || !Number.isFinite(techo)) return [0];
  let paso = pasoDe(techo / maxTicks);
  for (let i = 0; i < 12 && !reparteJusto(techo, paso); i++) paso = siguientePaso(paso);
  if (!reparteJusto(techo, paso)) return ticksLineales(0, techo, maxTicks + 1);
  return ticksLineales(0, techo, Math.round(techo / paso) + 1);
}

/** Escalera: el valor de xs[i] se mantiene hasta el siguiente punto. */
export function rutaEscalera(
  xs: ArrayLike<number>, ys: ArrayLike<number>, x: Escala, y: Escala, hacia: 'post' | 'pre' = 'post',
): string {
  const n = Math.min(xs.length, ys.length);
  if (n === 0) return '';
  let d = `M${x(xs[0]).toFixed(2)},${y(ys[0]).toFixed(2)}`;
  for (let i = 1; i < n; i++) {
    const px = x(xs[i]);
    const py = y(ys[i]);
    if (hacia === 'post') d += `H${px.toFixed(2)}V${py.toFixed(2)}`;
    else d += `V${py.toFixed(2)}H${px.toFixed(2)}`;
  }
  return d;
}

/** Escalera centrada en los puntos: sube a mitad de camino entre uno y otro. */
export function rutaEscaleraCentrada(xs: ArrayLike<number>, ys: ArrayLike<number>, x: Escala, y: Escala): string {
  const n = Math.min(xs.length, ys.length);
  if (n === 0) return '';
  let d = `M${x(xs[0]).toFixed(2)},${y(ys[0]).toFixed(2)}`;
  for (let i = 1; i < n; i++) {
    const medio = (x(xs[i - 1]) + x(xs[i])) / 2;
    d += `H${medio.toFixed(2)}V${y(ys[i]).toFixed(2)}H${x(xs[i]).toFixed(2)}`;
  }
  return d;
}

/** Polilínea por los puntos, tal cual. */
export function rutaPoligonal(xs: ArrayLike<number>, ys: ArrayLike<number>, x: Escala, y: Escala): string {
  const n = Math.min(xs.length, ys.length);
  const partes: string[] = [];
  for (let i = 0; i < n; i++) partes.push(`${i === 0 ? 'M' : 'L'}${x(xs[i]).toFixed(2)},${y(ys[i]).toFixed(2)}`);
  return partes.join('');
}

/** Rango de un grupo de series: [min, max] de todos sus `xs`, o null si está vacío. */
export function rangoDe(series: ArrayLike<ArrayLike<number>>): [number, number] | null {
  let lo = Infinity;
  let hi = -Infinity;
  for (let s = 0; s < series.length; s++) {
    const xs = series[s];
    for (let i = 0; i < xs.length; i++) {
      const v = xs[i];
      if (!Number.isFinite(v)) continue;
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
  }
  return lo <= hi ? [lo, hi] : null;
}
