/**
 * Lógica pura del método PERPENDICULAR de grosor cortical (perpendicularData).
 *
 * Lo que defienden estos tests:
 *  - los parámetros que el panel acepta son EXACTAMENTE los que el backend
 *    acepta (mismos límites; enteros donde allá son enteros): nada que pase la
 *    UI puede dar un 422;
 *  - lo guardado en el navegador se sanea campo por campo (nunca rompe el panel);
 *  - el tamaño de píxel: manda el header del .dcm y, sin header (UTE), sale de
 *    FOV ÷ matriz — la decisión D4 del runbook;
 *  - la identidad del pedido (clavePedido) no depende del orden de las claves y
 *    cambia cuando cambia cualquiera de las entradas;
 *  - las series de los gráficos y el color por estado (los mismos del overlay).
 */

import { describe, expect, it } from 'vitest';

import {
  ESTADISTICAS, MUESTREOS, NORMALES, PARAM_POR_CLAVE, PERP_PARAMETROS, PERP_PARAMS_DEFAULT,
  SIN_USO_EN_REPLICA, STATUS_META,
  clavePedido, cargarParams, colorEstado, distanciaPerfil, espaciadoInicial, espaciadoTexto,
  espaciadoValido, estadoIngles, estadisticaIngles, filasParams, fmtMm, fovEntreMatriz,
  grosoresValidos, limitesRequest, normalizarRoi, numeroPerfil, origenEspaciado, parametroValido,
  paramsValidos, parseNumero, perfilIntensidad, puntosGrosor, sanitizarParams,
} from 'components/admin/segmentacion/perpendicularData';
import type { PerpendicularRequest } from 'types/segmentacion.types';
import { paramsCon, resultadoSintetico, SPACING } from './perpendicularFixture';

type Entradas = Omit<PerpendicularRequest, 'mask_id' | 'analysis_id' | 'sujeto_id' | 'detail_index'>;

function entradas(over: Partial<Entradas> = {}): Entradas {
  return {
    roi: { x0: 60, y0: 90, x1: 140, y1: 130 },
    seed: { x: 100, y: 100 },
    params: paramsCon(),
    ...over,
  };
}

