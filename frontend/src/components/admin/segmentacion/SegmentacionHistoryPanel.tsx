'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * SegmentacionHistoryPanel
 * ========================
 * Historial persistente de análisis de segmentación ósea, con el mismo estilo
 * visual que el historial de /admin/mapas-t2 (tarjeta colapsable, filtro por
 * sujeto, refrescar, filas expandibles con preview + métricas + descargas).
 *
 * Consume `GET /analysis` (resúmenes agrupados por análisis). Cada fila muestra
 * el modo (metaheurístico/manual), las áreas cortical/médula y el GROSOR MEDIO;
 * al expandir, el overlay del último grosor + descarga de Excel.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import {
  MdContentCopy, MdDownload, MdExpandLess, MdExpandMore, MdFolder, MdOpenInNew, MdRefresh, MdStraighten,
} from 'react-icons/md';

import Card from 'components/card';
import { SegmentacionService } from 'services/segmentacion.service';
import type { AnalysisSummary } from 'types/segmentacion.types';

function fmtDate(iso?: string | null): string {
  if (!iso) return '—';
  try { return new Date(iso).toLocaleString(currentRegion(), { dateStyle: 'short', timeStyle: 'short' }); }
  catch { return iso; }
}

function ModoBadge({ modo }: { modo: string | null }) {
  const uiText = useUiText();
  if (!modo) return null;
  const manual = modo === 'manual';
  return (
    <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold whitespace-nowrap ${
      manual ? 'bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300'
        : 'bg-brand-100 text-brand-700 dark:bg-brand-900/30 dark:text-brand-300'}`}>
      {manual ? 'Manual' : uiText("Metaheurístico")}
    </span>
  );
}

function SourceBadge({ a }: { a: AnalysisSummary }) {
  if (a.source_type !== 'dicom') return null;
  const es3d = !!a.dicom?.eje;
  return (
    <span className="rounded bg-indigo-100 px-1.5 py-0.5 text-[10px] font-semibold whitespace-nowrap text-indigo-700 dark:bg-indigo-900/30 dark:text-indigo-300">
      DICOM {es3d ? `· ${a.dicom?.eje} #${a.dicom?.indice}` : '2D'}
    </span>
  );
}

interface Props {
  sujetoId?: string | null;
  /** Señal para recargar (cambia su valor tras crear área/grosor). */
  reloadKey?: unknown;
}

