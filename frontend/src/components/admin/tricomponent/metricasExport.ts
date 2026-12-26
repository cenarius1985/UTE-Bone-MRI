/**
 * Exportación y derivadas de métricas T2* (TSV / Excel / cards).
 * =================================================================
 *
 * Las cards que el usuario ve bajo el gráfico Plotly son `plot_data.metrics`
 * (array de ModelMetric, una por modelo: tricomponente LSQ/MLE en sus
 * variantes Short/Long/BM, más Marrow Prior). Aquí la convertimos a formato
 * ANCHO —una sola fila con una columna por valor— para que al copiarla/pegarla
 * en una hoja de cálculo cada número caiga en su columna.
 *
 * NOMBRES: desde el 2026-08-14 el backend etiqueta el tricomponente con la
 * reconstrucción real ("3-Comp+SENSE LSQ — Short", "3-Comp+CS MLE — BM",
 * "3-Comp+RSS …"); antes decía "3-Comp+CS" siempre (donde CS era chemical
 * shift, no compressed sensing). Por eso el matching es POR PATRÓN
 * (optimizador + sub-etiqueta), no por nombre exacto: los análisis viejos
 * persistidos con el nombre antiguo siguen matcheando.
 *
 * El orden de columnas es canónico y FIJO. Las columnas NUEVAS se añaden AL
 * FINAL para no desplazar las de hojas ya armadas.
 *
 * Unidades: T2 vive en µs dentro de ModelMetric pero se exporta en ms (÷1000),
 * igual que la card que ve el usuario. Las fracciones se renormalizan al
 * TOTAL de la señal (ver fracAguaSobreTotal): short+long+bm suma 100.
 */

import type { ModelMetric } from 'types/tricomponent.types';

// ── Columnas canónicas ────────────────────────────────────────────────────────
//
// `opt` + `sub` identifican la métrica por patrón dentro de su ajuste; las
// fracciones Short/Long se renormalizan con el frac_bm DEL MISMO optimizador —
// nunca se mezcla LSQ con MLE.

interface MetricaCol {
  opt: 'LSQ' | 'MLE';
  sub: 'Short' | 'Long' | 'BM';
  t2Label: string;
  fracLabel: string;
}

export const METRICAS_ORDER: MetricaCol[] = [
  { opt: 'LSQ', sub: 'Short', t2Label: 'T2* LSQ Short (ms)', fracLabel: 'Frac % LSQ Short' },
  { opt: 'LSQ', sub: 'Long',  t2Label: 'T2* LSQ Long (ms)',  fracLabel: 'Frac % LSQ Long' },
  { opt: 'LSQ', sub: 'BM',    t2Label: 'T2* LSQ BM (ms)',    fracLabel: 'Frac % LSQ BM' },
  { opt: 'MLE', sub: 'Short', t2Label: 'T2* MLE Short (ms)', fracLabel: 'Frac % MLE Short' },
  { opt: 'MLE', sub: 'Long',  t2Label: 'T2* MLE Long (ms)',  fracLabel: 'Frac % MLE Long' },
  { opt: 'MLE', sub: 'BM',    t2Label: 'T2* MLE BM (ms)',    fracLabel: 'Frac % MLE BM' },
];

const MARROW_NAME = 'Marrow Prior';
const MARROW_T2_LABEL = 'T2* Marrow (ms)';
const MARROW_STD_LABEL = 'T2* ± Marrow (ms)';

// Ancla bi-comp (2026-08-29): T2 de grasa medido por el modelo que lleva la
// oscilación del shift químico. Viaja en plot_data.metrics con el pool de
// agua (T2_w) y la fracción de grasa de la ROI de médula en extra.
const MARROW_BICOMP_NAME = 'Marrow Prior Bi-Comp';
const MARROW_BICOMP_T2_LABEL = 'T2* Marrow bi-comp (ms)';
const MARROW_BICOMP_T2W_LABEL = 'T2* agua medula (ms)';
const MARROW_BICOMP_FRAC_LABEL = 'Frac % grasa medula';

