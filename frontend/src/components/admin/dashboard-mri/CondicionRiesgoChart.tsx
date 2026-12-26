'use client';
import { useUiText } from 'components/Language';
import dynamic from 'next/dynamic';
import Card from 'components/card';

const Chart = dynamic(() => import('react-apexcharts'), { ssr: false });

interface CondicionRiesgoChartProps {
  porCondicion: Record<string, number>;
}

const CondicionRiesgoChart = ({ porCondicion }: CondicionRiesgoChartProps) => {
  const uiText = useUiText();
  const entries = porCondicion ? Object.entries(porCondicion) : [];

  // Sort descending by count
  const sorted = [...entries].sort((a, b) => b[1] - a[1]);
  const labels = sorted.map(([k]) => k);
  const values = sorted.map(([, v]) => v);
  const total = values.reduce((a, b) => a + b, 0);

  if (labels.length === 0 || total === 0) {
    return (
      <Card extra="w-full p-4">
        <div className="mb-4 w-full text-left">
          <h4 className="text-xl font-bold text-navy-700 dark:text-white">
            {uiText("Condiciones de Riesgo")}
          </h4>
          <p className="mt-1 text-sm text-gray-500">
            {uiText("Distribucion de condiciones clinicas")}
          </p>
        </div>
        <div className="flex h-[250px] items-center justify-center">
          <p className="text-sm text-gray-400">{uiText("Sin datos")}</p>
        </div>
      </Card>
    );
  }

  const series = [{ name: 'Pacientes', data: values }];

  const options: ApexCharts.ApexOptions = {
    chart: { type: 'bar', toolbar: { show: false } },
    colors: ['#7551FF'],
    plotOptions: {
      bar: { horizontal: true, borderRadius: 4, barHeight: '60%' },
    },
    xaxis: {
      categories: labels,
      labels: {
        style: { colors: '#A3AED0', fontSize: '12px' },
      },
    },
    yaxis: {
      labels: {
        style: { colors: '#A3AED0', fontSize: '12px' },
      },
    },
    grid: {
      show: true,
      strokeDashArray: 5,
      borderColor: '#E2E8F0',
      xaxis: { lines: { show: true } },
      yaxis: { lines: { show: false } },
    },
    dataLabels: { enabled: true, style: { fontSize: '11px' } },
    tooltip: { theme: 'dark' },
  };

  return (
    <Card extra="w-full p-4">
      <div className="mb-4 w-full text-left">
        <h4 className="text-xl font-bold text-navy-700 dark:text-white">
          {uiText("Condiciones de Riesgo")}
        </h4>
        <p className="mt-1 text-sm text-gray-500">
          {uiText("Distribucion de condiciones clinicas")}
        </p>
      </div>
      <div className="h-[250px] w-full">
        <Chart options={options} series={series} type="bar" width="100%" height="100%" />
      </div>
    </Card>
  );
};

export default CondicionRiesgoChart;
