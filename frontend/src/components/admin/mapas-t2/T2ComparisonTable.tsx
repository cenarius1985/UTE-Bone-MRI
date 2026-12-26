'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * T2ComparisonTable
 * =================
 * Tabla comparativa de stats (mean / median / percentiles / R²) de hasta 3
 * mapas T2 (Total / Water / Fat). Llama a GET /t2-map/comparison.
 *
 * Si los 3 IDs disponibles, también renderiza un histograma superpuesto
 * (con su tabla de datos plegable) y los enlaces al Excel y al informe PDF
 * de cada serie.
 */

import { useEffect, useState } from 'react';
import { MdFileDownload, MdOpenInNew, MdPictureAsPdf } from 'react-icons/md';

import HistogramDataTable from 'components/admin/mapas-t2/HistogramDataTable';
import type { HistogramSeries } from 'components/admin/mapas-t2/histogramData';
import { MapasT2Service } from 'services/mapasT2.service';
import type {
  ComparisonResponse,
  T2HistogramData,
  T2StatsResponse,
} from 'types/mapasT2.types';

interface Props {
  t2Id?: string;
  t2WaterId?: string;
  t2FatId?: string;
  /** Id del sujeto de prueba (carpeta de reconstrucción sin el prefijo horario):
   *  es la clave con la que se cruzan los datos entre análisis y con el Excel. */
  idSujeto?: string | null;
  /** Callback opcional — el padre recibe la ComparisonResponse cuando se carga.
   *  Usado por T2LLMAnalysisCard para construir el prompt sin re-fetchear. */
  onComparisonLoaded?: (data: ComparisonResponse | null) => void;
}

const SERIE_COLOR: Record<'total' | 'water' | 'fat', string> = {
  total: '#2563eb', water: '#0d9488', fat: '#ea580c',
};

function fmtNumber(v: unknown, digits = 1): string {
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  if (!Number.isFinite(n)) return '—';
  return n.toFixed(digits);
}

function fmtInt(v: unknown): string {
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  if (!Number.isFinite(n)) return '—';
  return Math.round(n).toLocaleString(currentRegion());
}

function isIntegerMetric(metric: string): boolean {
  return metric === 'n_pixels_cortical' || metric === 'n_pixels_fitted';
}

