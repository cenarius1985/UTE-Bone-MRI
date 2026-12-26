'use client';

import { useUiText } from 'components/Language';
/**
 * ROIDataTable
 * ============
 * Tabla completa de datos ROI por TE (señal, ruido, SNR, médula) con selectores
 * en cascada para filtrar:
 *   fecha desde/hasta  →  paciente  →  análisis
 *
 * Los valores de los selectores se obtienen de `/history/facets` (un único
 * fetch por rango) y se agrupan en memoria. La tabla en sí consulta
 * `/roi-data` con paginación real (skip/limit).
 *
 * Incluye descarga de Excel comprehensivo desde Parse (multi-hoja).
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { MdDownload, MdRefresh } from 'react-icons/md';

import { fmtSenal } from 'components/admin/tricomponent/formatSenal';
import { TricomponentService } from 'services/tricomponent.service';
import type {
  AnalysisFacet, DatosROIItem, ROIDataResponse,
} from 'types/tricomponent.types';

// ── Helpers ───────────────────────────────────────────────────────────────────

// fmt1 queda para lo adimensional (TE en µs, SNR en dB, razones). Las
// magnitudes de SEÑAL usan fmtSenal, que no asume la escala: ver formatSenal.ts.
function fmt1(v: number): string { return isFinite(v) ? v.toFixed(1) : '—'; }
function fmtInt(v: number): string { return isFinite(v) ? String(Math.round(v)) : '—'; }

const PAGE_SIZES = [10, 20, 50, 100] as const;

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function monthAgoIso(): string {
  const d = new Date();
  d.setMonth(d.getMonth() - 1);
  return d.toISOString().slice(0, 10);
}

// ── Paginador ──────────────────────────────────────────────────────────────

function Pagination({
  currentPage,
  totalPages,
  onChange,
}: {
  currentPage: number;
  totalPages: number;
  onChange: (page: number) => void;
}) {
  const uiText = useUiText();
  if (totalPages <= 1) return null;

  // Generar rango de páginas a mostrar (ventana de ±2 alrededor de la actual)
  const pages: (number | '…')[] = [];
  const push = (n: number | '…') => {
    if (pages[pages.length - 1] !== n) pages.push(n);
  };
  push(0);
  if (currentPage > 3) push('…');
  for (let p = Math.max(1, currentPage - 2); p <= Math.min(totalPages - 2, currentPage + 2); p++) push(p);
  if (currentPage < totalPages - 4) push('…');
  if (totalPages > 1) push(totalPages - 1);

  return (
    <div className="flex items-center gap-1 text-xs">
      <button
        disabled={currentPage === 0}
        onClick={() => onChange(currentPage - 1)}
        className="rounded border border-gray-200 dark:border-navy-600 px-2 py-1 hover:border-brand-400 disabled:opacity-40"
        title={uiText("Anterior")}
      >
        ‹
      </button>
      {pages.map((p, i) =>
        p === '…' ? (
          <span key={`e${i}`} className="px-1 text-gray-400">…</span>
        ) : (
          <button
            key={p}
            onClick={() => onChange(p)}
            className={[
              'min-w-[28px] rounded px-2 py-1 border',
              p === currentPage
                ? 'bg-brand-500 text-white border-brand-500'
                : 'border-gray-200 dark:border-navy-600 hover:border-brand-400 text-gray-600 dark:text-gray-300',
            ].join(' ')}
          >
            {p + 1}
          </button>
        ),
      )}
      <button
        disabled={currentPage >= totalPages - 1}
        onClick={() => onChange(currentPage + 1)}
        className="rounded border border-gray-200 dark:border-navy-600 px-2 py-1 hover:border-brand-400 disabled:opacity-40"
        title={uiText("Siguiente")}
      >
        ›
      </button>
    </div>
  );
}

// ── Props ─────────────────────────────────────────────────────────────────────

interface Props {
  /** Si se provee, los selectores quedan fijos a este ID y no se muestran. */
  fixedAnalysisId?: string;
}

