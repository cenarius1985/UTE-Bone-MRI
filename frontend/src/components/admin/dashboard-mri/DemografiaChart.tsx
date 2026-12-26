'use client';
import { useUiText } from 'components/Language';
import dynamic from 'next/dynamic';
import Card from 'components/card';

const Chart = dynamic(() => import('react-apexcharts'), { ssr: false });

interface DemografiaChartProps {
  porSexo: Record<string, number>;
  porSitio: Record<string, number>;
}

const SEXO_COLORS = ['#4318FF', '#E31A1A'];
const SITIO_COLORS = ['#01B574', '#FFB547', '#7551FF'];

const DemografiaChart = ({ porSexo, porSitio }: DemografiaChartProps) => {
  const uiText = useUiText();
  const sexoEntries = porSexo ? Object.entries(porSexo) : [];
  const sitioEntries = porSitio ? Object.entries(porSitio) : [];

  const sexoTotal = sexoEntries.reduce((a, [, v]) => a + v, 0);
  const sitioTotal = sitioEntries.reduce((a, [, v]) => a + v, 0);

  const sexoOptions: ApexCharts.ApexOptions = {
    labels: sexoEntries.map(([k]) => k),
    colors: SEXO_COLORS,
    chart: { type: 'pie' },
    legend: { show: true, position: 'bottom' },
    dataLabels: { enabled: true },
    tooltip: { enabled: true, theme: 'dark' },
    states: { hover: { filter: { type: 'none' } } },
  };

  const sitioOptions: ApexCharts.ApexOptions = {
    labels: sitioEntries.map(([k]) => k),
    colors: SITIO_COLORS,
    chart: { type: 'pie' },
    legend: { show: true, position: 'bottom' },
    dataLabels: { enabled: true },
    tooltip: { enabled: true, theme: 'dark' },
    states: { hover: { filter: { type: 'none' } } },
  };

  return (
    <Card extra="w-full p-4">
      <div className="mb-4 w-full text-left">
        <h4 className="text-xl font-bold text-navy-700 dark:text-white">
          {uiText("Demografia de Pacientes")}
        </h4>
        <p className="mt-1 text-sm text-gray-500">
          {uiText("Distribucion por sexo y sitio anatomico")}
        </p>
      </div>
      <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
        <div className="flex flex-col items-center">
          <p className="mb-2 text-sm font-medium text-gray-600 dark:text-gray-300">
            {uiText("Por Sexo")}
          </p>
          <div className="h-[220px] w-full">
            {sexoTotal > 0 ? (
              <Chart
                options={sexoOptions}
                series={sexoEntries.map(([, v]) => v)}
                type="pie"
                width="100%"
                height="100%"
              />
            ) : (
              <div className="flex h-full items-center justify-center">
                <p className="text-sm text-gray-400">{uiText("Sin datos")}</p>
              </div>
            )}
          </div>
        </div>
        <div className="flex flex-col items-center">
          {/*
            Sitios MEDIDOS: sujetos con ≥1 análisis por sitio efectivo
            (tibia / peroné) — el registro declara un único sitio de ficha
            ('Tibia' en todos) y el donut salía 100 % mentiroso. Un sujeto
            medido en ambos sitios cuenta en los dos.
          */}
          <p className="mb-2 text-sm font-medium text-gray-600 dark:text-gray-300">
            {uiText("Por Sitio Anatómico (medido)")}
          </p>
          <div className="h-[220px] w-full">
            {sitioTotal > 0 ? (
              <Chart
                options={sitioOptions}
                series={sitioEntries.map(([, v]) => v)}
                type="pie"
                width="100%"
                height="100%"
              />
            ) : (
              <div className="flex h-full items-center justify-center">
                <p className="text-sm text-gray-400">{uiText("Sin datos")}</p>
              </div>
            )}
          </div>
        </div>
      </div>
    </Card>
  );
};

export default DemografiaChart;
