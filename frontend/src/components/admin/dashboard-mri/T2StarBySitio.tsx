'use client';
import { useUiText } from 'components/Language';
import dynamic from 'next/dynamic';
import Card from 'components/card';

const Chart = dynamic(() => import('react-apexcharts'), { ssr: false });

interface T2StarBySitioProps {
  porSitio: Record<string, { t2_bw_media: number; t2_pw_media: number; n: number }>;
}

const T2StarBySitio = ({ porSitio }: T2StarBySitioProps) => {
  const uiText = useUiText();
  const entries = porSitio ? Object.entries(porSitio) : [];

  if (entries.length === 0) {
    return (
      <Card extra="w-full p-4">
        <div className="mb-4 w-full text-left">
          <h4 className="text-xl font-bold text-navy-700 dark:text-white">
            {uiText("T2* por Sitio Anatomico")}
          </h4>
          <p className="mt-1 text-sm text-gray-500">
            {uiText("Comparacion de valores T2* entre sitios")}
          </p>
        </div>
        <div className="flex h-[250px] items-center justify-center">
          <p className="text-sm text-gray-400">{uiText("Sin datos")}</p>
        </div>
      </Card>
    );
  }

  const siteNames = entries.map(([k]) => k);
  const bwValues = entries.map(([, v]) => v.t2_bw_media || 0);
  const pwValues = entries.map(([, v]) => v.t2_pw_media || 0);
  const nValues = entries.map(([, v]) => v.n || 0);

  const subtitle = siteNames
    .map((name, i) => `${name} (n=${nValues[i]})`)
    .join(' | ');

  const series = [
    { name: 'T2* BW', data: bwValues },
    { name: 'T2* PW', data: pwValues },
  ];

  const options: ApexCharts.ApexOptions = {
    chart: { type: 'bar', toolbar: { show: false } },
    colors: ['#4318FF', '#01B574'],
    xaxis: {
      categories: siteNames,
      labels: {
        style: { colors: '#A3AED0', fontSize: '12px', fontWeight: '500' },
      },
      axisBorder: { show: false },
      axisTicks: { show: false },
    },
    yaxis: {
      title: { text: 'us', style: { color: '#A3AED0' } },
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
      bar: { borderRadius: 6, columnWidth: '50%' },
    },
    dataLabels: { enabled: false },
    legend: { show: true, position: 'top' },
    tooltip: { theme: 'dark' },
  };

  return (
    <Card extra="w-full p-4">
      <div className="mb-4 w-full text-left">
        <h4 className="text-xl font-bold text-navy-700 dark:text-white">
          {uiText("T2* por Sitio Anatomico")}
        </h4>
        <p className="mt-1 text-sm text-gray-500">{uiText(subtitle)}</p>
      </div>
      <div className="h-[300px] w-full">
        <Chart options={options} series={series} type="bar" width="100%" height="100%" />
      </div>
    </Card>
  );
};

export default T2StarBySitio;
