/**
 * perpendicularData
 * ==================
 * Lógica PURA del método PERPENDICULAR de grosor cortical (perfiles
 * perpendiculares al borde; test.m): valores por defecto y ficha de cada
 * parámetro (límites visibles + ayuda), saneamiento de lo guardado,
 * normalización de las entradas del lienzo y las series de los gráficos.
 *
 * Sin React ni DOM → se prueba con vitest (tests/perpendicularData.test.ts).
 * Los límites de cada parámetro son los mismos que valida el backend
 * (PerpendicularParams, core/api_segmentacion).
 */

import type {
  PerpendicularParams,
  PerpendicularProfile,
  PerpendicularRequest,
  PerpendicularResult,
  PerpendicularStatistic,
  PerpendicularStatus,
  Roi,
} from 'types/segmentacion.types';

// ── Parámetros: defaults + ficha ─────────────────────────────────────────────

export const PERP_PARAMS_DEFAULT: PerpendicularParams = {
  thr: 100,
  length_px: 35,
  start_offset_px: 3,
  step_px: 0.1,
  min_mm: 1,
  max_mm: 7,
  statistic: 'mean_all',
  n_smallest: 10,
  sampling: 'subpixel',
  normals: 'local',
  window: 4,
  resid_max_px: 3,
  salto_max: 15,
};

export type ClaveNumerica = Exclude<keyof PerpendicularParams, 'statistic' | 'sampling' | 'normals'>;

export interface ParametroNumerico {
  clave: ClaveNumerica;
  label: string;
  /** Qué cambia al modificarlo (texto que ve el usuario bajo el campo). */
  ayuda: string;
  min: number;               // límite de validación, visible en el campo
  max: number | null;        // null = sin tope
  step: number;
  unidad?: string;
  /** El campo es entero en el backend (un decimal daría 422): sólo se aceptan enteros. */
  entero?: boolean;
}

export const PERP_PARAMETROS: ParametroNumerico[] = [
  {
    clave: 'thr', label: 'Umbral de intensidad (thr)', min: 0, max: null, step: 1,
    ayuda: 'Un píxel es «oscuro» si su intensidad cruda es menor que este valor, y el grosor se mide entre los dos cruces del umbral. ' +
      'Al subirlo la banda oscura se ve más gruesa; al bajarlo, más fina. En el rectángulo se pintan en rojo los píxeles que quedan por debajo.',
  },
  {
    clave: 'length_px', label: 'Largo del perfil', min: 1, max: 500, step: 1, unidad: 'px',
    ayuda: 'Largo de cada perfil perpendicular, desde el borde hacia la banda oscura. Si es más corto que la banda, el perfil no encuentra ' +
      'la salida y queda sin medida. En la réplica exacta de test.m son las líneas enteras que avanza, no píxeles.',
  },
  {
    clave: 'start_offset_px', label: 'Inicio antes del borde', min: 0, max: 50, step: 1, unidad: 'px',
    ayuda: 'Cuántos píxeles arranca el perfil ANTES del borde (lado claro; sólo muestreo sub-píxel). Sirve para que el cruce de entrada ' +
      'se detecte aunque el borde rastreado quede uno o dos píxeles corrido.',
  },
  {
    clave: 'step_px', label: 'Paso de muestreo', min: 0.01, max: 1, step: 0.01, unidad: 'px',
    ayuda: 'Paso con que se muestrea la intensidad a lo largo del perfil (sólo muestreo sub-píxel). Con paso más fino los cruces del umbral ' +
      'se ubican con más resolución.',
  },
  {
    clave: 'min_mm', label: 'Grosor mínimo válido', min: 0, max: null, step: 0.1, unidad: 'mm',
    ayuda: 'Límite inferior del rango de grosores aceptados. Los perfiles por debajo quedan marcados «fuera de rango» y no entran en la estadística.',
  },
  {
    clave: 'max_mm', label: 'Grosor máximo válido', min: 0.1, max: null, step: 0.1, unidad: 'mm',
    ayuda: 'Límite superior del rango de grosores aceptados (debe ser mayor que el mínimo). Los perfiles por encima quedan marcados ' +
      '«fuera de rango» y no entran en la estadística.',
  },
  {
    clave: 'n_smallest', label: 'N de «N menores»', min: 1, max: 500, step: 1, entero: true,
    ayuda: 'Cuántos perfiles más finos promedia la estadística «N menores» (la de test.m). También fija N del valor comparable con test.m.',
  },
  {
    clave: 'window', label: 'Ventana de la normal local', min: 1, max: 50, step: 1, entero: true,
    ayuda: 'Cuántos puntos del borde, a cada lado, entran al ajuste de la normal local de cada perfil (sólo muestreo sub-píxel con «Normal local del borde»).',
  },
  {
    clave: 'resid_max_px', label: 'Residuo máximo del borde', min: 0.1, max: 50, step: 0.5, unidad: 'px',
    ayuda: 'Distancia máxima de un punto del borde a la recta ajustada. Los que se pasan son «borde atípico» y quedan fuera de la estadística.',
  },
  {
    clave: 'salto_max', label: 'Salto máximo del borde', min: 1, max: 200, step: 1, unidad: 'px', entero: true,
    ayuda: 'Salto máximo del borde entre dos líneas consecutivas. Si el borde salta más (o retrocede más), el rastreo se corta ahí y se avisa.',
  },
];

