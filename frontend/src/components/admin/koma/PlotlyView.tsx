'use client';

import { currentText } from 'components/Language';
/**
 * PlotlyView — wrapper de react-plotly.js con SSR desactivado.
 * Plotly accede a `window`/`document`, por lo que NO puede renderizarse en el servidor.
 *
 * IMPORTANTE: las figuras de KomaMRIPlots traen `width`/`height` FIJOS en su layout,
 * lo que hace que desborden el contenedor (y se solapen con otros elementos).
 * Aquí se ELIMINAN esos campos y se fuerza `autosize` + responsive para que el
 * gráfico se ajuste a su caja (height del contenedor) y reaccione a los cambios.
 */

import dynamic from 'next/dynamic';

// Plotly SOLO en cliente (no SSR). Factory con plotly.js-dist-min (el proyecto NO
// tiene 'plotly.js/dist/plotly'), igual que el chart del tricomponente.
const Plot = dynamic(
  async () => {
    const [{ default: Plotly }, { default: createPlotlyComponent }] = await Promise.all([
      import('plotly.js-dist-min'),
      import('react-plotly.js/factory'),
    ]);
    return createPlotlyComponent(Plotly as any);
  },
  { ssr: false, loading: () => <div className="flex h-full items-center justify-center text-sm text-gray-400">{currentText("Cargando gráfico…")}</div> },
);

interface PlotlyViewProps {
  data: any[];
  layout?: Partial<Record<string, any>>;
  config?: Partial<Record<string, any>>;
  className?: string;
  style?: React.CSSProperties;
}

export default function PlotlyView({
  data,
  layout = {},
  config = { responsive: true, displaylogo: false },
  className,
  style,
}: PlotlyViewProps) {
  // Quitar dimensiones fijas que trae la figura de KomaMRIPlots y forzar autosize.
  const restLayout: Record<string, any> = { ...(layout ?? {}) };
  delete restLayout.width;
  delete restLayout.height;
  const mergedLayout = {
    margin: { l: 40, r: 20, t: 30, b: 40 },
    ...restLayout,
    autosize: true,
  };

  return (
    <div
      className={className}
      style={{ height: 360, width: '100%', overflow: 'hidden', ...style }}
    >
      {/* @ts-ignore — tipos de react-plotly.js no son estrictos */}
      <Plot
        data={data}
        layout={mergedLayout}
        config={config}
        useResizeHandler
        style={{ width: '100%', height: '100%' }}
      />
    </div>
  );
}
