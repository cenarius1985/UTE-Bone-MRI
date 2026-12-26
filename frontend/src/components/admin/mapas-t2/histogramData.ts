/**
 * histogramData
 * ==============
 * Los datos EXACTOS del gráfico «Distribución T2* (µs) — histogramas
 * superpuestos» en forma de tabla: una fila por bin y serie, cada una con el id
 * del análisis. Es la parte calculada de `HistogramDataTable` (sin React) para
 * poder probarla y reutilizarla.
 *
 * Los bins de una serie NO coinciden con los de otra (cada una va de su propio
 * mínimo a su máximo), así que la tabla es larga (serie · bin) y no ancha.
 */

import type { T2HistogramData } from 'types/mapasT2.types';

export type SerieKey = 'total' | 'water' | 'fat';

export interface HistogramSeries {
  key: SerieKey;
  label: string;
  color: string;
  t2MapId: string;
  hist: T2HistogramData | null;
}

export interface FilaHistograma {
  serie: string;
  color: string;
  idAnalisis: string;
  bin: number;
  desde: number;
  hasta: number;
  centro: number;
  pixeles: number;
  /** Porcentaje del total de píxeles que entra al histograma de ESA serie. */
  pct: number;
}

/**
 * Filas serie · bin. `bins_us` tiene un elemento más que `counts` (los bordes):
 * el bin i va de `bins_us[i]` a `bins_us[i + 1]`. Un histograma con más bordes
 * que conteos (o al revés) se recorta al mínimo común en vez de leer `undefined`.
 */
export function filasDeHistograma(series: HistogramSeries[]): FilaHistograma[] {
  const filas: FilaHistograma[] = [];
  for (const s of series) {
    const h = s.hist;
    if (!h || !Array.isArray(h.counts) || h.counts.length === 0) continue;
    const n = Math.min(h.counts.length, (h.bins_us?.length ?? 0) - 1);
    const counts = h.counts.slice(0, n);
    const total = counts.reduce((a, b) => a + b, 0);
    counts.forEach((c, i) => {
      const desde = h.bins_us[i];
      const hasta = h.bins_us[i + 1];
      filas.push({
        serie: s.label,
        color: s.color,
        idAnalisis: s.t2MapId,
        bin: i + 1,
        desde,
        hasta,
        centro: (desde + hasta) / 2,
        pixeles: c,
        pct: total > 0 ? (c / total) * 100 : 0,
      });
    });
  }
  return filas;
}

/** Cuántos píxeles y bins trae cada serie con histograma. */
export function totalesDeHistograma(series: HistogramSeries[]): string {
  return series
    .filter((s) => s.hist && s.hist.counts.length > 0)
    .map((s) => {
      const h = s.hist as T2HistogramData;
      const n = h.counts.reduce((a, b) => a + b, 0);
      return `${s.label}: ${n.toLocaleString('es-CL')} píxeles en ${h.counts.length} bin${h.counts.length === 1 ? '' : 's'}`;
    })
    .join(' · ');
}

/** Cabecera de la tabla y del texto para copiar (mismo orden que las filas). */
export const CABECERA_HISTOGRAMA = [
  'Serie', 'id_sujeto', 'id_análisis', 'Bin',
  'Desde (µs)', 'Hasta (µs)', 'Centro (µs)', 'Píxeles', '% de la serie',
] as const;

/**
 * Las filas como texto separado por tabulaciones: pegado en Excel cae una
 * columna por campo. Los µs van con 4 decimales (el ancho de un bin puede ser
 * menor que 1 µs) y el porcentaje con 2.
 */
export function filasComoTexto(
  filas: FilaHistograma[], idSujeto?: string | null,
): string {
  return [
    CABECERA_HISTOGRAMA.join('\t'),
    ...filas.map((f) => [
      f.serie, idSujeto ?? '', f.idAnalisis, String(f.bin),
      f.desde.toFixed(4), f.hasta.toFixed(4), f.centro.toFixed(4),
      String(f.pixeles), f.pct.toFixed(2),
    ].join('\t')),
  ].join('\n');
}
