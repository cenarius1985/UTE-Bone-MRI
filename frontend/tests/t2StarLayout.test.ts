/**
 * El layout de Plotly nunca puede llevar una clave en `undefined`.
 *
 * EL BUG QUE ESTO FIJA
 * --------------------
 * `yaxis2: undefined` NO significa «sin eje derecho» para Plotly: itera las
 * claves del layout, intenta construir un eje a partir de `undefined` y LANZA.
 * La promesa de `newPlot` ni resuelve ni rechaza, y el gráfico queda en blanco
 * sin un solo error visible.
 *
 * Tuvo roto el modo de prior FIJO entero —el que no dibuja médula, y el modo por
 * defecto— porque sin médula `yaxis2` caía a `undefined`. Con médula había objeto
 * y se veía: de ahí «los análisis viejos se ven y los nuevos no».
 *
 * Reproducido en Plotly puro, fuera de React: `yaxis2: undefined` → excepción;
 * sin la clave → dibuja. Estos tests defienden la regla que lo evita.
 */

import { describe, expect, it } from 'vitest';

import {
  ALTO_DECAY,
  ALTO_DECAY_LEYENDA_ABAJO,
  altoDecayLayout,
  buildDecayLayout,
  hayMedula,
} from 'components/admin/tricomponent/t2StarLayout';
import type { T2StarPlotData } from 'types/tricomponent.types';

const base = (over: Partial<T2StarPlotData> = {}): T2StarPlotData => ({
  te_us: [20, 50, 100, 200, 500, 1000, 2500, 4000, 8000, 12200, 20000, 25000],
  te_fit_us: [],
  signal_tejido: [1, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.15, 0.1, 0.08],
  signal_std: [],
  snr_db: [],
  fits: [],
  marrow_signal: null,
  noise_floor: 0.01,
  sigma_ruido: 0.005,
  metrics: [],
  tipo_tejido: 'cortical',
  ...over,
} as unknown as T2StarPlotData);

/** Recorre el objeto y devuelve las rutas cuyo valor es exactamente `undefined`. */
function clavesUndefined(obj: unknown, ruta = ''): string[] {
  if (Array.isArray(obj)) {
    return obj.flatMap((v, i) => clavesUndefined(v, `${ruta}[${i}]`));
  }
  if (obj && typeof obj === 'object') {
    const salida: string[] = [];
    for (const [k, v] of Object.entries(obj)) {
      const aqui = ruta ? `${ruta}.${k}` : k;
      if (v === undefined) salida.push(aqui);
      else salida.push(...clavesUndefined(v, aqui));
    }
    return salida;
  }
  return [];
}

describe('el layout jamás emite una clave undefined', () => {
  it('sin médula (modo fijo) — el caso que estaba roto', () => {
    const layout = buildDecayLayout(base({ marrow_signal: null }), false);
    expect(clavesUndefined(layout)).toEqual([]);
    // Y la clave que lo rompía NO está presente, no está en undefined:
    expect('yaxis2' in layout).toBe(false);
  });

  it('con médula (modo roi_medula) — el que siempre funcionó', () => {
    const layout = buildDecayLayout(
      base({ marrow_signal: [1, 2, 3] as any }), true);
    expect(clavesUndefined(layout)).toEqual([]);
    expect('yaxis2' in layout).toBe(true);
  });

  it('sin noise floor tampoco deja shapes en undefined', () => {
    const layout = buildDecayLayout(base({ noise_floor: null as any }), false);
    expect(clavesUndefined(layout)).toEqual([]);
    expect('shapes' in layout).toBe(false);
  });

  it('con datos vacíos no revienta ni deja undefined', () => {
    const layout = buildDecayLayout(
      base({ te_us: [], noise_floor: null as any }), false);
    expect(clavesUndefined(layout)).toEqual([]);
  });
});

describe('la banda del piso de ruido va en la unidad del eje', () => {
  // t2r_20261204_151708_dd0477: la señal viaja en unidades del escáner
  // (~1e-4) y el eje va en S/S₀. El piso crudo sobre ese eje quedaba pegado al
  // cero: delgado como un pelo, invisible.
  const real = (over: Partial<T2StarPlotData> = {}): T2StarPlotData => base({
    signal_tejido: [9.607370913961918e-05, 8.82798260957521e-05, 1e-4],
    te_us: [30, 50, 100],
    noise_floor: 1.4972813177025641e-05,
    ...over,
  } as unknown as T2StarPlotData);

  const banda = (layout: Record<string, unknown>): { y0: unknown; y1: unknown } =>
    (layout.shapes as { y0: unknown; y1: unknown }[])[0];

  it('con s0 se divide: la banda ocupa su lugar de verdad en el eje normalizado', () => {
    const { y0, y1 } = banda(buildDecayLayout(real(), false, { s0: 9.607370913961918e-05 }));
    expect(y0).toBe(0);
    expect(y1 as number).toBeCloseTo(0.1558, 3);
    expect(y1 as number).toBeGreaterThan(0.1);
  });

  it('sin s0, o con uno que no sirve, va como siempre (cruda)', () => {
    expect(banda(buildDecayLayout(real(), false)).y1).toBe(1.4972813177025641e-05);
    expect(banda(buildDecayLayout(real(), false, { s0: null })).y1).toBe(1.4972813177025641e-05);
    expect(banda(buildDecayLayout(real(), false, { s0: 0 })).y1).toBe(1.4972813177025641e-05);
    expect(banda(buildDecayLayout(real(), false, { s0: NaN })).y1).toBe(1.4972813177025641e-05);
  });

  it('la señal normalizada de siempre (S/S₀ ≈ 1) no cambia', () => {
    const { y1 } = banda(buildDecayLayout(base(), false, { s0: 1 }));
    expect(y1).toBe(0.01);
  });
});

