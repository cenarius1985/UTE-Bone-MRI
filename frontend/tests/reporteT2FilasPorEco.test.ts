/**
 * La tabla de señal por eco del reporte, para cualquier análisis.
 *
 * POR QUÉ ESTO MERECE TESTS
 * -------------------------
 * Los recálculos (`t2r_`) no guardan filas `DatosROI`: 3 373 de los 4 501
 * análisis de la base (2026-12-10) salían con «Datos ROI por TE (0 imágenes)»
 * en blanco. Pero el recálculo sí guarda sus series. Estas pruebas fijan que
 * la tabla sale de las series PROPIAS del análisis —nunca de las filas de ROI
 * del original— y que lo que no se guardó se ve como ausente, no como un 0.
 *
 * Los valores son de dos análisis reales.
 */

import { describe, expect, it } from 'vitest';

import {
  columnasPorEco,
  filasDesdeRoi,
  filasDesdeSeries,
  filasPorEco,
  textoTe,
} from 'components/admin/reporte-t2/filasPorEco';
import type { DatosROIItem } from 'types/tricomponent.types';

type Series = Parameters<typeof filasDesdeSeries>[0];
type Grafico = Parameters<typeof filasDesdeSeries>[1];

// ── t2r_20261204_151708_dd0477 — recálculo en bandas libres, 16 ecos ──
// Trae las series completas y el SNR del gráfico; la dispersión dentro de la
// ROI quedó en ceros (los recálculos no la guardan).
const DD0477: Series = {
  datos_te_us: [30, 50, 100, 200],
  datos_promedio_tejido: [9.607370913961918e-05, 8.82798260957521e-05, 9.990763183234395e-05, 9.672461624910695e-05],
  datos_std_ruido: [4.640073711925652e-06, 6.821692056066814e-06, 6.956674951652531e-06, 6.934836164873559e-06],
  datos_promedio_medula: [0.0001994171009222367, 0.0001969209732688514, 0.0002079921456431199, 0.0002089297235341229],
  datos_promedio_ruido: [2.019254316110164e-05, 2.291731877370312e-05, 2.173100074287504e-05, 1.85827593668364e-05],
} as unknown as Series;
const DD0477_PLOT = {
  te_us: [30, 50, 100, 200],
  signal_tejido: [1, 0.92, 1.04, 1.01],
  signal_std: [0, 0, 0, 0],
  snr_db: [26.32159356292832, 22.2393871663163, 23.14393906396606, 22.89001620008736],
  marrow_signal: [0.0001994171009222367, 0.0001969209732688514, 0.0002079921456431199, 0.0002089297235341229],
} as unknown as Grafico;

// ── t2r_20260830_163949_adfd63 — recálculo sobre píxeles del mapa T2, 12 ecos ──
// Sin media de la ROI de ruido guardada.
const ADFD63: Series = {
  datos_te_us: [30, 60, 100, 200],
  datos_promedio_tejido: [0.0001082451551490905, 0.0001067783360715686, 0.000108888918284241, 0.0001095580957649202],
  datos_std_ruido: [4.005709968168958e-07, 8.196631142709521e-07, 7.399804644592223e-07, 6.97307598329644e-07],
  datos_promedio_medula: [0.0001862678512295063, 0.0001915338960735915, 0.0001962309974120357, 0.0001971759898319411],
  datos_promedio_ruido: null,
} as unknown as Series;

describe('de las series que el propio análisis guardó', () => {
  it('un eco, una fila, con los valores tal cual viajan', () => {
    const filas = filasDesdeSeries(DD0477, DD0477_PLOT);
    expect(filas).toHaveLength(4);
    expect(filas[0]).toEqual({
      teUs: 30,
      senal: 9.607370913961918e-05,
      stdTejido: null,
      stdRuido: 4.640073711925652e-06,
      promRuido: 2.019254316110164e-05,
      snrDb: 26.32159356292832,
      medula: 0.0001994171009222367,
      stdMedula: null,
    });
  });

  it('la dispersión en ceros no se muestra como una dispersión de cero', () => {
    // Los recálculos guardan `signal_std` lleno de ceros. Un 0 de verdad
    // significaría «todos los píxeles de la ROI midieron exactamente lo
    // mismo»; aquí significa «no se guardó».
    expect(filasDesdeSeries(DD0477, DD0477_PLOT).map((f) => f.stdTejido)).toEqual([null, null, null, null]);
  });

  it('lo que no se guardó va en null', () => {
    const filas = filasDesdeSeries(ADFD63, null);
    expect(filas[0].promRuido).toBeNull();
    // Sin SNR guardado se calcula con la definición del extractor.
    expect(filas[0].snrDb).toBeCloseTo(20 * Math.log10(0.0001082451551490905 / 4.005709968168958e-07), 9);
  });

  it('el SNR guardado manda; sin él, 20·log10(señal / σ del fondo)', () => {
    const sinSnr = { ...DD0477_PLOT, snr_db: [] } as Grafico;
    const calculado = filasDesdeSeries(DD0477, sinSnr)[0].snrDb!;
    expect(calculado).toBeCloseTo(26.3216, 3);
    // …que es lo que el análisis había guardado:
    expect(calculado).toBeCloseTo(DD0477_PLOT.snr_db![0], 3);
  });

  it('sin σ del fondo no hay SNR calculable', () => {
    expect(filasDesdeSeries({ ...DD0477, datos_std_ruido: null }, null)[0].snrDb).toBeNull();
  });

  it('la señal sale del documento; si no la trae, del gráfico', () => {
    const sinSenal = { ...DD0477, datos_promedio_tejido: null } as unknown as Series;
    expect(filasDesdeSeries(sinSenal, DD0477_PLOT)[0].senal).toBe(1);
    const sinTe = { ...DD0477, datos_te_us: null } as unknown as Series;
    expect(filasDesdeSeries(sinTe, DD0477_PLOT).map((f) => f.teUs)).toEqual([30, 50, 100, 200]);
  });

  it('médula en ceros en todos los ecos = análisis anterior a la ROI de médula', () => {
    const viejo = { ...DD0477, datos_promedio_medula: [0, 0, 0, 0] } as unknown as Series;
    expect(filasDesdeSeries(viejo, null).map((f) => f.medula)).toEqual([null, null, null, null]);
  });

  it('sale ordenada por TE, aunque las series vinieran desordenadas', () => {
    const desordenado = {
      ...DD0477,
      datos_te_us: [200, 30, 100, 50],
      datos_promedio_tejido: [4, 1, 3, 2],
      datos_std_ruido: null,
      datos_promedio_medula: null,
      datos_promedio_ruido: null,
    } as unknown as Series;
    const filas = filasDesdeSeries(desordenado, null);
    expect(filas.map((f) => f.teUs)).toEqual([30, 50, 100, 200]);
    expect(filas.map((f) => f.senal)).toEqual([1, 2, 3, 4]);
  });
});