export default function SegmentacionHistoryPanel({ sujetoId, reloadKey }: Props) {
  const uiText = useUiText();
  const [open, setOpen] = useState(true);
  const [items, setItems] = useState<AnalysisSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState('');
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const r = await SegmentacionService.listAnalyses(sujetoId ?? undefined);
      setItems(r.analyses);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [sujetoId]);

  useEffect(() => { if (open) load(); }, [open, load, reloadKey]);

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return items;
    return items.filter((a) =>
      (a.sujeto_id || '').toLowerCase().includes(q) || (a.folder || '').toLowerCase().includes(q));
  }, [items, filter]);

  const toggle = (k: string) => setExpanded((m) => ({ ...m, [k]: !m[k] }));
  const copyId = async (id: string) => { try { await navigator.clipboard.writeText(id); } catch { /* */ } };

  return (
    <Card extra="w-full overflow-hidden">
      <button onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-5 py-4 text-left transition-colors hover:bg-gray-50 dark:hover:bg-navy-700">
        <div className="flex items-center gap-2.5">
          <MdFolder className="h-5 w-5 flex-shrink-0 text-brand-500" />
          <span className="text-base font-bold text-navy-700 dark:text-white">{uiText("Historial de análisis")}</span>
          <span className="ml-2 text-xs font-medium text-gray-600 dark:text-gray-300">({filtered.length})</span>
        </div>
        <div className="flex flex-shrink-0 items-center gap-1.5 text-brand-500">
          <span className="text-xs font-medium">{open ? uiText("Ocultar") : uiText("Ver")}</span>
          {open ? <MdExpandLess className="h-5 w-5" /> : <MdExpandMore className="h-5 w-5" />}
        </div>
      </button>

      {open && (
        <div className="border-t border-gray-100 px-5 pb-5 dark:border-navy-600">
          <div className="mb-4 mt-3 flex flex-wrap items-center gap-3">
            <input type="text" placeholder={uiText("Filtrar por sujeto o carpeta…")} value={filter}
              onChange={(e) => setFilter(e.target.value)}
              className="min-w-[180px] flex-1 rounded border border-gray-200 bg-white px-3 py-1.5 text-sm dark:border-navy-600 dark:bg-navy-700 dark:text-white" />
            <button onClick={load} disabled={loading}
              className="inline-flex items-center gap-1 rounded border border-gray-200 bg-white px-2 py-1.5 text-xs text-gray-700 hover:bg-gray-50 disabled:opacity-50 dark:border-navy-600 dark:bg-navy-800 dark:text-gray-300">
              <MdRefresh className={loading ? 'animate-spin' : ''} /> {uiText("Refrescar")}
            </button>
          </div>

          {error && <p className="mb-3 text-sm text-red-500">{uiText(error)}</p>}
          {loading && <p className="text-sm text-gray-500">{uiText("Cargando…")}</p>}
          {!loading && filtered.length === 0 && (
            <div className="rounded-md border border-dashed border-gray-300 bg-gray-50 p-4 text-center text-xs text-gray-500 dark:border-navy-600 dark:bg-navy-800 dark:text-gray-400">
              {uiText("Sin análisis para los filtros actuales.")}
            </div>
          )}

          <div className="space-y-2">
            {filtered.map((a) => {
              const key = a.analysis_id;
              const isOpen = !!expanded[key];
              const mean = a.thickness_summary?.mean_mm;
              return (
                <div key={key} className="overflow-hidden rounded-md border border-gray-200 dark:border-navy-600">
                  {/* Fila resumen */}
                  <div role="button" tabIndex={0} onClick={() => toggle(key)}
                    onKeyDown={(e) => { if (e.key === 'Enter') toggle(key); }}
                    className="flex cursor-pointer items-center gap-2 bg-white px-3 py-2.5 text-sm hover:bg-gray-50 dark:bg-navy-800 dark:hover:bg-navy-700">
                    {a.preview_url ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={a.preview_url} alt="" className="h-12 w-12 flex-shrink-0 rounded bg-black object-contain" />
                    ) : <div className="h-12 w-12 flex-shrink-0 rounded bg-gray-100 dark:bg-navy-700" />}
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="truncate font-semibold text-navy-700 dark:text-white">{a.sujeto_id || '—'}</span>
                        <ModoBadge modo={a.modo} />
                        <SourceBadge a={a} />
                      </div>
                      <div className="truncate text-xs text-gray-500">
                        {a.source_type === 'dicom'
                          ? `${a.dicom?.modality ?? 'DICOM'} · ${a.dicom?.eje ? `${a.dicom.eje} #${a.dicom.indice}` : 'Localizer 2D'}`
                          : `${a.date} · ${a.folder}`}
                      </div>
                      <div className="text-[11px] text-gray-400">{uiText("seg")} {a.n_seg} {uiText("· másc")} {a.n_mask} {uiText("· grosor")} {a.n_thk}</div>
                    </div>
                    {/* Métrica destacada: GROSOR MEDIO */}
                    <div className="flex-shrink-0 text-right">
                      {mean != null ? (
                        <>
                          <div className="text-lg font-bold leading-none text-brand-600 dark:text-brand-300">{mean}</div>
                          <div className="text-[10px] text-gray-400">{uiText("mm grosor medio")}</div>
                        </>
                      ) : a.area_cortical_mm2 != null ? (
                        <>
                          <div className="text-sm font-bold leading-none text-indigo-600 dark:text-indigo-300">{a.area_cortical_mm2}</div>
                          <div className="text-[10px] text-gray-400">mm² cortical</div>
                        </>
                      ) : <span className="text-[10px] text-gray-400">{uiText("sin medición")}</span>}
                    </div>
                    {isOpen ? <MdExpandLess className="h-4 w-4 text-brand-500" /> : <MdExpandMore className="h-4 w-4 text-brand-500" />}
                  </div>

                  {/* Detalle expandido */}
                  {isOpen && (
                    <div className="border-t border-gray-100 bg-gray-50/50 px-4 py-4 dark:border-navy-700 dark:bg-navy-900/30">
                      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                        <div>
                          <p className="mb-2 text-xs font-semibold text-gray-600 dark:text-gray-300">{uiText("Visualización")}</p>
                          {(a.last_overlay_url || a.preview_url) ? (
                            <a href={a.last_overlay_url || a.preview_url || '#'} target="_blank" rel="noopener noreferrer"
                              className="block rounded border border-gray-200 bg-white p-1 hover:border-brand-400 dark:border-navy-600 dark:bg-navy-800">
                              {/* eslint-disable-next-line @next/next/no-img-element */}
                              <img src={a.last_overlay_url || a.preview_url || ''} alt="overlay"
                                className="mx-auto block max-h-[36vh] w-full object-contain" style={{ imageRendering: 'pixelated' }} />
                            </a>
                          ) : <p className="text-xs text-gray-500">{uiText("Sin imagen disponible.")}</p>}
                        </div>
                        <div className="space-y-2 text-sm">
                          <p className="text-xs font-semibold text-gray-600 dark:text-gray-300">
                            {uiText("Mediciones")}
                            {/* Último grosor del análisis medido por TRAMO (promedio de un
                                segmento, runbook grosor-cortical-tramo) o por PERPENDICULAR
                                (perfiles al borde sobre la imagen original) — se distingue de
                                la cruz para no leer un promedio como una medición puntual. */}
                            {(a.medicion === 'tramo' || a.medicion === 'perpendicular') && (
                              <span className="ml-1.5 rounded bg-brand-100 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-brand-700 dark:bg-brand-900/40 dark:text-brand-300">
                                {a.medicion === 'tramo' ? uiText("Tramo") : 'Perpendicular'}
                              </span>
                            )}
                          </p>
                          <div className="grid grid-cols-2 gap-2">
                            <Metric label="Cortical" value={a.area_cortical_mm2} unit="mm²" />
                            <Metric label={uiText("Médula")} value={a.area_marrow_mm2} unit="mm²" />
                            <Metric
                              label={a.medicion === 'tramo' ? uiText("Grosor medio (tramo)")
                                : a.medicion === 'perpendicular' ? uiText("Grosor medio (perpendicular)") : uiText("Grosor medio")}
                              value={a.thickness_summary?.mean_mm} unit="mm" accent
                            />
                            <Metric label={uiText("Grosor σ")} value={a.thickness_summary?.std_mm} unit="mm" />
                            <Metric label={uiText("Grosor mín")} value={a.thickness_summary?.min_mm} unit="mm" />
                            <Metric label={uiText("Grosor máx")} value={a.thickness_summary?.max_mm} unit="mm" />
                          </div>
                          <div className="flex flex-wrap items-center gap-2 pt-1">
                            {a.last_thk_id && (
                              <a href={SegmentacionService.exportExcelUrl(a.last_thk_id)} target="_blank" rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 dark:border-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300">
                                <MdDownload className="h-3.5 w-3.5" /> Excel
                              </a>
                            )}
                            {/* La medición perpendicular tiene página propia: estadísticas,
                                comparable con test.m y gráficos por perfil. */}
                            {a.medicion === 'perpendicular' && a.last_thk_id && (
                              <Link href={`/admin/segmentacion/grosor/${a.last_thk_id}`}
                                className="inline-flex items-center gap-1 rounded border border-gray-200 px-2 py-1 text-xs text-gray-600 hover:bg-gray-50 hover:text-brand-600 dark:border-navy-600 dark:text-gray-300">
                                <MdOpenInNew className="h-3.5 w-3.5" /> {uiText("Ver detalle")}
                              </Link>
                            )}
                            <button onClick={() => copyId(a.analysis_id)}
                              className="inline-flex items-center gap-1 rounded border border-gray-200 px-2 py-1 text-xs text-gray-600 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-300">
                              <MdContentCopy className="h-3.5 w-3.5" /> {uiText("Copiar ID")}
                            </button>
                          </div>
                          <p className="pt-1 font-mono text-[10px] text-gray-400">{a.analysis_id}</p>
                          <p className="text-[10px] text-gray-400">{uiText("creado")} {fmtDate(a.created_at)}</p>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </Card>
  );
}

function Metric({ label, value, unit, accent }: {
  label: string; value: number | null | undefined; unit: string; accent?: boolean;
}) {
  const uiText = useUiText();
  return (
    <div className={`rounded border px-2 py-1.5 ${accent
      ? 'border-brand-300 bg-brand-50 dark:border-brand-700 dark:bg-brand-900/30'
      : 'border-gray-200 bg-white dark:border-navy-600 dark:bg-navy-800'}`}>
      <div className="flex items-center gap-1 text-[10px] text-gray-500 dark:text-gray-400">
        {accent && <MdStraighten className="h-3 w-3" />}{uiText(label)}
      </div>
      <div className={`font-mono text-sm font-semibold ${accent ? 'text-brand-700 dark:text-brand-300' : 'text-gray-800 dark:text-gray-100'}`}>
        {value != null ? `${value} ${unit}` : '—'}
      </div>
    </div>
  );
}