// ── Componente ────────────────────────────────────────────────────────────────

export default function ROIDataTable({ fixedAnalysisId }: Props) {
  const uiText = useUiText();
  // Selectores en cascada
  const [fechaDesde, setFechaDesde] = useState(monthAgoIso());
  const [fechaHasta, setFechaHasta] = useState(todayIso());
  const [pacienteSel, setPacienteSel] = useState<string>('');
  const [analysisSel, setAnalysisSel] = useState<string>(fixedAnalysisId ?? '');

  // Facetas (lista plana) desde el backend
  const [facets, setFacets] = useState<AnalysisFacet[]>([]);
  const [facetsLoading, setFacetsLoading] = useState(false);
  const [facetsError, setFacetsError] = useState<string | null>(null);

  // Datos de la tabla
  const [data, setData]       = useState<ROIDataResponse | null>(null);
  const [dataLoading, setDataLoading] = useState(false);
  const [dataError, setDataError]     = useState<string | null>(null);
  const [skip, setSkip]               = useState(0);
  const [limit, setLimit]             = useState<number>(20);

  // ── Cargar facetas cuando cambia el rango de fecha ──────────────────────────

  const loadFacets = useCallback(() => {
    if (fixedAnalysisId) return; // modo fijo: no se usan facetas
    setFacetsLoading(true);
    setFacetsError(null);
    TricomponentService.listHistoryFacets({
      fecha_desde: fechaDesde || undefined,
      fecha_hasta: fechaHasta || undefined,
      limit: 1000,
    })
      .then(r => setFacets(r.items))
      .catch(e => setFacetsError(e instanceof Error ? e.message : String(e)))
      .finally(() => setFacetsLoading(false));
  }, [fechaDesde, fechaHasta, fixedAnalysisId]);

  useEffect(() => { loadFacets(); }, [loadFacets]);

  // ── Derivar opciones de pacientes y análisis ────────────────────────────────

  const pacientesDisponibles = useMemo(() => {
    const set = new Set<string>();
    for (const f of facets) set.add(f.paciente_id);
    return Array.from(set).sort();
  }, [facets]);

  const analysisDisponibles = useMemo(() => {
    if (!pacienteSel) return [] as AnalysisFacet[];
    return facets
      .filter(f => f.paciente_id === pacienteSel)
      .sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''));
  }, [facets, pacienteSel]);

  // Si el paciente seleccionado ya no está en la lista (cambió el rango), limpiar
  useEffect(() => {
    if (pacienteSel && !pacientesDisponibles.includes(pacienteSel)) {
      setPacienteSel('');
      setAnalysisSel('');
    }
  }, [pacientesDisponibles, pacienteSel]);

  // Si el análisis seleccionado ya no está en la lista, limpiar
  useEffect(() => {
    if (!analysisSel || fixedAnalysisId) return;
    const exists = analysisDisponibles.some(a => a.analysis_id === analysisSel);
    if (!exists) setAnalysisSel('');
  }, [analysisDisponibles, analysisSel, fixedAnalysisId]);

  // ── Cargar datos ROI cuando cambia el análisis o paginación ────────────────
  // REGLA: la tabla filtra SIEMPRE por analysis_id, nunca por paciente_id.
  // Si no hay análisis seleccionado, la tabla queda vacía (placeholder).

  const loadData = useCallback(() => {
    if (!analysisSel) {
      setData(null);
      setDataError(null);
      setDataLoading(false);
      return;
    }
    setDataLoading(true);
    setDataError(null);
    TricomponentService.listROIData({
      analysis_id: analysisSel,
      skip,
      limit,
    })
      .then(setData)
      .catch(e => setDataError(e instanceof Error ? e.message : String(e)))
      .finally(() => setDataLoading(false));
  }, [analysisSel, skip, limit]);

  useEffect(() => { loadData(); }, [loadData]);

  // Reset de paginación al cambiar filtros
  useEffect(() => { setSkip(0); }, [analysisSel, limit]);

  // ── Escuchar eliminación de análisis desde el historial ─────────────────
  // Cuando el panel de historial borra un análisis, se dispara 'analysis-deleted'
  // con el analysis_id afectado. Si coincide con el seleccionado aquí, limpiamos
  // y recargamos facetas para que el selector también lo reflete.
  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent<{ analysis_id?: string }>).detail;
      const deletedId = detail?.analysis_id;
      if (!deletedId) return;
      if (deletedId === analysisSel) {
        setAnalysisSel('');
        setData(null);
      }
      loadFacets();
    };
    window.addEventListener('analysis-deleted', handler);
    return () => window.removeEventListener('analysis-deleted', handler);
  }, [analysisSel, loadFacets]);

  // ── Derivados de paginación ────────────────────────────────────────────────

  const totalPages  = data ? Math.ceil(data.total / limit) : 0;
  const currentPage = Math.floor(skip / limit);

  // ── Render ─────────────────────────────────────────────────────────────────

  return (
    <div className="flex flex-col gap-4">

      {/* ── Selectores en cascada ── */}
      {!fixedAnalysisId && (
        <div className="rounded-xl border border-gray-200 dark:border-navy-700 p-3">
          <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-brand-600 dark:text-brand-400">
            {uiText("Filtrar análisis")}
          </p>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="flex flex-col gap-1">
              <label className="text-xs text-gray-500 dark:text-gray-400">{uiText("Fecha desde")}</label>
              <input
                type="date"
                value={fechaDesde}
                onChange={e => setFechaDesde(e.target.value)}
                className="rounded-lg border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-3 py-1.5 text-sm focus:outline-none focus:border-brand-400"
              />
            </div>
            <div className="flex flex-col gap-1">
              <label className="text-xs text-gray-500 dark:text-gray-400">{uiText("Fecha hasta")}</label>
              <input
                type="date"
                value={fechaHasta}
                onChange={e => setFechaHasta(e.target.value)}
                className="rounded-lg border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-3 py-1.5 text-sm focus:outline-none focus:border-brand-400"
              />
            </div>
            <div className="flex flex-col gap-1">
              <label className="text-xs text-gray-500 dark:text-gray-400">
                {uiText("Paciente (")}{pacientesDisponibles.length})
              </label>
              <select
                value={pacienteSel}
                onChange={e => { setPacienteSel(e.target.value); setAnalysisSel(''); }}
                disabled={facetsLoading || pacientesDisponibles.length === 0}
                className="rounded-lg border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-3 py-1.5 text-sm focus:outline-none focus:border-brand-400 disabled:opacity-50"
              >
                <option value="">{uiText("— Todos —")}</option>
                {pacientesDisponibles.map(p => (
                  <option key={p} value={p}>{p}</option>
                ))}
              </select>
            </div>
            <div className="flex flex-col gap-1">
              <label className="text-xs text-gray-500 dark:text-gray-400">
                {uiText("Análisis (")}{analysisDisponibles.length})
              </label>
              <select
                value={analysisSel}
                onChange={e => setAnalysisSel(e.target.value)}
                disabled={!pacienteSel || analysisDisponibles.length === 0}
                className="rounded-lg border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-3 py-1.5 text-sm focus:outline-none focus:border-brand-400 disabled:opacity-50 font-mono"
              >
                <option value="">{uiText("— Todos los del paciente —")}</option>
                {analysisDisponibles.map(a => (
                  <option key={a.analysis_id} value={a.analysis_id}>
                    {a.analysis_id} · {a.tipo_tejido} · {a.algoritmo.toUpperCase()}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {facetsLoading && <p className="mt-2 text-xs text-gray-400">{uiText("Cargando facetas…")}</p>}
          {facetsError  && <p className="mt-2 text-xs text-red-500">{uiText("Error facetas:")} {facetsError}</p>}
          {!facetsLoading && !facetsError && facets.length === 0 && (
            <p className="mt-2 text-xs text-gray-400">
              {uiText("No hay análisis en el rango de fechas seleccionado.")}
            </p>
          )}
        </div>
      )}

      {fixedAnalysisId && (
        <div className="flex items-center gap-2 rounded-lg bg-brand-50 dark:bg-brand-900/20 px-3 py-2">
          <span className="text-xs text-gray-500">{uiText("Análisis fijo:")}</span>
          <span className="font-mono text-xs text-brand-600 dark:text-brand-400">
            {fixedAnalysisId}
          </span>
        </div>
      )}

      {/* ── Controles inferiores: page size + export ── */}
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1">
          <label className="text-xs text-gray-500 dark:text-gray-400">{uiText("Filas por página")}</label>
          <select
            value={limit}
            onChange={e => setLimit(Number(e.target.value))}
            className="rounded-lg border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-2 py-1.5 text-sm"
          >
            {PAGE_SIZES.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>

        <button
          onClick={loadData}
          className="rounded-lg p-1.5 text-gray-400 hover:text-gray-600"
          title={uiText("Recargar")}
        >
          <MdRefresh className={`h-5 w-5 ${dataLoading ? 'animate-spin' : ''}`} />
        </button>

        <div className="flex flex-wrap gap-2 ml-auto">
          {/* Export contextual: un análisis, o TODOS los del sujeto seleccionado. */}
          {analysisSel ? (
            <a
              href={TricomponentService.getROIDataExportUrl(analysisSel)}
              download
              className="flex items-center gap-1 rounded-lg bg-green-500 px-3 py-1.5 text-xs font-medium text-white hover:bg-green-600 shadow-sm"
              title={uiText("Exportar Excel multi-hoja del análisis (DatosROI + Resultados + Curvas + Métricas)")}
            >
              <MdDownload className="h-4 w-4" />
              {uiText("Exportar análisis")}
            </a>
          ) : pacienteSel ? (
            <a
              href={TricomponentService.getROIDataExportByPacienteUrl(pacienteSel)}
              download
              className="flex items-center gap-1 rounded-lg bg-green-500 px-3 py-1.5 text-xs font-medium text-white hover:bg-green-600 shadow-sm"
              title={uiText("Exportar Excel con TODOS los análisis del sujeto seleccionado")}
            >
              <MdDownload className="h-4 w-4" />
              {uiText("Exportar sujeto (todos)")}
            </a>
          ) : (
            <button
              disabled
              className="flex items-center gap-1 rounded-lg bg-gray-200 dark:bg-navy-700 px-3 py-1.5 text-xs font-medium text-gray-400 cursor-not-allowed"
              title={uiText("Selecciona un sujeto o un análisis para habilitar la descarga")}
            >
              <MdDownload className="h-4 w-4" />
              {uiText("Exportar Excel")}
            </button>
          )}

          {/* Export de toda la base (sólo en el panel completo, no en modo fijo). */}
          {!fixedAnalysisId && (
            <a
              href={TricomponentService.getROIDataExportAllUrl({ fechaDesde, fechaHasta })}
              download
              className="flex items-center gap-1 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white hover:bg-brand-600 shadow-sm"
              title={uiText("Exportar TODA la base de datos ROI a Excel (respeta el rango de fechas seleccionado)")}
            >
              <MdDownload className="h-4 w-4" />
              {uiText("Exportar toda la base")}
            </a>
          )}
        </div>
      </div>

      {/* ── Info paginación + paginador superior ── */}
      {data && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-500 dark:text-gray-400">
          <span>
            {data.total === 0
              ? uiText("Sin datos")
              : uiText("{{0}}–{{1}} de {{2}} filas", data.skip + 1, Math.min(data.skip + limit, data.total), data.total)}
          </span>
          <Pagination
            currentPage={currentPage}
            totalPages={totalPages}
            onChange={p => setSkip(p * limit)}
          />
        </div>
      )}

      {/* ── Estado ── */}
      {dataLoading && (
        <div className="h-32 rounded-xl bg-gray-100 dark:bg-navy-800 animate-pulse" />
      )}
      {dataError && <p className="text-sm text-red-500">{dataError}</p>}

      {/* ── Tabla ── */}
      {!dataLoading && data && data.items.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-gray-200 dark:border-navy-700">
          <table className="w-full text-xs">
            <thead className="bg-gray-50 dark:bg-navy-800 border-b border-gray-200 dark:border-navy-700">
              <tr>
                {[
                  'TE (µs)', 'Señal Tejido', 'STD Tejido', 'Mediana', 'Min', 'Max',
                  'N Píx', 'STD Ruido', 'Prom. Ruido', 'SNR (dB)', 'SNR Ratio',
                  'Médula', 'STD Médula',
                  'Paciente', 'Análisis', 'Fecha', 'Hora', 'Algoritmo',
                ].map(h => (
                  <th key={h} className="px-3 py-2 text-left font-semibold text-gray-500 dark:text-gray-400 whitespace-nowrap">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100 dark:divide-navy-700">
              {data.items.map((row: DatosROIItem, i: number) => (
                <tr key={row.object_id ?? i} className="hover:bg-gray-50 dark:hover:bg-navy-700 transition-colors">
                  <td className="px-3 py-1.5 font-mono text-brand-600 dark:text-brand-400">{fmt1(row.te_us)}</td>
                  <td className="px-3 py-1.5 font-mono">{fmtSenal(row.promedio_tejido)}</td>
                  <td className="px-3 py-1.5 font-mono text-gray-500">{fmtSenal(row.std_tejido)}</td>
                  <td className="px-3 py-1.5 font-mono text-gray-500">{fmtSenal(row.mediana_tejido)}</td>
                  <td className="px-3 py-1.5 font-mono text-gray-500">{fmtSenal(row.min_tejido)}</td>
                  <td className="px-3 py-1.5 font-mono text-gray-500">{fmtSenal(row.max_tejido)}</td>
                  <td className="px-3 py-1.5 font-mono text-gray-500">{fmtInt(row.num_pixeles_tejido)}</td>
                  <td className="px-3 py-1.5 font-mono text-blue-500">{fmtSenal(row.std_ruido, 2)}</td>
                  <td className="px-3 py-1.5 font-mono text-gray-500">{fmtSenal(row.promedio_ruido)}</td>
                  {/* SNR en dB y la razón son adimensionales: no escalan con la señal. */}
                  <td className="px-3 py-1.5 font-mono">{fmt1(row.snr_db)}</td>
                  <td className="px-3 py-1.5 font-mono text-gray-500">{fmt1(row.snr_ratio)}</td>
                  <td className="px-3 py-1.5 font-mono text-yellow-600">{fmtSenal(row.promedio_medula)}</td>
                  <td className="px-3 py-1.5 font-mono text-gray-500">{fmtSenal(row.std_medula)}</td>
                  <td className="px-3 py-1.5 text-gray-600 dark:text-gray-300">{row.paciente_id}</td>
                  <td className="px-3 py-1.5 font-mono text-gray-400 text-[10px] max-w-[120px] truncate" title={row.analysis_id}>{row.analysis_id}</td>
                  <td className="px-3 py-1.5 text-gray-400">{row.fecha}</td>
                  <td className="px-3 py-1.5 text-gray-400">{row.hora}</td>
                  <td className="px-3 py-1.5 uppercase text-gray-400">{row.algoritmo}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {!dataLoading && !data && !dataError && (
        <p className="text-sm text-gray-400">
          {uiText("Selecciona un")} <b>{uiText("análisis")}</b> {uiText("para ver los datos ROI por TE. La tabla se filtra siempre por")} <code>analysis_id</code>.
        </p>
      )}
      {!dataLoading && data && data.items.length === 0 && !dataError && (
        <p className="text-sm text-gray-400">{uiText("Sin datos para este análisis.")}</p>
      )}

      {/* Paginador inferior (visible cuando hay muchas páginas) */}
      {data && totalPages > 1 && (
        <div className="flex justify-center pt-2">
          <Pagination
            currentPage={currentPage}
            totalPages={totalPages}
            onChange={p => setSkip(p * limit)}
          />
        </div>
      )}
    </div>
  );
}
