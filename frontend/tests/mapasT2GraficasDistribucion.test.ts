/**
 * Ejes y trazos de las gráficas de distribución T2* de la web (histograma,
 * escala logarítmica, acumulada y señal media por eco).
 *
 * LO QUE AQUÍ SE PROTEGE
 * ----------------------
 * · Las escalas llevan los datos a su sitio: lineal y logarítmica.
 * · Las marcas de los ejes son números redondos, están dentro del rango y no
 *   se amontonan (un máximo de marcas por eje).
 * · El eje y de 0 al techo cae justo en el techo (0 · 25 · 50) y nunca queda
 *   en un solo cero.
 * · Cada eje usa los decimales justos para que se vea el paso entre marcas.
 * · Los números se escriben como en el informe (12.756,9), sin notación
 *   científica.
 * · Las escaleras arrancan y terminan donde deben.
 */

import { describe, expect, it } from 'vitest';

import {
  decimalesDe, escalaLineal, escalaLog, formatoNumero, pasoDe, pasoEntre, rangoDe, rutaEscalera,
  rutaEscaleraCentrada, rutaPoligonal, techoRedondo, ticksDeEjeY, ticksLineales, ticksLog,
} from 'components/admin/mapas-t2/graficasDistribucion';

const cerca = (a: number, b: number, tol = 1e-9) => Math.abs(a - b) <= tol * Math.max(1, Math.abs(b));

describe('escalas', () => {
  it('lineal: los extremos y el punto medio caen donde deben', () => {
    const x = escalaLineal(0, 30000, 66, 704);
    expect(x(0)).toBe(66);
    expect(x(30000)).toBe(704);
    expect(x(15000)).toBe(385);
  });

  it('logarítmica: una década ocupa lo mismo arriba que abajo', () => {
    const x = escalaLog(1000, 100000, 0, 600);
    expect(cerca(x(1000), 0)).toBe(true);
    expect(cerca(x(10000), 300)).toBe(true);
    expect(cerca(x(100000), 600)).toBe(true);
    expect(cerca(x(10 ** 3.5), 150)).toBe(true);
  });

  it('logarítmica: con cero o negativo, NaN (no hay logaritmo)', () => {
    const x = escalaLog(1000, 100000, 0, 600);
    expect(Number.isNaN(x(0))).toBe(true);
    expect(Number.isNaN(x(-5))).toBe(true);
  });
});

describe('pasoDe y techoRedondo', () => {
  it('el paso redondo más pequeño que no baje del pedido', () => {
    expect(pasoDe(3)).toBe(5);
    expect(pasoDe(2.6)).toBe(5);
    expect(pasoDe(2.5)).toBe(2.5);
    expect(pasoDe(0.3)).toBe(0.5);
    expect(pasoDe(7)).toBe(10);
    expect(pasoDe(0.07)).toBeCloseTo(0.1, 12);
  });

  it('sin paso válido, 1', () => {
    expect(pasoDe(0)).toBe(1);
    expect(pasoDe(-4)).toBe(1);
    expect(pasoDe(Number.NaN)).toBe(1);
  });

  it('el techo redondo más cercano que no baje del pedido', () => {
    expect(techoRedondo(7)).toBe(10);
    expect(techoRedondo(2.6)).toBe(5);
    expect(techoRedondo(2.5)).toBe(2.5);
    expect(techoRedondo(282)).toBe(500);
    expect(techoRedondo(1200)).toBe(2000);
  });

  it('sin techo válido, 1', () => {
    expect(techoRedondo(0)).toBe(1);
    expect(techoRedondo(-5)).toBe(1);
    expect(techoRedondo(Number.POSITIVE_INFINITY)).toBe(1);
  });
});

describe('ticksLineales — marcas del eje x', () => {
  it('números redondos dentro del rango', () => {
    const t = ticksLineales(4252.638916015625, 32487.810546875, 7);
    expect(t).toEqual([5000, 10000, 15000, 20000, 25000, 30000]);
  });

  it('de 0 a 30000 cae en ambos extremos', () => {
    expect(ticksLineales(0, 30000, 7)).toEqual([0, 5000, 10000, 15000, 20000, 25000, 30000]);
  });

  it('respeta el máximo de marcas', () => {
    for (const [min, max] of [[0, 30000], [0, 12.5], [0, 1], [1000, 1000000], [-50, 50]]) {
      expect(ticksLineales(min, max, 7).length).toBeLessThanOrEqual(7);
    }
  });

  it('rango nulo o invertido: una sola marca', () => {
    expect(ticksLineales(5, 5)).toEqual([5]);
    expect(ticksLineales(10, 5)).toEqual([10]);
  });
});

