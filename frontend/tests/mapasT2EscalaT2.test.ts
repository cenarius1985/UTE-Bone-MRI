/**
 * Escala de color T2* de los mapas: qué números lleva la barra y que no se
 * pisen unos con otros —el defecto que había: cifras estiradas debajo de un
 * mapa, o encogidas hasta no leerse con tres en una fila—.
 *
 * LO QUE AQUÍ SE PROTEGE
 * ----------------------
 * · Los dos extremos —el rango con que se pintó el mapa— van siempre.
 * · Los números de en medio son valores redondos, y nunca se pisan: si no
 *   caben en el ancho de la barra, sobra el del medio, nunca un extremo.
 * · Con más ancho no salen menos números que con menos.
 * · Una barra tan estrecha que ni los extremos caben juntos se avisa
 *   (`extremosSePisen`): el de la derecha baja a una segunda fila.
 * · Los números van en ms a partir de 1000 µs, como en el resto del módulo.
 */

import { describe, expect, it } from 'vitest';

import {
  ANCHO_SUPUESTO_PX, MAX_MARCAS, TEXTO_ESCALA_PX, anchoDeEtiqueta, cajaDeMarca, elegirTicks,
  extremosSePisen, fmtUsTick, type MarcaDeEscala,
} from 'components/admin/mapas-t2/escalaT2';
import { pasoDe } from 'components/admin/mapas-t2/graficasDistribucion';

// Rango real: el del mapa de la sesión 2026-07-20/073544_TIBIA-20000611162950
// (percentiles 5–95 con que se pintó).
const JULIO: [number, number] = [4252.638916015625, 32487.810546875];

/** Anchuras reales de la barra: debajo de un mapa, y de tres mapas en una fila. */
const ANCHOS = [120, 200, 330, 518, 700, 1200];

function extremosSon(ticks: MarcaDeEscala[], min: number, max: number) {
  expect(ticks[0]).toMatchObject({ valor: min, posicion: 0, ancla: 'izq' });
  expect(ticks[ticks.length - 1]).toMatchObject({ valor: max, posicion: 1, ancla: 'der' });
}

/** Ningún número empieza antes de que termine el anterior. */
function noSePisan(ticks: MarcaDeEscala[], ancho: number) {
  const cajas = ticks.map((t) => cajaDeMarca(t, ancho));
  for (let i = 1; i < cajas.length; i++) {
    expect(cajas[i][0]).toBeGreaterThanOrEqual(cajas[i - 1][1]);
  }
}

describe('elegirTicks — extremos y número de cifras', () => {
  it('lleva siempre los dos extremos, el del rango con que se pintó el mapa', () => {
    for (const ancho of ANCHOS) {
      extremosSon(elegirTicks(JULIO[0], JULIO[1], ancho), JULIO[0], JULIO[1]);
    }
  });

  it('no pasa de seis cifras, extremos incluidos', () => {
    for (const ancho of ANCHOS) {
      expect(elegirTicks(JULIO[0], JULIO[1], ancho).length).toBeLessThanOrEqual(MAX_MARCAS);
    }
  });

  it('respeta el máximo que se le diga', () => {
    for (const maxMarcas of [2, 3, 4, 5]) {
      const ticks = elegirTicks(0, 120000, 900, maxMarcas);
      expect(ticks.length).toBeLessThanOrEqual(maxMarcas);
      extremosSon(ticks, 0, 120000);
    }
  });

  it('con más ancho no salen menos números que con menos', () => {
    let anterior = 0;
    for (const ancho of ANCHOS) {
      const n = elegirTicks(JULIO[0], JULIO[1], ancho).length;
      expect(n).toBeGreaterThanOrEqual(anterior);
      anterior = n;
    }
  });

  it('debajo de un mapa (518 px) lee el rango y dos marcas redondas en medio', () => {
    const ticks = elegirTicks(JULIO[0], JULIO[1], 518);
    expect(ticks.map((t) => fmtUsTick(t.valor))).toEqual(['4.3 ms', '10 ms', '20 ms', '32 ms']);
    noSePisan(ticks, 518);
  });

  it('con sitio para todas, la marca de 30 ms cabe junto al extremo', () => {
    const ticks = elegirTicks(JULIO[0], JULIO[1], 1200);
    expect(ticks.map((t) => fmtUsTick(t.valor))).toEqual(['4.3 ms', '10 ms', '20 ms', '30 ms', '32 ms']);
    noSePisan(ticks, 1200);
  });
});

