/**
 * Qué se lee de cada pool de un análisis y de dónde salió su T2* de médula.
 *
 * POR QUÉ ESTO MERECE TESTS
 * -------------------------
 * `T2* de médula = 21,912 ms` es una medida del bi-componente de la ROI de
 * médula cuando el ajuste la congeló en esa ancla, un valor declarado a mano
 * cuando el ancla es fija, o un número sin respaldo cuando el pool no tiene
 * señal. El reporte web decía «ajustado libre (P7)» en un T2* que no se había
 * ajustado, y no sabía si un pool estaba podado, vacío o en el límite.
 *
 * Los casos son análisis reales de la base del 2026-12-10, uno por modo de
 * médula.
 */

import { describe, expect, it } from 'vitest';

import {
  filasAncla,
  lecturaDePool,
  lecturaMedula,
  notaBmCongelado,
  t2BmCongelado,
  topesDelPool,
} from 'components/admin/reporte-t2/lecturaPools';
import type { ModelMetric, T2StarResults } from 'types/tricomponent.types';

const metrica = (
  name: string,
  t2_us: number | null,
  fraccion_pct: number | null,
  extra: Partial<ModelMetric> = {},
): ModelMetric => ({
  name, t2_us, t2_std_us: null, fraccion_pct, r2: null, rmse: null, color: null, extra: {}, ...extra,
});

type Medula = Parameters<typeof lecturaMedula>[0];

/** Un análisis con sólo los campos que el reporte lee; el resto no se consulta. */
const resultados = (r: Partial<T2StarResults>): T2StarResults => r as unknown as T2StarResults;

// ── t2r_20261204_151708_dd0477 — recálculo en bandas libres con ancla declarada ──
// El documento anota origen `libre`, pero `t2_bm_congelado` es true y el ancla
// vale exactamente lo que se declaró en los priors (21 912,27 µs). BM podado.
const DD0477 = resultados({
  origen_t2_bm: 'libre',
  t2_bm_congelado: true,
  t2_bm_us: 21912.272727272724,
  t2_bm_ancla_us: 21912.272727272724,
  modelo_prior_medula: null,
  t2_medula_medido_us: null,
  priors_usados: { origen_t2_bm: 'fijo', t2_bm_fijo_us: 21912.272727272724 },
});
const DD0477_METRICS: ModelMetric[] = [
  metrica('3-Comp+CS LSQ — BM', 21912.272727272724, 0, { t2_congelado: true }),
  metrica('3-Comp+CS MLE — BM', 21912.272727272724, 0, { t2_congelado: true }),
];

// ── t2_20261006_224030_578cdb — original, híbrido: ancla medida y congelada ──
// Anterior a la marca `t2_bm_congelado` (null): el congelado SÓLO se ve en la
// métrica de médula del gráfico. El ancla del bi-comp (22 015,40 µs) es el T2*
// publicado, sin recorte.
const HIBRIDO = resultados({
  origen_t2_bm: 'libre',
  t2_bm_congelado: null,
  t2_bm_us: 22015.396710683744,
  t2_bm_ancla_us: 22015.396710683744,
  modelo_prior_medula: 'bi-comp',
  t2_medula_medido_us: 22015.396710683744,
  priors_usados: { origen_t2_bm: 'roi_medula', congelar_ancla_medida: true },
});
const HIBRIDO_METRICS: ModelMetric[] = [
  metrica('3-Comp+CS LSQ — BM', 22015.396710683744, 63.84700362039379, { t2_congelado: true }),
  metrica('3-Comp+CS MLE — BM', 22015.396710683744, 87.60403481053274, { t2_congelado: true }),
];

