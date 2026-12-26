'use client';
import { useUiText } from 'components/Language';
import Card from 'components/card';
import type { T2Stats } from 'types/dashboard';

interface T2StarSummaryProps {
  t2star: T2Stats;
}

interface ReferenceRange {
  label: string;
  key: 'bw' | 'pw' | 'bm' | 'mono';
  min: number;
  max: number;
}

const REFERENCES: ReferenceRange[] = [
  { label: 'Bound Water (BW)', key: 'bw', min: 300, max: 600 },
  { label: 'Pore Water (PW)', key: 'pw', min: 1000, max: 5000 },
  { label: 'Bone Marrow (BM)', key: 'bm', min: 30000, max: 120000 },
  { label: 'Mono T2*', key: 'mono', min: 1000, max: 8000 },
];

function getMediaAndSd(
  t2star: T2Stats,
  key: string,
): { media: number; sd: number } {
  switch (key) {
    case 'bw':
      return { media: t2star.t2_bw_media, sd: t2star.t2_bw_sd };
    case 'pw':
      return { media: t2star.t2_pw_media, sd: t2star.t2_pw_sd };
    case 'bm':
      return { media: t2star.t2_bm_media, sd: t2star.t2_bm_sd };
    case 'mono':
      return { media: t2star.t2_mono_media, sd: t2star.t2_mono_sd };
    default:
      return { media: 0, sd: 0 };
  }
}

function getEstado(
  value: number,
  min: number,
  max: number,
): { label: string; color: string } {
  if (value === 0) return { label: 'N/A', color: 'bg-gray-200 text-gray-600' };
  const marginLow = min * 0.8;
  const marginHigh = max * 1.2;
  if (value >= min && value <= max) {
    return { label: 'Normal', color: 'bg-green-100 text-green-700' };
  }
  if (value >= marginLow && value <= marginHigh) {
    return { label: 'Limitrofe', color: 'bg-orange-100 text-orange-700' };
  }
  return { label: 'Fuera de rango', color: 'bg-red-100 text-red-700' };
}

const T2StarSummary = ({ t2star }: T2StarSummaryProps) => {
  const uiText = useUiText();
  if (!t2star) return null;

  /*
    PRD 15: las medias ya no promedian todo. Sobre QUÉ n están — y qué
    quedó fuera (recalcs del masivo, sujetos del banco, ajustes con
    parámetros en tope) — tiene que estar al lado del número, no en la
    documentación: una media de 3 análisis y una de 300 se leen igual si
    el n no viaja.
  */
  const nUsados = t2star.n_usados ?? t2star.total_analisis;
  const exclusiones: string[] = [];
  if (t2star.n_no_fiable) exclusiones.push(`${t2star.n_no_fiable} no fiables`);
  if (t2star.n_recalculos) exclusiones.push(`${t2star.n_recalculos} recálculos`);
  if (t2star.n_banco) exclusiones.push(`${t2star.n_banco} banco`);

  const rec3 = t2star.por_recomendado?.['3-Comp-CS'] ?? 0;
  const rec2 = t2star.por_recomendado?.['2-Comp-CS'] ?? 0;
  const sinVeredicto = t2star.n_sin_veredicto ?? 0;
  const nPodados = t2star.n_pool_podado ?? 0;
  const hayVeredicto = rec3 + rec2 + sinVeredicto > 0;

  return (
    <Card extra="w-full p-4">
      <div className="mb-4 w-full text-left">
        <h4 className="text-xl font-bold text-navy-700 dark:text-white">
          {uiText("Resumen T2* por Compartimento")}
        </h4>
        <p className="mt-1 text-sm text-gray-500">
          {uiText("Medias sobre")} <b>{nUsados}</b> {uiText("análisis originales fiables")}
          {exclusiones.length > 0 && (
            <> {uiText("· excluidos:")} {exclusiones.join(', ')}</>
          )}
          {t2star.n_sin_evaluar ? (
            <> · {t2star.n_sin_evaluar} {uiText("previos sin evaluar (cuentan)")}</>
          ) : null}
        </p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-200 dark:border-navy-600">
              <th className="px-3 py-2 text-left font-medium text-gray-600 dark:text-gray-300">
                Compartimento
              </th>
              <th className="px-3 py-2 text-right font-medium text-gray-600 dark:text-gray-300">
                {uiText("Media (us)")}
              </th>
              <th className="px-3 py-2 text-right font-medium text-gray-600 dark:text-gray-300">
                SD
              </th>
              <th className="px-3 py-2 text-center font-medium text-gray-600 dark:text-gray-300">
                {uiText("Referencia")}
              </th>
              <th className="px-3 py-2 text-center font-medium text-gray-600 dark:text-gray-300">
                {uiText("Estado")}
              </th>
            </tr>
          </thead>
          <tbody>
            {REFERENCES.map((ref) => {
              const { media, sd } = getMediaAndSd(t2star, ref.key);
              const estado = getEstado(media, ref.min, ref.max);
              return (
                <tr
                  key={ref.key}
                  className="border-b border-gray-100 dark:border-navy-700"
                >
                  <td className="px-3 py-2 font-medium text-navy-700 dark:text-white">
                    {uiText(ref.label)}
                  </td>
                  <td className="px-3 py-2 text-right text-gray-700 dark:text-gray-300">
                    {media === 0 ? 'N/A' : media.toFixed(1)}
                  </td>
                  <td className="px-3 py-2 text-right text-gray-700 dark:text-gray-300">
                    {sd === 0 ? 'N/A' : sd.toFixed(1)}
                  </td>
                  <td className="px-3 py-2 text-center text-gray-500 dark:text-gray-400">
                    {ref.min.toLocaleString()} - {ref.max.toLocaleString()}
                  </td>
                  <td className="px-3 py-2 text-center">
                    <span
                      className={`inline-block rounded-full px-2 py-0.5 text-xs font-semibold ${estado.color}`}
                    >
                      {uiText(estado.label)}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/*
        Veredicto AICc (PRD 13/15): qué modelo respaldan los datos en el
        conjunto. El protocolo reporta tricomp, pero si la mayoría de los
        análisis recomienda 2-comp, eso ES un hallazgo del estudio — hasta
        ahora era invisible fuera del panel análisis por análisis.
      */}
      {hayVeredicto && (
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-gray-100 dark:border-navy-700 pt-3">
          <span className="text-xs font-semibold uppercase tracking-wide text-gray-500 dark:text-gray-400">
            {uiText("Veredicto AICc")}
          </span>
          <span className="rounded-full bg-orange-100 px-2.5 py-0.5 text-xs font-semibold text-orange-700 dark:bg-orange-500/20 dark:text-orange-300">
            3-Comp: {rec3}
          </span>
          <span className="rounded-full bg-blue-100 px-2.5 py-0.5 text-xs font-semibold text-blue-700 dark:bg-blue-500/20 dark:text-blue-300">
            2-Comp: {rec2}
          </span>
          {sinVeredicto > 0 && (
            <span className="rounded-full bg-gray-100 px-2.5 py-0.5 text-xs font-medium text-gray-500 dark:bg-navy-700 dark:text-gray-400">
              {uiText("sin veredicto:")} {sinVeredicto}
            </span>
          )}
          {nPodados > 0 && (
            <span
              className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-700 dark:bg-amber-500/20 dark:text-amber-300"
              title={uiText("Análisis donde la poda por parsimonia eliminó al menos un pool (fracción fijada en 0)")}
            >
              ⚠ {nPodados} {uiText("con pool podado")}
            </span>
          )}
        </div>
      )}
    </Card>
  );
};

export default T2StarSummary;
