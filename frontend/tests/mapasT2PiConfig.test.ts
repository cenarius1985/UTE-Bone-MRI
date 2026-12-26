/**
 * Mapa PI dual-eco de mapas-t2: ecos, escala y qué se genera solo al abrir.
 *
 * LO QUE AQUÍ SE PROTEGE
 * ----------------------
 * · Los ecos se eligen de la rejilla DEFINIDA del recon (la del piloto, 16
 *   ecos) y por defecto son 30 µs → 12 200 µs. La última elección queda
 *   recordada y se re-ancla a la rejilla cuando el protocolo cambia.
 * · La escala por defecto es la natural del índice, 0–100 %; la automática
 *   (p5–p95) sólo si se pide, y esa elección también se recuerda.
 * · El PI SE VE SIN PULSAR NADA: al abrir, un mapa sin PI se genera con los
 *   ecos elegidos; uno con el PI pintado en otra escala se repinta con SUS
 *   propios ecos (los valores no cambian); uno hecho con otros ecos NO se
 *   toca — se muestra como está.
 * · El PI sale con el zoom en la máscara por defecto (caja cuadrada de la
 *   segmentación, 30 % de margen, agrandada sin interpolar). Un PI guardado
 *   sin ese zoom —los anteriores al encuadre no registran el dato— se
 *   regenera con sus propios ecos; con «imagen completa» elegido, al revés.
 */

import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import {
  ESCALA_PI_POR_DEFECTO, TE_LARGO_CANONICO_US, agruparCalculos, cargarEscala, cargarTes,
  encuadreDelPi, etiquetaEscalaPi, fmtTe, guardarEscala, guardarTes, hayQueGenerarPi, planDeApertura,
  tesDelPi, tesDistintosALosElegidos,
} from 'components/admin/mapas-t2/piConfig';
import type { PiOverlayResponse } from 'types/mapasT2.types';

// La rejilla real del sujeto de prueba (GET /t2-map/{id}/pi-info).
const REJILLA = [30, 50, 100, 200, 500, 600, 800, 1000, 2500, 4000, 8000, 10000, 12200, 16000, 20000, 25000];

// Node no trae localStorage: un Map en memoria, con la misma firma.
let almacen = new Map<string, string>();
beforeEach(() => {
  almacen = new Map();
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: {
      getItem: (k: string) => almacen.get(k) ?? null,
      setItem: (k: string, v: string) => { almacen.set(k, String(v)); },
    },
  });
});
afterEach(() => { delete (globalThis as { localStorage?: unknown }).localStorage; });

/** Un PI guardado, tal como lo devuelve pi_previo (sólo lo que leen estas funciones). */
function piGuardado(params: PiOverlayResponse['params']): PiOverlayResponse {
  return { params } as PiOverlayResponse;
}

const FIJO_30_12200 = piGuardado({ te_corto_us: 30, te_largo_us: 12200, escala: '0-100', encuadre: 'mascara' });
const AUTO_30_12200 = piGuardado({ te_corto_us: 30, te_largo_us: 12200, escala: 'auto', encuadre: 'mascara' });
const FIJO_100_16000 = piGuardado({ te_corto_us: 100, te_largo_us: 16000, escala: '0-100', encuadre: 'mascara' });


describe('piConfig — ecos por defecto y última elección', () => {
  it('por defecto: primer eco (30 µs) y el eco más cercano a 12 200 µs', () => {
    expect(TE_LARGO_CANONICO_US).toBe(12200);
    expect(cargarTes(REJILLA)).toEqual({ corto: 30, largo: 12200 });
  });

  it('si la rejilla no trae 12 200 µs exactos, toma el eco más cercano', () => {
    // Sin el en-fase: 10 000 (distancia 2 200) gana a 16 000 (distancia 3 800).
    expect(cargarTes(REJILLA.filter((t) => t !== 12200))).toEqual({ corto: 30, largo: 10000 });
  });

  it('recuerda la última elección y la re-ancla a la rejilla', () => {
    guardarTes({ corto: 200, largo: 16000 });
    expect(cargarTes(REJILLA)).toEqual({ corto: 200, largo: 16000 });
    // Otro protocolo, sin esos ecos: cae al eco definido más cercano de cada uno.
    expect(cargarTes([30, 100, 500, 1000, 8000, 12000, 25000])).toEqual({ corto: 100, largo: 12000 });
  });

  it('una elección que en la rejilla nueva queda invertida vuelve a los canónicos', () => {
    // 90 000 µs y 5 µs no existen: caen a 25 000 y a 30 — el largo debajo del corto.
    guardarTes({ corto: 90000, largo: 5 });
    expect(cargarTes(REJILLA)).toEqual({ corto: 30, largo: 12200 });
  });

  it('si los dos ecos quedan iguales, también vuelve a los canónicos', () => {
    guardarTes({ corto: 25000, largo: 24000 });
    expect(cargarTes(REJILLA)).toEqual({ corto: 30, largo: 12200 });
    // Con una rejilla de un solo eco no hay par posible: devuelve ese eco.
    expect(cargarTes([30])).toEqual({ corto: 30, largo: 30 });
  });

  it('lo guardado que no es un número positivo no se considera', () => {
    almacen.set('mapas-t2.pi.teCortoUs', 'abc');
    almacen.set('mapas-t2.pi.teLargoUs', '-5');
    expect(cargarTes(REJILLA)).toEqual({ corto: 30, largo: 12200 });
  });

  it('las etiquetas de los selects: µs abajo de 1000, ms con tres decimales', () => {
    expect(fmtTe(30)).toBe('30 µs');
    expect(fmtTe(999)).toBe('999 µs');
    expect(fmtTe(1000)).toMatch(/^1[.,]000\s?ms$/);
    expect(fmtTe(12200)).toMatch(/^12[.,]200\s?ms$/);
  });
});

