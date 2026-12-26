'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * MapasT2PersistentHistory
 * ========================
 * LISTADO del historial persistente (GET /history), leído desde /admin/mapas-t2.
 *
 *   Reconstrucción → Sesión (segmentación origen) → chips por job
 *
 * Cada chip (T2 Total / T2 Water / T2 Fat / Sep A/G / Segmentación) lleva a la
 * página de DETALLE exclusiva del análisis: /admin/mapas-t2/detalle/{job_id}.
 * El detalle ya no vive inline — el listado se mantiene compacto y navegable.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { MdChevronRight, MdFileDownload, MdFolder, MdRefresh } from 'react-icons/md';

import Card from 'components/card';
import {
  HistoryItem, KIND_META, MARCA_FASE_HMRGC, avisoSeparaciones, etiquetaConHora, etiquetasRepetidas,
  fmtDate, idSujetoDe, naceDeSeparacionConFase, separacionesConFase, tabOrder, tituloDeAnalisis,
} from 'components/admin/mapas-t2/historyUtils';
import { MapasT2Service } from 'services/mapasT2.service';

interface Props {
  /** Recarga externa (p. ej. al completar un pipeline en esta sesión). */
  refreshKey?: number;
}

export default function MapasT2PersistentHistory({ refreshKey }: Props) {
  const uiText = useUiText();
  const [open, setOpen] = useState(true);
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filterPaciente, setFilterPaciente] = useState('');
  const [filterKind, setFilterKind] = useState<'all' | 'segmentation' | 't2_map' | 'wf'>('all');
  /** Límite inferior opcional del Excel general (día de creación del análisis). */
  const [excelDesde, setExcelDesde] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const url = `/api/mapas-t2/api/v1/history?limit=200&_t=${Date.now()}`;
      const data = await fetch(url, { cache: 'no-store' }).then((r) => r.json());
      setItems(data.items || []);
    } catch (e: unknown) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open) load();
  }, [open, load, refreshKey]);

  const filtered = useMemo(() => {
    let result = items;
    if (filterPaciente.trim()) {
      const q = filterPaciente.trim().toLowerCase();
      // El texto busca en el id del sujeto, en la carpeta y en el id viejo del paciente.
      result = result.filter((it) =>
        idSujetoDe(it).toLowerCase().includes(q)
        || (it.paciente_id || '').toLowerCase().includes(q)
        || (it.carpeta_reconstruccion || '').toLowerCase().includes(q));
    }
    if (filterKind !== 'all') {
      result = result.filter((it) => it.kind === filterKind);
    }
    return result;
  }, [items, filterPaciente, filterKind]);

  /**
   * Agrupación jerárquica:
   *   Reconstrucción ({date}/{folder}) → Sesión (seg_id origen) → jobs
   */
  interface Sesion {
    session_id: string;
    timestamp: string;
    items: HistoryItem[];
  }

  const grouped = useMemo(() => {
    const byRecon = new Map<string, HistoryItem[]>();
    for (const it of filtered) {
      const key = it.carpeta_reconstruccion
        ? `${it.fecha_reconstruccion || '?'} / ${it.carpeta_reconstruccion}`
        : `Paciente ${it.paciente_id || '—'}`;
      if (!byRecon.has(key)) byRecon.set(key, []);
      byRecon.get(key)!.push(it);
    }

    const result: Array<{ reconKey: string; sesiones: Sesion[] }> = [];
    for (const [reconKey, reconItems] of byRecon.entries()) {
      const bySession = new Map<string, HistoryItem[]>();
      for (const it of reconItems) {
        const sid = it.kind === 'segmentation'
          ? it.job_id
          : (it.segmentation_ref ?? `huerfano_${it.job_id}`);
        if (!bySession.has(sid)) bySession.set(sid, []);
        bySession.get(sid)!.push(it);
      }
      const sesiones: Sesion[] = Array.from(bySession.entries()).map(([sid, sitems]) => ({
        session_id: sid,
        timestamp: sitems.map((x) => x.created_at || '').filter(Boolean).sort().pop() || '',
        items: [...sitems].sort((a, b) => tabOrder(a) - tabOrder(b)),
      }));
      sesiones.sort((a, b) => b.timestamp.localeCompare(a.timestamp));
      result.push({ reconKey, sesiones });
    }
    return result;
  }, [filtered]);

  // ── Paginación cliente (por sesión) ────────────────────────────────────────
  const [pageSize, setPageSize] = useState(10);
  const [page, setPage] = useState(0);
  useEffect(() => { setPage(0); }, [filterPaciente, filterKind, pageSize]);

  const flatSesiones = useMemo(() => {
    const flat: Array<{ reconKey: string; sesion: Sesion }> = [];
    for (const { reconKey, sesiones } of grouped) {
      for (const sesion of sesiones) flat.push({ reconKey, sesion });
    }
    return flat;
  }, [grouped]);

  const totalSesiones = flatSesiones.length;
  const totalPages = Math.max(1, Math.ceil(totalSesiones / pageSize));
  const currentPage = Math.min(page, totalPages - 1);
  const pageStart = currentPage * pageSize;
  const pageEnd = Math.min(pageStart + pageSize, totalSesiones);
  const pageItems = flatSesiones.slice(pageStart, pageEnd);

  const pageGrouped = useMemo(() => {
    const map = new Map<string, Sesion[]>();
    for (const { reconKey, sesion } of pageItems) {
      if (!map.has(reconKey)) map.set(reconKey, []);
      map.get(reconKey)!.push(sesion);
    }
    return Array.from(map.entries());
  }, [pageItems]);

  return (
    <Card extra="w-full overflow-hidden">
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between px-5 py-4 text-left hover:bg-gray-50 dark:hover:bg-navy-700 transition-colors"
      >
        <div className="flex items-center gap-2.5">
          <MdFolder className="h-5 w-5 text-brand-500 flex-shrink-0" />
          <span className="text-base font-bold text-navy-700 dark:text-white">
            {uiText("Historial de análisis")}
          </span>
          <span className="text-xs text-gray-400 font-normal hidden sm:inline">
            {uiText("— cada análisis abre su página de detalle")}
          </span>
          <span className="text-xs font-medium text-gray-600 dark:text-gray-300 ml-2">
            ({filtered.length})
          </span>
        </div>
        <span className="text-xs font-medium text-brand-500">{open ? uiText("Ocultar") : uiText("Ver")}</span>
      </button>

      {open && (
        <div className="px-5 pb-5 border-t border-gray-100 dark:border-navy-600">
          <div className="mt-3 mb-4 flex flex-wrap items-center gap-3">
            <input
              type="text"
              placeholder={uiText("Filtrar por id del sujeto (p. ej. TIBIA-20000921234058) o carpeta…")}
              value={filterPaciente}
              onChange={(e) => setFilterPaciente(e.target.value)}
              className="flex-1 min-w-[180px] rounded border border-gray-200 bg-white px-3 py-1.5 text-sm dark:bg-navy-700 dark:text-white dark:border-navy-600"
            />
            <select
              value={filterKind}
              onChange={(e) => setFilterKind(e.target.value as 'all' | 'segmentation' | 't2_map' | 'wf')}
              className="rounded border border-gray-200 bg-white px-3 py-1.5 text-sm dark:bg-navy-700 dark:text-white dark:border-navy-600"
            >
              <option value="all">{uiText("Todos los tipos")}</option>
              <option value="segmentation">{uiText("Segmentaciones")}</option>
              <option value="t2_map">{uiText("Mapas T2")}</option>
              <option value="wf">{uiText("Separaciones A/G")}</option>
            </select>
            <button
              onClick={load}
              disabled={loading}
              className="inline-flex items-center gap-1 rounded border border-gray-200 bg-white px-2 py-1.5 text-xs text-gray-700 hover:bg-gray-50 dark:bg-navy-800 dark:text-gray-300 dark:border-navy-600 disabled:opacity-50"
            >
              <MdRefresh className={loading ? 'animate-spin' : ''} /> {uiText("Refrescar")}
            </button>
          </div>

          {/* Excel general: los datos de TODOS los análisis, cada fila con su id_sujeto */}
          <div className="mb-4 flex flex-wrap items-center gap-2 text-xs text-gray-600 dark:text-gray-300">
            <span>{uiText("Análisis creados desde")}</span>
            <input
              type="date"
              value={excelDesde}
              onChange={(e) => setExcelDesde(e.target.value)}
              title={uiText("Deja vacío para llevar todos. La fecha es el día en que se creó el análisis, no el de la adquisición")}
              className="rounded border border-gray-200 bg-white px-2 py-1 text-xs dark:bg-navy-700 dark:text-white dark:border-navy-600"
            />
            <a
              href={MapasT2Service.exportExcelGeneralUrl(excelDesde ? { fecha_desde: excelDesde } : undefined)}
              target="_blank"
              rel="noopener noreferrer"
              title={uiText("Un libro con todas las hojas de datos de todos los análisis (sujetos, mapas, distribución, percentiles, píxeles, señal por eco, PI, separaciones); cada fila lleva su id_sujeto")}
              className="inline-flex items-center gap-1 rounded border border-emerald-300 bg-emerald-50 px-2 py-1.5 font-semibold text-emerald-700 hover:bg-emerald-100 dark:bg-emerald-900/30 dark:text-emerald-300 dark:border-emerald-700"
            >
              <MdFileDownload /> {uiText("Excel general (todos los sujetos)")}
            </a>
          </div>

          {error && <p className="text-sm text-red-500 mb-3">{uiText(error)}</p>}
          {loading && <p className="text-sm text-gray-500">{uiText("Cargando…")}</p>}
          {!loading && totalSesiones === 0 && (
            <div className="rounded-md border border-dashed border-gray-300 bg-gray-50 p-4 text-center text-xs text-gray-500 dark:bg-navy-800 dark:border-navy-600 dark:text-gray-400">
              {uiText("Sin análisis persistidos para los filtros actuales.")}
            </div>
          )}

          {!loading && totalSesiones > 0 && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2 text-xs text-gray-600 dark:text-gray-300">
                <span>
                  {uiText("Mostrando sesiones")} <strong>{pageStart + 1}</strong>–<strong>{pageEnd}</strong> {uiText("de")} <strong>{totalSesiones}</strong>
                </span>
                <span className="ml-auto">{uiText("Sesiones por página:")}</span>
                <select
                  value={pageSize}
                  onChange={(e) => setPageSize(Number(e.target.value))}
                  className="rounded border border-gray-200 bg-white px-2 py-1 dark:bg-navy-700 dark:text-white dark:border-navy-600"
                >
                  <option value="5">5</option>
                  <option value="10">10</option>
                  <option value="20">20</option>
                  <option value="50">50</option>
                </select>
              </div>

              {pageGrouped.map(([reconKey, sesionesPage]) => {
                // El sujeto es el mismo en todas las sesiones de una reconstrucción.
                const idSujeto = sesionesPage[0]?.items[0]
                  ? idSujetoDe(sesionesPage[0].items[0])
                  : '';
                return (
                <div key={reconKey} className="rounded-md border border-gray-200 dark:border-navy-600 overflow-hidden">
                  <div className="bg-gray-50 dark:bg-navy-700 px-3 py-2 text-xs font-semibold text-gray-700 dark:text-gray-200 flex flex-wrap items-center gap-2">
                    <MdFolder className="h-4 w-4" />
                    <span className="font-mono">{reconKey}</span>
                    {idSujeto && (
                      <>
                        <span
                          className="rounded bg-brand-50 px-1.5 py-0.5 text-[11px] font-bold text-brand-700 dark:bg-brand-900/30 dark:text-brand-300"
                          title={uiText("Id del sujeto de prueba: la carpeta sin el prefijo horario. Es la clave para cruzar este análisis con los demás del mismo sujeto.")}
                        >
                          {uiText("Sujeto")} {idSujeto}
                        </span>
                        <a
                          href={MapasT2Service.exportExcelGeneralUrl({
                            id_sujeto: idSujeto,
                            ...(excelDesde ? { fecha_desde: excelDesde } : {}),
                          })}
                          target="_blank"
                          rel="noopener noreferrer"
                          title={uiText("Excel con los datos de todos los análisis de este sujeto")}
                          className="text-[11px] font-semibold text-emerald-700 hover:underline dark:text-emerald-300"
                        >
                          {uiText("Excel del sujeto")}
                        </a>
                      </>
                    )}
                    <span className="ml-auto text-gray-500">
                      {sesionesPage.length} {uiText("sesión")}{sesionesPage.length !== 1 ? 'es' : ''}
                    </span>
                  </div>

                  {sesionesPage.map((sesion, sIdx) => {
                    const sessionNum = sesionesPage.length - sIdx;
                    // Análisis repetidos de una misma serie (reproceso con la misma
                    // máscara): la etiqueta sola no los distingue, se agrega la hora.
                    const repetidas = etiquetasRepetidas(sesion.items);
                    const aviso = avisoSeparaciones(sesion.items);
                    // Las separaciones con ecos complejos (y sus mapas Water/Fat)
                    // llevan la marca φ: la etiqueta sola no las distingue.
                    const conFase = separacionesConFase(sesion.items);
                    return (
                      <div
                        key={sesion.session_id}
                        className="border-t border-gray-100 dark:border-navy-700 px-3 py-2.5 flex flex-wrap items-center gap-2 hover:bg-gray-50 dark:hover:bg-navy-700/50"
                      >
                        <span className="text-xs font-bold text-brand-700 dark:text-brand-300 whitespace-nowrap">
                          {uiText("Sesión #")}{sessionNum}
                        </span>
                        <span className="text-xs text-gray-500 dark:text-gray-400 whitespace-nowrap">
                          {sesion.timestamp ? fmtDate(sesion.timestamp) : '—'}
                        </span>
                        {aviso && (
                          <span
                            className="text-[11px] text-violet-700 dark:text-violet-300"
                            title={uiText("Cada mapa Water/Fat se calculó sobre la separación agua/grasa creada en su misma hora. Al pasar el puntero sobre un mapa se indica su separación; el Excel del sujeto lleva una hoja por separación.")}
                          >
                            {aviso}
                          </span>
                        )}
                        <div className="flex flex-wrap items-center gap-1.5 ml-auto">
                          {sesion.items.map((it) => {
                            const m = KIND_META[it.kind];
                            return (
                              <Link
                                key={it.job_id}
                                href={`/admin/mapas-t2/detalle/${it.job_id}`}
                                className={`inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${m?.chip ?? ''}`}
                                title={tituloDeAnalisis(it)}
                              >
                                {etiquetaConHora(it, repetidas)}
                                {naceDeSeparacionConFase(it, conFase) && (
                                  <span className={MARCA_FASE_HMRGC.className} title={uiText(MARCA_FASE_HMRGC.title)}>
                                    {uiText(MARCA_FASE_HMRGC.texto)}
                                  </span>
                                )}
                                {it.n_pixels_fit != null && (
                                  <span className="text-[10px] font-normal opacity-70">
                                    {it.n_pixels_fit.toLocaleString(currentRegion())} px
                                  </span>
                                )}
                                {it.area_cortical_px != null && (
                                  <span className="text-[10px] font-normal opacity-70">
                                    {it.area_cortical_px.toLocaleString(currentRegion())} px²
                                  </span>
                                )}
                                <MdChevronRight className="h-3.5 w-3.5" />
                              </Link>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}
                  </div>
                );
              })}

              {totalPages > 1 && (
                <div className="mt-4 flex items-center justify-center gap-1 text-xs">
                  <button
                    onClick={() => setPage(0)}
                    disabled={currentPage === 0}
                    className="px-2 py-1 rounded border border-gray-200 bg-white hover:bg-gray-50 disabled:opacity-40 dark:bg-navy-800 dark:border-navy-600 dark:text-gray-300"
                  >«</button>
                  <button
                    onClick={() => setPage((p) => Math.max(0, p - 1))}
                    disabled={currentPage === 0}
                    className="px-2 py-1 rounded border border-gray-200 bg-white hover:bg-gray-50 disabled:opacity-40 dark:bg-navy-800 dark:border-navy-600 dark:text-gray-300"
                  >‹</button>
                  {Array.from({ length: totalPages }, (_, i) => i)
                    .filter((i) => Math.abs(i - currentPage) <= 2 || i === 0 || i === totalPages - 1)
                    .reduce<Array<number | '...'>>((acc, i) => {
                      const prev = acc[acc.length - 1];
                      if (prev !== undefined && prev !== '...' && i - (prev as number) > 1) acc.push('...');
                      acc.push(i);
                      return acc;
                    }, [])
                    .map((entry, idx) => entry === '...' ? (
                      <span key={`gap-${idx}`} className="px-2 text-gray-400">…</span>
                    ) : (
                      <button
                        key={entry}
                        onClick={() => setPage(entry as number)}
                        className={`px-2.5 py-1 rounded border ${
                          entry === currentPage
                            ? 'bg-brand-500 text-white border-brand-500'
                            : 'border-gray-200 bg-white hover:bg-gray-50 dark:bg-navy-800 dark:border-navy-600 dark:text-gray-300'
                        }`}
                      >{(entry as number) + 1}</button>
                    ))}
                  <button
                    onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
                    disabled={currentPage === totalPages - 1}
                    className="px-2 py-1 rounded border border-gray-200 bg-white hover:bg-gray-50 disabled:opacity-40 dark:bg-navy-800 dark:border-navy-600 dark:text-gray-300"
                  >›</button>
                  <button
                    onClick={() => setPage(totalPages - 1)}
                    disabled={currentPage === totalPages - 1}
                    className="px-2 py-1 rounded border border-gray-200 bg-white hover:bg-gray-50 disabled:opacity-40 dark:bg-navy-800 dark:border-navy-600 dark:text-gray-300"
                  >»</button>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
