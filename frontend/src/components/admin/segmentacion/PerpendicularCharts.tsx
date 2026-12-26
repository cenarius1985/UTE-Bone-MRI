'use client';

/**
 * PerpendicularCharts
 * ===================
 * Los tres gráficos enlazados del método PERPENDICULAR de grosor cortical
 * (textos en inglés, como el resto de las figuras de análisis):
 *
 *   1. Cortical thickness along the bone edge — al hacer click en un punto se
 *      elige el perfil que muestra el gráfico 3.
 *   2. Distribution of the valid thicknesses.
 *   3. Intensity profile — del perfil elegido, o del representativo.
 *
 * Las trazas y los layouts salen de perpendicularChartLayout (puro y probado);
 * acá sólo el render con Plotly en cliente. Los valores numéricos van en las
 * tarjetas de afuera (PerpendicularResultado), no encima de los gráficos.
 */

import { useLabels } from 'components/Language';
import dynamic from 'next/dynamic';
import { useMemo } from 'react';

import { CONFIG_GRAFICOS, graficosPerpendicular } from 'components/admin/segmentacion/perpendicularChartLayout';
import type { PerpendicularResponse } from 'types/segmentacion.types';

// Plotly SOLO en cliente (no SSR), con el bundle min: mismo modismo que
// T2StarPlotlyChart.
const Plot = dynamic(
  async () => {
    const [{ default: Plotly }, { default: createPlotlyComponent }] = await Promise.all([
      import('plotly.js-dist-min'),
      import('react-plotly.js/factory'),
    ]);
    return createPlotlyComponent(Plotly as any);
  },
  { ssr: false, loading: () => <div className="flex h-[320px] items-center justify-center text-sm text-gray-400"><ChartLoading /></div> },
) as any;

interface Props {
  resultado: PerpendicularResponse;
  /** Perfil whose intensities are shown in the third chart; null = the representative one. */
  perfilElegido: number | null;
  onElegirPerfil?: (indice: number | null) => void;
}

const MARCO = 'rounded-lg border border-gray-200 bg-white dark:border-navy-700';

export default function PerpendicularCharts({ resultado, perfilElegido, onElegirPerfil }: Props) {
  const tr = useLabels();
  const { params, pixel_spacing_mm: spacing } = resultado;
  const g = useMemo(
    () => {
      const charts = graficosPerpendicular(resultado, spacing, params, perfilElegido);
      // The builder returns fresh chart objects. Only translate their presentation fields.
      for (const {layout, trazas} of [charts.borde, charts.histograma, charts.perfil]) {
        layout.title.text = layout.title.text.replace(/<b>(.*?)<\/b>/, (_, title) =>
          '<b>' + tr(title).replace('Intensity profile', tr('Intensity profile')).replace(' — profile ', ' — ' + tr('Profile').toLowerCase() + ' ') + '</b>');
        for (const axis of [layout.xaxis, layout.yaxis]) {
          if (typeof axis.title === 'string') axis.title = tr(axis.title);
        }
        for (const item of [...trazas, ...(layout.annotations || [])]) {
          for (const field of ['text', 'name', 'hovertemplate']) {
            const text = item[field];
            if (typeof text === 'string') {
              item[field] = tr(text).replace(/\b(Profiles?|Distance|Thickness|Intensity|Threshold|Mean|Median)\b/g, tr)
                .replace('thickness =', tr('Thickness').toLowerCase() + ' =');
            }
          }
        }
      }
      return charts;
    },
    [resultado, spacing, params, perfilElegido, tr],
  );

  return (
    <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
      <div className={MARCO}>
        <Plot
          data={g.borde.trazas} layout={g.borde.layout} config={CONFIG_GRAFICOS} useResizeHandler
          style={{ width: '100%' }}
          onClick={(e: { points: { customdata: unknown[] }[] }) => {
            // customdata[0] = índice del perfil (lo pone graficoBorde)
            const i = e.points?.[0]?.customdata?.[0];
            if (typeof i === 'number') onElegirPerfil?.(i);
          }}
        />
      </div>
      <div className={MARCO}>
        <Plot
          data={g.histograma.trazas} layout={g.histograma.layout} config={CONFIG_GRAFICOS}
          useResizeHandler style={{ width: '100%' }}
        />
      </div>
      <div className={`${MARCO} lg:col-span-2`}>
        {g.hayPerfil ? (
          <Plot
            data={g.perfil.trazas} layout={g.perfil.layout} config={CONFIG_GRAFICOS}
            useResizeHandler style={{ width: '100%' }}
          />
        ) : (
          // vista previa: sólo trae las intensidades de un perfil por pedido
          <div className="flex h-[320px] items-center justify-center px-6 text-center text-sm text-gray-400">
            {tr('Perfil de intensidad. Selecciona un punto del primer gráfico para ver su perfil.')}
          </div>
        )}
      </div>
    </div>
  );
}

function ChartLoading() {
  const tr = useLabels();
  return <>{tr('Cargando gráfico…')}</>;
}
