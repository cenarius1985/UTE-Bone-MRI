/**
 * Qué dice cada marca de límite (`params_en_tope`) — y de qué pool es.
 *
 * POR QUÉ ESTO MERECE TESTS
 * -------------------------
 * Las fracciones del ajuste se reparten la señal por partes (ver
 * `poolsDelTope`), así que `f_pw` en el máximo NO habla del agua de poro:
 * dice que la médula quedó sin señal. Leerla por el pool del nombre atribuía
 * la marca al pool equivocado en 1 881 de las 6 257 marcas de la base —y era
 * la marca más común de todas. Los casos de aquí son análisis reales.
 */

import { describe, expect, it } from 'vitest';

import {
  fraccionesSinDeterminar,
  indexarTopes,
  lecturaFraccionSinDeterminar,
  lecturaTope,
  leerTopes,
  parsearTopes,
  poolsDelTope,
  poolDeParam,
  textoTope,
  type TopeInfo,
} from 'components/admin/tricomponent/topes';

/** La marca tal como la escribe el núcleo: `f_pw@max(1)`. */
const marca = (raw: string): TopeInfo => {
  const t = indexarTopes([raw]).get(raw.split('@')[0]);
  if (!t) throw new Error(`formato desconocido: ${raw}`);
  return t;
};

describe('de qué pool es una marca de límite', () => {
  it('las de T2* y amplitud son del pool que nombran', () => {
    expect(poolsDelTope(marca('T2_bw@max(1500)'))).toEqual(['BW']);
    expect(poolsDelTope(marca('T2_pw@min(15000)'))).toEqual(['PW']);
    expect(poolsDelTope(marca('T2_bm@min(6872.4)'))).toEqual(['BM']);
    expect(poolsDelTope(marca('S_bm@min(0)'))).toEqual(['BM']);
  });

  it('f_bw = 0 y f_pw = 0: ese pool no aporta señal', () => {
    expect(poolsDelTope(marca('f_bw@min(0)'))).toEqual(['BW']);
    expect(poolsDelTope(marca('f_pw@min(0)'))).toEqual(['PW']);
  });

  it('f_pw = 1: la MÉDULA se queda sin señal, y el agua de poro en su borde superior', () => {
    // f_pw reparte el agua RESTANTE (lo que no es agua ligada) entre poro y
    // médula: en 1, todo va al poro y a la médula no le queda nada. Es la marca
    // que deja la poda del pool BM. El poro quedó con toda su parte: es un
    // borde suyo también.
    expect(poolsDelTope(marca('f_pw@max(1)'))).toEqual(['PW', 'BM']);
    // Y por eso NO se le puede atribuir SÓLO al pool PW:
    expect(poolDeParam('f_pw')).toBe('PW');
  });

  it('f_bw = 1: el agua ligada se queda con toda la señal', () => {
    expect(poolsDelTope(marca('f_bw@max(1)'))).toEqual(['BW', 'PW', 'BM']);
  });

  it('S_0 y una entrada sin formato no son de ningún pool', () => {
    expect(poolsDelTope(marca('S_0@min(0)'))).toEqual([]);
    expect(poolsDelTope(indexarTopes(['formato nuevo']).get('formato nuevo')!)).toEqual([]);
    expect(poolDeParam('S_0')).toBeNull();
  });
});

describe('el límite dicho corto, con su unidad', () => {
  it('los T2* llevan µs; las fracciones y amplitudes no llevan unidad', () => {
    expect(textoTope(marca('T2_bw@min(1500)'))).toBe('T2_bw en el mínimo (1500 µs)');
    expect(textoTope(marca('f_pw@max(1)'))).toBe('f_pw en el máximo (1)');
    expect(textoTope(marca('S_bm@min(0)'))).toBe('S_bm en el mínimo (0)');
  });

  it('sin límite legible no se inventa el número', () => {
    expect(textoTope(indexarTopes(['otro formato']).get('otro formato')!))
      .toBe('otro formato: en el límite del rango de búsqueda');
  });
});

