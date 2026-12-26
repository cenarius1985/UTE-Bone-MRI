/**
 * perpendicularChartLayout
 * ========================
 * Trazas y layouts de los tres gráficos del método PERPENDICULAR de grosor
 * cortical (textos en inglés, como el resto de las figuras de análisis).
 *
 * Puros: sin React ni Plotly → se prueban con vitest
 * (tests/perpendicularChartLayout.test.ts).
 *
 *   1. Cortical thickness along the bone edge — un punto por perfil con
 *      grosor, coloreado por su estado; al hacer click se elige el perfil del
 *      gráfico 3.
 *   2. Distribution of the valid thicknesses — histograma de los perfiles válidos.
 *   3. Intensity profile — intensidad cruda del perfil elegido, con el umbral
 *      y los cruces de entrada y salida.
 *
 * Regla del proyecto (tests/t2StarLayout.test.ts): NINGÚN layout puede llevar
 * una clave en `undefined` — Plotly lanza y el gráfico queda en blanco. Las
 * ramas vacías se representan con arreglos o con la clave ausente, nunca con
 * una clave cuyo valor sea `undefined`.
 */

import {
  estadisticaIngles, grosoresValidos, numeroPerfil, perfilIntensidad, puntosGrosor,
} from 'components/admin/segmentacion/perpendicularData';
import type { PerfilIntensidad } from 'components/admin/segmentacion/perpendicularData';
import type { PerpendicularParams, PerpendicularResult } from 'types/segmentacion.types';

export interface LayoutGrafico {
  title: { text: string; font: { size: number } };
  xaxis: Record<string, unknown>;
  yaxis: Record<string, unknown>;
  yaxis2?: Record<string, unknown>;
  legend: Record<string, unknown>;
  margin: Record<string, unknown>;
  plot_bgcolor: string;
  paper_bgcolor: string;
  hovermode: string;
  height: number;
  shapes?: Record<string, unknown>[];
  annotations?: Record<string, unknown>[];
}

export interface TrazasYLayout {
  trazas: Record<string, unknown>[];
  layout: LayoutGrafico;
}

export const CONFIG_GRAFICOS = {
  responsive: true,
  displaylogo: false,
  modeBarButtonsToRemove: ['lasso2d', 'select2d'],
  toImageButtonOptions: { format: 'png', filename: 'cortical_thickness_profiles', scale: 2 },
};

const COLOR_VALOR = '#111827';

function layoutBase(titulo: string, xTitle: string, yTitle: string): LayoutGrafico {
  return {
    title: { text: `<b>${titulo}</b>`, font: { size: 14 } },
    xaxis: { title: xTitle, gridcolor: '#e5e7eb' },
    yaxis: { title: yTitle, gridcolor: '#e5e7eb' },
    legend: { orientation: 'h', x: 0, y: -0.28 },
    margin: { l: 70, r: 30, t: 48, b: 78 },
    plot_bgcolor: '#fafafa',
    paper_bgcolor: 'white',
    hovermode: 'closest',
    height: 320,
  };
}

/** Texto con que entra el valor principal en la leyenda (inglés: texto del gráfico). */
function nombreValor(statistic: string, value: number | null): string {
  return `${estadisticaIngles(statistic)}: ${value == null ? '—' : value.toFixed(3)} mm`;
}

/**
 * 1. Grosor a lo largo del borde: línea del valor principal + un punto por perfil.
 * `params` trae el rango de grosor aceptado (min_mm, max_mm), con el que se midió.
 * El motivo de cada estado llega en español y no va en el tooltip: queda en el
 * Excel (hoja Perfiles) y se entiende en el perfil de intensidad (gráfico 3).
 */