// NLL lo aporta el modelo MLE (ver extraction_service.py, `extra={"NLL": ...}`).
// LSQ y MLE ajustan la misma verosimilitud, así que el NLL es compartido: basta
// leerlo de la primera métrica MLE que aparezca en el lote.
const NLL_HEADER = 'NLL';

/** ¿Es esta métrica el pool `sub` del optimizador `opt`? Tolerante al nombre de
 *  reconstrucción (SENSE/CS/RSS) y al formato viejo "3-Comp+CS". */
function esMetricaTricomp(m: ModelMetric, opt: string, sub: string): boolean {
  return !!m?.name && m.name.startsWith('3-Comp') && (m.name.includes(opt) || (opt === 'MLE' && m.name.includes('MAP'))) && m.name.endsWith(`— ${sub}`);
}

interface GrupoMetricas {
  mShort?: ModelMetric;
  mLong?: ModelMetric;
  mBm?: ModelMetric;
}

/** Métricas del tricomponente agrupadas por optimizador (el ajuste de cada
 *  grupo compartió amplitudes y fracciones; no se mezclan entre sí). */
function gruposPorOptimizador(metrics: ModelMetric[]): Map<'LSQ' | 'MLE', GrupoMetricas> {
  const out = new Map<'LSQ' | 'MLE', GrupoMetricas>([
    ['LSQ', {}],
    ['MLE', {}],
  ]);
  for (const c of METRICAS_ORDER) {
    const m = metrics.find((mm) => esMetricaTricomp(mm, c.opt, c.sub));
    if (!m) continue;
    const g = out.get(c.opt)!;
    if (c.sub === 'Short') g.mShort = m;
    else if (c.sub === 'Long') g.mLong = m;
    else g.mBm = m;
  }
  return out;
}

// ── Derivadas: fracciones sobre el total de la señal + porosidad ──────────────
//
// El backend reporta las fracciones con DOS denominadores distintos
// (relajacionTransversalTri.py:807-811 en LSQ, :1336-1343 en MLE):
//
//   frac_bw = S_bw / (S_bw + S_pw)        · 100   ← % de la señal de AGUA
//   frac_pw = S_pw / (S_bw + S_pw)        · 100   ← % de la señal de AGUA
//   frac_bm = S_bm / (S_bw + S_pw + S_bm) · 100   ← % de la señal TOTAL
//
// Por eso Short+Long suma 100 entre sí y la contaminación BM se les AGREGA
// (17.8 + 82.2 + 15.7 = 115.7). Para ver el comportamiento sobre el TOTAL de
// la señal (short+long+bm = 100) NO alcanza con dividir cada porcentaje por la
// suma — los denominadores difieren y eso introduce error de segundo orden.
// La conversión EXACTA desde los porcentajes:
//
//   S_bm relativo al agua:  x = f_bm / (100 − f_bm)
//   n_short = f_short / (1 + x) = f_short · (100 − f_bm) / 100
//   n_long  = f_long  / (1 + x) = f_long  · (100 − f_bm) / 100
//   n_bm    = f_bm                    (ya está sobre el total)
//
// Verificación con 17.8 / 82.2 / 15.7 → 15.0 / 69.3 / 15.7 = 100.0 exacto.

/**
 * Convierte una fracción de agua (Short o Long, % de la señal de agua) a su
 * valor sobre el TOTAL de la señal, usando el frac_bm del MISMO ajuste.
 * Sin BM (null/NaN), el agua YA es el total y se devuelve tal cual.
 */
export function fracAguaSobreTotal(
  aguaPct: number | null | undefined,
  fracBmPct: number | null | undefined,
): number | null {
  if (aguaPct == null || !isFinite(aguaPct)) return null;
  if (fracBmPct == null || !isFinite(fracBmPct)) return aguaPct;
  if (fracBmPct >= 100) return 0; // toda la señal es médula
  return (aguaPct * (100 - fracBmPct)) / 100;
}

/**
 * Umbral de pool vacío (%): por debajo, una fracción es indistinguible de
 * cero y cualquier índice construido sobre ella es un 100/0 disfrazado —
 * S_short/(S_short + 0) = 100 % no es porosidad, es un pool que el ajuste
 * dejó sin señal. Mismo criterio que las tarjetas (T2* = n/d).
 */