describe('¿el T2* de médula quedó congelado?', () => {
  it('sí por la marca del documento', () => {
    expect(t2BmCongelado(DD0477, [])).toBe(true);
  });

  it('sí por la métrica del gráfico cuando el documento no tiene la marca', () => {
    // 248 análisis de la base son así: sin esta fuente leían «ajustado libre».
    expect(t2BmCongelado(HIBRIDO, HIBRIDO_METRICS)).toBe(true);
  });

  it('sí por origen fijo: el ancla declarada siempre se congela', () => {
    // t2_20260724_160625_f3c267, anterior a ambas marcas.
    expect(t2BmCongelado(resultados({ origen_t2_bm: 'fijo', t2_bm_us: 50000, t2_bm_ancla_us: 50000 }), null))
      .toBe(true);
  });

  it('no cuando el pool se ajustó', () => {
    const libre = resultados({ origen_t2_bm: 'libre', t2_bm_congelado: false, t2_bm_us: 15300 });
    expect(t2BmCongelado(libre, [metrica('3-Comp+CS MLE — BM', 15300, 12)])).toBe(false);
    // Y sin ningún dato tampoco se afirma:
    expect(t2BmCongelado(resultados({ t2_bm_us: null }), null)).toBe(false);
  });

  it('la métrica de OTRO valor no sirve: se mira la del T2* publicado', () => {
    // La métrica dice congelado en 21 912,27 µs, pero el análisis publica 15 300.
    expect(t2BmCongelado(
      resultados({ origen_t2_bm: 'libre', t2_bm_us: 15300 }), DD0477_METRICS)).toBe(false);
  });
});

describe('de dónde salió el T2* de médula', () => {
  it('ancla declarada, congelada — aunque el documento diga «libre»', () => {
    const r = lecturaMedula(DD0477, DD0477_METRICS);
    expect(r.congelado).toBe(true);
    expect(r.origen).toBe('congelado en el ancla fija declarada antes de ajustar — no se ajustó');
    expect(r.medida).toBe(false);
  });

  it('ancla medida en la ROI del sujeto, congelada (híbrido)', () => {
    const r = lecturaMedula(HIBRIDO, HIBRIDO_METRICS);
    expect(r.origen).toBe('congelado en el ancla medida en la ROI de médula del propio sujeto — no se ajustó');
    expect(r.medida).toBe(true);
  });

  // t2_20260830_163949_adfd63: el ancla se midió en la ROI, salió fuera del
  // rango fisiológico y el recorte la congela. El documento anota «fijo».
  it('el ancla medida y recortada sigue siendo medida aunque el documento anote «fijo»', () => {
    const r = lecturaMedula(resultados({
      origen_t2_bm: 'fijo', t2_bm_congelado: true, t2_bm_us: 30000, t2_bm_ancla_us: 30000,
      modelo_prior_medula: 'bi-comp', t2_medula_medido_us: 16957.4,
      priors_usados: { origen_t2_bm: 'roi_medula', congelar_ancla_medida: true },
    }), null);
    expect(r.origen).toBe('congelado en el ancla medida en la ROI de médula del propio sujeto — no se ajustó');
    expect(r.medida).toBe(true);
  });

  it('congelado sin origen registrado: no se le atribuye ni al que midió ni al que declaró', () => {
    const r = lecturaMedula(resultados({ t2_bm_us: 50000, t2_bm_congelado: true }), null);
    expect(r.origen).toBe('congelado en el ancla — no se ajustó');
    expect(r.medida).toBeNull();
  });

  it('ajustado alrededor del valor medido, con su ventana', () => {
    const r = lecturaMedula(resultados({
      origen_t2_bm: 'roi_medula', t2_bm_congelado: false, t2_bm_us: 18000,
      priors_usados: { origen_t2_bm: 'roi_medula', ventana_prior_relativa: 0.5 },
    }), []);
    expect(r.congelado).toBe(false);
    expect(r.origen).toBe('ajustado alrededor del valor medido en la ROI de médula del propio sujeto (ventana ± 50 %)');
  });

  it('ajustado libre, sin ancla', () => {
    expect(lecturaMedula(resultados({ origen_t2_bm: 'libre', t2_bm_congelado: false, t2_bm_us: 9000 }), []).origen)
      .toBe('ajustado libre, sin ancla');
  });

  it('sin origen registrado no se inventa uno', () => {
    const r = lecturaMedula(resultados({ t2_bm_us: 9000 }), null);
    expect(r.origen).toBe('sin origen registrado');
    expect(r.congelado).toBe(false);
    expect(r.medida).toBeNull();
  });
});

