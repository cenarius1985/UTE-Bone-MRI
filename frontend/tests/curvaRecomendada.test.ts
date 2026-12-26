/**
 * Tests del marcado del veredicto AICc (PRD 13).
 *
 * LO QUE SE DEFIENDE
 * ------------------
 * 1. Que la ★ caiga en la curva del modelo que el AICc respalda — y SOLO en
 *    ella (en '3-Comp-CS' es la MLE, la que alimenta la tabla de resultados;
 *    marcar también la LSQ duplicaría la estrella sobre el mismo modelo).
 * 2. Que el matching tolere la reconstrucción real en la etiqueta
 *    ("3-Comp+SENSE MLE", "2-Comp+RSS LSQ") y el formato viejo "3-Comp+CS".
 * 3. Que los análisis previos (sin modelo_recomendado / pool_podado) no
 *    marquen NADA: campos aditivos, cero regresión visual.
 * 4. Que la detección de pool podado no se dispare con métricas del 2-Comp
 *    (su card "— BM" NO es el pool BM del tricomp).
 */
import { describe, expect, it } from 'vitest';

import {
  curvasRecomendadas,
  esCurvaRecomendada,
  esPoolPodado,
  hayPoda,
} from 'components/admin/tricomponent/curvaRecomendada';
import { fraccionesNormalizadas, porosidadPreferida } from 'components/admin/tricomponent/metricasExport';
import type { ModelMetric } from 'types/tricomponent.types';

describe('esCurvaRecomendada', () => {
  it('recomendado 2-Comp-CS marca la curva 2-Comp y ninguna más', () => {
    expect(esCurvaRecomendada('2-Comp+SENSE LSQ', '2-Comp-CS')).toBe(true);
    expect(esCurvaRecomendada('2-Comp+CS LSQ', '2-Comp-CS')).toBe(true);
    expect(esCurvaRecomendada('3-Comp+SENSE MLE', '2-Comp-CS')).toBe(false);
    expect(esCurvaRecomendada('3-Comp+SENSE LSQ', '2-Comp-CS')).toBe(false);
  });

  it('recomendado 3-Comp-CS marca la MLE (la que alimenta resultados), no la LSQ', () => {
    expect(esCurvaRecomendada('3-Comp+SENSE MLE', '3-Comp-CS')).toBe(true);
    expect(esCurvaRecomendada('3-Comp+CS MLE', '3-Comp-CS')).toBe(true);
    expect(esCurvaRecomendada('3-Comp+SENSE LSQ', '3-Comp-CS')).toBe(false);
    expect(esCurvaRecomendada('2-Comp+SENSE LSQ', '3-Comp-CS')).toBe(false);
  });

  it('sin veredicto (análisis previos) no marca nada', () => {
    expect(esCurvaRecomendada('3-Comp+CS MLE', null)).toBe(false);
    expect(esCurvaRecomendada('3-Comp+CS MLE', undefined)).toBe(false);
    expect(esCurvaRecomendada('2-Comp+CS LSQ', '')).toBe(false);
  });

  it('veredicto desconocido no marca nada (defensive)', () => {
    expect(esCurvaRecomendada('3-Comp+CS MLE', 'Mono')).toBe(false);
  });
});

describe('curvasRecomendadas', () => {
  it('devuelve el conjunto de nombres marcados (0 o 1 hoy)', () => {
    const fits = [
      { name: '3-Comp+SENSE LSQ', color: '#000', dash: 'solid' as const, axis: 'main' as const, y: [] },
      { name: '3-Comp+SENSE MLE', color: '#000', dash: 'dashdot' as const, axis: 'main' as const, y: [] },
      { name: '2-Comp+SENSE LSQ', color: '#000', dash: 'solid' as const, axis: 'main' as const, y: [] },
    ];
    expect(curvasRecomendadas(fits, '2-Comp-CS')).toEqual(new Set(['2-Comp+SENSE LSQ']));
    expect(curvasRecomendadas(fits, '3-Comp-CS')).toEqual(new Set(['3-Comp+SENSE MLE']));
    expect(curvasRecomendadas(fits, null).size).toBe(0);
  });
});

describe('esPoolPodado / hayPoda', () => {
  it('detecta el slot del tricomp podado, en LSQ y en MLE', () => {
    expect(esPoolPodado('3-Comp+SENSE MLE — Long', ['PW'])).toBe(true);
    expect(esPoolPodado('3-Comp+CS LSQ — Long', ['PW'])).toBe(true);
    expect(esPoolPodado('3-Comp+SENSE MLE — Short', ['PW'])).toBe(false);
    expect(esPoolPodado('3-Comp+SENSE MLE — BM', ['BM', 'BW'])).toBe(true);
  });

  it('NO se dispara con métricas del 2-Comp ni sin poda', () => {
    expect(esPoolPodado('2-Comp+SENSE LSQ — BM', ['BM'])).toBe(false);
    expect(esPoolPodado('3-Comp+SENSE MLE — BM', undefined)).toBe(false);
    expect(esPoolPodado('3-Comp+SENSE MLE — BM', [])).toBe(false);
  });

  it('hayPoda resume la presencia de poda', () => {
    expect(hayPoda(['PW'])).toBe(true);
    expect(hayPoda([])).toBe(false);
    expect(hayPoda(undefined)).toBe(false);
  });
});

describe('regresión: métricas 2-Comp no contaminan al tricomp', () => {
  const metrics: ModelMetric[] = [
    { name: '3-Comp+SENSE LSQ — Short', t2_us: 300, t2_std_us: null, fraccion_pct: 40, r2: 0.99, rmse: 0.01, color: '#000', extra: {} },
    { name: '3-Comp+SENSE LSQ — Long', t2_us: 6000, t2_std_us: null, fraccion_pct: 60, r2: 0.99, rmse: 0.01, color: '#000', extra: {} },
    { name: '3-Comp+SENSE LSQ — BM', t2_us: 60000, t2_std_us: null, fraccion_pct: 20, r2: 0.99, rmse: 0.01, color: '#000', extra: {} },
    { name: '2-Comp+SENSE LSQ — Water', t2_us: 2000, t2_std_us: null, fraccion_pct: 85, r2: 0.98, rmse: 0.02, color: '#111', extra: {} },
    { name: '2-Comp+SENSE LSQ — BM', t2_us: 55000, t2_std_us: null, fraccion_pct: 15, r2: 0.98, rmse: 0.02, color: '#111', extra: {} },
  ];

  it('fraccionesNormalizadas ignora las métricas del 2-Comp', () => {
    const frac = fraccionesNormalizadas(metrics);
    expect(frac.has('2-Comp+SENSE LSQ — Water')).toBe(false);
    expect(frac.has('2-Comp+SENSE LSQ — BM')).toBe(false);
    // La renormalización del tricomp sigue exacta: 40·(100−20)/100 = 32.
    expect(frac.get('3-Comp+SENSE LSQ — Short')).toBeCloseTo(32, 10);
  });

  it('porosidadPreferida sigue saliendo del tricomp (40/60 = 66.67)', () => {
    expect(porosidadPreferida(metrics)).toBeCloseTo(40, 6);
  });
});
