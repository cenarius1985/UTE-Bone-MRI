/**
 * El reporte T2* no puede mezclar dos ajustes en una misma fila.
 *
 * QUÉ FIJA
 * --------
 * El valor de T2* que publica un análisis (`results.t2_bw_us`, …) sale de
 * `_extract_results`, que toma el MLE en cuanto dejó resultados. El gráfico
 * guardado, en cambio, sólo trae los ajustes que CONVERGIERON y, si el análisis
 * se pidió sin MLE, sólo el LSQ. La tabla del reporte (`ReportResults`) pone al
 * lado de cada valor su ± 1σ y su porosidad, que se leen del gráfico: si se
 * toman «del MLE porque sí», a un valor del LSQ se le pega el σ del MLE.
 *
 * Medido sobre el inventario (4501 análisis, 2026-12-10): en 30 casos el valor
 * publicado era el del LSQ con un MLE distinto al lado; en 0 el valor venía de
 * un ajuste que el gráfico no guardó. Por eso el ajuste se reconoce por el
 * VALOR (`ajusteDelValor`) y no por una preferencia a ciegas.
 */

import { describe, expect, it } from 'vitest';

import {
  ajusteDelValor,
  calcPorosidad,
  porosidadPorGrupo,
  sigmaPoolPreferido,
} from 'components/admin/tricomponent/metricasExport';
import type { ModelMetric } from 'types/tricomponent.types';

type Opt = 'LSQ' | 'MLE';
type Sub = 'Short' | 'Long' | 'BM';

function metrica(
  opt: Opt, sub: Sub, t2: number | null, std: number | null, frac: number | null, amp: number | null = null,
  nombre = `3-Comp+SENSE ${opt} — ${sub}`,
): ModelMetric {
  return {
    name: nombre, t2_us: t2, t2_std_us: std, fraccion_pct: frac, amplitud: amp,
    r2: 0.99, rmse: 0.01, color: '#000000', extra: {},
  };
}

/** Dos ajustes que dan números DISTINTOS: el caso en que la regla se nota. */
const DISTINTOS: ModelMetric[] = [
  metrica('LSQ', 'Short', 400.0, 20.0, 20.0, 20.0),
  metrica('LSQ', 'Long', 9000.0, 300.0, 80.0, 80.0),
  metrica('MLE', 'Short', 430.5, 12.0, 25.0, 25.0),
  metrica('MLE', 'Long', 8200.0, 150.0, 75.0, 75.0),
];

/** Sólo el LSQ en el gráfico: el MLE no convergió o el análisis se pidió sin él. */
const SOLO_LSQ: ModelMetric[] = [
  metrica('LSQ', 'Short', 400.0, 20.0, 20.0, 20.0),
  metrica('LSQ', 'Long', 9000.0, 300.0, 80.0, 80.0),
];

describe('ajusteDelValor: el ajuste cuyo T2* es el valor publicado', () => {
  it('con dos ajustes distintos distingue el valor del MLE del valor del LSQ', () => {
    expect(ajusteDelValor(DISTINTOS, 'Short', 430.5)).toBe('MLE');
    expect(ajusteDelValor(DISTINTOS, 'Short', 400.0)).toBe('LSQ');
    expect(ajusteDelValor(DISTINTOS, 'Long', 8200.0)).toBe('MLE');
    expect(ajusteDelValor(DISTINTOS, 'Long', 9000.0)).toBe('LSQ');
  });

  it('si los dos ajustes dan el mismo valor, el MLE (mismo orden que porosidadPreferida)', () => {
    const iguales = [...SOLO_LSQ, metrica('MLE', 'Short', 400.0, 11.0, 20.0), metrica('MLE', 'Long', 9000.0, 90.0, 80.0)];
    expect(ajusteDelValor(iguales, 'Short', 400.0)).toBe('MLE');
  });

  it('admite el redondeo del viaje por JSON, no otro número', () => {
    expect(ajusteDelValor(DISTINTOS, 'Short', 400.0 + 4e-10)).toBe('LSQ');
    expect(ajusteDelValor(DISTINTOS, 'Short', 400.0 + 4e-4)).toBeNull();
  });

  it('un valor que ningún ajuste guardado dio (el MLE no convergió) no se le atribuye a otro', () => {
    expect(ajusteDelValor(SOLO_LSQ, 'Short', 430.5)).toBeNull();
  });

  it('reconoce el nombre viejo "3-Comp+CS"', () => {
    const viejo = [metrica('LSQ', 'Short', 400.0, 20.0, 20.0, 20.0, '3-Comp+CS LSQ — Short')];
    expect(ajusteDelValor(viejo, 'Short', 400.0)).toBe('LSQ');
  });

  it('sin gráfico, sin valor o sin el pool: null', () => {
    expect(ajusteDelValor(null, 'Short', 400.0)).toBeNull();
    expect(ajusteDelValor([], 'Short', 400.0)).toBeNull();
    expect(ajusteDelValor(DISTINTOS, 'Short', null)).toBeNull();
    expect(ajusteDelValor(DISTINTOS, 'Short', NaN)).toBeNull();
    // Un pool podado viaja con T2* null: no es «el valor» de nadie.
    expect(ajusteDelValor([metrica('MLE', 'Short', null, null, 0.0)], 'Short', 430.5)).toBeNull();
    // El BM no está en ningún ajuste guardado.
    expect(ajusteDelValor(DISTINTOS, 'BM', 300.0)).toBeNull();
  });
});