export const POOL_VACIO_PCT = 0.5;

/**
 * Índice de porosidad (definición convencida con el usuario):
 *   short / (short + long) · 100
 * — fracción de agua ligada respecto al agua total, sin contar contaminación.
 *
 * Esta función es el FALLBACK para análisis previos a la persistencia de
 * amplitudes: usa la razón de fracciones, que con las definiciones actuales del
 * backend (frac_bw y frac_pw comparten denominador) es numéricamente idéntica
 * a la razón de intensidades.
 *
 * Con un pool de agua VACÍO devuelve null: el 100 % (o 0 %) que saldría no
 * describe el hueso, describe el hueco del ajuste.
 */
export function calcPorosidad(
  fracShort: number | null | undefined,
  fracLong: number | null | undefined,
): number | null {
  if (fracShort == null || fracLong == null) return null;
  if (!isFinite(fracShort) || !isFinite(fracLong)) return null;
  if (fracShort < POOL_VACIO_PCT || fracLong < POOL_VACIO_PCT) return null;
  const denom = fracShort + fracLong;
  if (denom <= 0) return null;
  return (fracShort / denom) * 100;
}

/**
 * Porosidad calculada DIRECTO desde las intensidades de señal del ajuste:
 *   S_short / (S_short + S_long) · 100
 * Las amplitudes (S_i en TE=0, unidades arbitrarias) viajan en
 * ModelMetric.amplitud desde que el backend las persiste; la razón es
 * adimensional e independiente del escalado de la señal.
 *
 * Pool vacío → null, mismo criterio que calcPorosidad.
 */
export function porosidadDesdeAmplitudes(
  ampShort: number | null | undefined,
  ampLong: number | null | undefined,
): number | null {
  if (ampShort == null || ampLong == null) return null;
  if (!isFinite(ampShort) || !isFinite(ampLong)) return null;
  const denom = ampShort + ampLong;
  if (denom <= 0) return null;
  if (ampShort < denom * POOL_VACIO_PCT / 100
      || ampLong < denom * POOL_VACIO_PCT / 100) return null;
  return (ampShort / denom) * 100;
}

/**
 * Porosidad de un optimizador: DIRECTO por intensidades cuando las amplitudes
 * están persistidas; si no (análisis viejos), razón de fracciones.
 */
export function porosidadPorGrupo(
  metrics: ModelMetric[],
  grupo: 'LSQ' | 'MLE',
): number | null {
  const g = gruposPorOptimizador(metrics).get(grupo);
  if (!g?.mShort || !g.mLong) return null;
  const directa = porosidadDesdeAmplitudes(g.mShort.amplitud ?? null, g.mLong.amplitud ?? null);
  if (directa != null) return directa;
  return calcPorosidad(g.mShort.fraccion_pct ?? null, g.mLong.fraccion_pct ?? null);
}

/**
 * Porosidad del modelo principal para la tabla de resultados: prefiere MLE
 * (mismo criterio que _extract_results elige el modelo principal) y cae a LSQ.
 */
export function porosidadPreferida(metrics: ModelMetric[] | null | undefined): number | null {
  if (!metrics || metrics.length === 0) return null;
  return porosidadPorGrupo(metrics, 'MLE') ?? porosidadPorGrupo(metrics, 'LSQ');
}

/**
 * El ajuste cuyo T2* del pool `sub` ES `valorUs` — el que publicó ese valor.
 *
 * Los valores del análisis (`results.t2_*_us`) salen de `_extract_results`, que
 * toma el MLE en cuanto dejó resultados; el gráfico, en cambio, sólo guarda los
 * ajustes que convergieron y, si el análisis se pidió sin MLE, sólo el LSQ. Ni
 * el uno ni el otro se puede adivinar de la petición: se reconoce por el número.
 * Con los dos ajustes dando el mismo valor, el MLE —mismo orden con que
 * `porosidadPreferida` elige el ajuste—. null si ningún ajuste guardado lo dio.
 */