describe('ficha de parámetros', () => {
  it('cubre cada parámetro numérico una sola vez, y son los del backend', () => {
    const clavesNumericas = Object.keys(PERP_PARAMS_DEFAULT).filter(
      (k) => !['statistic', 'sampling', 'normals'].includes(k),
    );
    const deLaFicha = PERP_PARAMETROS.map((p) => p.clave);
    expect([...deLaFicha].sort()).toEqual([...clavesNumericas].sort());
    expect(new Set(deLaFicha).size).toBe(deLaFicha.length);
    // thr, length_px, start_offset_px, step_px, min_mm, max_mm, n_smallest, window, resid_max_px, salto_max
    expect(PERP_PARAMETROS).toHaveLength(10);
  });

  it('sin límites invisibles: cada campo declara límites, paso y una ayuda que dice qué cambia', () => {
    PERP_PARAMETROS.forEach((p) => {
      expect(Number.isFinite(p.min)).toBe(true);
      expect(p.max === null || p.max > p.min).toBe(true);
      expect(p.step).toBeGreaterThan(0);
      expect(p.ayuda.length).toBeGreaterThan(40);
    });
  });

  it('los enteros del backend son enteros acá (n_smallest, window, salto_max)', () => {
    const enteros = PERP_PARAMETROS.filter((p) => p.entero).map((p) => p.clave);
    expect(enteros).toEqual(['n_smallest', 'window', 'salto_max']);
    expect(parametroValido('n_smallest', 10.5)).toBe(false);
    expect(parametroValido('window', 4.5)).toBe(false);
    expect(parametroValido('salto_max', 15.5)).toBe(false);
    expect(parametroValido('n_smallest', 10)).toBe(true);
    // los decimales sí aceptan decimales
    expect(parametroValido('step_px', 0.05)).toBe(true);
    expect(parametroValido('thr', 112.5)).toBe(true);
  });

  it('los límites son inclusivos y «sin tope» no tiene tope', () => {
    expect(parametroValido('thr', 0)).toBe(true);
    expect(parametroValido('thr', -1)).toBe(false);
    expect(parametroValido('thr', 1e9)).toBe(true);
    expect(parametroValido('length_px', 500)).toBe(true);
    expect(parametroValido('length_px', 501)).toBe(false);
    expect(parametroValido('step_px', 0.01)).toBe(true);
    expect(parametroValido('step_px', 0.009)).toBe(false);
    expect(parametroValido('step_px', 1)).toBe(true);
    expect(parametroValido('step_px', 1.01)).toBe(false);
    expect(parametroValido('start_offset_px', 50)).toBe(true);
    expect(parametroValido('start_offset_px', 51)).toBe(false);
    expect(parametroValido('window', 0)).toBe(false);
    expect(parametroValido('window', 50)).toBe(true);
    expect(parametroValido('window', 51)).toBe(false);
    expect(parametroValido('resid_max_px', 50)).toBe(true);
    expect(parametroValido('resid_max_px', 50.1)).toBe(false);
    expect(parametroValido('salto_max', 200)).toBe(true);
    expect(parametroValido('salto_max', 201)).toBe(false);
    expect(parametroValido('max_mm', 0.1)).toBe(true);
    expect(parametroValido('max_mm', 0.05)).toBe(false);
    expect(parametroValido('min_mm', 0)).toBe(true);
    expect(parametroValido('min_mm', -0.1)).toBe(false);
    expect(parametroValido('thr', NaN)).toBe(false);
    expect(parametroValido('thr', Infinity)).toBe(false);
  });
});

describe('paramsValidos: se puede enviar al backend', () => {
  it('los por defecto son válidos', () => {
    expect(paramsValidos(paramsCon())).toBe(true);
  });

  it('el rango de grosor debe crecer', () => {
    expect(paramsValidos(paramsCon({ min_mm: 7, max_mm: 7 }))).toBe(false);
    expect(paramsValidos(paramsCon({ min_mm: 8, max_mm: 7 }))).toBe(false);
    expect(paramsValidos(paramsCon({ min_mm: 2, max_mm: 6 }))).toBe(true);
  });

  it('un número fuera de límites o una opción desconocida lo invalida', () => {
    expect(paramsValidos(paramsCon({ thr: -1 }))).toBe(false);
    expect(paramsValidos(paramsCon({ n_smallest: 10.5 }))).toBe(false);
    expect(paramsValidos(paramsCon({ statistic: 'moda' as never }))).toBe(false);
    expect(paramsValidos(paramsCon({ sampling: 'lineal' as never }))).toBe(false);
    expect(paramsValidos(paramsCon({ normals: 'libre' as never }))).toBe(false);
  });

  it('las tres opciones conocidas pasan', () => {
    ESTADISTICAS.forEach((e) => expect(paramsValidos(paramsCon({ statistic: e.valor }))).toBe(true));
    MUESTREOS.forEach((m) => expect(paramsValidos(paramsCon({ sampling: m.valor }))).toBe(true));
    NORMALES.forEach((n) => expect(paramsValidos(paramsCon({ normals: n.valor }))).toBe(true));
    expect(ESTADISTICAS.map((e) => e.valor)).toEqual(['mean_all', 'n_smallest', 'median']);
    expect(MUESTREOS.map((m) => m.valor)).toEqual(['subpixel', 'replica']);
    expect(NORMALES.map((n) => n.valor)).toEqual(['local', 'global']);
  });
});