describe('sigmaPoolPreferido: la σ es del ajuste que publicó el valor', () => {
  it('con el valor publicado, toma la σ del ajuste que dio ESE número', () => {
    expect(sigmaPoolPreferido(DISTINTOS, 'Short', 430.5)).toBe(12.0);   // valor del MLE
    expect(sigmaPoolPreferido(DISTINTOS, 'Short', 400.0)).toBe(20.0);    // valor del LSQ
    expect(sigmaPoolPreferido(DISTINTOS, 'Long', 9000.0)).toBe(300.0);
    expect(sigmaPoolPreferido(DISTINTOS, 'Long', 8200.0)).toBe(150.0);
  });

  it('el valor publicado es del LSQ y el MLE trae otro: nunca la σ del MLE', () => {
    // Era el fallo: se prefería al MLE por traer el pool.
    expect(sigmaPoolPreferido(DISTINTOS, 'Short')).toBe(12.0);           // sin valor: preferencia vieja
    expect(sigmaPoolPreferido(DISTINTOS, 'Short', 400.0)).toBe(20.0);
  });

  it('el ajuste que dio el valor no guardó la σ: null, no la del otro', () => {
    const sinSigma = [
      metrica('LSQ', 'Short', 400.0, 20.0, 20.0),
      metrica('MLE', 'Short', 430.5, null, 25.0),
    ];
    expect(sigmaPoolPreferido(sinSigma, 'Short', 430.5)).toBeNull();
  });

  it('un valor de un ajuste que el gráfico no guardó va solo, sin σ prestada', () => {
    expect(sigmaPoolPreferido(SOLO_LSQ, 'Short', 430.5)).toBeNull();
  });

  it('sin valor se conserva MLE → LSQ', () => {
    expect(sigmaPoolPreferido(DISTINTOS, 'Short')).toBe(12.0);
    expect(sigmaPoolPreferido(SOLO_LSQ, 'Short')).toBe(20.0);
    expect(sigmaPoolPreferido(SOLO_LSQ, 'BM')).toBeNull();
    expect(sigmaPoolPreferido(null, 'Short')).toBeNull();
    expect(sigmaPoolPreferido(DISTINTOS, 'Short', NaN)).toBe(12.0);
  });

  it('la σ sale en valor absoluto', () => {
    expect(sigmaPoolPreferido([metrica('LSQ', 'Short', 400.0, -20.0, 20.0)], 'Short', 400.0)).toBe(20.0);
  });
});

describe('porosidad de la fila del reporte: del mismo ajuste que las fracciones de al lado', () => {
  it('con un valor publicado del LSQ, la porosidad es la del LSQ (no la del MLE)', () => {
    // La fila muestra frac del ajuste publicado: la porosidad tiene que salir de ahí.
    expect(porosidadPorGrupo(DISTINTOS, 'LSQ')).toBe(20.0);
    expect(porosidadPorGrupo(DISTINTOS, 'MLE')).toBeCloseTo(25.0);
    // Y el fallback desde los fracciones publicadas coincide con el ajuste publicado.
    expect(calcPorosidad(20.0, 80.0)).toBe(20.0);
  });

  it('un pool vacío en el ajuste publicado da null aunque el otro ajuste lo traiga', () => {
    const vacio = [
      metrica('LSQ', 'Short', 400.0, 20.0, 0.2, 0.2),
      metrica('LSQ', 'Long', 9000.0, 300.0, 99.8, 99.8),
      metrica('MLE', 'Short', 430.5, 12.0, 25.0, 25.0),
      metrica('MLE', 'Long', 8200.0, 150.0, 75.0, 75.0),
    ];
    expect(porosidadPorGrupo(vacio, 'LSQ')).toBeNull();
    expect(calcPorosidad(0.2, 99.8)).toBeNull();
  });
});