export function ajusteDelValor(
  metrics: ModelMetric[] | null | undefined,
  sub: 'Short' | 'Long' | 'BM',
  valorUs: number | null | undefined,
): 'MLE' | 'LSQ' | null {
  if (!metrics || metrics.length === 0 || valorUs == null || !isFinite(valorUs)) return null;
  const grupos = gruposPorOptimizador(metrics);
  for (const opt of ['MLE', 'LSQ'] as const) {
    const g = grupos.get(opt);
    const m = sub === 'Short' ? g?.mShort : sub === 'Long' ? g?.mLong : g?.mBm;
    const t2 = m?.t2_us;
    if (t2 != null && isFinite(t2) && Math.abs(t2 - valorUs) <= 1e-9 * Math.max(1, Math.abs(valorUs))) {
      return opt;
    }
  }
  return null;
}

/**
 * La métrica del pool `sub` tal como la publicó el análisis: la del ajuste cuyo
 * T2* es `valorUs` (`ajusteDelValor`). Es la que hay que leer para todo lo que
 * acompaña a ese valor en una misma fila —su ± 1σ, si quedó congelado—: la de
 * otro ajuste describe OTRO resultado, aunque haya corrido sobre los mismos
 * datos. null si el valor no corresponde a ningún ajuste guardado en el gráfico.
 */
export function metricaDelValor(
  metrics: ModelMetric[] | null | undefined,
  sub: 'Short' | 'Long' | 'BM',
  valorUs: number | null | undefined,
): ModelMetric | null {
  const opt = ajusteDelValor(metrics, sub, valorUs);
  if (!opt || !metrics) return null;
  const g = gruposPorOptimizador(metrics).get(opt);
  return (sub === 'Short' ? g?.mShort : sub === 'Long' ? g?.mLong : g?.mBm) ?? null;
}

/**
 * ± 1σ del T2* de un pool (µs) tal como lo publica el análisis.
 *
 * Con `valorUs` (results.t2_bw_us, …) el σ es el del ajuste que publicó ese
 * valor (`ajusteDelValor`): prefiriendo a ciegas al MLE, a un valor del LSQ se
 * le pegaba la σ del MLE. Sin `valorUs` se prefiere el MLE y se cae al LSQ.
 *
 * El σ es del MISMO ajuste que el valor: si ese ajuste no guardó la
 * incertidumbre —o ningún ajuste guardado dio ese valor—, se devuelve null en
 * vez de tomar la de otro.
 */
export function sigmaPoolPreferido(
  metrics: ModelMetric[] | null | undefined,
  sub: 'Short' | 'Long' | 'BM',
  valorUs: number | null | undefined = null,
): number | null {
  if (!metrics || metrics.length === 0) return null;
  const grupos = gruposPorOptimizador(metrics);
  const metricaDel = (opt: 'LSQ' | 'MLE'): ModelMetric | undefined =>
    sub === 'Short' ? grupos.get(opt)?.mShort : sub === 'Long' ? grupos.get(opt)?.mLong : grupos.get(opt)?.mBm;
  let orden: readonly ('MLE' | 'LSQ')[];
  if (valorUs != null && isFinite(valorUs)) {
    const opt = ajusteDelValor(metrics, sub, valorUs);
    orden = opt ? [opt] : [];
  } else {
    orden = ['MLE', 'LSQ'];
  }
  for (const opt of orden) {
    const m = metricaDel(opt);
    if (!m) continue;
    return m.t2_std_us != null && isFinite(m.t2_std_us) ? Math.abs(m.t2_std_us) : null;
  }
  return null;
}

/**
 * Fracción de cada métrica renormalizada al TOTAL de la señal (suman 100 entre
 * Short+Long+BM), indexada por el nombre real de la métrica. Para las CARDS del
 * gráfico: `fracNorm.get(m.name) ?? m.fraccion_pct`. Los análisis de cualquier
 * época funcionan — la conversión se hace en el cliente desde las fracciones.
 */
