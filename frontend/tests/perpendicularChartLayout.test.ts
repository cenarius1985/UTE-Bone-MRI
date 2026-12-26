/**
 * Trazas y layouts de los gráficos del método PERPENDICULAR
 * (perpendicularChartLayout).
 *
 * Lo que defienden estos tests:
 *  - la regla del proyecto (tests/t2StarLayout.test.ts): NINGÚN layout ni traza
 *    lleva una clave en `undefined` — Plotly lanza y el gráfico queda en blanco;
 *  - los tres gráficos se construyen en TODOS los estados del resultado: sin
 *    perfiles válidos, con uno solo, en la vista previa (sin intensidades), con
 *    un perfil sin cruce de salida;
 *  - el click del gráfico 1 identifica el perfil (customdata[0]);
 *  - los perfiles se nombran desde 1 (customdata[2], nombre y título del gráfico
 *    3): el mismo número de la figura guardada y del Excel;
 *  - los textos de los gráficos van en inglés, sin excepción (ni siquiera el
 *    motivo en español que manda el backend se cuela en un tooltip);
 *  - las cubas del histograma contienen siempre todos los valores.
 */

import { describe, expect, it } from 'vitest';

import {
  CONFIG_GRAFICOS, anchoCuba, cubas, graficoBorde, graficoHistograma, graficoPerfil, graficosPerpendicular,
} from 'components/admin/segmentacion/perpendicularChartLayout';
import type { TrazasYLayout } from 'components/admin/segmentacion/perpendicularChartLayout';
import type { PerpendicularProfile, PerpendicularResult, PerpendicularStats } from 'types/segmentacion.types';
import { paramsCon, respuestaSintetica, resultadoSintetico, SPACING } from './perpendicularFixture';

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

/** Todos los textos que Plotly muestra: títulos, nombres de leyenda y tooltips. */
function textosGrafico(c: TrazasYLayout): string[] {
  const out: string[] = [];
  c.trazas.forEach((t) => {
    if (typeof t.name === 'string') out.push(t.name);
    if (typeof t.hovertemplate === 'string') out.push(t.hovertemplate);
  });
  const lay = c.layout as { title?: { text?: string }; xaxis?: { title?: string }; yaxis?: { title?: string } };
  [lay.title?.text, lay.xaxis?.title, lay.yaxis?.title].forEach((t) => { if (typeof t === 'string') out.push(t); });
  (c.layout.annotations as { text?: string }[] | undefined)?.forEach((a) => { if (a.text) out.push(a.text); });
  return out;
}

function statsVacio(): PerpendicularStats {
  return { value_mm: null, std_mm: null, min_mm: null, max_mm: null, mean_px: null, n: 0, members: [] };
}

function sinValidos(): PerpendicularResult {
  return resultadoSintetico({
    profiles: resultadoSintetico().profiles.map((q) => ({
      ...q, status: 'invalid', reason: 'sin cruce de entrada', thickness_mm: null, thickness_px: null,
      entry: null, exit: null, in_statistic: false, intensity: null,
    })),
    stats: { mean_all: statsVacio(), n_smallest: statsVacio(), median: statsVacio() },
    headline: { statistic: 'mean_all', value_mm: null, std_mm: null, n: 0 },
    replica: { available: true, reason: null, n_total: 4, n_valid: 0, stats: statsVacio(), step_mm: 0.442 },
    warnings: ['Ningún perfil dio un grosor válido.'],
  });
}

function unValido(): PerpendicularResult {
  const base = resultadoSintetico();
  const profiles: PerpendicularProfile[] = base.profiles.map((q) => (q.index === 0 ? q : {
    ...q, status: 'invalid', reason: 'sin cruce de salida dentro del largo del perfil', thickness_mm: null,
    thickness_px: null, entry: null, exit: null, in_statistic: false,
  }));
  const uno = { value_mm: 5, std_mm: null, min_mm: 5, max_mm: 5, mean_px: 16, n: 1, members: [] };
  return {
    ...base, profiles,
    stats: { mean_all: uno, n_smallest: uno, median: uno },
    headline: { statistic: 'mean_all', value_mm: 5, std_mm: null, n: 1 },
  };
}