describe('sanitizarParams / cargarParams: lo guardado en el navegador', () => {
  it('algo que no es un objeto cae a los por defecto (copia nueva)', () => {
    [null, undefined, 'x', 42, [], ''].forEach((bruto) => {
      expect(sanitizarParams(bruto)).toEqual(PERP_PARAMS_DEFAULT);
    });
    expect(sanitizarParams(null)).not.toBe(PERP_PARAMS_DEFAULT);
  });

  it('lo que sirve se conserva tal cual', () => {
    const p = sanitizarParams(paramsCon({ thr: 150, statistic: 'median', sampling: 'replica', normals: 'global', window: 6 }));
    expect(p).toEqual(paramsCon({ thr: 150, statistic: 'median', sampling: 'replica', normals: 'global', window: 6 }));
  });

  it('un valor fuera de límites cae al default de ESE campo, sin arrastrar los demás', () => {
    const p = sanitizarParams(paramsCon({ thr: -5, step_px: 5, length_px: 0, window: 60, n_smallest: 10.5, start_offset_px: 7 }));
    expect(p.thr).toBe(PERP_PARAMS_DEFAULT.thr);
    expect(p.step_px).toBe(PERP_PARAMS_DEFAULT.step_px);
    expect(p.length_px).toBe(PERP_PARAMS_DEFAULT.length_px);
    expect(p.window).toBe(PERP_PARAMS_DEFAULT.window);
    expect(p.n_smallest).toBe(PERP_PARAMS_DEFAULT.n_smallest);
    expect(p.start_offset_px).toBe(7);
  });

  it('un número guardado como texto no se acepta (se validó como número tipeado)', () => {
    expect(sanitizarParams({ thr: '150' }).thr).toBe(PERP_PARAMS_DEFAULT.thr);
    expect(sanitizarParams({ thr: NaN }).thr).toBe(PERP_PARAMS_DEFAULT.thr);
    expect(sanitizarParams({ thr: null }).thr).toBe(PERP_PARAMS_DEFAULT.thr);
  });

  it('opciones desconocidas caen a las por defecto', () => {
    const p = sanitizarParams({ statistic: 'moda', sampling: 'lineal', normals: 'libre' });
    expect(p.statistic).toBe('mean_all');
    expect(p.sampling).toBe('subpixel');
    expect(p.normals).toBe('local');
  });

  it('un rango de grosor invertido se repara subiendo el máximo (no se rechaza todo)', () => {
    const p = sanitizarParams({ min_mm: 8, max_mm: 7 });
    expect(p.min_mm).toBe(8);
    expect(p.max_mm).toBeGreaterThan(8);
    expect(paramsValidos(p)).toBe(true);
  });

  it('cargarParams: sin nada guardado o con JSON roto → por defecto', () => {
    expect(cargarParams(null)).toEqual(PERP_PARAMS_DEFAULT);
    expect(cargarParams('')).toEqual(PERP_PARAMS_DEFAULT);
    expect(cargarParams('{thr:')).toEqual(PERP_PARAMS_DEFAULT);
    expect(cargarParams('null')).toEqual(PERP_PARAMS_DEFAULT);
    expect(cargarParams('[1,2]')).toEqual(PERP_PARAMS_DEFAULT);
  });

  it('cargarParams: JSON válido se sanea igual', () => {
    expect(cargarParams(JSON.stringify({ thr: 120, min_mm: 2 }))).toEqual(paramsCon({ thr: 120, min_mm: 2 }));
    expect(cargarParams(JSON.stringify({ thr: -1 })).thr).toBe(PERP_PARAMS_DEFAULT.thr);
  });

  it('cada carga devuelve una copia: mutarla no corrompe los por defecto', () => {
    const p = cargarParams(null);
    p.thr = 999;
    expect(PERP_PARAMS_DEFAULT.thr).toBe(100);
    expect(cargarParams(null).thr).toBe(100);
  });
});