describe('de las filas de ROI del análisis', () => {
  const roi = [
    { te_us: 200, promedio_tejido: 0.5, std_tejido: 0.01, std_ruido: 0.002, promedio_ruido: 0.01, snr_db: 24, promedio_medula: null, std_medula: null },
    { te_us: 30, promedio_tejido: 1, std_tejido: 0.02, std_ruido: 0.002, promedio_ruido: 0.01, snr_db: 30, promedio_medula: 0.3, std_medula: 0.01 },
    { te_us: 100, promedio_tejido: null, std_tejido: null, std_ruido: null, promedio_ruido: null, snr_db: null, promedio_medula: null, std_medula: null },
  ] as unknown as DatosROIItem[];

  it('ordenadas por TE, sin las filas sin señal', () => {
    const filas = filasDesdeRoi(roi);
    expect(filas.map((f) => f.teUs)).toEqual([30, 200]);
    expect(filas[0].stdTejido).toBe(0.02);
    expect(filas[0].stdMedula).toBe(0.01);
    expect(filas[1].medula).toBeNull();
  });
});

describe('cuáles salen', () => {
  it('las de ROI si el análisis las guardó', () => {
    const r = filasPorEco([{ te_us: 30, promedio_tejido: 1 } as DatosROIItem], DD0477, DD0477_PLOT);
    expect(r.origen).toBe('roi');
    expect(r.filas).toHaveLength(1);
  });

  it('si no, las series propias del análisis', () => {
    const r = filasPorEco([], DD0477, DD0477_PLOT);
    expect(r.origen).toBe('serie');
    expect(r.filas).toHaveLength(4);
  });

  it('sin series guardadas la tabla queda vacía, no reviente', () => {
    expect(filasPorEco([], null, null)).toEqual({ filas: [], origen: 'serie' });
  });
});

describe('qué columnas tienen algo que mostrar', () => {
  it('la de médula sólo si algún eco trajo señal de médula', () => {
    const con = columnasPorEco(filasDesdeSeries(DD0477, DD0477_PLOT));
    expect(con).toEqual({ stdTejido: false, stdRuido: true, promRuido: true, medula: true, stdMedula: false });
    const sin = columnasPorEco(filasDesdeSeries(ADFD63, null));
    expect(sin.promRuido).toBe(false);
    expect(sin.medula).toBe(true);
  });

  it('con filas de ROI completas, todas', () => {
    expect(columnasPorEco(filasDesdeRoi([
      { te_us: 30, promedio_tejido: 1, std_tejido: 0.02, std_ruido: 0.002, promedio_ruido: 0.01, snr_db: 30, promedio_medula: 0.3, std_medula: 0.01 },
    ] as unknown as DatosROIItem[]))).toEqual({ stdTejido: true, stdRuido: true, promRuido: true, medula: true, stdMedula: true });
  });

  it('sin filas, ninguna', () => {
    expect(columnasPorEco([])).toEqual({ stdTejido: false, stdRuido: false, promRuido: false, medula: false, stdMedula: false });
  });
});

describe('el TE tal como está en la rejilla', () => {
  it('entero sin decimales; con uno solo si no es entero', () => {
    // Antes salía «30.0» por el formato fijo de un decimal.
    expect(textoTe(30)).toBe('30');
    expect(textoTe(12200)).toBe('12200');
    expect(textoTe(12.5)).toBe('12.5');
  });
});