/** La vista previa sólo trae las intensidades de UN perfil: acá, de ninguno. */
function vistaPrevia(): PerpendicularResult {
  const base = resultadoSintetico();
  return { ...base, profiles: base.profiles.map((q) => ({ ...q, intensity: null })) };
}

/** Un perfil con intensidades pero sin cruce de salida (banda más larga que el perfil). */
function perfilSinSalida(): PerpendicularResult {
  const base = resultadoSintetico();
  return {
    ...base,
    representative_index: 3,
    profiles: base.profiles.map((q) => (q.index === 3 ? { ...q, intensity: [300, 20, 20, 20, 20, 20, 20, 20, 20, 280, 290] } : q)),
  };
}

const CASOS: [string, PerpendicularResult][] = [
  ['resultado normal', resultadoSintetico()],
  ['sin perfiles válidos', sinValidos()],
  ['un solo perfil válido', unValido()],
  ['vista previa sin intensidades', vistaPrevia()],
  ['perfil sin cruce de salida', perfilSinSalida()],
];

function tres(res: PerpendicularResult, perfilElegido: number | null) {
  return graficosPerpendicular(res, SPACING, paramsCon(), perfilElegido);
}

describe('el layout jamás emite una clave undefined', () => {
  CASOS.forEach(([nombre, res]) => {
    it(`${nombre} — sin perfil elegido`, () => {
      const g = tres(res, null);
      [g.borde, g.histograma, g.perfil].forEach((c) => {
        expect(clavesUndefined(c.trazas), 'trazas').toEqual([]);
        expect(clavesUndefined(c.layout), 'layout').toEqual([]);
      });
    });

    it(`${nombre} — con un perfil elegido que puede no traer intensidades`, () => {
      const g = tres(res, 1);
      [g.borde, g.histograma, g.perfil].forEach((c) => {
        expect(clavesUndefined(c.trazas), 'trazas').toEqual([]);
        expect(clavesUndefined(c.layout), 'layout').toEqual([]);
      });
      // yaxis2 sólo existe en el histograma; en los otros dos la clave NO está (no está en undefined)
      expect('yaxis2' in g.borde.layout).toBe(false);
      expect('yaxis2' in g.perfil.layout).toBe(false);
    });
  });
});

describe('gráfico 1 — grosor a lo largo del borde', () => {
  it('línea del valor principal + un punto por perfil con grosor', () => {
    const g = graficoBorde(resultadoSintetico(), paramsCon());
    expect(g.trazas).toHaveLength(2);
    expect(g.trazas[0].mode).toBe('lines');
    expect(g.trazas[0].y).toEqual([5, 5]);
    expect(g.trazas[0].name).toBe('Mean of the N smallest: 5.000 mm');
    expect(g.trazas[1].mode).toBe('markers');
    expect(g.trazas[1].x).toEqual([0, 0.3125, 0.625]);           // el sin medida no se dibuja
    expect(g.trazas[1].y).toEqual([5, 5.4, 8]);
    expect(g.trazas[1].marker).toMatchObject({ color: ['#22c55e', '#22c55e', '#f59e0b'] });
  });

  it('la franja «valid range» es el rango con que se midió', () => {
    const g = graficoBorde(resultadoSintetico(), paramsCon({ min_mm: 2, max_mm: 6 }));
    expect(g.layout.shapes).toHaveLength(1);
    expect(g.layout.shapes![0]).toMatchObject({ type: 'rect', xref: 'paper', y0: 2, y1: 6 });
    expect(g.layout.annotations).toEqual([expect.objectContaining({ text: 'valid range' })]);
  });

  it('el click identifica el perfil: customdata[0] = índice, [1] = estado en inglés, [2] = número', () => {
    const g = graficoBorde(resultadoSintetico(), paramsCon());
    expect(g.trazas[1].customdata).toEqual([[0, 'Valid', 1], [1, 'Valid', 2], [2, 'Out of range', 3]]);
  });

  it('los perfiles se nombran desde 1 en el tooltip, como en la figura guardada y el Excel', () => {
    const g = graficoBorde(resultadoSintetico(), paramsCon());
    expect(g.trazas[1].hovertemplate).toContain('Profile %{customdata[2]}');
    expect(g.trazas[1].hovertemplate).not.toContain('Profile %{customdata[0]}');
    // un perfil de índice alto: el número que se muestra es índice + 1
    const base = resultadoSintetico();
    const res: PerpendicularResult = {
      ...base,
      representative_index: 50,
      profiles: [{ ...base.profiles[0], index: 50, intensity: base.profiles[0].intensity }],
    };
    const p = tres(res, null).perfil;
    expect(p.trazas[0].name).toBe('Profile 51');
    expect(p.trazas[0].hovertemplate).toContain('<extra>Profile 51</extra>');
    expect(p.layout.title.text).toBe('<b>Intensity profile — profile 51</b>');
  });

  it('sin valor principal no hay línea, pero los puntos siguen (para poder elegir perfil)', () => {
    const g = graficoBorde(sinValidos(), paramsCon());
    expect(g.trazas).toHaveLength(1);
    expect(g.trazas[0].mode).toBe('markers');
    expect(g.trazas[0].x).toEqual([]);
  });

  it('un valor principal que no coincide con ningún punto también dibuja su línea', () => {
    const res = resultadoSintetico();
    res.headline = { statistic: 'mean_all', value_mm: 6.1, std_mm: 0.9, n: 2 };
    const g = graficoBorde(res, paramsCon());
    expect(g.trazas[0].y).toEqual([6.1, 6.1]);
  });
});