export function graficoBorde(res: PerpendicularResult, params: PerpendicularParams): TrazasYLayout {
  const { headline } = res;
  const puntos = puntosGrosor(res);
  const trazas: Record<string, unknown>[] = [];
  if (headline.value_mm != null) {
    const x0 = puntos.x.length ? Math.min(...puntos.x) : 0;
    const x1 = puntos.x.length ? Math.max(...puntos.x) : 1;
    trazas.push({
      x: [x0, x1], y: [headline.value_mm, headline.value_mm],
      mode: 'lines', type: 'scatter', name: nombreValor(headline.statistic, headline.value_mm),
      line: { color: COLOR_VALOR, dash: 'dash', width: 1.5 },
      hovertemplate: `${estadisticaIngles(headline.statistic)} = %{y:.3f} mm<extra></extra>`,
    });
  }
  trazas.push({
    x: puntos.x, y: puntos.y,
    mode: 'markers', type: 'scatter', name: 'Profiles',
    marker: { color: puntos.colors, size: puntos.sizes, line: { color: 'black', width: 0.8 } },
    // [índice de perfil, estado en inglés, número de perfil]: el índice identifica
    // el punto al hacer click; el número (1-based) es el que ve el usuario, el
    // mismo del título (b) de la figura guardada y del Excel
    customdata: puntos.indices.map((_, i) => [puntos.indices[i], puntos.estados[i], numeroPerfil(puntos.indices[i])]),
    hovertemplate: 'Profile %{customdata[2]}<br>Distance: %{x:.2f} mm<br>Thickness: %{y:.3f} mm'
      + '<br>%{customdata[1]}<extra></extra>',
  });
  return {
    trazas,
    layout: {
      ...layoutBase('Cortical thickness along the bone edge', 'Distance along the edge (mm)', 'Cortical thickness (mm)'),
      // franja del rango de grosor aceptado
      shapes: [{
        type: 'rect', xref: 'paper', yref: 'y', x0: 0, x1: 1,
        y0: params.min_mm, y1: params.max_mm,
        fillcolor: 'rgba(34,197,94,0.08)', line: { width: 0 }, layer: 'below',
      }],
      annotations: [{
        xref: 'paper', yref: 'y', x: 1, y: params.max_mm, xanchor: 'right', yanchor: 'bottom',
        text: 'valid range', showarrow: false, font: { color: '#6b7280', size: 10 },
      }],
    },
  };
}

/** Ancho de cuba «redondo» (1, 2, 2.5, 5 × 10^n) para unas 12 cubas. */
export function anchoCuba(min: number, max: number): number {
  const crudo = (max - min) / 12 || 1;
  const pot = 10 ** Math.floor(Math.log10(crudo));
  const m = crudo / pot;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * pot;
}

/** Cubas del histograma: ancho redondo —nunca más fino que la resolución de los
 *  propios valores— y bordes que contienen seguro el mínimo y el máximo. */
export function cubas(min: number, max: number): { start: number; end: number; size: number } {
  const size = Math.max(anchoCuba(min, max), Math.max(Math.abs(min), Math.abs(max)) * 1e-6);
  return {
    size,
    // El arranque queda una pizca POR DEBAJO del borde redondo: por error de
    // redondeo, floor(min/size)·size puede quedar un pelín arriba del mínimo y el
    // primer valor se saldría de la primera cuba.
    start: (Math.floor(min / size) - 1e-6) * size,
    end: Math.ceil(max / size) * size + size / 2,
  };
}

/** 2. Histograma de los grosores válidos + línea del valor principal (sobre un
 *  eje oculto 0–1, para que cruce el gráfico a altura completa). */
export function graficoHistograma(res: PerpendicularResult): TrazasYLayout {
  const { headline } = res;
  const v = grosoresValidos(res).todos;
  const trazas: Record<string, unknown>[] = [];
  if (v.length) {
    trazas.push({
      x: v, type: 'histogram', name: 'Valid profiles',
      xbins: cubas(Math.min(...v), Math.max(...v)),
      marker: { color: '#22c55e', line: { color: '#166534', width: 1 } },
      hovertemplate: 'Thickness: %{x:.3f} mm<br>Profiles: %{y}<extra></extra>',
    });
  }
  if (headline.value_mm != null) {
    trazas.push({
      x: [headline.value_mm, headline.value_mm], y: [0, 1], yaxis: 'y2',
      mode: 'lines', type: 'scatter', name: nombreValor(headline.statistic, headline.value_mm),
      line: { color: COLOR_VALOR, dash: 'dash', width: 1.5 },
      hovertemplate: `${estadisticaIngles(headline.statistic)} = %{x:.3f} mm<extra></extra>`,
    });
  }
  const layout = layoutBase('Distribution of the valid thicknesses', 'Cortical thickness (mm)', 'Profiles');
  layout.yaxis = { ...layout.yaxis, rangemode: 'tozero' };
  // eje oculto 0–1: la línea del valor principal se dibuja a altura completa
  layout.yaxis2 = { overlaying: 'y', range: [0, 1], showgrid: false, zeroline: false, showticklabels: false };
  layout.margin = { ...layout.margin, b: 92 };
  return { trazas, layout };
}