export const PARAM_POR_CLAVE: Record<ClaveNumerica, ParametroNumerico> = Object.fromEntries(
  PERP_PARAMETROS.map((p) => [p.clave, p]),
) as Record<ClaveNumerica, ParametroNumerico>;

export const ESTADISTICAS: { valor: PerpendicularParams['statistic']; label: string; ayuda: string }[] = [
  { valor: 'mean_all', label: 'Media de todos los válidos', ayuda: 'Promedia los grosores de todos los perfiles válidos del tramo.' },
  { valor: 'n_smallest', label: 'Media de los N menores', ayuda: 'Promedia los N grosores más finos (la estadística de test.m).' },
  { valor: 'median', label: 'Mediana', ayuda: 'Grosor que deja la mitad de los perfiles válidos por debajo y la otra mitad por encima.' },
];

export const MUESTREOS: { valor: PerpendicularParams['sampling']; label: string; ayuda: string }[] = [
  { valor: 'subpixel', label: 'Sub-píxel (interpolado)', ayuda: 'El perfil sigue la «Dirección del perfil» elegida y la intensidad se interpola cada «Paso de muestreo»: recomendado.' },
  { valor: 'replica', label: 'Réplica exacta de test.m', ayuda: 'Muestreo literal del script (líneas enteras y redondeo de MATLAB): para comparar con él. Avanza una línea entera del eje de rastreo por muestra, así que el paso depende de la inclinación del borde; si queda demasiado grueso se avisa.' },
];

export const NORMALES: { valor: PerpendicularParams['normals']; label: string; ayuda: string }[] = [
  { valor: 'local', label: 'Normal local del borde', ayuda: 'Cada perfil sale perpendicular al borde en su propio punto: sigue las curvaturas.' },
  { valor: 'global', label: 'Normal de la recta ajustada', ayuda: 'Todos los perfiles son perpendiculares a la recta ajustada al tramo, como en test.m.' },
];

/** Parámetros que la réplica exacta de test.m NO usa: sus perfiles salen del
 *  borde (sin «Inicio antes del borde»), avanzan una línea entera por muestra
 *  (sin «Paso de muestreo») y son perpendiculares a la recta ajustada (sin
 *  «Dirección del perfil» ni «Ventana de la normal local»). El panel los
 *  deshabilita mientras ese muestreo está elegido. */
export const SIN_USO_EN_REPLICA: ClaveNumerica[] = ['start_offset_px', 'step_px', 'window'];

/** Un parámetro numérico se puede enviar al backend: dentro de sus límites
 *  (los mismos que valida él) y entero si allá es entero. */
export function parametroValido(clave: ClaveNumerica, valor: number): boolean {
  const p = PARAM_POR_CLAVE[clave];
  return Number.isFinite(valor) && valor >= p.min && (p.max === null || valor <= p.max)
    && (!p.entero || Number.isInteger(valor));
}

/** Los parámetros completos son válidos: números dentro de límites, rango de
 *  grosor creciente y opciones conocidas. */
