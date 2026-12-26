'use client';
import { useUiText } from 'components/Language';
import dynamic from 'next/dynamic';
import Card from 'components/card';

const Chart = dynamic(() => import('react-apexcharts'), { ssr: false });

interface AdquisicionesChartProps {
  adquisicionesPorMes: { mes: string; n: number }[];
  estudiosPorMes: { mes: string; n: number }[];
}

const AdquisicionesChart = ({
  adquisicionesPorMes,
  estudiosPorMes,
}: AdquisicionesChartProps) => {
  const uiText = useUiText();
  const adq = adquisicionesPorMes || [];
  const est = estudiosPorMes || [];

  // Merge all month labels and sort
  const allMonths = Array.from(
    new Set([...adq.map((a) => a.mes), ...est.map((e) => e.mes)]),
  ).sort();

  const adqMap = new Map(adq.map((a) => [a.mes, a.n]));
  const estMap = new Map(est.map((e) => [e.mes, e.n]));

  const series = [
    {
      name: 'Pacientes',
      data: allMonths.map((m) => adqMap.get(m) || 0),
    },
    {
      name: 'Estudios',
      data: allMonths.map((m) => estMap.get(m) || 0),
    },
  ];

  const total = series[0].data.reduce((a, b) => a + b, 0) +
    series[1].data.reduce((a, b) => a + b, 0);

  if (allMonths.length === 0 || total === 0) {
    return (
      <Card extra="w-full p-4">
        <div className="mb-4 w-full text-left">
          <h4 className="text-xl font-bold text-navy-700 dark:text-white">
            {uiText("Adquisiciones por Mes")}
          </h4>
          <p className="mt-1 text-sm text-gray-500">
            {uiText("Pacientes y estudios registrados mensualmente")}
          </p>
        </div>
        <div className="flex h-[250px] items-center justify-center">
          <p className="text-sm text-gray-400">{uiText("Sin datos")}</p>
        </div>
      </Card>
    );
  }

  const options: ApexCharts.ApexOptions = {
    chart: { type: 'bar', toolbar: { show: false } },
    colors: ['#4318FF', '#01B574'],
    xaxis: {
      categories: allMonths,
      labels: {
        style: { colors: '#A3AED0', fontSize: '12px', fontWeight: '500' },
      },
      axisBorder: { show: false },
      axisTicks: { show: false },
    },
    yaxis: {
      labels: {
        style: { colors: '#CBD5E0', fontSize: '12px' },
      },
    },
    grid: {
      show: true,
      strokeDashArray: 5,
      borderColor: '#E2E8F0',
      yaxis: { lines: { show: true } },
      xaxis: { lines: { show: false } },
    },
    plotOptions: {
      bar: { borderRadius: 6, columnWidth: '45%' },
    },
    dataLabels: { enabled: false },
    legend: { show: true, position: 'top' },
    tooltip: { theme: 'dark' },
  };

  return (
    <Card extra="w-full p-4">
      <div className="mb-4 w-full text-left">
        <h4 className="text-xl font-bold text-navy-700 dark:text-white">
          {uiText("Adquisiciones por Mes")}
        </h4>
        <p className="mt-1 text-sm text-gray-500">
          {uiText("Pacientes y estudios registrados mensualmente")}
        </p>
      </div>
      <div className="h-[300px] w-full">
        <Chart options={options} series={series} type="bar" width="100%" height="100%" />
      </div>
    </Card>
  );
};

export default AdquisicionesChart;
