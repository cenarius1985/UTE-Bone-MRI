'use client';
import { useUiText } from 'components/Language';
import Card from 'components/card';
import { MdPeople, MdCake, MdMonitorWeight, MdMedication } from 'react-icons/md';

interface SujetosTableProps {
  totalPacientes: number;
  edadMedia: number;
  imcMedio: number;
  porcentajeFarmaco: number;
}

const SujetosTable = ({
  totalPacientes,
  edadMedia,
  imcMedio,
  porcentajeFarmaco,
}: SujetosTableProps) => {
  const uiText = useUiText();
  const metrics = [
    {
      icon: <MdPeople className="h-5 w-5" />,
      label: 'Total pacientes',
      value: totalPacientes || 0,
      unit: '',
    },
    {
      icon: <MdCake className="h-5 w-5" />,
      label: 'Edad media',
      value: edadMedia ? edadMedia.toFixed(1) : 'N/A',
      unit: edadMedia ? ' anos' : '',
    },
    {
      icon: <MdMonitorWeight className="h-5 w-5" />,
      label: 'IMC medio',
      value: imcMedio ? imcMedio.toFixed(1) : 'N/A',
      unit: imcMedio ? ' kg/m2' : '',
    },
    {
      icon: <MdMedication className="h-5 w-5" />,
      label: 'Con farmaco',
      value: porcentajeFarmaco ? porcentajeFarmaco.toFixed(0) : '0',
      unit: '%',
    },
  ];

  return (
    <Card extra="w-full p-4">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h4 className="text-xl font-bold text-navy-700 dark:text-white">
            {uiText("Resumen de Sujetos")}
          </h4>
          <p className="mt-1 text-sm text-gray-500">
            {uiText("Datos demograficos generales del estudio")}
          </p>
        </div>
        <a
          href="/admin/registro-pacientes"
          className="text-sm font-medium text-brand-500 hover:text-brand-600 dark:text-brand-400"
        >
          {uiText("Ver registro completo de pacientes →")}
        </a>
      </div>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        {metrics.map((m) => (
          <div
            key={m.label}
            className="flex flex-col items-center rounded-[16px] bg-lightPrimary p-4 dark:bg-navy-700"
          >
            <div className="mb-2 flex items-center justify-center text-brand-500 dark:text-white">
              {m.icon}
            </div>
            <p className="text-2xl font-bold text-navy-700 dark:text-white">
              {m.value}
              <span className="text-sm font-normal text-gray-500">{uiText(m.unit)}</span>
            </p>
            <p className="mt-1 text-xs text-gray-500">{uiText(m.label)}</p>
          </div>
        ))}
      </div>
    </Card>
  );
};

export default SujetosTable;