export function fraccionesNormalizadas(metrics: ModelMetric[]): Map<string, number | null> {
  const out = new Map<string, number | null>();
  for (const opt of ['LSQ', 'MLE'] as const) {
    const g = gruposPorOptimizador(metrics).get(opt);
    if (!g?.mShort || !g.mLong) continue;
    const fbm = g.mBm?.fraccion_pct ?? null;
    out.set(g.mShort.name, fracAguaSobreTotal(g.mShort.fraccion_pct ?? null, fbm));
    out.set(g.mLong.name, fracAguaSobreTotal(g.mLong.fraccion_pct ?? null, fbm));
    if (g.mBm) out.set(g.mBm.name, g.mBm.fraccion_pct ?? null); // ya es % del total
  }
  return out;
}

/**
 * Redondea a `dec` decimales y sanear extremos:
 *  - |v| < 1e-6 → 0  (fracciones que el ajuste manda a ~0 por underflow numérico
 *    salían como 2.89e-12; físicamente son 0 y el usuario no quiere ver notación
 *    científica en su hoja).
 *  - redondea al número de cifras con sentido clínico (T2: 3 decimales de ms,
 *    fracción/NLL: 4), evitando colas tipo …47890987 que sólo ensucian.
 *  - NaN/Infinity → null.
 */
function sanea(v: number | null | undefined, dec: number): number | null {
  if (v == null || !isFinite(v)) return null;
  if (Math.abs(v) < 1e-6) return 0;
  const r = Number(v.toFixed(dec));
  return isFinite(r) ? r : null;
}

// ── PI clásico dual-eco (M8) ─────────────────────────────────────────────────
//
// S(TE_largo)/S(TE_corto)·100 con S = promedio ROI del TEJIDO por imagen
// (Rajapakse 2015 / Jerban 2023; a 0,55 T el TE largo canónico es 12,2 ms =
// primer en-fase a 82 Hz — ver docs/formulas_indice_porosidad.md). Se calcula
// en el cliente desde datos_te_us + datos_promedio_tejido (escala NPY de
// cuantificación, sin el echo_scale_factor de los PNG). Adimensional: inmune
// al escalado de la señal.

export interface PIclasico {
  pi: number | null;
  /** TE del eco realmente usado (el más cercano al pedido), µs. */
  teCortoEfectivoUs: number | null;
  teLargoEfectivoUs: number | null;
  /** Intensidades ROI promediadas de esos ecos (unidades de señal). */
  sCorto: number | null;
  sLargo: number | null;
}

/** TEs únicos del análisis (µs), ordenados. */
export function tesDisponibles(datosTeUs: number[]): number[] {
  const unicos = Array.from(new Set(
    datosTeUs.filter((t) => t != null && isFinite(t)),
  ));
  return unicos.sort((a, b) => a - b);
}

/**
 * Señal ROI agrupada por TE: cuando la rejilla repite TE (hoy 2 imágenes por
 * TE), se promedian — el PI es un cociente y el promedio es la versión
 * razonable. Devuelve pares [te, señal] ordenados por TE.
 */
function senalPorTe(
  datosTeUs: number[],
  senal: number[],
): Array<[number, number]> {
  const acum = new Map<number, { s: number; n: number }>();
  datosTeUs.forEach((te, i) => {
    if (te == null || !isFinite(te)) return;
    const v = senal[i];
    if (v == null || !isFinite(v)) return;
    const cur = acum.get(te) ?? { s: 0, n: 0 };
    acum.set(te, { s: cur.s + v, n: cur.n + 1 });
  });
  return [...acum.entries()]
    .map(([te, { s, n }]) => [te, s / n] as [number, number])
    .sort((a, b) => a[0] - b[0]);
}

/**
 * PI clásico desde las señales por TE. Los TEs PEDIDOS no tienen que existir
 * en la rejilla: se usa el eco más cercano y los TEs efectivos viajan en el
 * resultado (y al Excel) para que nadie compare 12,2 ms contra 2,2 ms.
 */