describe('elegirTicks — las marcas de en medio', () => {
  it('van a paso de un número redondo (1, 2, 2.5, 5 × 10ⁿ), ordenadas y entre los extremos', () => {
    for (const [min, max] of [JULIO, [0, 100000], [0, 60], [800, 12000], [15, 95], [1000, 1000000]]) {
      for (const ancho of ANCHOS) {
        const ticks = elegirTicks(min, max, ancho);
        extremosSon(ticks, min, max);
        noSePisan(ticks, ancho);
        const interiores = ticks.slice(1, -1);
        interiores.forEach((t) => {
          expect(t.valor).toBeGreaterThan(min);
          expect(t.valor).toBeLessThan(max);
          expect(t.ancla).toBe('centro');
        });
        for (let i = 1; i < ticks.length; i++) {
          expect(ticks[i].posicion).toBeGreaterThan(ticks[i - 1].posicion);
        }
        // Con dos o más: mismas separaciones, y ese paso es un número redondo
        // del que cada marca es múltiplo (10 ms · 20 ms · 30 ms).
        if (interiores.length >= 2) {
          const paso = interiores[1].valor - interiores[0].valor;
          expect(pasoDe(paso)).toBeCloseTo(paso, 9);
          interiores.forEach((t, i) => {
            if (i > 0) expect(t.valor - interiores[i - 1].valor).toBeCloseTo(paso, 9);
            expect(Math.round(t.valor / paso) * paso).toBeCloseTo(t.valor, 9);
          });
        }
      }
    }
  });

  it('en una barra estrecha (tres mapas en una fila) no se amontonan', () => {
    for (const ancho of [120, 200, 330]) {
      const ticks = elegirTicks(JULIO[0], JULIO[1], ancho);
      extremosSon(ticks, JULIO[0], JULIO[1]);
      noSePisan(ticks, ancho);
    }
  });

  it('rango degenerado (mínimo == máximo): sólo los extremos', () => {
    const ticks = elegirTicks(10000, 10000, 518);
    expect(ticks.map((t) => t.valor)).toEqual([10000, 10000]);
  });

  it('sin ancho medido todavía, supone el ancho por defecto', () => {
    expect(elegirTicks(0, 100, 0)).toEqual(elegirTicks(0, 100, ANCHO_SUPUESTO_PX));
    expect(elegirTicks(0, 100, Number.NaN)).toEqual(elegirTicks(0, 100, ANCHO_SUPUESTO_PX));
  });
});

describe('extremosSePisen — barra tan estrecha que ni los extremos caben juntos', () => {
  it('en una barra normal, no', () => {
    for (const ancho of ANCHOS) expect(extremosSePisen(JULIO[0], JULIO[1], ancho)).toBe(false);
  });

  it('en una de 40 px, sí', () => {
    expect(extremosSePisen(JULIO[0], JULIO[1], 40)).toBe(true);
  });

  it('coincide con lo que decide elegirTicks: los extremos se pisaban', () => {
    const ancho = 60;
    const [izq, der] = [cajaDeMarca(elegirTicks(0, 100, ancho)[0], ancho), cajaDeMarca(elegirTicks(0, 100, ancho)[1], ancho)];
    expect(extremosSePisen(0, 100, ancho)).toBe(der[0] < izq[1] + 6);
  });
});

describe('fmtUsTick — cómo se escriben las cifras', () => {
  it('microsegundos por debajo de 1000, milisegundos desde ahí', () => {
    expect(fmtUsTick(425)).toBe('425 µs');
    expect(fmtUsTick(999)).toBe('999 µs');
    expect(fmtUsTick(1500)).toBe('1.5 ms');
    expect(fmtUsTick(10000)).toBe('10 ms');
    expect(fmtUsTick(32487.8)).toBe('32 ms');
  });

  it('el ancho de un número sale de sus letras (letra monoespaciada)', () => {
    expect(anchoDeEtiqueta('10 ms')).toBe(5 * TEXTO_ESCALA_PX * 0.6 + 2);
    expect(anchoDeEtiqueta('100 ms')).toBeGreaterThan(anchoDeEtiqueta('99 ms'));
  });
});