describe('gráfico 2 — distribución de los grosores válidos', () => {
  it('histograma de los válidos + línea del valor principal sobre el eje oculto', () => {
    const g = graficoHistograma(resultadoSintetico());
    expect(g.trazas).toHaveLength(2);
    expect(g.trazas[0].type).toBe('histogram');
    expect(g.trazas[0].x).toEqual([5, 5.4]);                    // el de fuera de rango no entra
    expect(g.trazas[1].yaxis).toBe('y2');
    expect(g.trazas[1].x).toEqual([5, 5]);
    expect(g.layout.yaxis2).toMatchObject({ overlaying: 'y', range: [0, 1], showticklabels: false });
    expect(g.layout.yaxis).toMatchObject({ rangemode: 'tozero' });
  });

  it('sin perfiles válidos no hay histograma ni línea, y el layout sigue siendo válido', () => {
    const g = graficoHistograma(sinValidos());
    expect(g.trazas).toEqual([]);
    expect(clavesUndefined(g.layout)).toEqual([]);
    expect(g.layout.title.text).toContain('Distribution of the valid thicknesses');
  });

  it('las cubas contienen siempre todos los valores, también con uno solo', () => {
    const g = graficoHistograma(unValido());
    const b = g.trazas[0].xbins as { start: number; end: number; size: number };
    expect(b.size).toBeGreaterThan(0);
    expect(b.start).toBeLessThanOrEqual(5);
    expect(b.end).toBeGreaterThan(5);
  });

  it('las cubas contienen todos los valores en rangos incómodos de redondeo', () => {
    // (mínimo, máximo) de los grosores válidos: flotantes que no caen justo en un borde de cuba
    const rangos: [number, number][] = [
      [5, 5.4], [0.1 + 0.2, 0.7], [1 / 3, 2 / 3], [2, 2], [0.95, 1.05], [0, 0.3], [12.3, 12.300001],
      [5.000000000000001, 5.000000000000002],
    ];
    rangos.forEach(([a, b]) => {
      const c = cubas(a, b);
      expect(c.size, `${a}–${b}: ancho`).toBeGreaterThan(0);
      expect(c.start, `${a}–${b}: arranque`).toBeLessThanOrEqual(a);
      expect(c.end, `${a}–${b}: fin`).toBeGreaterThan(b);
      // y el valor más alto cae DENTRO de la última cuba, con margen de media cuba:
      // nº de cubas = ceil((fin − arranque) / ancho) > (b − arranque) / ancho + 0.5
      const nCubas = Math.ceil((c.end - c.start) / c.size);
      expect((b - c.start) / c.size, `${a}–${b}`).toBeLessThanOrEqual(nCubas - 0.5);
    });
  });

  it('las cubas del histograma son las de cubas()', () => {
    const g = graficoHistograma(unValido());
    expect(g.trazas[0].xbins).toEqual(cubas(5, 5));
    expect(g.trazas[0].xbins).toMatchObject({ start: expect.any(Number), end: expect.any(Number), size: expect.any(Number) });
  });
});