export default function T2ComparisonTable({
  t2Id, t2WaterId, t2FatId, idSujeto, onComparisonLoaded,
}: Props) {
  const uiText = useUiText();
  const [data, setData] = useState<ComparisonResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [hist, setHist] = useState<Record<string, T2HistogramData | null>>({});

  useEffect(() => {
    if (!t2Id && !t2WaterId && !t2FatId) {
      setData(null);
      onComparisonLoaded?.(null);
      return;
    }
    setLoading(true);
    setError(null);
    MapasT2Service.getComparison({ t2_id: t2Id, t2w_id: t2WaterId, t2f_id: t2FatId })
      .then((d) => {
        setData(d);
        onComparisonLoaded?.(d);
      })
      .catch((e) => {
        setError(String(e));
        onComparisonLoaded?.(null);
      })
      .finally(() => setLoading(false));
    // onComparisonLoaded omitido del deps: si el padre no la memoiza no queremos
    // disparar re-fetch.  El padre puede asumir un nuevo fetch por cambio de IDs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [t2Id, t2WaterId, t2FatId]);

  // Cargar histogramas en paralelo (sólo para los IDs presentes)
  useEffect(() => {
    const pending: Array<[string, string | undefined]> = [
      ['total', t2Id],
      ['water', t2WaterId],
      ['fat',   t2FatId],
    ];
    Promise.all(
      pending
        .filter(([, id]) => !!id)
        .map(([key, id]) =>
          MapasT2Service.getStats(id as string)
            .then((s: T2StatsResponse) => [key, s.histogram] as const)
            .catch(() => [key, null] as const),
        ),
    ).then((entries) => {
      setHist(Object.fromEntries(entries));
    });
  }, [t2Id, t2WaterId, t2FatId]);

  if (loading) return <p className="text-sm text-gray-500">{uiText("Cargando comparación…")}</p>;
  if (error)   return <p className="text-sm text-red-500">Error: {uiText(error)}</p>;
  if (!data)   return null;

  /** Id del análisis bajo el nombre de cada serie: es con lo que se cruzan los datos. */
  function idDeSerie(id?: string | null) {
    return id ? (
      <span className="block font-mono text-[10px] font-normal text-gray-400">{id}</span>
    ) : null;
  }

  return (
    <div className="space-y-4">
      {idSujeto && (
        <p className="text-xs text-gray-600 dark:text-gray-300">
          {uiText("Sujeto de prueba:")} <code className="font-mono font-semibold">{idSujeto}</code>
        </p>
      )}

      {/* Tabla de stats */}
      <div className="rounded-md border border-gray-200 bg-white dark:bg-navy-800 dark:border-navy-600 overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead className="bg-gray-50 dark:bg-navy-700 text-gray-600 dark:text-gray-300">
            <tr>
              <th className="px-3 py-2 text-left font-semibold">{uiText("Métrica")}</th>
              {data.t2_id      && <th className="px-3 py-2 text-right font-semibold">{uiText("Total")}{idDeSerie(data.t2_id)}</th>}
              {data.t2_water_id && <th className="px-3 py-2 text-right font-semibold">{uiText("Water")}{idDeSerie(data.t2_water_id)}</th>}
              {data.t2_fat_id   && <th className="px-3 py-2 text-right font-semibold">{uiText("Fat")}{idDeSerie(data.t2_fat_id)}</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100 dark:divide-navy-700">
            {data.rows.map((row) => {
              const isInt = isIntegerMetric(row.metrica);
              return (
                <tr key={row.metrica}>
                  <td className="px-3 py-1.5 text-gray-700 dark:text-gray-200 font-mono text-xs">
                    {row.metrica}
                  </td>
                  {data.t2_id && (
                    <td className="px-3 py-1.5 text-right text-gray-800 dark:text-gray-100">
                      {isInt ? fmtInt(row.total) : fmtNumber(row.total, 2)}
                    </td>
                  )}
                  {data.t2_water_id && (
                    <td className="px-3 py-1.5 text-right text-gray-800 dark:text-gray-100">
                      {isInt ? fmtInt(row.water) : fmtNumber(row.water, 2)}
                    </td>
                  )}
                  {data.t2_fat_id && (
                    <td className="px-3 py-1.5 text-right text-gray-800 dark:text-gray-100">
                      {isInt ? fmtInt(row.fat) : fmtNumber(row.fat, 2)}
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Descargas: Excel e informe (PDF tamaño oficio) de cada serie */}
      <div className="flex flex-wrap items-center gap-2">
        {([['Total', t2Id], ['Water', t2WaterId], ['Fat', t2FatId]] as const)
          .filter(([, id]) => !!id)
          .map(([label, id]) => (
            <span key={label} className="inline-flex items-center gap-1.5">
              <a
                href={MapasT2Service.exportExcelUrl(id as string)}
                className="inline-flex items-center gap-1 rounded border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 dark:bg-emerald-900/30 dark:text-emerald-300 dark:border-emerald-700"
                target="_blank"
                rel="noopener noreferrer"
              >
                <MdFileDownload /> Excel {uiText(label)}
              </a>
              <a
                href={MapasT2Service.reportPdfUrl(id as string)}
                target="_blank"
                rel="noopener noreferrer"
                title={uiText("Informe en PDF (tamaño oficio) de este mapa: identificación, imágenes, distribución, señal por eco y calidad. Se descarga como <id_análisis>_<id_sujeto>.pdf")}
                className="inline-flex items-center gap-1 rounded border border-rose-300 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100 dark:bg-rose-900/30 dark:text-rose-300 dark:border-rose-700"
              >
                <MdPictureAsPdf /> {uiText("Informe")} {uiText(label)} (PDF)
              </a>
              <a
                href={MapasT2Service.reportPdfUrl(id as string, true)}
                target="_blank"
                rel="noopener noreferrer"
                title={uiText("Abrir el informe en una pestaña nueva")}
                className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-200"
              >
                <MdOpenInNew />
              </a>
            </span>
          ))}
      </div>

      {/* Histograma simple (SVG bars superpuestos) + sus datos */}
      {(hist.total || hist.water || hist.fat) && (
        <>
          <SimpleHistogram
            total={hist.total ?? null}
            water={hist.water ?? null}
            fat={hist.fat ?? null}
          />
          <HistogramDataTable
            idSujeto={idSujeto}
            titulo={uiText("Datos del histograma — Distribución T2* (µs)")}
            series={([
              { key: 'total', label: 'Total', color: SERIE_COLOR.total, t2MapId: t2Id ?? '',      hist: hist.total ?? null },
              { key: 'water', label: 'Water', color: SERIE_COLOR.water, t2MapId: t2WaterId ?? '', hist: hist.water ?? null },
              { key: 'fat',   label: 'Fat',   color: SERIE_COLOR.fat,   t2MapId: t2FatId ?? '',   hist: hist.fat ?? null },
            ] as HistogramSeries[]).filter((s) => !!s.t2MapId)}
          />
        </>
      )}
    </div>
  );
}

// ── Histograma SVG ──────────────────────────────────────────────────────────


function SimpleHistogram({
  total, water, fat,
}: {
  total: T2HistogramData | null;
  water: T2HistogramData | null;
  fat: T2HistogramData | null;
}) {
  const uiText = useUiText();
  // Reescalar al mismo eje X: unión de rangos
  const all = [total, water, fat].filter(Boolean) as T2HistogramData[];
  if (!all.length) return null;
  const xmin = Math.min(...all.map((h) => h.bins_us[0] ?? 0));
  const xmax = Math.max(...all.map((h) => h.bins_us[h.bins_us.length - 1] ?? 1));
  const ymax = Math.max(
    1,
    ...all.flatMap((h) => h.counts),
  );

  const W = 600;
  const H = 220;
  const padL = 50;
  const padB = 30;
  const innerW = W - padL - 10;
  const innerH = H - padB - 10;

  function xToPx(x: number) {
    return padL + ((x - xmin) / Math.max(1e-10, xmax - xmin)) * innerW;
  }
  function yToPx(y: number) {
    return H - padB - (y / ymax) * innerH;
  }

  function bars(hist: T2HistogramData | null, color: string, opacity: number) {
    if (!hist || hist.counts.length === 0) return null;
    const rects = hist.counts.map((c, i) => {
      const x0 = xToPx(hist.bins_us[i]);
      const x1 = xToPx(hist.bins_us[i + 1]);
      const y0 = yToPx(c);
      const y1 = yToPx(0);
      return (
        <rect
          key={i}
          x={x0}
          y={y0}
          width={Math.max(1, x1 - x0 - 0.5)}
          height={Math.max(0, y1 - y0)}
          fill={color}
          opacity={opacity}
        />
      );
    });
    return <>{rects}</>;
  }

  return (
    <div className="rounded-md border border-gray-200 bg-white p-3 dark:bg-navy-800 dark:border-navy-600">
      <p className="mb-2 text-sm font-semibold text-gray-700 dark:text-gray-200">
        {uiText("Distribución T2* (µs) — histogramas superpuestos")}
      </p>
      <svg width={W} height={H} className="block max-w-full">
        {/* Ejes */}
        <line x1={padL} y1={H - padB} x2={W - 10} y2={H - padB} stroke="#94a3b8" />
        <line x1={padL} y1={10}        x2={padL}    y2={H - padB} stroke="#94a3b8" />
        {/* Bars */}
        {bars(total, '#2563eb', 0.45)}
        {bars(water, '#0d9488', 0.45)}
        {bars(fat,   '#ea580c', 0.45)}
        {/* Etiquetas eje X */}
        <text x={padL}    y={H - 8} fontSize="10" fill="#64748b">{xmin.toFixed(0)}</text>
        <text x={W - 10}  y={H - 8} fontSize="10" fill="#64748b" textAnchor="end">{xmax.toFixed(0)}</text>
        <text x={W / 2}   y={H - 8} fontSize="10" fill="#64748b" textAnchor="middle">T2* (µs)</text>
        {/* Etiqueta Y */}
        <text x={padL - 6} y={15}                fontSize="10" fill="#64748b" textAnchor="end">{ymax}</text>
      </svg>
      <div className="mt-1 flex gap-3 text-xs text-gray-600 dark:text-gray-300">
        {total && <span><span className="inline-block h-3 w-3 align-middle" style={{ background: '#2563eb', opacity: 0.55 }} /> {uiText("Total")}</span>}
        {water && <span><span className="inline-block h-3 w-3 align-middle" style={{ background: '#0d9488', opacity: 0.55 }} /> {uiText("Water")}</span>}
        {fat   && <span><span className="inline-block h-3 w-3 align-middle" style={{ background: '#ea580c', opacity: 0.55 }} /> {uiText("Fat")}</span>}
      </div>
    </div>
  );
}