describe('ticksLog — marcas del eje logarítmico', () => {
  it('con pocas décadas: 1, 2 y 5 × 10ⁿ', () => {
    expect(ticksLog(1000, 31623, 8)).toEqual([1000, 2000, 5000, 10000, 20000]);
  });

  it('con muchas décadas: sólo las potencias de 10', () => {
    expect(ticksLog(1, 1000000, 8)).toEqual([1, 10, 100, 1000, 10000, 100000, 1000000]);
  });

  it('si ni las potencias de 10 caben, una sí y otra no: el eje nunca queda sin números', () => {
    expect(ticksLog(1, 1000000, 4)).toEqual([1, 100, 10000, 1000000]);
    expect(ticksLog(1, 1000000, 2)).toEqual([1, 1000000]);
    expect(ticksLog(1, 1000000, 1).length).toBe(1);
  });

  it('nunca pasan del máximo, van dentro del rango y ordenadas', () => {
    const rangos: [number, number][] = [
      [1, 1000000], [1000, 31623], [4252.6 / 1.15, 32487.8 * 1.15], [1, 10], [0.1, 0.9],
    ];
    for (const [min, max] of rangos) {
      for (const maxTicks of [4, 6, 8, 9, 12]) {
        const t = ticksLog(min, max, maxTicks);
        expect(t.length).toBeGreaterThanOrEqual(1);
        expect(t.length).toBeLessThanOrEqual(maxTicks);
        t.forEach((v) => {
          expect(v).toBeGreaterThanOrEqual(min * (1 - 1e-9));
          expect(v).toBeLessThanOrEqual(max * (1 + 1e-9));
        });
        for (let i = 1; i < t.length; i++) expect(t[i]).toBeGreaterThan(t[i - 1]);
      }
    }
  });

  it('rango no positivo o nulo: una sola marca', () => {
    expect(ticksLog(0, 100, 8)).toEqual([0]);
    expect(ticksLog(5, 5, 8)).toEqual([5]);
  });
});

describe('ticksDeEjeY — marcas de 0 al techo', () => {
  it('en un techo redondo, la última marca es el techo', () => {
    for (const techo of [1, 2, 2.5, 5, 10, 20, 25, 50, 100, 250, 2000, 0.5]) {
      const t = ticksDeEjeY(techo);
      expect(t[0]).toBe(0);
      expect(t[t.length - 1]).toBeCloseTo(techo, 12);
      expect(t.length).toBeLessThanOrEqual(6);
      const paso = t[1] - t[0];
      for (let i = 1; i < t.length; i++) expect(t[i] - t[i - 1]).toBeCloseTo(paso, 12);
    }
  });

  it('un techo que no reparten los pasos redondos no deja el eje en un solo cero', () => {
    const t = ticksDeEjeY(7);
    expect(t.length).toBeGreaterThanOrEqual(3);
    expect(t[0]).toBe(0);
    t.forEach((v) => expect(v).toBeLessThanOrEqual(7));
  });

  it('sin techo válido, sólo el cero', () => {
    expect(ticksDeEjeY(0)).toEqual([0]);
    expect(ticksDeEjeY(-3)).toEqual([0]);
  });
});

describe('decimalesDe, pasoEntre y formatoNumero', () => {
  it('los decimales justos para que se vea el paso', () => {
    expect(decimalesDe(5000)).toBe(0);
    expect(decimalesDe(100)).toBe(0);
    expect(decimalesDe(2.5)).toBe(1);
    expect(decimalesDe(0.5)).toBe(1);
    expect(decimalesDe(0.25)).toBe(2);
  });

  it('el paso entre marcas consecutivas', () => {
    expect(pasoEntre([0, 25, 50])).toBe(25);
    expect(pasoEntre([0, 10, 20, 25])).toBe(5);
    expect(pasoEntre([7])).toBe(7);
  });

  it('números como en el informe: miles con punto y coma decimal', () => {
    expect(formatoNumero(12756.9, 1)).toBe('12.756,9');
    expect(formatoNumero(282)).toBe('282');
    expect(formatoNumero(0.125, 3)).toBe('0,125');
    expect(formatoNumero(1e21)).not.toMatch(/[eE]/);
  });

  it('un valor que no es número, raya', () => {
    expect(formatoNumero(Number.NaN)).toBe('—');
    expect(formatoNumero(Number.POSITIVE_INFINITY)).toBe('—');
  });
});

describe('trazos', () => {
  const x = escalaLineal(0, 20, 0, 200);
  const y = escalaLineal(0, 3, 300, 0);

  it('escalera: cada valor se mantiene hasta el siguiente punto', () => {
    expect(rutaEscalera([0, 10, 20], [1, 2, 3], x, y)).toBe('M0.00,200.00H100.00V100.00H200.00V0.00');
  });

  it('escalera hacia atrás («pre»): sube antes de avanzar', () => {
    expect(rutaEscalera([0, 10, 20], [1, 2, 3], x, y, 'pre'))
      .toBe('M0.00,200.00V100.00H100.00V0.00H200.00');
  });

  it('escalera centrada: cambia a mitad de camino entre un punto y otro', () => {
    expect(rutaEscaleraCentrada([0, 10, 20], [1, 2, 3], x, y))
      .toBe('M0.00,200.00H50.00V100.00H100.00H150.00V0.00H200.00');
  });

  it('polilínea por los puntos', () => {
    expect(rutaPoligonal([0, 10], [1, 2], x, y)).toBe('M0.00,200.00L100.00,100.00');
  });

  it('sin puntos, trazo vacío', () => {
    expect(rutaEscalera([], [], x, y)).toBe('');
    expect(rutaEscaleraCentrada([], [], x, y)).toBe('');
    expect(rutaPoligonal([], [], x, y)).toBe('');
  });

  it('con listas de distinta longitud, hasta la más corta', () => {
    expect(rutaPoligonal([0, 10, 20], [1, 2], x, y)).toBe('M0.00,200.00L100.00,100.00');
  });
});

describe('rangoDe — extensión común de varias series', () => {
  it('el mínimo y el máximo de todas', () => {
    expect(rangoDe([[3, 5], [1, 7]])).toEqual([1, 7]);
  });

  it('sin valores, null', () => {
    expect(rangoDe([])).toBeNull();
    expect(rangoDe([[], []])).toBeNull();
  });

  it('salta los valores que no son números', () => {
    expect(rangoDe([[Number.NaN, 4], [Number.POSITIVE_INFINITY, 9]])).toEqual([4, 9]);
  });
});