export function piClasicoDesdeSenal(
  datosTeUs: number[],
  senal: number[],
  teCortoUs: number,
  teLargoUs: number,
): PIclasico | null {
  const pares = senalPorTe(datosTeUs, senal);
  if (pares.length < 2) return null;
  const ecoMasCercano = (objetivo: number): [number, number] =>
    pares.reduce((best, p) =>
      Math.abs(p[0] - objetivo) < Math.abs(best[0] - objetivo) ? p : best);
  const [teC, sC] = ecoMasCercano(teCortoUs);
  const [teL, sL] = ecoMasCercano(teLargoUs);
  const pi = (teC !== teL && sC > 0 && isFinite(sL)) ? (sL / sC) * 100 : null;
  return {
    pi: pi != null && isFinite(pi) ? pi : null,
    teCortoEfectivoUs: teC,
    teLargoEfectivoUs: teL,
    sCorto: isFinite(sC) ? sC : null,
    sLargo: isFinite(sL) ? sL : null,
  };
}

/**
 * Devuelve la fila ancha como objeto plano (clave = header, valor =
 * número o null). Pensado para alimentar `XLSX.utils.json_to_sheet`.
 *
 * Los null se conservan (no se omite la clave) para que el orden de columnas sea
 * estable aunque falte un modelo: Excel/Sheets los deja en blanco.
 */
export function buildMetricasRow(
  metrics: ModelMetric[],
  piClasico?: PIclasico | null,
): Record<string, number | null> {
  const grupos = gruposPorOptimizador(metrics);
  const row: Record<string, number | null> = {};

  const metricaDe = (opt: 'LSQ' | 'MLE', sub: 'Short' | 'Long' | 'BM') => {
    const g = grupos.get(opt);
    return sub === 'Short' ? g?.mShort : sub === 'Long' ? g?.mLong : g?.mBm;
  };

  for (const c of METRICAS_ORDER) {
    const m = metricaDe(c.opt, c.sub);
    // T2 en ms (µs / 1000), 3 decimales. null/NaN/Infinity → null.
    row[c.t2Label] = m && m.t2_us != null
      ? sanea(m.t2_us / 1000, 3)
      : null;

    // Fracciones renormalizadas al TOTAL de la señal (short+long+bm = 100).
    // El BM ya viene sobre el total; Short/Long necesitan su frac_bm.
    const f = m ? (m.fraccion_pct ?? null) : null;
    const fTotal = c.sub === 'BM'
      ? f
      : fracAguaSobreTotal(f, grupos.get(c.opt)?.mBm?.fraccion_pct ?? null);
    row[c.fracLabel] = fTotal != null ? sanea(fTotal, 4) : null;
  }

  // Marrow Prior: sólo T2 (es un mono del prior de médula, sin fracción).
  const marrow = metrics.find((m) => m?.name === MARROW_NAME);
  row[MARROW_T2_LABEL] = marrow && marrow.t2_us != null
    ? sanea(marrow.t2_us / 1000, 3)
    : null;

  // NLL: primera métrica MLE que lo traiga.
  let nll: number | null = null;
  for (const m of metrics) {
    const v = m?.extra?.[NLL_HEADER];
    if (v != null && isFinite(v)) {
      nll = sanea(v, 4);
      break;
    }
  }
  row[NLL_HEADER] = nll;

  // Índice de porosidad por optimizador, AL FINAL: las hojas ya armadas con las
  // columnas anteriores no se desplazan. Cálculo directo por intensidades
  // (porosidadPorGrupo), con fallback a fracciones para análisis viejos.
  for (const grupo of ['LSQ', 'MLE'] as const) {
    row[`Porosidad % ${grupo} (S/(S+L))`] = sanea(porosidadPorGrupo(metrics, grupo), 4);
  }

  // PI clásico dual-eco (M8), al final de TODO: TEs efectivos + intensidades
  // usadas + el cociente — el cálculo completo queda auditable en la hoja.
  // Las señales viven en la escala NPY (~1e-3): 6 cifras significativas, no
  // decimales fijos, para no achatarlas con un toFixed.
  if (piClasico) {
    const sig = (v: number | null): number | null =>
      (v != null && isFinite(v)) ? Number(v.toPrecision(6)) : null;
    row['PI clasico TE corto→largo (%)'] = sanea(piClasico.pi, 2);
    row['TE corto efectivo (µs)'] = piClasico.teCortoEfectivoUs;
    row['TE largo efectivo (µs)'] = piClasico.teLargoEfectivoUs;
    row['S TE corto'] = sig(piClasico.sCorto);
    row['S TE largo'] = sig(piClasico.sLargo);
  }

  // Ancla bi-comp de médula, al FINAL: las hojas ya armadas no se desplazan.
  // El T2 de grasa del bi-comp junto al del mono hace VISIBLE el sesgo del
  // ancla viejo — dos columnas, misma ROI, dos estimadores.
  const marrowBc = metrics.find((m) => m?.name === MARROW_BICOMP_NAME);
  row[MARROW_BICOMP_T2_LABEL] = marrowBc && marrowBc.t2_us != null
    ? sanea(marrowBc.t2_us / 1000, 3)
    : null;
  const t2wBc = marrowBc?.extra?.['T2_w_us'];
  row[MARROW_BICOMP_T2W_LABEL] = t2wBc != null && isFinite(Number(t2wBc)) && Number(t2wBc) > 0
    ? sanea(Number(t2wBc) / 1000, 3)
    : null;
  row[MARROW_BICOMP_FRAC_LABEL] = marrowBc?.fraccion_pct != null
    ? sanea(marrowBc.fraccion_pct, 4)
    : null;

  // Incertidumbre ±1σ de cada T2* (t2_std_us de ModelMetric: covarianza de
  // curve_fit en LSQ, Hessiana de la NLL en MLE, bootstrap de residuos como
  // respaldo). Valor ABSOLUTO en ms, columna propia junto al bloque: un T2*
  // de 23 ms con ± 24 ms NO es una medida, es ruido — esta columna existe
  // para leerlo sin salir del Excel. El bi-comp de médula no calcula std.
  // Puerto exacto de fila_metricas() (history_export.py): mismas claves,
  // mismo orden. AL FINAL, como toda columna nueva.
  for (const c of METRICAS_ORDER) {
    const m = metricaDe(c.opt, c.sub);
    row[`T2* ± ${c.opt} ${c.sub} (ms)`] = m && m.t2_std_us != null
      ? sanea(Math.abs(m.t2_std_us) / 1000, 3)
      : null;
  }
  row[MARROW_STD_LABEL] = marrow && marrow.t2_std_us != null
    ? sanea(Math.abs(marrow.t2_std_us) / 1000, 3)
    : null;

  if (metrics.some(m => m.name?.startsWith('3-Comp') && m.name.includes('MAP'))) {
    return Object.fromEntries(Object.entries(row).map(([k, v]) => [k.replace('MLE', 'MAP'), v]));
  }
  return row;
}

