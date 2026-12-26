/**
 * Escala de color T2*: qué números lleva una barra de [mínimo, máximo] y dónde,
 * sin que se pisen unos con otros.
 *
 * LO QUE AQUÍ SE PROTEGE
 * ----------------------
 * · Los extremos —el rango con que está pintado el mapa— van siempre.
 * · Los números de en medio son valores «redondos» (1, 2, 2.5, 5 × 10ⁿ).
 * · Nunca se amontonan: si en el ancho de la barra no caben todos, sobra el
 *   del medio que estorba —nunca un extremo—. Con sitio salen como máximo seis.
 *
 * El ancho se sabe al dibujar (la misma escala va debajo de una imagen grande o
 * de tres en una fila): por eso `elegirTicks` lo recibe como argumento.
 */

export type AnclaDeMarca = 'izq' | 'der' | 'centro';

export interface MarcaDeEscala {
  /** T2* del tick, en µs. */
  valor: number;
  /** Posición sobre la barra: 0 = izquierda, 1 = derecha. */
  posicion: number;
  /** A qué borde del número corresponde el tick. */
  ancla: AnclaDeMarca;
}

/** Tamaño de letra de los números de la escala (px). */
export const TEXTO_ESCALA_PX = 11;

/** Máximo de números sobre la barra, extremos incluidos. */
export const MAX_MARCAS = 6;

/** Separación mínima entre dos números (px). */
const HUECO_PX = 6;

/** Ancho que se supone cuando la barra todavía no se ha medido (px). */
export const ANCHO_SUPUESTO_PX = 320;

export function fmtUsTick(v: number): string {
  if (v >= 1_000) return `${(v / 1_000).toFixed(v >= 10_000 ? 0 : 1)} ms`;
  return `${Math.round(v)} µs`;
}

/**
 * Ancho del número, en px. La escala va en letra monoespaciada: cada carácter
 * mide lo mismo (se supone 0.6 em, el más ancho de las letras monoespaciadas
 * del sistema), así que se calcula sin medir.
 */
export function anchoDeEtiqueta(texto: string, px: number = TEXTO_ESCALA_PX): number {
  return texto.length * px * 0.6 + 2;
}

/** Caja horizontal [inicio, fin] que ocupa el número de una marca. */
export function cajaDeMarca(m: MarcaDeEscala, anchoPx: number): [number, number] {
  const w = anchoDeEtiqueta(fmtUsTick(m.valor));
  if (m.ancla === 'izq') return [0, w];
  if (m.ancla === 'der') return [anchoPx - w, anchoPx];
  const x = m.posicion * anchoPx;
  return [x - w / 2, x + w / 2];
}

/** Si la caja `b` empieza antes de que `a` (que va antes) haya dejado sitio. */
function sePisan(a: [number, number], b: [number, number]): boolean {
  return b[0] < a[1] + HUECO_PX;
}

/** Múltiplos de `paso` estrictamente entre min y max. */
function multiplosEntre(paso: number, min: number, max: number): number[] {
  const out: number[] = [];
  for (let i = Math.ceil(min / paso); i * paso < max && out.length < 64; i++) {
    const v = i * paso;
    if (v > min) out.push(Math.round(v / paso) * paso);
  }
  return out;
}

/** Pasos «redondos», de menor a mayor, alrededor del tamaño del rango. */
function pasos(span: number): number[] {
  const out: number[] = [];
  const k0 = Math.floor(Math.log10(span));
  for (let k = k0 - 5; k <= k0 + 1; k++) {
    for (const m of [1, 2, 2.5, 5]) out.push(m * Math.pow(10, k));
  }
  return out;
}

/**
 * Las marcas de una barra de [min, max] que caben en `anchoPx` sin pisarse.
 *
 * Elige el paso más fino que deja como mucho `maxMarcas` números; si aún así
 * alguno no cabe al lado de su vecino, se omite.
 */
export function elegirTicks(
  min: number, max: number, anchoPx: number, maxMarcas: number = MAX_MARCAS,
): MarcaDeEscala[] {
  const izq: MarcaDeEscala = { valor: min, posicion: 0, ancla: 'izq' };
  const der: MarcaDeEscala = { valor: max, posicion: 1, ancla: 'der' };
  if (!(max > min) || !Number.isFinite(min) || !Number.isFinite(max)) return [izq, der];
  const span = max - min;
  const ancho = Number.isFinite(anchoPx) && anchoPx > 0 ? anchoPx : ANCHO_SUPUESTO_PX;

  const maxInteriores = Math.max(0, maxMarcas - 2);
  let interiores: number[] = [];
  for (const paso of pasos(span)) {
    // Más ticks de los que se van a enseñar: ni se enumeran.
    if (Math.floor(span / paso + 1e-9) > maxInteriores) continue;
    interiores = multiplosEntre(paso, min, max);
    if (interiores.length <= maxInteriores) break;
    interiores = [];
  }

  const marcadas: MarcaDeEscala[] = [izq];
  for (const v of interiores) {
    const m: MarcaDeEscala = { valor: v, posicion: (v - min) / span, ancla: 'centro' };
    const anterior = cajaDeMarca(marcadas[marcadas.length - 1], ancho);
    const propia = cajaDeMarca(m, ancho);
    // Tiene que caber entre el número anterior y el extremo derecho.
    if (!sePisan(anterior, propia) && !sePisan(propia, cajaDeMarca(der, ancho))) marcadas.push(m);
  }
  marcadas.push(der);
  return marcadas;
}

/** Si los dos extremos, solos, no caben uno al lado del otro. */
export function extremosSePisen(min: number, max: number, anchoPx: number): boolean {
  const ancho = Number.isFinite(anchoPx) && anchoPx > 0 ? anchoPx : ANCHO_SUPUESTO_PX;
  const izq: MarcaDeEscala = { valor: min, posicion: 0, ancla: 'izq' };
  const der: MarcaDeEscala = { valor: max, posicion: 1, ancla: 'der' };
  return sePisan(cajaDeMarca(izq, ancho), cajaDeMarca(der, ancho));
}