describe('números y tamaño de píxel', () => {
  it('parseNumero acepta coma decimal y rechaza lo que no es un número finito', () => {
    expect(parseNumero('0.33')).toBe(0.33);
    expect(parseNumero(' 0,33 ')).toBe(0.33);
    expect(parseNumero('1e-3')).toBe(0.001);
    expect(parseNumero('')).toBeNull();
    expect(parseNumero('   ')).toBeNull();
    expect(parseNumero('abc')).toBeNull();
    expect(parseNumero('Infinity')).toBeNull();
    expect(parseNumero('0,0,3')).toBeNull();
  });

  it('espaciadoValido: los dos valores, mayores que cero', () => {
    expect(espaciadoValido('0,3125', '0.3125')).toEqual([0.3125, 0.3125]);
    expect(espaciadoValido('0.5', '0.25')).toEqual([0.5, 0.25]);
    expect(espaciadoValido('0', '0.3125')).toBeNull();
    expect(espaciadoValido('-1', '0.3125')).toBeNull();
    expect(espaciadoValido('', '0.3125')).toBeNull();
    expect(espaciadoValido('0.3125', '')).toBeNull();
  });

  it('fovEntreMatriz: FOV ÷ N por eje; null si algún dato no sirve', () => {
    expect(fovEntreMatriz('140', 500, 500)).toEqual({ fila: 0.28, columna: 0.28 });
    expect(fovEntreMatriz('140', 448, 512)).toEqual({ fila: 0.3125, columna: 0.2734375 });
    expect(fovEntreMatriz('', 500, 500)).toBeNull();
    expect(fovEntreMatriz('0', 500, 500)).toBeNull();
    expect(fovEntreMatriz('140', 0, 500)).toBeNull();
    expect(fovEntreMatriz('140', 500, -1)).toBeNull();
    expect(fovEntreMatriz('abc', 500, 500)).toBeNull();
  });

  it('espaciadoTexto: redondea sin perder el valor y vuelve a parsearse igual', () => {
    expect(espaciadoTexto(0.1 + 0.2)).toBe('0.3');
    expect(espaciadoTexto(1 / 3)).toBe('0.33333');
    expect(espaciadoTexto(0.3125)).toBe('0.3125');
    expect(espaciadoTexto(0.2734375)).toBe('0.27344');
    [0.3125, 0.33, 0.28, 0.2734375, 1 / 3, 0.0007].forEach((v) => {
      expect(Number(espaciadoTexto(v))).toBeCloseTo(v, 4);
    });
  });

  it('D4 — con header: se usa el valor del .dcm aunque el FOV/N diga otra cosa', () => {
    expect(espaciadoInicial([0.3125, 0.35], '140', 500, 0)).toBe('0.3125');
    expect(espaciadoInicial([0.3125, 0.35], '140', 500, 1)).toBe('0.35');
  });

  it('D4 — UTE sin header: el campo sale de FOV ÷ N con los valores actuales', () => {
    expect(espaciadoInicial(null, '140', 500, 0)).toBe('0.28');
    expect(espaciadoInicial(null, '140', 500, 1)).toBe('0.28');
  });

  it('D4 — sin header y sin FOV/N: el campo queda vacío (se ingresa a mano)', () => {
    expect(espaciadoInicial(null, '', 0, 0)).toBe('');
    expect(espaciadoInicial(null, 'abc', 500, 1)).toBe('');
  });

  it('origenEspaciado: texto en español para cada origen que registra el backend', () => {
    expect(origenEspaciado('dicom_header')).toBe('header del .dcm');
    expect(origenEspaciado('manual')).toBe('ingresado a mano');
    expect(origenEspaciado('none')).toBe('sin dato');
    expect(origenEspaciado('otro')).toBe('otro');
  });
});

