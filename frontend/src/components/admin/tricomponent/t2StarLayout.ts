/**
 * Construcción del layout de Plotly para el gráfico de decaimiento T2*.
 *
 * POR QUÉ VIVE FUERA DEL COMPONENTE
 * --------------------------------
 * Para poder probarlo sin montar React ni Plotly. El bug que motivó esto no se
 * veía en ninguna prueba porque la lógica estaba enterrada en un `useMemo`.
 *
 * LA REGLA QUE NO SE PUEDE ROMPER
 * -------------------------------
 * **Ninguna clave del layout puede valer `undefined`.** Plotly itera las claves
 * del layout, y `yaxis2: undefined` NO significa «sin eje derecho»: intenta
 * construir un eje a partir de `undefined` y **lanza**. La promesa de `newPlot`
 * ni resuelve ni rechaza, y el gráfico queda en blanco —un `<div
 * class="js-plotly-plot">` vacío, sin un solo error a la vista—.
 *
 * Esto tuvo roto todo el modo de prior FIJO (el que no dibuja médula, y el modo
 * por defecto actual): sin médula, `yaxis2` caía a `undefined`. Con médula
 * (`roi_medula`) sí había objeto, y por eso «los análisis viejos se veían y los
 * nuevos no». Reproducido en Plotly puro, fuera de React: `yaxis2: undefined` →
 * excepción; sin la clave → dibuja.
 *
 * Por eso las claves opcionales se AÑADEN sólo cuando tienen valor, en vez de
 * asignarlas a `undefined`.
 */

import type { T2StarPlotData } from 'types/tricomponent.types';

/** Alto del gráfico de decaimiento, en px. Lo usa también el componente. */
export const ALTO_DECAY = 520;
/** Ídem con la leyenda en filas por debajo del eje X. */
export const ALTO_DECAY_LEYENDA_ABAJO = 580;

const MARGEN_T = 50;
const MARGEN_B = 50;
// Título del eje X arriba, leyenda en filas pegada al borde inferior.
const MARGEN_B_LEYENDA = 130;

export interface LayoutOpciones {
  /**
   * Señal del primer eco, en las mismas unidades crudas que `noise_floor`.
   *
   * El eje va en S/S₀ pero `noise_floor` viaja en unidades del escáner. Sin el
   * divisor la banda del piso de ruido se dibujaba en unidades crudas sobre un
   * eje normalizado: con señales de ~1e-4 quedaba delgada como un pelo pegada al
   * cero, invisible —el área del gráfico que menos se veía era justo la que
   * dice «aquí ya no hay señal». Si no se da (o no es > 0) va como siempre.
   */
  s0?: number | null;
  /**
   * Leyenda en filas por debajo del eje X, para hojas angostas. La leyenda
   * vertical por defecto vive a la derecha del área de dibujo: en una hoja de
   * 210 mm se llevaba la cuarta parte del ancho, con la curva apretada al lado.
   */
  leyendaAbajo?: boolean;
}

/** Alto del contenedor del gráfico según cómo vaya la leyenda. */
export function altoDecayLayout(leyendaAbajo: boolean): number {
  return leyendaAbajo ? ALTO_DECAY_LEYENDA_ABAJO : ALTO_DECAY;
}

// Mantener trazas y tooltips en µs. Solo las etiquetas del eje pasan a ms.
function ejeTiempoEco(teUs: number[]) {
  const ecos = [...new Set(teUs)].sort((a, b) => a - b);
  const min = ecos[0];
  const max = ecos[ecos.length - 1];
  // Mismo criterio que _eje_te del informe. Un TE cero debe seguir visible.
  if (ecos.length < 3 || !ecos.every(t => Number.isFinite(t) && t > 0) || max / min < 8) {
    return { title: 'TE (µs)', rangemode: 'tozero', zeroline: false };
  }
  return {
    title: { text: 'TE (ms, escala logarítmica)', standoff: 6 },
    type: 'log',
    // Plotly recibe límites log10 y marcas en las unidades originales.
    range: [Math.log10(min / 1.13), Math.log10(max * 1.10)],
    tickmode: 'array',
    tickvals: ecos,
    ticktext: ecos.map(t => String(Number((t / 1000).toPrecision(6)))),
    tickangle: -45,
    tickfont: { size: 10 },
    automargin: true,
    zeroline: false,
  };
}