export function paramsValidos(p: PerpendicularParams): boolean {
  return PERP_PARAMETROS.every(({ clave }) => parametroValido(clave, p[clave]))
    && p.max_mm > p.min_mm
    && ESTADISTICAS.some((e) => e.valor === p.statistic)
    && MUESTREOS.some((m) => m.valor === p.sampling)
    && NORMALES.some((n) => n.valor === p.normals);
}

/** Parámetros a partir de un objeto cualquiera (lo guardado en el navegador):
 *  cada valor se valida igual que uno tipeado; el que no sirve cae al default
 *  de ESE campo, y el rango de grosor se repara subiendo el máximo. */
export function sanitizarParams(bruto: unknown): PerpendicularParams {
  const fuente = (bruto && typeof bruto === 'object' ? bruto : {}) as Record<string, unknown>;
  const out: PerpendicularParams = { ...PERP_PARAMS_DEFAULT };
  PERP_PARAMETROS.forEach(({ clave }) => {
    const v = fuente[clave];
    if (typeof v === 'number' && parametroValido(clave, v)) out[clave] = v;
  });
  if (ESTADISTICAS.some((e) => e.valor === fuente.statistic)) out.statistic = fuente.statistic as PerpendicularParams['statistic'];
  if (MUESTREOS.some((m) => m.valor === fuente.sampling)) out.sampling = fuente.sampling as PerpendicularParams['sampling'];
  if (NORMALES.some((n) => n.valor === fuente.normals)) out.normals = fuente.normals as PerpendicularParams['normals'];
  if (out.max_mm <= out.min_mm) out.max_mm = out.min_mm + Math.max(out.min_mm, 1);
  return out;
}

/** Parámetros guardados (texto JSON) o los por defecto si no hay o están rotos. */
export function cargarParams(raw: string | null): PerpendicularParams {
  if (!raw) return { ...PERP_PARAMS_DEFAULT };
  try {
    return sanitizarParams(JSON.parse(raw));
  } catch {
    return { ...PERP_PARAMS_DEFAULT };
  }
}

// ── Números y espaciado ──────────────────────────────────────────────────────

/** Número desde un texto de input (acepta coma decimal); null si no es un número finito. */
export function parseNumero(texto: string): number | null {
  const limpio = texto.trim().replace(',', '.');
  if (!limpio) return null;
  const n = Number(limpio);
  return Number.isFinite(n) ? n : null;
}

/** [fila, columna] mm/px si ambos están y son > 0; si no, null. */
export function espaciadoValido(fila: string, columna: string): [number, number] | null {
  const f = parseNumero(fila);
  const c = parseNumero(columna);
  return f !== null && c !== null && f > 0 && c > 0 ? [f, c] : null;
}

/** Tamaño de píxel por eje a partir del FOV y el tamaño de la matriz; null si
 *  algún dato no sirve. */
export function fovEntreMatriz(fov: string, filas: number, columnas: number): { fila: number; columna: number } | null {
  const f = parseNumero(fov);
  if (f === null || f <= 0 || !(filas > 0) || !(columnas > 0)) return null;
  return { fila: f / filas, columna: f / columnas };
}

/** Redondeo que conserva el valor (para mostrarlo y volver a parsearlo igual). */
export function espaciadoTexto(v: number): string {
  return String(Number(v.toPrecision(5)));
}

/** Con qué se llenan los campos de tamaño de píxel al abrir el panel: el valor
 *  del .dcm si la imagen lo trae; si no, FOV ÷ N con los valores actuales. */
export function espaciadoInicial(
  headerSpacing: [number, number] | null, fovMm: string, n: number, eje: 0 | 1,
): string {
  if (headerSpacing) return espaciadoTexto(headerSpacing[eje]);
  const e = fovEntreMatriz(fovMm, n, n);
  return e ? espaciadoTexto(eje === 0 ? e.fila : e.columna) : '';
}

// ── Lienzo: rectángulo y límites del tramo ───────────────────────────────────

export const ROI_MIN_PX = 4;   // el backend exige al menos 4×4 píxeles

/** Rectángulo ordenado desde dos esquinas cualesquiera; null si es demasiado pequeño. */
export function normalizarRoi(ax: number, ay: number, bx: number, by: number): Roi | null {
  const x0 = Math.min(ax, bx);
  const x1 = Math.max(ax, bx);
  const y0 = Math.min(ay, by);
  const y1 = Math.max(ay, by);
  if (x1 - x0 < ROI_MIN_PX - 1 || y1 - y0 < ROI_MIN_PX - 1) return null;
  return { x0, y0, x1, y1 };
}