describe('anchoCuba: cubas redondas', () => {
  it('elige 1, 2, 2.5 o 5 por una potencia de diez, para unas 12 cubas', () => {
    expect(anchoCuba(0, 12)).toBe(1);
    expect(anchoCuba(5, 6)).toBe(0.1);
    expect(anchoCuba(0, 30)).toBe(2.5);
    expect(anchoCuba(0, 50)).toBe(5);
    expect(anchoCuba(0, 120)).toBe(10);
    expect(anchoCuba(0, 0.12)).toBe(0.01);
  });

  it('sin rango (un solo valor) no da cero', () => {
    expect(anchoCuba(5, 5)).toBe(1);
  });
});

describe('gráfico 3 — perfil de intensidad', () => {
  it('el representativo: intensidad, umbral, banda del tramo medido y su grosor', () => {
    const g = tres(resultadoSintetico(), null);
    expect(g.hayPerfil).toBe(true);
    expect(g.perfil.trazas).toHaveLength(2);
    expect(g.perfil.trazas[0]).toMatchObject({ name: 'Profile 1', mode: 'lines', connectgaps: false });
    expect((g.perfil.trazas[0].x as number[]).length).toBe(resultadoSintetico().profile_x_mm.length);
    expect(g.perfil.trazas[1].name).toBe('Threshold = 100');
    expect(g.perfil.layout.shapes).toHaveLength(1);
    expect(g.perfil.layout.shapes![0]).toMatchObject({ type: 'rect', x0: 0.3125, x1: 5.3125 });
    expect(g.perfil.layout.annotations![0].text).toBe('thickness = 5.000 mm');
    expect(g.perfil.layout.title.text).toContain('Intensity profile');
    expect(g.perfil.layout.title.text).toContain('profile 1');
    // la banda resaltada es la parte oscura de la curva (el eje nace en el borde y
    // arranca en negativo): no queda corrida por el margen de arranque
    const x = g.perfil.trazas[0].x as number[];
    const y = g.perfil.trazas[0].y as number[];
    expect(x[0]).toBeLessThan(0);
    const oscuro = x.filter((_, i) => y[i] < 100);
    expect(g.perfil.layout.shapes![0].x0).toBeCloseTo(oscuro[0], 10);
    expect(g.perfil.layout.shapes![0].x1).toBeCloseTo(oscuro[oscuro.length - 1] + 0.3125, 10);
    // el borde (x = 0) queda marcado con la línea del cero
    expect(g.perfil.layout.xaxis).toMatchObject({ zeroline: true, zerolinecolor: '#64748b', zerolinewidth: 1.5 });
  });

  it('el perfil elegido se pide por su índice y se nombra por su número (índice + 1)', () => {
    const base = resultadoSintetico();
    const res: PerpendicularResult = {
      ...base,
      profiles: base.profiles.map((q) => (
        q.index === 2 ? { ...q, intensity: [310, 320, 315, 310, ...Array<number>(16).fill(25), 290] } : q)),
    };
    const g = tres(res, 2);
    expect(g.hayPerfil).toBe(true);
    expect(g.perfil.trazas[0].name).toBe('Profile 3');
    expect(g.perfil.trazas[0].hovertemplate).toContain('<extra>Profile 3</extra>');
    expect(g.perfil.layout.title.text).toContain('profile 3');
    expect(g.perfil.layout.annotations![0].text).toBe('thickness = 8.000 mm');
  });

  it('vista previa sin intensidades: gráfico vacío y hayPerfil en false (se muestra la ayuda)', () => {
    const g = tres(vistaPrevia(), null);
    expect(g.hayPerfil).toBe(false);
    expect(g.perfil.trazas).toEqual([]);
    expect(g.perfil.layout.title.text).toContain('Intensity profile');
  });

  it('un perfil elegido que no trae intensidades tampoco se dibuja', () => {
    const g = tres(resultadoSintetico(), 1);
    expect(g.hayPerfil).toBe(false);
    expect(g.perfil.trazas).toEqual([]);
  });

  it('perfil sin cruce de salida: se dibuja la intensidad y el umbral, sin banda ni anotación', () => {
    const g = tres(perfilSinSalida(), null);
    expect(g.hayPerfil).toBe(true);
    expect(g.perfil.trazas).toHaveLength(2);
    expect(g.perfil.layout.shapes).toEqual([]);
    expect(g.perfil.layout.annotations).toEqual([]);
  });

  it('graficoPerfil sin perfil: title y ejes en inglés', () => {
    const g = graficoPerfil(null, 100);
    expect(g.trazas).toEqual([]);
    expect(g.layout.xaxis.title).toBe('Distance from the edge (mm)');
    expect(g.layout.yaxis.title).toBe('Signal intensity (raw units)');
    // sin curva no hay borde que marcar
    expect(g.layout.xaxis.zeroline).toBeUndefined();
  });
});

