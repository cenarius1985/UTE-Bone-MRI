'use client';
import { useUiText } from 'components/Language';
import dynamic from 'next/dynamic';
import Card from 'components/card';

const Chart = dynamic(() => import('react-apexcharts'), { ssr: false });

interface PipelineDonutProps {
  porEstado: Record<string, number>;
}

const STATE_COLORS: Record<string, string> = {
  completado: '#4318FF',
  pendiente: '#FFB547',
  reconstruyendo: '#01B574',
  error: '#E31A1A',
};

const PipelineDonut = ({ porEstado }: PipelineDonutProps) => {
  const uiText = useUiText();
  const entries = porEstado ? Object.entries(porEstado) : [];
  const labels = entries.map(([k]) => k);
  const series = entries.map(([, v]) => v);
  const colors = labels.map((l) => STATE_COLORS[l] || '#A3AED0');
  const total = series.reduce((a, b) => a + b, 0);

  if (total === 0) {
    return (
      <Card extra="w-full p-4 flex flex-col items-center">
        <div className="mb-4 w-full text-left">
          <h4 className="text-xl font-bold text-navy-700 dark:text-white">
            {uiText("Pipeline de Estudios")}
          </h4>
          <p className="mt-1 text-sm text-gray-500">
            {uiText("Estado actual de los estudios MRI-UTE")}
          </p>
        </div>
        <div className="flex h-[250px] w-full items-center justify-center">
          <p className="text-sm text-gray-400">{uiText("Sin datos")}</p>
        </div>
      </Card>
    );
  }

  const options: ApexCharts.ApexOptions = {
    labels,
    colors,
    chart: { type: 'donut' },
    states: { hover: { filter: { type: 'none' } } },
    legend: { show: true, position: 'bottom' },
    dataLabels: { enabled: true },
    plotOptions: {
      pie: {
        donut: {
          size: '55%',
          labels: {
            show: true,
            total: {
              show: true,
              label: 'Total',
              formatter: () => String(total),
            },
          },
        },
      },
    },
    tooltip: { enabled: true, theme: 'dark' },
    fill: { colors },
  };

  return (
    <Card extra="w-full p-4 flex flex-col items-center">
      <div className="mb-4 w-full text-left">
        <h4 className="text-xl font-bold text-navy-700 dark:text-white">
          {uiText("Pipeline de Estudios")}
        </h4>
        <p className="mt-1 text-sm text-gray-500">
          {uiText("Estado actual de los estudios MRI-UTE")}
        </p>
      </div>
      <div className="h-[250px] w-full">
        <Chart options={options} series={series} type="donut" width="100%" height="100%" />
      </div>
    </Card>
  );
};

export default PipelineDonut;