describe('lienzo: rectángulo y límites del tramo', () => {
  it('normalizarRoi ordena las esquinas vengan de donde vengan', () => {
    expect(normalizarRoi(140, 130, 60, 90)).toEqual({ x0: 60, y0: 90, x1: 140, y1: 130 });
    expect(normalizarRoi(60, 90, 140, 130)).toEqual({ x0: 60, y0: 90, x1: 140, y1: 130 });
    expect(normalizarRoi(60, 130, 140, 90)).toEqual({ x0: 60, y0: 90, x1: 140, y1: 130 });
  });

  it('normalizarRoi: el mínimo es 4×4 píxeles (inclusive), como exige el backend', () => {
    expect(normalizarRoi(10, 10, 13, 13)).toEqual({ x0: 10, y0: 10, x1: 13, y1: 13 });
    expect(normalizarRoi(10, 10, 12, 13)).toBeNull();
    expect(normalizarRoi(10, 10, 13, 12)).toBeNull();
    expect(normalizarRoi(10, 10, 10, 10)).toBeNull();
  });

  it('limitesRequest: los dos ordenados, o ninguno', () => {
    expect(limitesRequest(null, null)).toEqual({});
    expect(limitesRequest(100, null)).toEqual({});
    expect(limitesRequest(null, 103)).toEqual({});
    expect(limitesRequest(103, 100)).toEqual({ limit_a: 100, limit_b: 103 });
    expect(limitesRequest(100, 103)).toEqual({ limit_a: 100, limit_b: 103 });
    // «ninguno» = sin la clave, no una clave en undefined
    expect(Object.keys(limitesRequest(100, null))).toEqual([]);
    expect('limit_a' in limitesRequest(null, null)).toBe(false);
  });
});

describe('clavePedido: identidad de lo que se calcula', () => {
  it('no depende del orden de las claves (estado de la página o respuesta del backend)', () => {
    const a = entradas();
    const b: Entradas = {
      params: { normals: 'local', window: 4, thr: 100, min_mm: 1, max_mm: 7, sampling: 'subpixel',
        n_smallest: 10, statistic: 'mean_all', length_px: 35, step_px: 0.1, start_offset_px: 3,
        resid_max_px: 3, salto_max: 15 },
      seed: { y: 100, x: 100 },
      roi: { y1: 130, x1: 140, y0: 90, x0: 60 },
    };
    expect(clavePedido(a)).toBe(clavePedido(b));
  });

  it('opcional ausente o en null o en undefined: la misma clave', () => {
    const base = entradas();
    expect(clavePedido({ ...base, limit_a: undefined, limit_b: undefined, pixel_spacing_mm: undefined }))
      .toBe(clavePedido(base));
    expect(clavePedido({ ...base, limit_a: null, limit_b: null, pixel_spacing_mm: null }))
      .toBe(clavePedido(base));
  });

  it('cambia cuando cambia una entrada (y sólo entonces)', () => {
    const base = clavePedido(entradas());
    const distinto: [string, Entradas][] = [
      ['umbral', entradas({ params: paramsCon({ thr: 101 }) })],
      ['estadística', entradas({ params: paramsCon({ statistic: 'n_smallest' }) })],
      ['muestreo', entradas({ params: paramsCon({ sampling: 'replica' }) })],
      ['normales', entradas({ params: paramsCon({ normals: 'global' }) })],
      ['rectángulo', entradas({ roi: { x0: 60, y0: 90, x1: 141, y1: 130 } })],
      ['punto de partida', entradas({ seed: { x: 101, y: 100 } })],
      ['límites', entradas({ limit_a: 100, limit_b: 103 })],
      ['tamaño de píxel', entradas({ pixel_spacing_mm: [0.33, 0.33] })],
    ];
    distinto.forEach(([que, e]) => {
      expect(clavePedido(e), que).not.toBe(base);
    });
    // y el mismo pedido, otro objeto: la misma clave
    expect(clavePedido(entradas())).toBe(base);
  });
});

