'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * HistogramDataTable
 * ==================
 * Los datos EXACTOS del gráfico «Distribución T2* (µs) — histogramas
 * superpuestos»: los bins y conteos tal como los devuelve
 * GET /t2-map/{id}/stats, una fila por bin. Cada fila lleva el id del análisis
 * y el del sujeto de prueba, para cruzarla con el Excel y con el resto de los
 * datos del estudio. El cálculo de las filas vive en `histogramData.ts`.
 *
 * Plegable: cerrada no ocupa sitio junto al gráfico.
 */

import { useState } from 'react';
import { MdContentCopy, MdExpandLess, MdExpandMore } from 'react-icons/md';

import {
  CABECERA_HISTOGRAMA,
  HistogramSeries,
  filasComoTexto,
  filasDeHistograma,
  totalesDeHistograma,
} from 'components/admin/mapas-t2/histogramData';

function fmtUs(v: number): string {
  return v.toLocaleString(currentRegion(), { maximumFractionDigits: 2 });
}

function fmtPct(v: number): string {
  return v.toLocaleString(currentRegion(), { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

interface Props {
  series: HistogramSeries[];
  /** Id del sujeto de prueba (carpeta sin el prefijo horario). */
  idSujeto?: string | null;
  titulo?: string;
}

export default function HistogramDataTable({ series, idSujeto, titulo }: Props) {
  const uiText = useUiText();
  const [open, setOpen] = useState(false);
  const [copiado, setCopiado] = useState(false);

  const filas = filasDeHistograma(series);
  if (filas.length === 0) return null;

  async function copiar() {
    try {
      await navigator.clipboard.writeText(filasComoTexto(filas, idSujeto));
      setCopiado(true);
      setTimeout(() => setCopiado(false), 2000);
    } catch {
      /* portapapeles no disponible */
    }
  }

  const celda = 'px-2 py-1 whitespace-nowrap text-right';
  return (
    <div className="rounded-md border border-gray-200 bg-white dark:bg-navy-800 dark:border-navy-600">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left hover:bg-gray-50 dark:hover:bg-navy-700/50"
      >
        <span className="text-sm font-semibold text-gray-700 dark:text-gray-200">
          {uiText(titulo) ?? uiText("Datos del histograma")}
          <span className="ml-2 text-xs font-normal text-gray-500 dark:text-gray-400">
            — {filas.length} {uiText("filas (una por bin y serie)")}
          </span>
        </span>
        <span className="inline-flex items-center gap-1 whitespace-nowrap text-xs text-brand-600 dark:text-brand-300">
          {open ? <><MdExpandLess /> {uiText("Ocultar")}</> : <><MdExpandMore /> {uiText("Ver tabla")}</>}
        </span>
      </button>

      {open && (
        <div className="border-t border-gray-100 px-3 pb-3 pt-2 dark:border-navy-700">
          <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-gray-600 dark:text-gray-300">
            <span>{totalesDeHistograma(series)}</span>
            {idSujeto && (
              <span>
                {uiText("Sujeto de prueba:")} <code className="font-mono">{idSujeto}</code>
              </span>
            )}
            <button
              type="button"
              onClick={copiar}
              className="ml-auto inline-flex items-center gap-1 rounded border border-gray-200 bg-white px-2 py-1 text-xs text-gray-700 hover:bg-gray-50 dark:bg-navy-700 dark:text-gray-300 dark:border-navy-600"
              title={uiText("Copia las filas separadas por tabulador: se pegan directo en Excel")}
            >
              <MdContentCopy /> {copiado ? uiText("Copiado") : uiText("Copiar como tabla")}
            </button>
          </div>
          <div className="max-h-80 overflow-auto rounded border border-gray-200 dark:border-navy-600">
            <table className="min-w-full text-xs">
              <thead className="sticky top-0 bg-gray-50 text-gray-600 dark:bg-navy-700 dark:text-gray-300">
                <tr>
                  {CABECERA_HISTOGRAMA.map((c, i) => (
                    <th
                      key={c}
                      className={`${i >= 4 ? 'text-right' : 'text-left'} whitespace-nowrap px-2 py-1.5 font-semibold`}
                    >
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100 dark:divide-navy-700">
                {filas.map((f) => (
                  <tr key={`${f.idAnalisis}-${f.bin}`}>
                    <td className="px-2 py-1 whitespace-nowrap">
                      <span
                        className="mr-1.5 inline-block h-2.5 w-2.5 align-middle rounded-sm"
                        style={{ background: f.color, opacity: 0.7 }}
                      />
                      {f.serie}
                    </td>
                    <td className="px-2 py-1 font-mono text-gray-500 dark:text-gray-400 whitespace-nowrap">
                      {idSujeto ?? '—'}
                    </td>
                    <td className="px-2 py-1 font-mono text-gray-500 dark:text-gray-400 whitespace-nowrap">
                      {f.idAnalisis}
                    </td>
                    <td className={celda}>{f.bin}</td>
                    <td className={celda}>{fmtUs(f.desde)}</td>
                    <td className={celda}>{fmtUs(f.hasta)}</td>
                    <td className={celda}>{fmtUs(f.centro)}</td>
                    <td className={`${celda} font-semibold`}>{f.pixeles.toLocaleString(currentRegion())}</td>
                    <td className={celda}>{fmtPct(f.pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-1.5 text-[11px] text-gray-500 dark:text-gray-400">
            {uiText("Bins tal como en el gráfico: intervalos de igual ancho entre el mínimo y el máximo de cada serie (50 por defecto). Los píxeles con ajuste divergido no entran. Lo mismo, hoja")}
            <code> Distribucion</code> {uiText("del Excel de cada análisis.")}
          </p>
        </div>
      )}
    </div>
  );
}