/**
 * Devuelve la fila ancha como string TSV (valores separados por tab), sin
 * cabecera. Pensado para copiar al portapapeles: al pegar en Excel cada tab se
 * convierte en salto de columna.
 *
 * SEPARADOR DECIMAL = COMA. Las hojas en español (Excel/LibreOffice es-ES) no
 * reconocen el punto como decimal: "33.575" se interpreta como texto o como el
 * entero 3357502… Con coma ("33,575") se parsea como número correctamente.
 * El .xlsx (export directo) no pasa por acá: la lib xlsx escribe el número nativo
 * y Excel lo respeta sin importar el separador regional.
 *
 * Los null se emiten como cadena vacía, de modo que las columnas mantengan su
 * posición aunque falte un valor.
 */
export function buildMetricasTSV(metrics: ModelMetric[], piClasico?: PIclasico | null): string {
  const row = buildMetricasRow(metrics, piClasico);
  // El orden de Object.values coincide con el de inserción (ES2015+), que a su
  // vez sigue METRICAS_ORDER + Marrow + NLL + porosidades (+PI clásico) al final.
  return Object.values(row)
    .map((v) => {
      if (v == null) return '';
      // String(1.5) = "1.5" → reemplazamos el punto por coma para Excel es-ES.
      return String(v).replace('.', ',');
    })
    .join('\t');
}