describe('estados y etiquetas', () => {
  it('color por estado = los RGB del overlay del backend, y gris para lo desconocido', () => {
    // STATUS_VALID (34,197,94) · STATUS_RANGE (245,158,11) · STATUS_OUTLIER (255,140,0) · STATUS_INVALID (239,68,68)
    expect(colorEstado('valid')).toBe('#22c55e');
    expect(colorEstado('out_of_range')).toBe('#f59e0b');
    expect(colorEstado('outlier')).toBe('#ff8c00');
    expect(colorEstado('invalid')).toBe('#ef4444');
    expect(colorEstado('???')).toBe('#9ca3af');
    expect(new Set(Object.keys(STATUS_META).map(colorEstado)).size).toBe(4);
  });

  it('las etiquetas de la interfaz van en español y las de los gráficos en inglés', () => {
    expect(Object.values(STATUS_META).map((m) => m.label)).toEqual(['Válido', 'Fuera de rango', 'Borde atípico', 'Sin medida']);
    expect(estadoIngles('valid')).toBe('Valid');
    expect(estadoIngles('out_of_range')).toBe('Out of range');
    expect(estadoIngles('outlier')).toBe('Atypical edge');
    expect(estadoIngles('invalid')).toBe('No measurement');
    expect(estadoIngles('otro')).toBe('otro');
    expect(estadisticaIngles('mean_all')).toBe('Mean of valid profiles');
    expect(estadisticaIngles('n_smallest')).toBe('Mean of the N smallest');
    expect(estadisticaIngles('median')).toBe('Median');
    expect(estadisticaIngles('otro')).toBe('otro');
  });

  it('ningún texto de gráfico lleva ñ, acentos, ¿ o ¡', () => {
    const textos = [
      ...Object.keys(STATUS_META).map(estadoIngles),
      ...ESTADISTICAS.map((e) => estadisticaIngles(e.valor)),
    ];
    textos.forEach((t) => expect(t).not.toMatch(/[áéíóúñÁÉÍÓÚÑ¿¡]/));
  });

  it('filasParams: una fila por parámetro con su unidad, y las opciones con su etiqueta', () => {
    const filas = filasParams(paramsCon({ thr: 120, length_px: 40, statistic: 'median', sampling: 'replica', normals: 'global' }));
    expect(filas).toHaveLength(PERP_PARAMETROS.length + 3);
    expect(filas.slice(0, PERP_PARAMETROS.length).map((f) => f.label)).toEqual(PERP_PARAMETROS.map((p) => p.label));
    const por = Object.fromEntries(filas.map((f) => [f.label, f.valor]));
    expect(por['Umbral de intensidad (thr)']).toBe('120');
    expect(por['Largo del perfil']).toBe('40 px');
    expect(por['Paso de muestreo']).toBe('0.1 px');
    expect(por['Estadística principal']).toBe('Mediana');
    expect(por['Muestreo']).toBe('Réplica exacta de test.m');
    expect(por['Dirección del perfil']).toBe('Normal de la recta ajustada');
    // una opción desconocida no desaparece: se muestra tal cual
    const rara = filasParams(paramsCon({ statistic: 'otro' as never }));
    expect(rara[rara.length - 3]).toEqual({ label: 'Estadística principal', valor: 'otro' });
    // la etiqueta corta del muestreo: la larga se cortaba en el selector y en esta lista
    expect(por['Muestreo']).toBe('Réplica exacta de test.m');
    expect(MUESTREOS.find((m) => m.valor === 'subpixel')?.label).toBe('Sub-píxel (interpolado)');
    expect(MUESTREOS.every((m) => m.label.length <= 26)).toBe(true);
  });

  it('SIN_USO_EN_REPLICA: parámetros existentes, numéricos, sin repetir, y su ayuda lo dice', () => {
    expect(new Set(SIN_USO_EN_REPLICA).size).toBe(SIN_USO_EN_REPLICA.length);
    SIN_USO_EN_REPLICA.forEach((clave) => {
      expect(PARAM_POR_CLAVE[clave]).toBeDefined();
      expect(clave).not.toBe('thr');
    });
    // «Dirección del perfil» tampoco se usa con la réplica, pero no es numérica: la maneja el panel
    expect(SIN_USO_EN_REPLICA).toEqual(['start_offset_px', 'step_px', 'window']);
  });

  it('fmtMm: sin valor o no finito → raya', () => {
    expect(fmtMm(5)).toBe('5.000');
    expect(fmtMm(5.123456, 2)).toBe('5.12');
    expect(fmtMm(null)).toBe('—');
    expect(fmtMm(undefined)).toBe('—');
    expect(fmtMm(NaN)).toBe('—');
  });
});