/** 3. Perfil de intensidad elegido, con el umbral; sin perfil, el gráfico queda vacío. */
export function graficoPerfil(perfil: PerfilIntensidad | null, thr: number): TrazasYLayout {
  const trazas: Record<string, unknown>[] = [];
  const shapes: Record<string, unknown>[] = [];
  const annotations: Record<string, unknown>[] = [];
  if (perfil) {
    trazas.push({
      x: perfil.x, y: perfil.y,
      mode: 'lines', type: 'scatter', name: `Profile ${perfil.numero}`,
      line: { color: '#1d4ed8', width: 2 },
      connectgaps: false,
      hovertemplate: `Distance: %{x:.2f} mm<br>Intensity: %{y}<extra>Profile ${perfil.numero}</extra>`,
    });
    trazas.push({
      x: [perfil.x[0], perfil.x[perfil.x.length - 1]], y: [thr, thr],
      mode: 'lines', type: 'scatter', name: `Threshold = ${thr}`,
      line: { color: '#d946ef', dash: 'dash', width: 1.5 },
      hovertemplate: 'Threshold = %{y}<extra></extra>',
    });
    if (perfil.entradaMm != null && perfil.salidaMm != null) {
      // banda del tramo medido (entrada → salida) y su grosor encima
      shapes.push({
        type: 'rect', xref: 'x', yref: 'paper', x0: perfil.entradaMm, x1: perfil.salidaMm, y0: 0, y1: 1,
        fillcolor: 'rgba(29,78,216,0.10)', line: { width: 0 }, layer: 'below',
      });
      annotations.push({
        xref: 'x', yref: 'paper', x: (perfil.entradaMm + perfil.salidaMm) / 2, y: 1, yanchor: 'bottom',
        text: `thickness = ${(perfil.salidaMm - perfil.entradaMm).toFixed(3)} mm`,
        showarrow: false, font: { color: '#1d4ed8', size: 11 },
      });
    }
  }
  const layout = layoutBase(
    `Intensity profile${perfil ? ` — profile ${perfil.numero}` : ''}`,
    'Distance from the edge (mm)', 'Signal intensity (raw units)',
  );
  if (perfil) {
    // el eje nace en el borde cortical (x = 0): la línea del cero lo marca, y a su
    // izquierda queda el margen de arranque (lado claro)
    layout.xaxis = { ...layout.xaxis, zeroline: true, zerolinecolor: '#64748b', zerolinewidth: 1.5 };
  }
  return { trazas, layout: { ...layout, shapes, annotations } };
}

/**
 * Los tres gráficos de un resultado. `params` = los parámetros con que se midió
 * (de ahí salen el umbral y el rango aceptado); `perfilElegido` null = el representativo.
 */
export function graficosPerpendicular(
  res: PerpendicularResult, spacing: [number, number], params: PerpendicularParams, perfilElegido: number | null,
): {
  borde: TrazasYLayout; histograma: TrazasYLayout; perfil: TrazasYLayout; hayPerfil: boolean;
} {
  const perfil = perfilIntensidad(res, spacing, perfilElegido);
  return {
    borde: graficoBorde(res, params),
    histograma: graficoHistograma(res),
    perfil: graficoPerfil(perfil, params.thr),
    hayPerfil: perfil !== null,
  };
}