describe('la nota de la tarjeta BM del gráfico', () => {
  const cierre = ' — sin señal en esta ROI (fracción < 0,5 %).';
  const medida = `Congelado en el ancla (bi-comp de la ROI de médula)${cierre}`;
  const declarada = `Congelado en el ancla fija declarada antes de ajustar${cierre}`;

  // La tarjeta decía siempre «bi-comp de la ROI de médula», también en los 404
  // análisis de la base ajustados con un ancla declarada a mano.
  it('ancla declarada: lo dice, en vez de «bi-comp de la ROI de médula»', () => {
    expect(notaBmCongelado(DD0477, DD0477_METRICS)).toBe(declarada);
    expect(notaBmCongelado(DD0477, DD0477_METRICS)).not.toContain('bi-comp');
  });

  it('ancla medida: el texto de siempre', () => {
    expect(notaBmCongelado(HIBRIDO, HIBRIDO_METRICS)).toBe(medida);
  });

  it('ancla declarada en un análisis anterior a todas las marcas', () => {
    // t2_20260724_160625_f3c267: sólo `origen_t2_bm = 'fijo'`.
    expect(notaBmCongelado(resultados({ origen_t2_bm: 'fijo', t2_bm_us: 50000, t2_bm_ancla_us: 50000 }), null))
      .toBe(declarada);
  });

  it('congelado sin origen registrado: «el ancla», sin afirmar de dónde salió', () => {
    expect(notaBmCongelado(resultados({ t2_bm_us: 50000, t2_bm_congelado: true }), null))
      .toBe(`Congelado en el ancla${cierre}`);
  });

  it('con el pool ajustado no hay nota: el gráfico vuelve a su texto de siempre', () => {
    expect(notaBmCongelado(resultados({ origen_t2_bm: 'libre', t2_bm_congelado: false, t2_bm_us: 9000 }), []))
      .toBe('');
    // Ni sin results (un análisis con gráfico y sin resultados guardados).
    expect(notaBmCongelado(null, DD0477_METRICS)).toBe('');
  });
});