describe('series de los gráficos', () => {
  it('puntosGrosor: un punto por perfil con grosor; los sin medida no se dibujan', () => {
    const p = puntosGrosor(resultadoSintetico());
    expect(p.x).toEqual([0, 0.3125, 0.625]);
    expect(p.y).toEqual([5, 5.4, 8]);
    expect(p.colors).toEqual(['#22c55e', '#22c55e', '#f59e0b']);
    expect(p.sizes).toEqual([10, 10, 6]);       // los que entran en la estadística, más grandes
    expect(p.indices).toEqual([0, 1, 2]);
    expect(p.estados).toEqual(['Valid', 'Valid', 'Out of range']);
    // el índice identifica el punto: sirve para pedir ese perfil de intensidad
    expect(p.indices.map((i) => resultadoSintetico().profiles[i].index)).toEqual([0, 1, 2]);
  });

  it('puntosGrosor: sin ningún perfil con grosor queda vacío y sin errores', () => {
    const res = resultadoSintetico();
    res.profiles = res.profiles.map((q) => ({ ...q, thickness_mm: null }));
    const p = puntosGrosor(res);
    expect(p.x).toEqual([]);
    expect(p.indices).toEqual([]);
    expect(p.colors).toEqual([]);
  });

  it('grosoresValidos: sólo los válidos, y el subconjunto que entra en la estadística', () => {
    const g = grosoresValidos(resultadoSintetico());
    expect(g.todos).toEqual([5, 5.4]);
    expect(g.enEstadistica).toEqual([5, 5.4]);

    const res = resultadoSintetico();
    res.profiles = res.profiles.map((q) => (q.index === 1 ? { ...q, in_statistic: false } : q));
    // un «borde atípico» puede tener grosor pero no es válido
    res.profiles.push({ ...res.profiles[0], index: 4, status: 'outlier', thickness_mm: 6, in_statistic: false });
    const g2 = grosoresValidos(res);
    expect(g2.todos).toEqual([5, 5.4]);
    expect(g2.enEstadistica).toEqual([5]);
  });

  it('distanciaPerfil: mm desde el inicio del perfil, con el espaciado por eje', () => {
    expect(distanciaPerfil([100, 100], [100, 117], SPACING)).toBeCloseTo(17 * 0.3125, 10);
    // [fila, columna] = [0.5, 0.25]: dx va con el espaciado de columna, dy con el de fila
    expect(distanciaPerfil([0, 0], [4, 3], [0.5, 0.25])).toBeCloseTo(Math.hypot(4 * 0.25, 3 * 0.5), 10);
    expect(distanciaPerfil([0, 0], [10, 0], [0.5, 0.25])).toBeCloseTo(2.5, 10);
    expect(distanciaPerfil([0, 0], [0, 10], [0.5, 0.25])).toBeCloseTo(5, 10);
  });

  it('numeroPerfil: el número con que se nombra un perfil es índice + 1 (figura y Excel)', () => {
    expect([0, 1, 50].map(numeroPerfil)).toEqual([1, 2, 51]);
  });

  it('perfilIntensidad: el representativo cuando no se pide ninguno', () => {
    const res = resultadoSintetico();
    const p = perfilNoNulo(perfilIntensidad(res, SPACING, null));
    expect(p.indice).toBe(0);
    expect(p.numero).toBe(1);                 // se nombra desde 1, como en la figura y el Excel
    expect(p.x).toEqual(res.profile_x_mm);
    expect(p.y).toEqual(res.profiles[0].intensity);
    // el eje nace en el BORDE (y arranca 3 px antes, en negativo): la entrada está
    // 1 px dentro de la banda y la salida 16 px más allá
    expect(p.x[0]).toBeCloseTo(-3 * 0.3125, 10);
    expect(p.entradaMm).toBeCloseTo(0.3125, 10);
    expect(p.salidaMm).toBeCloseTo(5.3125, 10);
    // salida − entrada = el grosor del perfil
    expect(p.salidaMm! - p.entradaMm!).toBeCloseTo(res.profiles[0].thickness_mm!, 10);
  });

  it('perfilIntensidad: los cruces caen donde la curva cruza el umbral, sea cual sea el margen de arranque', () => {
    // Regresión: el eje `profile_x_mm` tiene origen en el borde y arranca
    // `start_offset_px` antes (negativo). Con la sola distancia al inicio del
    // perfil la banda resaltada quedaba corrida un margen a la derecha de la curva.
    [0, 3, 10].forEach((margen) => {
      const res = resultadoSintetico();
      // el eje se alarga con el margen para que siga cubriendo la salida del perfil
      const n = res.profile_x_mm.length + margen;
      res.profile_x_mm = Array.from({ length: n }, (_, i) => (i - margen) * 0.3125);
      const base = res.profiles[0];
      const oscuro = (x: number) => x >= 0.3125 && x <= 5.0;
      res.profiles[0] = {
        ...base, start: [base.start[0], base.edge_y - margen],
        intensity: res.profile_x_mm.map((x) => (oscuro(x) ? 20 : 300)),
      };
      const p = perfilNoNulo(perfilIntensidad(res, SPACING, null));
      expect(p.x[0], `margen ${margen}`).toBeCloseTo(-margen * 0.3125, 10);
      // misma posición sobre el eje con cualquier margen
      expect(p.entradaMm, `margen ${margen}`).toBeCloseTo(0.3125, 10);
      expect(p.salidaMm, `margen ${margen}`).toBeCloseTo(5.3125, 10);
      // y coincide con la banda oscura de la curva
      const bajo = p.x.filter((_, i) => p.y[i]! < 100);
      expect(p.entradaMm!).toBeCloseTo(bajo[0], 10);
      expect(p.salidaMm!).toBeCloseTo(bajo[bajo.length - 1] + 0.3125, 10);
      expect(p.salidaMm! - p.entradaMm!).toBeCloseTo(base.thickness_mm!, 10);
    });
  });

  it('perfilIntensidad: null cuando ese perfil no trae intensidades (vista previa)', () => {
    const res = resultadoSintetico();
    expect(perfilIntensidad(res, SPACING, 1)).toBeNull();     // sólo el representativo las trae
    expect(perfilIntensidad(res, SPACING, 99)).toBeNull();    // no existe
    expect(perfilIntensidad({ ...res, representative_index: 3 }, SPACING, null)).toBeNull();
    expect(perfilIntensidad({ ...res, profile_x_mm: [] }, SPACING, null)).toBeNull();
  });

  it('perfilIntensidad: un perfil sin cruce de salida entra con entradaMm/salidaMm en null', () => {
    const res = resultadoSintetico();
    res.profiles = res.profiles.map((q) => (q.index === 3 ? { ...q, intensity: [300, 20, 20, 20] } : q));
    const p = perfilNoNulo(perfilIntensidad(res, SPACING, 3));
    expect(p.indice).toBe(3);
    expect(p.numero).toBe(4);
    expect(p.entradaMm).toBeNull();
    expect(p.salidaMm).toBeNull();
  });
});

function perfilNoNulo<T>(p: T | null | undefined): T {
  if (p == null) throw new Error('se esperaba un perfil de intensidad');
  return p;
}
