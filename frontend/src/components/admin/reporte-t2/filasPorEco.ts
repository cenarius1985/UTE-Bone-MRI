/**
 * Una fila por eco para la tabla del reporte: de las filas de ROI del análisis
 * o, cuando no las hay, de las series que el propio análisis guardó.
 *
 * POR QUÉ
 * -------
 * Los recálculos (`t2r_`) no guardan filas `DatosROI`: 3 373 de los 4 501
 * análisis de la base (2026-12-10) salían con «Datos ROI por TE (0 imágenes)»
 * en blanco. Pero el recálculo sí guarda sus series completas
 * (`datos_te_us`, `datos_promedio_tejido`, `datos_std_ruido`,
 * `datos_promedio_medula`) y el gráfico guarda la dispersión y el SNR. Con eso
 * la tabla sale entera, diciendo de dónde salió. Es la misma lectura que el
 * informe PDF (`_filas_por_eco`).
 *
 * Lo que no quedó guardado va en `null`: la tabla omite la columna o pone «—».
 * Nunca se toman las filas de ROI del análisis ORIGINAL de un recálculo:
 * serían las de otro ajuste.
 */

import type { DatosROIItem, T2StarPlotData, T2StarResults } from 'types/tricomponent.types';

export interface FilaPorEco {
  teUs: number;
  /** Media de la ROI de tejido, en unidades del escáner. */
  senal: number;
  /** Dispersión DENTRO de la ROI de tejido; null si el análisis no la guardó. */
  stdTejido: number | null;
  /** Desviación estándar de la ROI de ruido, tal como la dejó el extractor. */
  stdRuido: number | null;
  /** Media de la ROI de ruido. */
  promRuido: number | null;
  snrDb: number | null;
  /** Media de la ROI de médula; null si no se guardó. */
  medula: number | null;
  stdMedula: number | null;
}

export type OrigenFilas = 'roi' | 'serie';

export interface FilasPorEco {
  filas: FilaPorEco[];
  origen: OrigenFilas;
}

const finito = (v: number | null | undefined): number | null =>
  typeof v === 'number' && isFinite(v) ? v : null;

/** De las filas `DatosROI` del propio análisis, ordenadas por TE. */
export function filasDesdeRoi(filas: DatosROIItem[]): FilaPorEco[] {
  return filas
    .filter((r) => finito(r.te_us) !== null && finito(r.promedio_tejido) !== null)
    .sort((a, b) => a.te_us - b.te_us)
    .map((r) => ({
      teUs: r.te_us,
      senal: r.promedio_tejido,
      stdTejido: finito(r.std_tejido),
      stdRuido: finito(r.std_ruido),
      promRuido: finito(r.promedio_ruido),
      snrDb: finito(r.snr_db),
      medula: finito(r.promedio_medula),
      stdMedula: finito(r.std_medula),
    }));
}

type SeriesGuardadas = Pick<
  T2StarResults,
  'datos_te_us' | 'datos_promedio_tejido' | 'datos_std_ruido' | 'datos_promedio_medula' | 'datos_promedio_ruido'
>;
type GraficoGuardado = Pick<T2StarPlotData, 'te_us' | 'signal_tejido' | 'signal_std' | 'snr_db' | 'marrow_signal'>;

const en = (lista: number[] | null | undefined, i: number): number | null =>
  lista && i < lista.length ? finito(lista[i]) : null;

/** true si la lista tiene al menos un valor finito y mayor que cero. */
const conSenal = (lista: number[] | null | undefined): boolean =>
  !!lista && lista.some((v) => typeof v === 'number' && isFinite(v) && v > 0);

/**
 * De las series del documento y, donde faltan, del gráfico guardado. SNR
 * eco a eco: el del gráfico o, sin él, la misma definición del extractor,
 * 20·log10(señal media de la ROI de tejido / σ del fondo).
 */
export function filasDesdeSeries(results: SeriesGuardadas, plot: GraficoGuardado | null): FilaPorEco[] {
  const te = results.datos_te_us?.length ? results.datos_te_us : (plot?.te_us ?? []);
  const senal = conSenal(results.datos_promedio_tejido)
    ? results.datos_promedio_tejido
    : (plot?.signal_tejido ?? []);
  const sigma = results.datos_std_ruido ?? null;
  const ruido = results.datos_promedio_ruido ?? null;
  const medula = conSenal(results.datos_promedio_medula)
    ? results.datos_promedio_medula
    : (plot?.marrow_signal ?? null);
  const desv = conSenal(plot?.signal_std) ? plot?.signal_std : null;
  const snrGuardado = plot?.snr_db ?? null;
  const filas: FilaPorEco[] = [];
  const n = Math.min(te.length, senal.length);
  for (let i = 0; i < n; i++) {
    const s = finito(senal[i]);
    if (s === null) continue;
    const teUs = finito(te[i]);
    if (teUs === null) continue;
    const stdRuido = en(sigma, i);
    const snrDb = en(snrGuardado, i)
      ?? (stdRuido && s > 0 ? 20 * Math.log10(s / stdRuido) : null);
    filas.push({
      teUs,
      senal: s,
      stdTejido: en(desv, i),
      stdRuido,
      promRuido: en(ruido, i),
      snrDb,
      medula: en(medula, i),
      stdMedula: null,
    });
  }
  // Por si las series se guardaron desordenadas: la tabla se lee eco a eco.
  return filas.sort((a, b) => a.teUs - b.teUs);
}

/**
 * Las filas de la tabla: las de ROI si el análisis las guardó; si no, las
 * series propias. `origen` dice cuáles salieron.
 */
export function filasPorEco(
  roiData: DatosROIItem[],
  results: SeriesGuardadas | null,
  plot: GraficoGuardado | null,
): FilasPorEco {
  const desdeRoi = filasDesdeRoi(roiData);
  if (desdeRoi.length > 0) return { filas: desdeRoi, origen: 'roi' };
  return { filas: results ? filasDesdeSeries(results, plot) : [], origen: 'serie' };
}

/** Qué columnas tienen algo que mostrar. */
export interface ColumnasPorEco {
  stdTejido: boolean;
  stdRuido: boolean;
  promRuido: boolean;
  medula: boolean;
  stdMedula: boolean;
}

export function columnasPorEco(filas: FilaPorEco[]): ColumnasPorEco {
  const hay = (f: (r: FilaPorEco) => number | null) => filas.some((r) => f(r) !== null);
  return {
    stdTejido: hay((r) => r.stdTejido),
    stdRuido: hay((r) => r.stdRuido),
    promRuido: hay((r) => r.promRuido),
    // Un 0 en todos los ecos no es señal de médula: los análisis anteriores a
    // la ROI de médula la guardaron así.
    medula: filas.some((r) => r.medula !== null && r.medula > 0),
    stdMedula: hay((r) => r.stdMedula),
  };
}

/**
 * El TE de la tabla: tal como está en la rejilla («30», «12200»), sin el
 * «.0» que le pone un formato de un decimal fijo.
 */
export function textoTe(us: number): string {
  return Number.isInteger(us) ? String(us) : us.toFixed(1);
}