describe('las filas del ancla', () => {
  it('congelada y medida: el valor del ancla y cómo salió la medida', () => {
    // t2r_20260830_163949_adfd63: el bi-comp midió 16,96 ms, quedó fuera del
    // rango fisiológico [30, 120] ms y el ancla se recortó a 30 ms.
    const filas = filasAncla(resultados({
      origen_t2_bm: 'fijo', t2_bm_congelado: null, t2_bm_us: 30000, t2_bm_ancla_us: 30000,
      modelo_prior_medula: 'bi-comp', t2_medula_medido_us: 16957.40717907512,
      r2_prior_medula: 0.9899351955917821, t2_w_medula_us: 34057.213720544285,
      fraccion_grasa_medula: 70.49178877861654,
      aviso_prior_medula: 'medido fuera del rango fisiológico — recortado',
      priors_usados: { origen_t2_bm: 'roi_medula', congelar_ancla_medida: true },
    }), [
      // En este análisis la métrica de médula NO trae `t2_congelado`: el
      // congelado se sabe por el origen `fijo`.
      metrica('3-Comp+CS MLE — BM', 30000.0, 27.072707922367723),
    ]);
    expect(filas).toEqual([
      ['Origen del T2* de médula', 'congelado en el ancla medida en la ROI de médula del propio sujeto — no se ajustó'],
      ['Ancla de T2* de médula', '30.00 ms — congelada: no se ajustó (5 parámetros libres)'],
      ['Ancla medida — modelo', 'bi-componente: agua de médula + grasa con desplazamiento químico'],
      ['Ancla medida — T2* de médula (pool lento), antes del recorte fisiológico', '16.96 ms'],
      ['Ancla medida — R² del ajuste de la ROI de médula', '0.9899'],
      ['Ancla medida — T2* del agua de médula (pool rápido)', '34.06 ms'],
      ['Ancla medida — fracción de la señal lenta en la ROI', '70.5 %'],
      ['Ancla medida — aviso', '⚠ medido fuera del rango fisiológico — recortado'],
    ]);
  });

  it('congelada y declarada: origen y valor, sin filas de una medida que no hubo', () => {
    expect(filasAncla(DD0477, DD0477_METRICS)).toEqual([
      ['Origen del T2* de médula', 'congelado en el ancla fija declarada antes de ajustar — no se ajustó'],
      ['Ancla de T2* de médula', '21.91 ms — congelada: no se ajustó (5 parámetros libres)'],
    ]);
  });

  it('el ancla la sirve el documento o, si no, el prior con el que se ajustó', () => {
    const sinAnclaEnDoc = resultados({ ...DD0477, t2_bm_ancla_us: null });
    expect(filasAncla(sinAnclaEnDoc, [])[1][1]).toContain('21.91 ms');
  });

  it('sin congelar no hay fila de ancla', () => {
    const filas = filasAncla(resultados({
      origen_t2_bm: 'roi_medula', t2_bm_congelado: false, t2_bm_us: 18000, t2_bm_ancla_us: 17000,
    }), []);
    expect(filas).toHaveLength(1);
    expect(filas[0][0]).toBe('Origen del T2* de médula');
  });

  it('la fracción de grasa viaja en %: un 0,8 % no se convierte en 80 %', () => {
    const filas = filasAncla(resultados({
      origen_t2_bm: 'fijo', t2_bm_us: 30000, modelo_prior_medula: 'bi-comp',
      t2_medula_medido_us: 22000, fraccion_grasa_medula: 0.809,
    }), []);
    expect(filas.find(([k]) => k.startsWith('Ancla medida — fracción'))?.[1]).toBe('0.8 %');
  });
});