describe('textos de los gráficos en inglés', () => {
  const ESPANOL = /[áéíóúñ¿¡]|\b(Grosor|Grosor(es)?|Perfil|Perfiles|Distancia|Intensidad|V[aá]lido|V[aá]lidos|Media|Mediana|Muestreo|Umbral|Rango|Borde)\b/;

  CASOS.forEach(([nombre, res]) => {
    [null, 0, 2, 3].forEach((elegido) => {
      it(`${nombre} · perfil ${elegido ?? 'representativo'}: ningún texto en español ni acentos`, () => {
        const g = tres(res, elegido);
        [g.borde, g.histograma, g.perfil].forEach((c) => {
          textosGrafico(c).forEach((t) => expect(t, t).not.toMatch(ESPANOL));
        });
      });
    });
  });

  it('el motivo en español del backend no entra en ninguna traza', () => {
    const g = tres(resultadoSintetico(), null);
    const json = JSON.stringify([g.borde.trazas, g.histograma.trazas, g.perfil.trazas]);
    expect(json).not.toContain('fuera del rango');
    expect(json).not.toContain('sin cruce');
    // y sí el estado, en inglés
    expect(json).toContain('Out of range');
  });

  it('títulos y ejes en inglés', () => {
    const g = tres(resultadoSintetico(), null);
    expect(g.borde.layout.title.text).toBe('<b>Cortical thickness along the bone edge</b>');
    expect(g.borde.layout.xaxis.title).toBe('Distance along the edge (mm)');
    expect(g.borde.layout.yaxis.title).toBe('Cortical thickness (mm)');
    expect(g.histograma.layout.yaxis.title).toBe('Profiles');
    expect(g.perfil.layout.title.text).toContain('Intensity profile');
  });
});

describe('configuración de Plotly', () => {
  it('sin logo, responsiva y exportando PNG a 2×', () => {
    expect(CONFIG_GRAFICOS).toEqual({
      responsive: true,
      displaylogo: false,
      modeBarButtonsToRemove: ['lasso2d', 'select2d'],
      toImageButtonOptions: { format: 'png', filename: 'cortical_thickness_profiles', scale: 2 },
    });
  });

  it('graficosPerpendicular con la respuesta completa (lo que recibe el componente)', () => {
    const res = respuestaSintetica();
    const g = graficosPerpendicular(res, res.pixel_spacing_mm, res.params, null);
    expect(g.hayPerfil).toBe(true);
    expect(g.borde.trazas).toHaveLength(2);
    expect(g.histograma.trazas).toHaveLength(2);
    expect(g.perfil.trazas).toHaveLength(2);
    expect(g.perfil.trazas[1].name).toBe(`Threshold = ${res.params.thr}`);
  });
});