describe('la leyenda en filas por debajo del eje X', () => {
  it('horizontal, pegada al borde inferior, con margen para que no se corte', () => {
    const layout = buildDecayLayout(base({ noise_floor: null as any }), false, { leyendaAbajo: true });
    expect(layout.legend).toEqual({ orientation: 'h', x: 0, xanchor: 'left', y: -0.325, yanchor: 'bottom' });
    expect(layout.margin).toEqual({ l: 70, r: 40, t: 50, b: 130 });
    expect(clavesUndefined(layout)).toEqual([]);
  });

  it('con médula reserva el eje derecho', () => {
    const layout = buildDecayLayout(base({ marrow_signal: [1, 2] as any }), true, { leyendaAbajo: true });
    expect(layout.margin).toEqual({ l: 70, r: 80, t: 50, b: 130 });
    expect(clavesUndefined(layout)).toEqual([]);
  });

  it('el alto del contenedor acompaña a la leyenda', () => {
    expect(ALTO_DECAY).toBe(520);
    expect(ALTO_DECAY_LEYENDA_ABAJO).toBe(580);
    expect(altoDecayLayout(false)).toBe(ALTO_DECAY);
    expect(altoDecayLayout(true)).toBe(ALTO_DECAY_LEYENDA_ABAJO);
  });

  it('por defecto la leyenda sigue a la derecha, como siempre', () => {
    const layout = buildDecayLayout(base(), false);
    expect((layout.legend as { orientation: string }).orientation).toBe('v');
    expect(layout.margin).toEqual({ l: 70, r: 40, t: 50, b: 50 });
  });
});

describe('hayMedula', () => {
  it('es falso con marrow_signal null (el default de modo fijo)', () => {
    expect(hayMedula(base({ marrow_signal: null }))).toBe(false);
  });

  it('es falso con array vacío — [] es truthy y reservaría el eje en balde', () => {
    expect(hayMedula(base({ marrow_signal: [] as any }))).toBe(false);
  });

  it('es verdadero sólo cuando hay puntos de médula de verdad', () => {
    expect(hayMedula(base({ marrow_signal: [0.1, 0.2] as any }))).toBe(true);
  });

  it('el eje derecho aparece exactamente cuando hayMedula lo dice', () => {
    const con = buildDecayLayout(base({ marrow_signal: [1, 2] as any }),
      hayMedula(base({ marrow_signal: [1, 2] as any })));
    const sin = buildDecayLayout(base({ marrow_signal: null }),
      hayMedula(base({ marrow_signal: null })));
    expect('yaxis2' in con).toBe(true);
    expect('yaxis2' in sin).toBe(false);
  });
});

describe('Tiempo de eco en el decaimiento UTE', () => {
  it('separa los ecos tempranos y rotula los TE medidos en ms sin modificar los datos', () => {
    const te_us = [30, 60, 100, 200, 500, 1000, 2500, 4000, 8000, 12200, 20000, 25000];
    const data = base({ te_us: [...te_us].reverse().concat(30) });
    const axis = buildDecayLayout(data, true, { leyendaAbajo: true }).xaxis;
    expect(axis).toMatchObject({
      type: 'log', tickvals: te_us,
      ticktext: ['0.03', '0.06', '0.1', '0.2', '0.5', '1', '2.5', '4', '8', '12.2', '20', '25'],
      range: [Math.log10(30 / 1.13), Math.log10(25000 * 1.10)],
    });
    expect(data.te_us).toEqual([...te_us].reverse().concat(30));
  });

  it('mantiene el eje lineal para series cortas, estrechas o con TE cero', () => {
    for (const te_us of [[], [30, 25000], [10, 20, 30], [0, 30, 500]]) {
      expect(buildDecayLayout(base({ te_us }), false).xaxis).toMatchObject({ rangemode: 'tozero' });
    }
  });
});