describe('qué se lee de cada pool', () => {
  it('podado y congelado a la vez: las dos cosas, cada una en su sitio', () => {
    // dd0477: la médula no se ajustó (congelada) y su fracción la fijó la poda.
    const r = lecturaDePool({
      pool: 'BM', fraccionPct: 0, podados: ['BM'], congelado: true,
      topes: ['f_pw@max(1)'], t2Us: 21912.272727272724, stdUs: null,
    });
    expect(r.marcas).toEqual([
      'podado: la fracción quedó fijada en 0 por parsimonia',
      'congelado: fijado en el ancla, sin ajuste',
      'en el límite: f_pw en el máximo (1)',
    ]);
    expect(r.texto).toBe(r.marcas.join(' · '));
  });

  it('podado reemplaza a vacío: la poda es una decisión, no un pool que salió en cero', () => {
    const r = lecturaDePool({ pool: 'BW', fraccionPct: 0, podados: ['BW'], topes: ['f_bw@min(0)'] });
    expect(r.marcas).toEqual([
      'podado: la fracción quedó fijada en 0 por parsimonia',
      'en el límite: f_bw en el mínimo (0)',
    ]);
  });

  it('vacío sin poda: menos de 0,5 % de la señal', () => {
    // t2r_20261204_151205_36adb9: agua ligada en 0,00007 %, y la poda fue de otro pool.
    expect(lecturaDePool({ pool: 'BW', fraccionPct: 7.293016399463296e-07, podados: ['BM'] }).marcas)
      .toEqual(['vacío: menos de 0.5 % de la señal; su T2* no es medible']);
  });

  it('0,81 % no es un pool vacío: el umbral es 0,5 %', () => {
    // t2_20260917_123957_5e4522 tiene 0,81 % de médula, sin poda.
    expect(lecturaDePool({ pool: 'BM', fraccionPct: 0.809, podados: [] }).marcas).toEqual([]);
  });

  it('el agua de poro con f_pw = 1 está en su borde: se quedó con toda el agua', () => {
    // dd0477: agua de poro al 58,65 %. `f_pw@max(1)` dice que la médula no
    // tuvo señal y que el poro se llevó toda el agua restante — es un borde
    // suyo también, y es donde mira quien lee «no fiable: f_pw@max(1)».
    expect(lecturaDePool({
      pool: 'PW', fraccionPct: 58.65, podados: ['BM'], topes: ['f_pw@max(1)'],
      t2Us: 15374.617655064068, stdUs: 6242.74,
    }).marcas).toEqual(['en el límite: f_pw en el máximo (1)']);
    // Pero las marcas de OTROS pools no se le cuelgan:
    expect(topesDelPool('PW', ['f_bw@min(0)', 'T2_bm@max(45000)'])).toEqual([]);
    expect(topesDelPool('BM', ['f_pw@max(1)']).map((t) => t.raw)).toEqual(['f_pw@max(1)']);
  });

  it('un pool sin marcas no lleva ninguna', () => {
    const r = lecturaDePool({ pool: 'PW', fraccionPct: 58.65, podados: ['BM'], topes: ['f_bw@min(0)'] });
    expect(r.marcas).toEqual([]);
    expect(r.texto).toBe('');
  });

  it('±1σ mayor que T2*: el ajuste no lo restringe', () => {
    // dd0477, agua ligada por máxima verosimilitud: 2,104 ± 2,677 ms — la
    // incertidumbre es mayor que el valor. El agua de poro (15,375 ± 14,724) no.
    expect(lecturaDePool({ pool: 'BW', fraccionPct: 41.35, t2Us: 2104.2553033080158, stdUs: 2676.643370160195 }).marcas)
      .toEqual(['±1σ > T2*: el ajuste no lo restringe']);
    expect(lecturaDePool({ pool: 'PW', fraccionPct: 58.65, t2Us: 15374.617655064068, stdUs: 14723.897258325615 }).marcas)
      .toEqual([]);
  });

  it('fracción en los dos bordes: el pool queda «sin determinar», no dos veces «en el límite»', () => {
    // t2r_20261204_151455_17553f: f_bw tocó los dos bordes (los dos ajustes no
    // coinciden) y el valor publicado de agua ligada es 1,5 %.
    const topes = ['f_bw@min(0)', 'f_bw@max(1)', 'f_pw@max(1)'];
    expect(lecturaDePool({ pool: 'BW', fraccionPct: 1.50894303497976, podados: ['BM'], topes }).marcas)
      .toEqual(['sin determinar: f_bw en los dos bordes (0 y 1) — los dos ajustes no coinciden']);
    // El desacuerdo es sobre el agua ligada; la médula conserva su propia lectura.
    expect(lecturaDePool({ pool: 'BM', fraccionPct: 0, podados: ['BM'], congelado: true, topes }).marcas).toEqual([
      'podado: la fracción quedó fijada en 0 por parsimonia',
      'congelado: fijado en el ancla, sin ajuste',
      'en el límite: f_bw en el máximo (1), f_pw en el máximo (1)',
    ]);
  });

  it('`topesDelPool` recorre la lista completa: las dos marcas de un parámetro cuentan', () => {
    const topes = ['f_bw@min(0)', 'f_bw@max(1)', 'f_pw@max(1)'];
    // `f_pw@max(1)` es de la médula (y del poro, en su borde), no del agua ligada.
    expect(topesDelPool('BW', topes).map((t) => t.raw)).toEqual(['f_bw@min(0)', 'f_bw@max(1)']);
    expect(topesDelPool('PW', topes).map((t) => t.raw)).toEqual(['f_bw@max(1)', 'f_pw@max(1)']);
    expect(topesDelPool('BM', topes).map((t) => t.raw)).toEqual(['f_bw@max(1)', 'f_pw@max(1)']);
  });

  it('sin fracción guardada no se afirma que esté vacío', () => {
    expect(lecturaDePool({ pool: 'BW', fraccionPct: null }).marcas).toEqual([]);
    expect(lecturaDePool({ pool: 'BW' }).marcas).toEqual([]);
    expect(lecturaDePool({ pool: 'BW', fraccionPct: NaN }).marcas).toEqual([]);
  });
});