describe('la lectura en palabras', () => {
  it('f_pw en el máximo (1) con BM podado: la poda dejó la médula en cero', () => {
    // t2r_20261204_151708_dd0477: «f_pw@max(1)», pool_podado ['BM'], 0 % de médula.
    const texto = lecturaTope(marca('f_pw@max(1)'), ['BM']);
    expect(texto).toContain('f_pw en el máximo (1)');
    expect(texto).toContain('el pool de médula (BM) quedó sin señal');
    expect(texto).toContain('poda por parsimonia');
    expect(texto).not.toContain('agua de poro (PW) quedó');
  });

  it('f_pw en el máximo (1) sin poda: el ajuste dejó el pool vacío', () => {
    // La mayoría de la base (1 615 análisis): menos de 0,5 % de médula sin
    // que hubiera poda.
    const texto = lecturaTope(marca('f_pw@max(1)'), []);
    expect(texto).toContain('el pool de médula (BM) quedó sin señal');
    expect(texto).toContain('el ajuste dejó ese pool vacío');
    expect(texto).not.toContain('poda');
  });

  it('f_bw en el mínimo (0): el agua ligada no aporta señal', () => {
    // t2r_20261204_151713_b9fb70: «f_bw@min(0)», pool_podado ['BW'], 0 % de BW.
    const texto = lecturaTope(marca('f_bw@min(0)'), ['BW']);
    expect(texto).toContain('el pool de agua ligada (BW) no aporta señal');
    expect(texto).toContain('poda por parsimonia');
    expect(texto).toContain('El T2* que se le asigna no describe nada');
  });

  it('f_pw en el mínimo (0): el agua de poro no aporta señal', () => {
    expect(lecturaTope(marca('f_pw@min(0)'), null))
      .toContain('el pool de agua de poro (PW) no aporta señal');
  });

  it('un T2* en el límite es el borde, no una medida', () => {
    const texto = lecturaTope(marca('T2_bw@max(1500)'), []);
    expect(texto).toBe('T2_bw en el máximo (1500 µs) — agua ligada (BW): es el límite fijado en el análisis, no una medida');
  });

  it('dice «en alguno de los ajustes»: las marcas se guardan unidas de los dos', () => {
    // En 24 de 1 080 marcas `f_bw@min(0)` la fracción publicada no es 0: el
    // borde lo tocó un ajuste y el valor salió del otro. No se puede afirmar
    // que EL valor publicado esté en cero.
    expect(lecturaTope(marca('f_bw@min(0)'), [])).toContain('en alguno de los ajustes');
    expect(lecturaTope(marca('f_pw@max(1)'), ['BM'])).toContain('en alguno de los ajustes');
  });
});

describe('una fracción marcada en los dos bordes', () => {
  // 25 análisis de la base (2026-12-10), p. ej. t2r_20261204_151455_17553f:
  // el ajuste por mínimos cuadrados dejó el agua ligada sin señal y el de
  // máxima verosimilitud se la dejó toda. El valor publicado: 1,5 %.
  const DOS_LADOS = ['f_bw@min(0)', 'f_bw@max(1)', 'f_pw@max(1)'];

  it('se detecta por nombre de parámetro', () => {
    expect(fraccionesSinDeterminar(DOS_LADOS)).toEqual(['f_bw']);
    expect(fraccionesSinDeterminar(['f_pw@max(1)'])).toEqual([]);
    expect(fraccionesSinDeterminar(['T2_bw@min(1500)', 'T2_bw@max(1500)'])).toEqual([]);
    expect(fraccionesSinDeterminar(null)).toEqual([]);
  });

  it('se lee UNA vez, como desacuerdo entre los dos ajustes', () => {
    const texto = leerTopes(DOS_LADOS, ['BM'])!;
    expect(texto).toContain('f_bw en los dos bordes (0 y 1): los dos ajustes del análisis no coinciden');
    expect(texto).toContain('la fracción de agua ligada no queda determinada por los datos');
    // Las dos marcas sueltas decían cosas opuestas: ninguna de las dos sale.
    expect(texto).not.toContain('f_bw en el mínimo (0)');
    expect(texto).not.toContain('f_bw en el máximo (1)');
    expect(texto!.split(' · ')).toHaveLength(2);
    // La de médula, que es de otro parámetro, sí:
    expect(texto).toContain('el pool de médula (BM) quedó sin señal');
  });

  it('`lecturaFraccionSinDeterminar` no dice nada de un parámetro de un solo borde', () => {
    expect(lecturaFraccionSinDeterminar('f_bw', ['f_bw@min(0)'])).toBe('');
    expect(lecturaFraccionSinDeterminar('f_pw', ['f_pw@min(0)', 'f_pw@max(1)'])).toContain('la fracción de agua de poro no queda determinada');
  });

  it('la lista completa conserva las dos; el índice por parámetro sólo la última', () => {
    expect(parsearTopes(DOS_LADOS)).toHaveLength(3);
    expect(indexarTopes(DOS_LADOS).get('f_bw')?.raw).toBe('f_bw@max(1)');
  });
});

describe('todas las marcas de un análisis', () => {
  it('las lee en el orden en que se guardaron', () => {
    const texto = leerTopes(['f_pw@max(1)', 'T2_bm@min(15000)'], ['BM']);
    expect(texto).toContain('el pool de médula (BM) quedó sin señal');
    expect(texto).toContain('T2_bm en el mínimo (15000 µs) — médula (BM): es el límite fijado en el análisis, no una medida');
    expect(texto!.indexOf('f_pw en el máximo')).toBeLessThan(texto!.indexOf('T2_bm en el mínimo'));
  });

  it('null sin marcas: no se inventa un aviso', () => {
    expect(leerTopes([])).toBeNull();
    expect(leerTopes(undefined)).toBeNull();
    expect(leerTopes(null)).toBeNull();
  });
});