type Limites = Pick<PerpendicularRequest, 'limit_a' | 'limit_b'>;

/** Límites del tramo para el pedido: los dos (ordenados) o ninguno. */
export function limitesRequest(a: number | null, b: number | null): Limites {
  if (a === null || b === null) return {};
  return { limit_a: Math.min(a, b), limit_b: Math.max(a, b) };
}

/** JSON canónico (claves ordenadas): el texto no depende del orden en que cada
 *  lado —el estado de la página o la respuesta del backend— tenga sus claves. */
function canonico(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(canonico);
  if (v && typeof v === 'object') {
    const o = v as Record<string, unknown>;
    return Object.fromEntries(Object.keys(o).sort().map((k) => [k, canonico(o[k])]));
  }
  return v;
}

/** Identidad de lo que se calcula: dos pedidos con la misma clave dan el mismo
 *  resultado. Sirve para saber si la vista previa corresponde a lo que se ve
 *  (y para no volver a calcular lo que ya está calculado). */
export function clavePedido(req: Omit<PerpendicularRequest, 'mask_id' | 'analysis_id' | 'sujeto_id' | 'detail_index'>): string {
  return JSON.stringify(canonico([
    req.roi, req.seed, req.limit_a ?? null, req.limit_b ?? null, req.pixel_spacing_mm ?? null, req.params,
  ]));
}

/** Texto del origen del tamaño de píxel tal como lo registra el backend. */
export function origenEspaciado(source: string): string {
  const textos: Record<string, string> = {
    dicom_header: 'header del .dcm',
    manual: 'ingresado a mano',
    fov_nx_manual: 'FOV ÷ N',
    none: 'sin dato',
  };
  return textos[source] ?? source;
}

// ── Estados de los perfiles ──────────────────────────────────────────────────

export const STATUS_META: Record<PerpendicularStatus, { label: string; color: string }> = {
  valid: { label: 'Válido', color: '#22c55e' },           // verde
  out_of_range: { label: 'Fuera de rango', color: '#f59e0b' },   // ámbar
  outlier: { label: 'Borde atípico', color: '#ff8c00' },   // naranja
  invalid: { label: 'Sin medida', color: '#ef4444' },     // rojo
};

/** Color de un perfil por su estado (los mismos RGB del overlay del backend). */
export function colorEstado(status: string): string {
  return (STATUS_META as Record<string, { label: string; color: string }>)[status]?.color ?? '#9ca3af';
}

const ESTADO_LABEL: Record<string, string> = {
  valid: 'Valid', out_of_range: 'Out of range', outlier: 'Atypical edge', invalid: 'No measurement',
};

/** Texto corto de un estado, en inglés (textos de los gráficos). */
export function estadoIngles(status: string): string {
  return ESTADO_LABEL[status] ?? status;
}

export function etiquetaEstadistica(statistic: string): string {
  return ESTADISTICAS.find((e) => e.valor === statistic)?.label ?? statistic;
}

const ESTADISTICA_EN: Record<PerpendicularStatistic, string> = {
  mean_all: 'Mean of valid profiles',
  n_smallest: 'Mean of the N smallest',
  median: 'Median',
};

/** Nombre corto de una estadística, en inglés (leyenda y tooltips de los gráficos). */
export function estadisticaIngles(statistic: string): string {
  return ESTADISTICA_EN[statistic as PerpendicularStatistic] ?? statistic;
}

/** Los parámetros como se muestran en la página de la medición guardada: una
 *  fila «etiqueta · valor» por parámetro, con la misma etiqueta del panel. */
export function filasParams(p: PerpendicularParams): { label: string; valor: string }[] {
  return [
    ...PERP_PARAMETROS.map((e) => ({ label: e.label, valor: `${p[e.clave]}${e.unidad ? ` ${e.unidad}` : ''}` })),
    { label: 'Estadística principal', valor: etiquetaEstadistica(p.statistic) },
    { label: 'Muestreo', valor: MUESTREOS.find((m) => m.valor === p.sampling)?.label ?? p.sampling },
    { label: 'Dirección del perfil', valor: NORMALES.find((n) => n.valor === p.normals)?.label ?? p.normals },
  ];
}