describe('piConfig — escala del mapa', () => {
  it('por defecto es 0–100 %, la escala natural del índice', () => {
    expect(ESCALA_PI_POR_DEFECTO).toBe('0-100');
    expect(cargarEscala()).toBe('0-100');
  });

  it('recuerda la automática sólo si se pidió; cualquier otra cosa cae a 0–100 %', () => {
    guardarEscala('auto');
    expect(cargarEscala()).toBe('auto');
    almacen.set('mapas-t2.pi.escala', 'otra-cosa');
    expect(cargarEscala()).toBe('0-100');
  });

  it('la etiqueta dice con qué rango se pintó el mapa', () => {
    expect(etiquetaEscalaPi(piGuardado({ escala: '0-100', vmin_pi: 0, vmax_pi: 100 }))).toBe('0–100 %');
    expect(etiquetaEscalaPi(piGuardado({ escala: 'auto', vmin_pi: 12, vmax_pi: 48 }))).toBe('escala automática (p5–p95)');
    // Los anteriores al registro del dato siempre se pintaron p5–p95.
    expect(etiquetaEscalaPi(piGuardado({ vmin_pi: 12, vmax_pi: 48 }))).toBe('escala automática (p5–p95)');
    expect(etiquetaEscalaPi(piGuardado({ escala: 'manual', vmin_pi: 0, vmax_pi: 60 }))).toBe('rango 0–60 %');
  });
});

describe('piConfig — qué se genera solo al abrir', () => {
  const ini = { corto: 30, largo: 12200 };

  it('un mapa sin PI se genera con los ecos elegidos', () => {
    expect(hayQueGenerarPi(null, '0-100')).toBe(true);
    const plan = planDeApertura([{ id: 'a', previo: null }], ini, '0-100');
    expect(plan).toEqual([{ sel: { corto: 30, largo: 12200, escala: '0-100', encuadre: 'mascara' }, ids: ['a'] }]);
  });

  it('un PI pintado en otra escala se repinta con SUS ecos: los valores no cambian', () => {
    expect(hayQueGenerarPi(AUTO_30_12200, '0-100')).toBe(true);
    // Hecho con 100 → 16 000 y pintado en automática: se repinta 0–100 % con 100 → 16 000.
    const autoOtro = piGuardado({ te_corto_us: 100, te_largo_us: 16000, escala: 'auto', encuadre: 'mascara' });
    expect(planDeApertura([{ id: 'a', previo: autoOtro }], ini, '0-100'))
      .toEqual([{ sel: { corto: 100, largo: 16000, escala: '0-100', encuadre: 'mascara' }, ids: ['a'] }]);
  });

  it('un PI hecho con otros ecos, en la escala elegida, NO se toca', () => {
    expect(hayQueGenerarPi(FIJO_100_16000, '0-100')).toBe(false);
    expect(planDeApertura([{ id: 'a', previo: FIJO_100_16000 }], ini, '0-100')).toEqual([]);
  });

  it('los PI anteriores al registro de la escala cuentan como automática', () => {
    // Sin `escala` ni `encuadre` registrados: pintado p5–p95 y con la imagen
    // completa (así salían antes de los dos datos).
    const viejo = piGuardado({ te_corto_us: 30, te_largo_us: 12200, vmin_pi: 12, vmax_pi: 48 });
    expect(hayQueGenerarPi(viejo, 'auto', 'completa')).toBe(false);
    expect(hayQueGenerarPi(viejo, '0-100', 'completa')).toBe(true);
  });

  it('un mapa cuyo PI guardado no trae ecos se repinta con los elegidos', () => {
    const sinTes = piGuardado({ escala: 'auto', encuadre: 'mascara' });
    expect(planDeApertura([{ id: 'a', previo: sinTes }], ini, '0-100'))
      .toEqual([{ sel: { corto: 30, largo: 12200, escala: '0-100', encuadre: 'mascara' }, ids: ['a'] }]);
  });

  it('sesión típica: Total sin PI, Water pintado en automática y Fat ya en 0–100 %', () => {
    const plan = planDeApertura([
      { id: 'total', previo: null },
      { id: 'water', previo: AUTO_30_12200 },
      { id: 'fat', previo: FIJO_30_12200 },
    ], ini, '0-100');
    // Total y Water comparten cálculo (30 → 12 200); Fat no se vuelve a generar.
    expect(plan).toEqual([{ sel: { corto: 30, largo: 12200, escala: '0-100', encuadre: 'mascara' }, ids: ['total', 'water'] }]);
  });

  it('con la escala automática elegida, el pintado en 0–100 % es el que se repinta', () => {
    expect(planDeApertura([
      { id: 'water', previo: FIJO_30_12200 },
      { id: 'fat', previo: AUTO_30_12200 },
    ], ini, 'auto')).toEqual([{ sel: { corto: 30, largo: 12200, escala: 'auto', encuadre: 'mascara' }, ids: ['water'] }]);
  });

  it('un cálculo por cada combinación distinta de ecos', () => {
    expect(agruparCalculos([
      { id: 'a', tes: { corto: 30, largo: 12200 } },
      { id: 'b', tes: { corto: 100, largo: 16000 } },
      { id: 'c', tes: { corto: 30, largo: 12200 } },
    ], '0-100')).toEqual([
      { sel: { corto: 30, largo: 12200, escala: '0-100', encuadre: 'mascara' }, ids: ['a', 'c'] },
      { sel: { corto: 100, largo: 16000, escala: '0-100', encuadre: 'mascara' }, ids: ['b'] },
    ]);
    expect(agruparCalculos([], 'auto')).toEqual([]);
  });
});