export function buildDecayLayout(
  data: T2StarPlotData,
  hayMedula: boolean,
  opciones: LayoutOpciones = {},
): Record<string, unknown> {
  const tipo = data.tipo_tejido
    ? data.tipo_tejido[0].toUpperCase() + data.tipo_tejido.slice(1)
    : '';
  const teMin = data.te_us.length ? Math.min(...data.te_us) : 0;
  const teMax = data.te_us.length ? Math.max(...data.te_us) : 0;

  const layout: Record<string, unknown> = {
    title: {
      text: `<b>T2* Decay</b>${tipo ? `  —  ${tipo}` : ''}  ·  TE ${teMin.toFixed(0)}-${teMax.toFixed(0)} µs`,
      font: { size: 15 },
    },
    xaxis: ejeTiempoEco(data.te_us),
    // Sin unidad: la intensidad MR es arbitraria. Se muestra S/S₀ — así el eje
    // va de 0 a 1 y no aparece el prefijo SI.
    yaxis: { title: 'Normalized signal (S/S₀)', rangemode: 'tozero' },
    legend: { orientation: 'v', x: 1.12, y: 1, xanchor: 'left', bgcolor: 'rgba(255,255,255,0.9)' },
    margin: { l: 70, r: hayMedula ? 100 : 40, t: MARGEN_T, b: MARGEN_B },
    hovermode: 'closest',
    plot_bgcolor: '#fafafa',
    paper_bgcolor: 'white',
  };

  if (opciones.leyendaAbajo) {
    // El borde INFERIOR de la leyenda queda al pie del gráfico y las filas
    // crecen hacia arriba: entren dos o tres, el título del eje X sigue
    // encima de ellas y nada se corta.
    const altoTrazo = ALTO_DECAY_LEYENDA_ABAJO - MARGEN_T - MARGEN_B_LEYENDA;
    layout.legend = {
      orientation: 'h', x: 0, xanchor: 'left',
      y: -(MARGEN_B_LEYENDA / altoTrazo), yanchor: 'bottom',
    };
    layout.margin = { l: 70, r: hayMedula ? 80 : 40, t: MARGEN_T, b: MARGEN_B_LEYENDA };
  }

  // El eje derecho SÓLO existe si hay médula que dibujar contra él.
  if (hayMedula) {
    layout.yaxis2 = {
      title: { text: 'Marrow (S/S₀)', font: { color: '#ff8f00' } },
      tickfont: { color: '#ff8f00' },
      overlaying: 'y',
      side: 'right',
      rangemode: 'tozero',
      showgrid: false,
    };
  }

  // La banda del noise floor sólo si hay noise floor. Mismo motivo: `shapes:
  // undefined` es una clave presente con valor inválido.
  if (data.noise_floor) {
    const { s0 } = opciones;
    layout.shapes = [
      {
        type: 'rect', xref: 'paper', yref: 'y',
        x0: 0, x1: 1, y0: 0,
        y1: typeof s0 === 'number' && isFinite(s0) && s0 > 0 ? data.noise_floor / s0 : data.noise_floor,
        fillcolor: 'rgba(231, 76, 60, 0.06)', line: { width: 0 },
      },
    ];
  }

  return layout;
}

/** ¿Hay serie de médula que dibujar contra el eje Y derecho? */
export function hayMedula(data: T2StarPlotData): boolean {
  return (data.marrow_signal?.length ?? 0) > 0;
}