export function fmtMm(v: number | null | undefined, dec = 3): string {
  return v == null || !Number.isFinite(v) ? '—' : v.toFixed(dec);
}

// ── Series de los gráficos (en inglés: textos de las figuras) ────────────────

export interface PuntosGrosor {
  /** Un punto por perfil con grosor medido. */
  x: number[];                                  // distancia a lo largo del borde (mm)
  y: number[];                                  // grosor (mm)
  colors: string[];                             // color por estado
  sizes: number[];                              // los que entran en la estadística, más grandes
  indices: number[];                            // índice del perfil (para enlazar con el perfil de intensidad)
  estados: string[];                            // estado en inglés (tooltip)
}

/** Grosor de cada perfil a lo largo del borde (los sin medida no se dibujan). */
export function puntosGrosor(res: PerpendicularResult): PuntosGrosor {
  const out: PuntosGrosor = { x: [], y: [], colors: [], sizes: [], indices: [], estados: [] };
  res.profiles.forEach((p) => {
    if (p.thickness_mm == null) return;
    out.x.push(p.dist_mm);
    out.y.push(p.thickness_mm);
    out.colors.push(colorEstado(p.status));
    out.sizes.push(p.in_statistic ? 10 : 6);
    out.indices.push(p.index);
    out.estados.push(estadoIngles(p.status));
  });
  return out;
}

/** Grosores válidos, y el subconjunto que entra en la estadística principal. */
export function grosoresValidos(res: PerpendicularResult): { todos: number[]; enEstadistica: number[] } {
  const todos: number[] = [];
  const enEstadistica: number[] = [];
  res.profiles.forEach((p) => {
    if (p.status !== 'valid' || p.thickness_mm == null) return;
    todos.push(p.thickness_mm);
    if (p.in_statistic) enEstadistica.push(p.thickness_mm);
  });
  return { todos, enEstadistica };
}

/** Número con que se nombra un perfil ante el usuario: 1-based, el mismo en los
 *  gráficos de la interfaz, en el título (b) de la figura guardada y en las
 *  columnas del Excel. El `index` del backend (posición desde 0) queda sólo
 *  como clave interna (elección del perfil, series de los gráficos). */
export function numeroPerfil(indice: number): number {
  return indice + 1;
}

export interface PerfilIntensidad {
  indice: number;                                // posición desde 0 (clave interna)
  numero: number;                                // número con que se nombra (indice + 1)
  x: number[];                                  // eje del perfil en mm: origen en el borde, negativo en el margen de arranque
  y: (number | null)[];                         // intensidad cruda
  entradaMm: number | null;                     // cruce de entrada (borde → banda), sobre ese eje
  salidaMm: number | null;                      // cruce de salida (banda → claro), sobre ese eje
}

/** Distancia (mm) desde el inicio de un perfil hasta un punto de la imagen. */
export function distanciaPerfil(start: [number, number], punto: [number, number], spacing: [number, number]): number {
  return Math.hypot((punto[0] - start[0]) * spacing[1], (punto[1] - start[1]) * spacing[0]);
}

/** Intensidades de UN perfil (el pedido, o el representativo). Null si ese
 *  perfil no trae intensidades.
 *
 *  Los cruces van sobre el eje `profile_x_mm`, que tiene su origen en el BORDE y
 *  arranca `start_offset_px` antes (en negativo): el inicio del perfil está en
 *  `x[0]`, no en 0. Con la sola distancia al inicio la banda resaltada quedaría
 *  corrida un margen de arranque hacia la derecha de la curva. */
export function perfilIntensidad(
  res: PerpendicularResult, spacing: [number, number], indice: number | null,
): PerfilIntensidad | null {
  const p: PerpendicularProfile | undefined = res.profiles.find((q) => q.index === (indice ?? res.representative_index));
  if (!p || !p.intensity || !p.intensity.length || !res.profile_x_mm.length) return null;
  const x0 = res.profile_x_mm[0];
  return {
    indice: p.index,
    numero: numeroPerfil(p.index),
    x: res.profile_x_mm,
    y: p.intensity,
    entradaMm: p.entry ? x0 + distanciaPerfil(p.start, p.entry, spacing) : null,
    salidaMm: p.exit ? x0 + distanciaPerfil(p.start, p.exit, spacing) : null,
  };
}