describe('piConfig — encuadre de la imagen (zoom en la máscara)', () => {
  const ini = { corto: 30, largo: 12200 };
  // Un PI guardado sin el dato de encuadre: anterior al zoom, imagen completa.
  const sinEncuadre = piGuardado({ te_corto_us: 30, te_largo_us: 12200, escala: '0-100' });

  it('por defecto el PI se genera con el zoom en la máscara', () => {
    expect(planDeApertura([{ id: 'a', previo: null }], ini, '0-100'))
      .toEqual([{ sel: { corto: 30, largo: 12200, escala: '0-100', encuadre: 'mascara' }, ids: ['a'] }]);
  });

  it('un mapa anterior al zoom (sin el dato) cuenta como imagen completa y se regenera con SUS ecos', () => {
    expect(encuadreDelPi(sinEncuadre)).toBe('completa');
    expect(hayQueGenerarPi(sinEncuadre, '0-100')).toBe(true);
    const otro = piGuardado({ te_corto_us: 100, te_largo_us: 16000, escala: '0-100' });
    expect(planDeApertura([{ id: 'a', previo: otro }], ini, '0-100'))
      .toEqual([{ sel: { corto: 100, largo: 16000, escala: '0-100', encuadre: 'mascara' }, ids: ['a'] }]);
  });

  it('un valor de encuadre que no se reconoce también cuenta como imagen completa', () => {
    expect(encuadreDelPi(piGuardado({ escala: '0-100', encuadre: 'loquesea' as never }))).toBe('completa');
    expect(encuadreDelPi(piGuardado({ escala: '0-100', encuadre: null }))).toBe('completa');
  });

  it('con «imagen completa» elegido, el PI que tiene el zoom es el que se repinta', () => {
    expect(hayQueGenerarPi(FIJO_30_12200, '0-100', 'completa')).toBe(true);
    expect(hayQueGenerarPi(sinEncuadre, '0-100', 'completa')).toBe(false);
    expect(planDeApertura([
      { id: 'water', previo: FIJO_30_12200 },
      { id: 'fat', previo: sinEncuadre },
    ], ini, '0-100', 'completa'))
      .toEqual([{ sel: { corto: 30, largo: 12200, escala: '0-100', encuadre: 'completa' }, ids: ['water'] }]);
  });

  it('el encuadre viaja con cada cálculo', () => {
    expect(agruparCalculos(
      [{ id: 'a', tes: { corto: 30, largo: 12200 } }], '0-100', 'completa',
    )).toEqual([{ sel: { corto: 30, largo: 12200, escala: '0-100', encuadre: 'completa' }, ids: ['a'] }]);
    // Un PI que ya tiene el encuadre elegido, con la escala elegida: no se toca.
    expect(planDeApertura([{ id: 'a', previo: FIJO_30_12200 }], ini, '0-100', 'mascara')).toEqual([]);
  });
});

describe('piConfig — ecos del PI que se ve frente a los elegidos', () => {
  it('lee los ecos con los que se calculó un PI', () => {
    expect(tesDelPi(FIJO_100_16000)).toEqual({ corto: 100, largo: 16000 });
    expect(tesDelPi(piGuardado({ escala: '0-100', encuadre: 'mascara' }))).toBeNull();
  });

  it('avisa sólo cuando el PI que se ve usó otros ecos', () => {
    expect(tesDistintosALosElegidos(FIJO_30_12200, { corto: 30, largo: 12200 })).toBe(false);
    expect(tesDistintosALosElegidos(FIJO_100_16000, { corto: 30, largo: 12200 })).toBe(true);
    // Falta un eco en el PI guardado: no se puede afirmar que sean los mismos.
    expect(tesDistintosALosElegidos(piGuardado({ escala: '0-100', encuadre: 'mascara' }), { corto: 30, largo: 12200 })).toBe(true);
  });
});
