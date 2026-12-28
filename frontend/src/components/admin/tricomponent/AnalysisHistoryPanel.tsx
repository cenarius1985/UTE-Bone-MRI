'use client';

import { currentRegion, useUiText } from 'components/Language';
import { UnifiedPanel } from './UnifiedPanel';
import { useEffect, useMemo, useState } from 'react';
import {
  MdAutorenew, MdContentCopy, MdDelete, MdDownload, MdExpandLess, MdExpandMore, MdImage, MdPrint, MdRefresh, MdTableChart,
} from 'react-icons/md';
import Swal from 'sweetalert2';

import PIEcoSelector, { cargarPIConfig, type PIConfig } from 'components/admin/tricomponent/PIEcoSelector';
import T2StarPlotlyChart from 'components/admin/tricomponent/T2StarPlotlyChart';
// Misma lectura del ancla que el reporte: la tarjeta BM dice si el ancla se midió o se declaró.
import { notaBmCongelado } from 'components/admin/reporte-t2/lecturaPools';
import TricomponentLLMAnalysisCard from 'components/admin/tricomponent/TricomponentLLMAnalysisCard';
import { buildMetricasRow, buildMetricasTSV, piClasicoDesdeSenal, tesDisponibles } from 'components/admin/tricomponent/metricasExport';
import { formatearPriors } from 'components/admin/tricomponent/priorsFormat';
import PriorsPanel, { PRIORS_DEFECTO, type PriorsValores } from 'components/admin/tricomponent/PriorsPanel';
import { priorsDesdePerfil } from 'components/admin/tricomponent/priorsProfile';
import { TricomponentService } from 'services/tricomponent.service';

import type {
  AnalysisHistoryItem,
  OrigenT2BM,
  RecalcularResponse,
  T2StarPlotData,
  T2StarResults,
  TipoTejido,
} from 'types/tricomponent.types';


// Extrae HH:MM:SS de un folder con formato "HHMMSS_Paciente-X"
function extractHoraFromFolder(folder: string | undefined): string | undefined {
  if (!folder) return undefined;
  const six = folder.slice(0, 6);
  if (!/^\d{6}$/.test(six)) return undefined;
  return `${six.slice(0, 2)}:${six.slice(2, 4)}:${six.slice(4, 6)}`;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function fmtMs(us: number | null): string {
  if (us == null || !isFinite(us)) return '—';
  return `${(us / 1000).toFixed(2)} ms`;
}

function tejidoLabel(t: string): string {
  const map: Record<string, string> = {
    cortical: 'Cortical', medula: 'Médula', tejido: 'Tejido', grasa: 'Grasa',
  };
  return map[t] ?? t;
}

/**
 * Items del mismo lote CONTIGUOS y ordenados (sección, luego recon) — pero
 * NUNCA colapsados: son análisis independientes que se lanzaron juntos y así
 * deben seguirse viendo. El lote aparece en la posición de su primer miembro
 * en el orden temporal original; los singles no se tocan.
 */
const ORDEN_ALGO: Record<string, number> = { cs: 0, rss: 1, sense: 2 };
function ordenarContiguos(items: AnalysisHistoryItem[]): AnalysisHistoryItem[] {
  const lotesSalidos = new Set<string>();
  const salida: AnalysisHistoryItem[] = [];
  for (const it of items) {
    if (!it.batch_id) { salida.push(it); continue; }
    if (lotesSalidos.has(it.batch_id)) continue;   // el lote ya salió entero
    const lote = items.filter(x => x.batch_id === it.batch_id);
    lote.sort((a, b) =>
      ((a.roi_indice ?? 0) - (b.roi_indice ?? 0)) ||
      ((ORDEN_ALGO[a.algoritmo] ?? 9) - (ORDEN_ALGO[b.algoritmo] ?? 9)));
    salida.push(...lote);
    lotesSalidos.add(it.batch_id);
  }
  return salida;
}

// ── Ítem expandible ───────────────────────────────────────────────────────────

function HistoryItem({
  item,
  onDelete,
  hermanosLote,
  onRecalculated,
}: {
  item: AnalysisHistoryItem;
  onDelete: (item: AnalysisHistoryItem) => void;
  /** M9: los demás análisis del MISMO lote (para el recálculo de lote). */
  hermanosLote?: AnalysisHistoryItem[];
  onRecalculated?: () => void;
}) {
  const uiText = useUiText();
  const [open, setOpen] = useState(false);
  const [plotData, setPlotData] = useState<T2StarPlotData | null>(null);
  const [results, setResults] = useState<T2StarResults | null>(null);
  const [plotLoading, setPlotLoading] = useState(false);
  const [plotError, setPlotError] = useState<string | null>(null);
  const [plotFetched, setPlotFetched] = useState(false);

  // Al expandir, cargar plot_data + results desde Parse (via getAnalysisJob) para
  // re-renderizar el gráfico Plotly y el panel de análisis LLM desde el historial.
  // El fetch es perezoso: solo se hace la primera vez que se expande cada ítem.
  useEffect(() => {
    if (!open || plotFetched || !item.analysis_id) return;
    setPlotLoading(true);
    setPlotError(null);
    TricomponentService.getAnalysisJob(item.analysis_id)
      .then(job => {
        setPlotData(job.plot_data ?? null);
        setResults(job.results ?? null);
      })
      .catch(e => setPlotError(e instanceof Error ? e.message : String(e)))
      .finally(() => {
        setPlotLoading(false);
        setPlotFetched(true);
      });
  }, [open, plotFetched, item.analysis_id]);

  // ── Exportación de métricas (copiar TSV / descargar .xlsx) ─────────────────
  // Mismos handlers que en T2StarResultsPanel: leen plotData.metrics (ya cargado
  // perezosamente al expandir) y arman la fila ancha en formato ordenado.
  // Con él viaja el PI clásico dual-eco (M8) calculado de las señales por TE
  // del análisis (results), con los TEs elegibles del propio estudio.
  const [copiado, setCopiado] = useState(false);
  const tes = useMemo(() => tesDisponibles(results?.datos_te_us ?? []), [results?.datos_te_us]);
  const [piCfg, setPiCfg] = useState<PIConfig | null>(null);
  useEffect(() => {
    // Al cargar los results (expand) se resuelven los defaults/sticky contra
    // la rejilla de ESTE análisis; si el protocolo cambió, el TE guardado se
    // ajusta al eco más cercano disponible.
    setPiCfg(cargarPIConfig(results?.datos_te_us ?? []));
  }, [results?.datos_te_us]);
  const piRes = useMemo(
    () => (piCfg && results && tes.length >= 2
      ? piClasicoDesdeSenal(results.datos_te_us, results.datos_promedio_tejido ?? [],
                            piCfg.teCortoUs, piCfg.teLargoUs)
      : null),
    [piCfg, results, tes],
  );

  // ── M9: recálculo desde las series persistidas ─────────────────────────
  const [recalcOpen, setRecalcOpen] = useState(false);
  const [recalcPriors, setRecalcPriors] = useState<PriorsValores>({ ...PRIORS_DEFECTO });
  const [recalcOrigen, setRecalcOrigen] = useState<OrigenT2BM>('fijo');
  const [recalcBusy, setRecalcBusy] = useState(false);
  const [recalcProg, setRecalcProg] = useState<string | null>(null);

  const priorsDoc: Record<string, unknown> =
    (results?.priors_usados as Record<string, unknown> | null | undefined) ?? {};
  const abrirRecalc = () => {
    // M9 (decisión del usuario): el recálculo usa el PERFIL ACTIVO al momento
    // de aplicarlo — lo que esté encendido ahora en el panel (p.ej. bandas
    // libres), no los priors con los que salió el original. Respaldo: los
    // priors del propio ítem mientras carga / si no hay perfil guardado.
    setRecalcPriors(priorsDesdePerfil(priorsDoc));
    setRecalcOrigen(priorsDoc.origen_t2_bm === 'roi_medula' ? 'roi_medula' : 'fijo');
    setRecalcProg(null);
    setRecalcOpen(true);
    TricomponentService.getPriorsProfile()
      .then(resp => {
        const valores = resp.valores as Record<string, unknown>;
        setRecalcPriors(priorsDesdePerfil(valores));
        setRecalcOrigen(valores.origen_t2_bm === 'roi_medula' ? 'roi_medula' : 'fijo');
      })
      .catch(() => { /* sin perfil guardado: queda la precarga del ítem */ });
  };

  const _priorsBody = () => ({ origen_t2_bm: recalcOrigen, ...recalcPriors });

  async function handleRecalcular(lote: boolean) {
    const objetivos = (lote && hermanosLote?.length ? hermanosLote : [item]).filter(o => o.object_id);
    if (!objetivos.length) return;
    setRecalcBusy(true);
    setRecalcProg(lote ? `0/${objetivos.length}` : null);
    const batchId = lote ? `recalc_${Date.now()}` : undefined;
    let aviso: string | null = null;
    let ultimo: RecalcularResponse | null = null;
    let errores = 0;
    for (let i = 0; i < objetivos.length; i++) {
      try {
        const resp = await TricomponentService.recalcular(objetivos[i].object_id!, {
          priors: _priorsBody(),
          batch_id: batchId,
          batch_total: lote ? objetivos.length : undefined,
        });
        ultimo = resp;
        if (resp.aviso_ruido) aviso = resp.aviso_ruido;
      } catch {
        errores += 1;
      }
      setRecalcProg(`${i + 1}/${objetivos.length}`);
    }
    setRecalcBusy(false);
    setRecalcOpen(false);
    if (ultimo) {
      void Swal.fire({
        icon: errores ? 'warning' : 'success',
        title: errores
          ? uiText("Recálculo: {{0}} ok, {{1}} fallaron", objetivos.length - errores, errores)
          : (lote ? uiText("Lote recalculado ({{0}})", objetivos.length) : uiText("Análisis recalculado")),
        html: `<span class="text-xs font-mono">${ultimo.analysis_id}</span>`
          + (aviso ? `<br/><span class="text-xs text-amber-600 text-left">${aviso}</span>` : ''),
      });
      onRecalculated?.();
    }
  }

  async function handleCopyMetricas() {
    if (!plotData?.metrics?.length) return;
    const tsv = buildMetricasTSV(plotData.metrics, piRes ?? undefined);
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(tsv);
      } else {
        throw new Error('clipboard API no disponible');
      }
    } catch {
      const ta = document.createElement('textarea');
      ta.value = tsv;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand('copy'); } catch { /* sin portapapeles */ }
      document.body.removeChild(ta);
    }
    setCopiado(true);
    window.setTimeout(() => setCopiado(false), 2000);
  }

  async function handleDownloadXlsx() {
    if (!plotData?.metrics?.length || !item.analysis_id) return;
    const XLSX = await import('xlsx');
    const row = buildMetricasRow(plotData.metrics, piRes ?? undefined);
    const ws = XLSX.utils.json_to_sheet([row]);
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, 'Métricas');
    XLSX.writeFile(wb, `metricas_${item.analysis_id}.xlsx`);
  }

  return (
    <div className="rounded-xl border border-gray-200 dark:border-navy-700 overflow-hidden">
      <div
        className="w-full flex items-center justify-between px-4 py-3 hover:bg-gray-50 dark:hover:bg-navy-700 transition-colors text-left cursor-pointer"
        onClick={() => setOpen(v => !v)}
        role="button"
        tabIndex={0}
        onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') setOpen(v => !v); }}
      >
        <div className="flex flex-col gap-0.5">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-medium text-sm text-gray-800 dark:text-white">
              {uiText("Paciente")} {item.paciente_id}
            </span>
            <span className="rounded-full bg-indigo-100 dark:bg-indigo-900/30 text-indigo-700 dark:text-indigo-300 text-xs px-2 py-0.5 font-medium">
              {tejidoLabel(item.tipo_tejido)}
            </span>
            <span className="text-xs uppercase text-gray-400">{item.algoritmo}{item.algoritmo==='m2' && (item.fase_m2==null?uiText(" · fase sin registro"):item.fase_m2?uiText(" · con corrección"):uiText(" · sin corrección"))}</span>
            {item.batch_id && (
              <span
                className="rounded-full bg-brand-100 dark:bg-brand-900/30 text-brand-700 dark:text-brand-300 text-xs px-2 py-0.5 font-semibold"
                title={uiText("Lanzado junto a otros análisis (lote {{0}})", item.batch_id)}
              >
                {uiText("⧉ lote·")}{item.batch_total ?? '—'}
              </span>
            )}
            {item.batch_id && <a className="text-sm text-brand-600 underline" onClick={e=>e.stopPropagation()}
              href={'/admin/analisis-t2?repetir='+encodeURIComponent(item.batch_id)}>{uiText("Reabrir ROI del lote")}</a>}
            {item.etiqueta_roi && (
              <span
                className="rounded-full bg-amber-100 dark:bg-amber-900/30 text-amber-800 dark:text-amber-300 text-xs px-2 py-0.5 font-semibold"
                title={uiText("Sección {{0}} del set del lote", item.roi_indice ?? 0)}
              >
                {item.etiqueta_roi}
              </span>
            )}
            {item.sitio_anatomico && (
              <span
                className="rounded-full bg-teal-100 dark:bg-teal-900/30 text-teal-800 dark:text-teal-300 text-xs px-2 py-0.5 font-semibold"
                title={
                  item.sitio_anatomico_origen === 'analisis'
                    ? uiText("Sitio declarado por el análisis")
                    : uiText("Sitio heredado del registro del paciente")
                }
              >
                🦴 {item.sitio_anatomico}
              </span>
            )}
            {item.usar_alineadas && (
              <span className="text-xs text-teal-600 dark:text-teal-400">{uiText("alineado")}</span>
            )}
            {item.modo_tejido === 'pixeles' && (
              ['capas_t2','reloj_t2','franjas_t2'].includes(item.seleccion_origen??'') ? (
                <span className="rounded-full bg-teal-100 px-2 py-0.5 text-xs text-teal-800">
                  {item.seleccion_origen==='capas_t2' ? uiText("Capas corticales") : item.seleccion_origen==='reloj_t2'?uiText("Reloj T2"):uiText("Franja T2")} · {item.seleccion_n_pixeles} px
                </span>
              ) : item.seleccion_origen === 'lineas_segmentacion' ? (
                <span
                  className="rounded-full bg-amber-100 dark:bg-amber-900/30 text-amber-700 dark:text-amber-300 text-xs px-2 py-0.5 font-semibold"
                  title={
                    `Líneas de segmentación (perfil de porosidad, PRD 11)` +
                    (item.seleccion_n_pixeles != null ? ` · ${item.seleccion_n_pixeles} px` : '')
                  }
                >
                  {uiText("📏 Líneas")}{item.seleccion_n_pixeles != null ? ` · ${item.seleccion_n_pixeles} px` : ''}
                </span>
              ) : (
              <span
                className="rounded-full bg-brand-100 dark:bg-brand-900/30 text-brand-700 dark:text-brand-300 text-xs px-2 py-0.5 font-semibold"
                title={
                  `Mapa T2 (decaimiento rápido)` +
                  (item.seleccion_n_pixeles != null ? ` · ${item.seleccion_n_pixeles} px` : '') +
                  (item.seleccion_umbral_t2_us != null ? ` · T2 ≤ ${item.seleccion_umbral_t2_us.toFixed(0)} µs` : '')
                }
              >
                {uiText("⚡ Mapa T2")}{item.seleccion_percentil != null ? ` · P=${item.seleccion_percentil}%` : ''}
              </span>
              )
            )}
          </div>
          <span className="text-xs text-gray-400">
            {item.fecha_reconstruccion}
            {item.created_at && ` · ${new Date(item.created_at).toLocaleString(currentRegion())}`}
          </span>
        </div>
        <div className="flex items-center gap-3 shrink-0 ml-2">
          {item.recalculo_de && (
            <span className="rounded-md bg-purple-100 px-2 py-0.5 text-[11px] font-semibold
                             text-purple-700 dark:bg-purple-500/20 dark:text-purple-300"
                  title={uiText("Recálculo de {{0}} — el original no se tocó", item.recalculo_de)}>
              {uiText("↻ recálculo")}
            </span>
          )}
          {item.t2_bw_us != null && (
            <span className="text-xs font-mono text-gray-500">
              T2*bw {fmtMs(item.t2_bw_us)}
            </span>
          )}
          {item.t2_mono_us != null && (
            <span className="text-xs font-mono text-gray-500">
              T2* {fmtMs(item.t2_mono_us)}
            </span>
          )}
          {item.analysis_id && (
            <button
              onClick={e => {
                e.stopPropagation();
                window.open(`/admin/reporte-t2/${item.analysis_id}`, '_blank', 'noopener');
              }}
              title="Abrir reporte imprimible (PDF)"
              className="flex items-center justify-center rounded-lg border border-brand-200 p-1.5 text-brand-500 hover:bg-brand-50 dark:border-brand-800 dark:hover:bg-brand-900/20 transition-colors"
              aria-label={uiText("Imprimir reporte")}
            >
              <MdPrint className="h-4 w-4" />
            </button>
          )}
          <button
            onClick={e => { e.stopPropagation(); onDelete(item); }}
            title={uiText("Eliminar análisis y todos sus archivos")}
            className="flex items-center justify-center rounded-lg border border-red-200 p-1.5 text-red-500 hover:bg-red-50 dark:border-red-800 dark:hover:bg-red-900/20 transition-colors"
            aria-label={uiText("Eliminar análisis")}
          >
            <MdDelete className="h-4 w-4" />
          </button>
          {open ? <MdExpandLess className="h-5 w-5 text-gray-400" /> : <MdExpandMore className="h-5 w-5 text-gray-400" />}
        </div>
      </div>

      {open && (
        <div className="px-4 pb-4 border-t border-gray-100 dark:border-navy-700 pt-3 flex flex-col gap-4">
          {results?.unified && <UnifiedPanel fit={results.unified} />}
          {/* Métricas + Descargas */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="flex flex-col gap-1 text-sm">
              <p className="font-semibold text-xs text-gray-400 uppercase mb-1">{uiText("Resultados")}</p>
              {item.t2_bw_us != null && <p>T2* BW: <span className="font-mono">{fmtMs(item.t2_bw_us)}</span></p>}
              {item.t2_pw_us != null && <p>T2* PW: <span className="font-mono">{fmtMs(item.t2_pw_us)}</span></p>}
              {item.t2_bm_us != null && <p>T2* BM: <span className="font-mono">{fmtMs(item.t2_bm_us)}</span></p>}
              {item.t2_mono_us != null && <p>T2* mono: <span className="font-mono">{fmtMs(item.t2_mono_us)}</span></p>}
              {item.r2_ajuste != null && <p>R²: <span className="font-mono">{item.r2_ajuste.toFixed(4)}</span></p>}
              {item.rmse != null && <p>RMSE: <span className="font-mono">{item.rmse.toFixed(2)}</span></p>}
              <p className="text-xs text-gray-400 mt-1">
                {uiText("Modelo:")} {item.modelo_principal} · {item.converged ? uiText("✓ Convergió") : uiText("⚠ No convergió")}
              </p>
              {/*
                Marca de no fiable en el listado. Aquí importa porque el
                historial es donde se comparan análisis entre sí: un ajuste con
                parámetros en el límite no debe poder confundirse con uno bueno
                sólo porque su R² sea alto.

                Sólo se pinta cuando `fiable === false`. Los análisis guardados
                antes de esta versión traen `undefined`, y en ese caso no se
                muestra nada: es preferible el silencio a afirmar que algo es
                fiable sin haberlo comprobado.
              */}
              {item.fiable_pw!=null && <span className="rounded border px-2 text-xs">
                {uiText("Ligada ·")} {item.fiable_bw?uiText("Fiable"):uiText("Revisar")} {uiText("· Poro ·")} {item.fiable_pw?uiText("Fiable"):uiText("Revisar")} {uiText("· Grasa ·")} {item.fiable_fat?uiText("Fiable"):uiText("Revisar")}
              </span>}
              {item.fiable_complejo!=null && <span className="rounded border px-2 text-xs">
                {uiText("Complejo conjunto ·")} {item.fiable_complejo?uiText("Fiable"):uiText("Revisar")}
              </span>}
              {item.fiable === false && (
                <p className="mt-1 inline-flex items-center gap-1 rounded-md bg-amber-100 px-2 py-0.5
                              text-xs font-semibold text-amber-800
                              dark:bg-amber-500/20 dark:text-amber-300">
                  ⚠ {item.fiable_complejo==null?uiText("No fiable"):uiText("Revisar criterio combinado")}
                  {item.motivos_fiabilidad?.length ? ' · ' + item.motivos_fiabilidad.join(', ') : ''}
                  {(item.params_en_tope ?? []).length > 0 && (
                    <span className="font-mono font-normal">
                      · {(item.params_en_tope ?? []).map(p => p.split('@')[0]).join(', ')} {uiText("en el límite")}
                    </span>
                  )}
                </p>
              )}
              {item.fiable !== false && item.modelo_recomendado === '2-Comp-CS' && (
                <p className="mt-1 text-xs text-amber-600 dark:text-amber-400">
                  {uiText("⚠ AICc recomienda 2 componentes")}
                </p>
              )}

              {/* Selección por píxeles: líneas de segmentación (PRD 11) o Mapa T2 */}
              {item.modo_tejido === 'pixeles' && (
                <div className="mt-2 rounded-lg border border-brand-100 dark:border-brand-900/40 bg-brand-50/50 dark:bg-brand-900/10 p-2">
                  <p className="font-semibold text-xs text-brand-600 dark:text-brand-400 uppercase mb-1">
                    {item.seleccion_origen === 'lineas_segmentacion'
                      ? uiText("📏 Líneas de segmentación · perfil de porosidad")
                      : item.seleccion_origen==='capas_t2' ? uiText("Capas corticales") : item.seleccion_origen === 'franjas_t2' ? uiText("Barrido continuo por franjas") : item.seleccion_origen === 'reloj_t2' ? uiText("Reloj cortical · Mapas T2") : uiText("⚡ Mapa T2 · decaimiento rápido")}
                  </p>
                  {item.seleccion_percentil != null && (
                    <p className="text-xs">{uiText("Percentil:")} <span className="font-mono font-semibold">{item.seleccion_percentil}%</span> {uiText("más rápido")}</p>
                  )}
                  {item.seleccion_n_pixeles != null && (
                    <p className="text-xs">{uiText("Píxeles TEJIDO:")} <span className="font-mono">{item.seleccion_n_pixeles}</span></p>
                  )}
                  {item.seleccion_umbral_t2_us != null && (
                    <p className="text-xs">{uiText("Umbral T2 ≤")} <span className="font-mono">{item.seleccion_umbral_t2_us.toFixed(0)}</span> µs</p>
                  )}
                  {(item.fraccion_agua != null || item.fraccion_grasa != null) && (
                    <p className="text-xs text-gray-500 mt-0.5">
                      {item.fraccion_agua != null && <>{uiText("Agua (BW+PW):")} <span className="font-mono">{item.fraccion_agua.toFixed(1)} %</span></>}
                      {item.fraccion_agua != null && item.fraccion_grasa != null && ' · '}
                      {item.fraccion_grasa != null && <>{uiText("Grasa (BM):")} <span className="font-mono">{item.fraccion_grasa.toFixed(1)} %</span></>}
                    </p>
                  )}
                </div>
              )}
            </div>

            {/* Archivos descargables */}
            {item.analysis_id && (
              <div className="flex flex-col gap-2">
                <p className="font-semibold text-xs text-gray-400 uppercase mb-1">{uiText("Archivos")}</p>
                <a
                  href={TricomponentService.getPreviewRoiUrl(item.analysis_id)}
                  download={`preview_rois_${item.paciente_id}_${item.tipo_tejido}.jpg`}
                  className="flex items-center gap-2 rounded-lg border border-gray-200 dark:border-navy-700 px-3 py-2 text-sm text-brand-500 hover:bg-brand-50 dark:hover:bg-brand-900/20 transition-colors"
                  title={uiText("Descargar preview de ROIs")}
                >
                  <MdImage className="h-4 w-4 shrink-0" />
                  Preview ROIs (.jpg)
                </a>
                <a
                  href={TricomponentService.getROIDataExportUrl(item.analysis_id)}
                  download={`analisis_${item.paciente_id}_${item.tipo_tejido}.xlsx`}
                  className="flex items-center gap-2 rounded-lg border border-gray-200 dark:border-navy-700 px-3 py-2 text-sm text-brand-500 hover:bg-brand-50 dark:hover:bg-brand-900/20 transition-colors"
                  title={uiText("Descargar Excel completo (DatosROI + ResultadosT2 + Curvas + Métricas)")}
                >
                  <MdTableChart className="h-4 w-4 shrink-0" />
                  {uiText("Excel completo (.xlsx)")}
                </a>
                <button
                  type="button"
                  onClick={abrirRecalc}
                  disabled={!item.object_id}
                  className="flex items-center gap-2 rounded-lg border border-purple-200 dark:border-purple-800 px-3 py-2 text-sm text-purple-600 dark:text-purple-300 hover:bg-purple-50 dark:hover:bg-purple-900/20 transition-colors disabled:opacity-40"
                  title={uiText("M9: re-ajustar con las series ya extraídas (sin re-dibujar ROIs) y los priors que elijas. Escribe un análisis NUEVO; el original no se toca.")}
                >
                  <MdAutorenew className="h-4 w-4 shrink-0" />
                  {uiText("Recalcular")}
                </button>
              </div>
            )}
          </div>

          {/* Gráfico T2* Plotly — reconstruido desde plot_data_json persistido en Parse. */}
          {item.analysis_id && (
            <div>
              <div className="flex items-center justify-between mb-1">
                <p className="font-semibold text-xs text-gray-400 uppercase">{uiText("Gráfico T2*")}</p>
                {/*
                  Exportar métricas (LSQ + MLE + Marrow) en formato ancho. Sólo
                  aparecen si hay plotData con métricas — mismo criterio que las
                  cards que renderiza T2StarPlotlyChart abajo.
                */}
                {plotData?.metrics?.length ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={handleCopyMetricas}
                      className="flex items-center gap-1 rounded-lg border border-gray-300 px-3 py-1.5 text-xs text-gray-600 hover:border-brand-400 hover:text-brand-600 dark:border-navy-700 dark:text-gray-300 transition-colors"
                      title={uiText("Copia T2* y fracciones de todos los modelos al portapapeles (TSV, para pegar en Excel)")}
                    >
                      <MdContentCopy className="h-4 w-4" />
                      {copiado ? uiText("✓ Copiado") : uiText("Copiar métricas")}
                    </button>
                    <button
                      type="button"
                      onClick={handleDownloadXlsx}
                      className="flex items-center gap-1 rounded-lg border border-gray-300 px-3 py-1.5 text-xs text-gray-600 hover:border-brand-400 hover:text-brand-600 dark:border-navy-700 dark:text-gray-300 transition-colors"
                      title={uiText("Descarga las métricas como archivo .xlsx (una fila por análisis)")}
                    >
                      <MdDownload className="h-4 w-4" />
                      {uiText("Descargar .xlsx")}
                    </button>
                    {piCfg && piRes?.pi != null && (
                      <span className="rounded-lg bg-brand-100 dark:bg-brand-900/30 px-2.5 py-1 text-xs font-bold text-brand-700 dark:text-brand-300"
                            title={uiText("PI clásico dual-eco con los TEs elegidos (viaja al Excel con sus intensidades)")}>
                        {uiText("PI clásico:")} {piRes.pi.toFixed(2)} %
                      </span>
                    )}
                  </div>
                ) : null}
              </div>
              {plotData?.metrics?.length && piCfg && (
                <div className="mb-2">
                  <PIEcoSelector tes={tes} config={piCfg} onChange={setPiCfg} />
                </div>
              )}
              {plotLoading && (
                <div className="h-32 rounded-lg bg-gray-100 dark:bg-navy-800 animate-pulse flex items-center justify-center text-sm text-gray-400">
                  {uiText("Cargando gráfico…")}
                </div>
              )}
              {!plotLoading && plotError && (
                <p className="text-sm text-red-500">{uiText("No se pudo cargar el gráfico:")} {plotError}</p>
              )}
              {!plotLoading && !plotError && plotData && (
                <T2StarPlotlyChart data={plotData} notaAncla={notaBmCongelado(results, plotData.metrics)} />
              )}
              {/* Priors usados en ESTE análisis (P4): los del propio
                  análisis, no los del perfil — dos análisis seguidos pueden
                  diferir sólo en esto. Formateo compartido en priorsFormat.ts. */}
              {!plotLoading && formatearPriors(results?.priors_usados).length > 0 && (
                <div className="mt-2 rounded-lg border border-gray-100 bg-gray-50 px-3 py-2 dark:border-navy-700 dark:bg-navy-800">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                    {uiText("Priors usados")}
                  </p>
                  <ul className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-gray-500 dark:text-gray-400">
                    {formatearPriors(results?.priors_usados).map(pr => (
                      <li key={pr.clave}>
                        {pr.etiqueta}: <b className="font-mono">{pr.valor}</b>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {!plotLoading && !plotError && plotFetched && !plotData && (
                <p className="text-sm text-gray-400">
                  {uiText("Este análisis no tiene datos Plotly persistidos (análisis antiguo previo a esta feature).")}
                </p>
              )}
            </div>
          )}

          {/* Preview ROIs del análisis */}
          {item.analysis_id && (
            <div>
              <p className="font-semibold text-xs text-gray-400 uppercase mb-1">Preview ROIs</p>
              <img
                src={TricomponentService.getPreviewRoiUrl(item.analysis_id)}
                alt="Preview ROIs"
                className="rounded-lg border border-gray-200 dark:border-navy-700 w-full max-h-48 object-contain bg-white"
                onError={e => { (e.target as HTMLImageElement).style.display = 'none'; }}
              />
            </div>
          )}

          {/* Pre-análisis LLM (restaurado o nuevo) — visible al expandir cualquier item del historial.
              Resuelve la persistencia del análisis IA al refrescar la página o al volver al historial. */}
          {item.analysis_id && results && (
            <TricomponentLLMAnalysisCard
              analysisId={item.analysis_id}
              results={results}
              plotData={plotData}
              tipoTejido={item.tipo_tejido as TipoTejido}
              pacienteId={item.paciente_id}
              fecha={item.fecha_reconstruccion ?? undefined}
              hora={extractHoraFromFolder(item.carpeta_reconstruccion)}
              algoritmo={item.algoritmo}
            />
          )}
          {item.analysis_id && plotFetched && !results && !plotError && (
            <p className="text-xs text-gray-400 italic">
              {uiText("Sin")} <code>results</code> {uiText("persistidos para este análisis — el pre-análisis IA no está disponible (análisis muy antiguo previo a esta feature).")}
            </p>
          )}
        </div>
      )}
          {/* ── M9: diálogo de recálculo ── */}
          {recalcOpen && (
            <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto
                            bg-black/40 p-4"
                 onClick={() => { if (!recalcBusy) setRecalcOpen(false); }}>
              <div className="mt-8 w-full max-w-xl rounded-2xl border border-gray-200
                              bg-white p-4 dark:border-navy-600 dark:bg-navy-800"
                   onClick={e => e.stopPropagation()}>
                <div className="mb-2 flex items-center gap-2">
                  <MdAutorenew className="h-5 w-5 text-purple-500" />
                  <p className="text-sm font-bold text-gray-700 dark:text-gray-200">
                    {uiText("Recalcular")} {item.etiqueta_roi ? `· ${item.etiqueta_roi}` : ''} · {item.algoritmo.toUpperCase()}
                  </p>
                  <button type="button" onClick={() => setRecalcOpen(false)} disabled={recalcBusy}
                          className="ml-auto text-gray-400 hover:text-gray-600 disabled:opacity-40">✕</button>
                </div>
                <p className="mb-3 text-xs leading-snug text-gray-500 dark:text-gray-400">
                  {uiText("Re-ajusta con las")} <b>{uiText("series ya extraídas")}</b> {uiText("de este análisis — sin re-dibujar ROIs. Escribe un análisis")} <b>{uiText("NUEVO")}</b> {uiText("que copia paciente, recon y etiqueta; el original no se toca. Los priors arrancan como los de este análisis.")}
                  {item.algoritmo === 'rss' && !results?.datos_promedio_ruido && (
                    <span className="mt-1 block text-amber-600 dark:text-amber-400">
                      {uiText("⚠ RSS sin media del fondo persistida: el recálculo usará ruido Rician (N=1) en vez de la chi-N del original.")}
                    </span>
                  )}
                </p>
                <div className="max-h-[55vh] overflow-y-auto pr-1">
                  <PriorsPanel valores={recalcPriors} onChange={setRecalcPriors}
                               origenT2bm={recalcOrigen} />
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <button type="button" onClick={() => handleRecalcular(false)}
                          disabled={recalcBusy}
                          className="rounded-lg bg-purple-600 px-4 py-2 text-sm font-semibold
                                     text-white hover:bg-purple-700 disabled:opacity-40">
                    {recalcBusy ? (recalcProg ?? uiText("Calculando…")) : uiText("Recalcular")}
                  </button>
                  {(hermanosLote?.length ?? 0) > 1 && (
                    <button type="button" onClick={() => handleRecalcular(true)}
                            disabled={recalcBusy}
                            className="rounded-lg border border-purple-300 px-4 py-2 text-sm
                                       font-semibold text-purple-600 hover:bg-purple-50
                                       disabled:opacity-40 dark:border-purple-700 dark:text-purple-300"
                            title={uiText("Recalcula los {{0}} análisis del lote con ESTOS priors (mismo batch nuevo)", hermanosLote!.length)}>
                      {recalcBusy ? (recalcProg ?? '…') : uiText("Recalcular lote ({{0}})", hermanosLote!.length)}
                    </button>
                  )}
                  {recalcBusy && recalcProg && (
                    <span className="text-xs font-mono text-gray-500">{recalcProg}</span>
                  )}
                </div>
              </div>
            </div>
          )}
    </div>
  );
}

// ── Panel principal ───────────────────────────────────────────────────────────

// ── Paginador numérico (reusado del ROIDataTable) ─────────────────────────────

const PAGE_SIZES_HIST = [5, 10, 20, 50] as const;

function HistoryPagination({
  currentPage, totalPages, onChange,
}: { currentPage: number; totalPages: number; onChange: (p: number) => void }) {
  if (totalPages <= 1) return null;
  const pages: (number | '…')[] = [];
  const push = (n: number | '…') => { if (pages[pages.length - 1] !== n) pages.push(n); };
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
      >‹</button>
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
          >{p + 1}</button>
        ),
      )}
      <button
        disabled={currentPage >= totalPages - 1}
        onClick={() => onChange(currentPage + 1)}
        className="rounded border border-gray-200 dark:border-navy-600 px-2 py-1 hover:border-brand-400 disabled:opacity-40"
      >›</button>
    </div>
  );
}

export default function AnalysisHistoryPanel() {
  const uiText = useUiText();
  const [allItems, setAllItems]   = useState<AnalysisHistoryItem[]>([]);
  const [loading, setLoading]     = useState(false);
  const [error, setError]         = useState<string | null>(null);
  const [searchInput, setSearchInput] = useState('');
  const [filter, setFilter]       = useState('');

  // Filtro de fechas del export masivo: EXCLUSIVAMENTE por fecha de CREACIÓN
  // del análisis (no la de reconstrucción de la carpeta). Por defecto HOY en
  // ambos calendarios — el caso habitual es "los análisis de hoy"; para
  // exportar todo el historial se limpian las fechas. toISOString() para que
  // el default coincida por construcción con la fecha UTC que compara el
  // backend (mismo día salvo franja nocturna).
  const hoyUtc = () => new Date().toISOString().slice(0, 10);
  const [fechaDesde, setFechaDesde] = useState(hoyUtc);
  const [fechaHasta, setFechaHasta] = useState(hoyUtc);

  // Paginación cliente (el backend trae hasta 200)
  const [pageSize, setPageSize]   = useState<number>(10);
  const [page, setPage]           = useState<number>(0);

  const load = () => {
    setLoading(true);
    setError(null);
    TricomponentService.listHistory({ limit: 200 })
      .then(r => setAllItems(r.items))
      .catch(e => setError(e.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  // Filtrado en cliente — instantáneo, sin llamadas adicionales
  const [methodFilter,setMethodFilter]=useState('');
  const visibleItems=allItems.filter(item=>{
    if(!methodFilter)return true;
    if(methodFilter==='m2_on'||methodFilter==='m2_off')
      return item.algoritmo==='m2' && item.fase_m2===(methodFilter==='m2_on');
    return item.algoritmo===methodFilter;
  });
  const filtered = filter.trim()
    ? visibleItems.filter(item =>
        item.paciente_id.toLowerCase().includes(filter.trim().toLowerCase()) ||
        item.carpeta_reconstruccion.toLowerCase().includes(filter.trim().toLowerCase())
      )
    : visibleItems;

  const totalPages   = Math.max(1, Math.ceil(filtered.length / pageSize));
  const currentPage  = Math.min(page, totalPages - 1);
  const pageStart    = currentPage * pageSize;
  const pageItems    = ordenarContiguos(filtered).slice(pageStart, pageStart + pageSize);

  // Reset página al cambiar filtro o pageSize
  useEffect(() => { setPage(0); }, [methodFilter, filter, pageSize, allItems.length]);

  const handleSearch = () => setFilter(searchInput);
  const handleReset  = () => { setSearchInput(''); setFilter(''); load(); };

  // ── Descarga masiva: Excel con TODOS los análisis del rango ─────────────
  // Una fila por análisis: marca temporal completa, métricas T2* (LSQ/MLE
  // Short/Long/BM + fracciones + porosidad), registro del paciente, links al
  // Preview ROIs y — desde M8 — el PI clásico dual-eco por análisis con los
  // TEs elegidos de la LISTA de disponibles (aplicados a todos; cada análisis
  // usa su eco más cercano y reporta los efectivos).
  const [tesLista, setTesLista] = useState<{ te_us: number; n_analisis: number }[]>([]);
  const [piTeCorto, setPiTeCorto] = useState(() =>
    Number(localStorage.getItem('analisis-t2.pi.bulk.corto')) || 30);
  const [piTeLargo, setPiTeLargo] = useState(() =>
    Number(localStorage.getItem('analisis-t2.pi.bulk.largo')) || 12200);

  // Lista de TEs disponibles (unión del historial reciente) — llega una vez.
  useEffect(() => {
    let vivo = true;
    TricomponentService.getTesDisponibles()
      .then(r => { if (vivo && r.tes.length > 0) setTesLista(r.tes); })
      .catch(() => { /* sin lista: los selects muestran sólo la elección */ });
    return () => { vivo = false; };
  }, []);

  // Si la elección guardada ya no existe en la lista (protocolo nuevo), se
  // ajusta sola: corto al menor disponible, largo al más cercano a 12.200 µs.
  useEffect(() => {
    if (tesLista.length === 0) return;
    const tes = tesLista.map(t => t.te_us);
    if (!tes.includes(piTeCorto)) {
      setPiTeCorto(Math.min(...tes));
    }
    if (!tes.includes(piTeLargo)) {
      setPiTeLargo(tes.reduce((b, t) => Math.abs(t - 12200) < Math.abs(b - 12200) ? t : b));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tesLista]);

  const handleDescargarExcel = () => {
    // Rango invertido: mejor no pedir — el backend responde 422, pero con
    // window.location.href el navegador mostraría el JSON crudo en vez de
    // la página. (Visto en producción: desde=hoy, hasta=julio.)
    if (fechaDesde && fechaHasta && fechaDesde > fechaHasta) {
      void Swal.fire({
        icon: 'warning',
        title: uiText("Rango de fechas invertido"),
        html: uiText("La fecha <b>desde</b> ({{0}}) es posterior a la <b>hasta</b> ({{1}}).<br/><span class=\"text-xs text-gray-500\">Corrige las fechas y vuelve a intentar.</span>", fechaDesde, fechaHasta),
        confirmButtonText: uiText("Entendido"),
      });
      return;
    }
    try {
      localStorage.setItem('analisis-t2.pi.bulk.corto', String(piTeCorto));
      localStorage.setItem('analisis-t2.pi.bulk.largo', String(piTeLargo));
    } catch { /* best-effort */ }
    window.location.href = TricomponentService.getHistoryExportUrl({
      fecha_desde: fechaDesde || undefined,
      fecha_hasta: fechaHasta || undefined,
      pi_te_corto_us: piTeCorto > 0 ? piTeCorto : undefined,
      pi_te_largo_us: piTeLargo > 0 ? piTeLargo : undefined,
    });
  };

  // ── Eliminar análisis con confirmación SweetAlert ─────────────────────────
  const handleDelete = async (item: AnalysisHistoryItem) => {
    const confirm = await Swal.fire({
      icon: 'warning',
      title: uiText("¿Eliminar análisis?"),
      html:
        uiText("Se borrará <b>permanentemente</b>:<br/>") +
        uiText("<span class=\"text-xs\">• Documento Parse <b>AnalisisT2Star</b></span><br/>") +
        uiText("<span class=\"text-xs\">• Todas las filas <b>DatosROI</b> asociadas</span><br/>") +
        uiText("<span class=\"text-xs\">• Archivos en disco (preview JPG, Excel)</span><br/><br/>") +
        `<span class="font-mono text-xs text-gray-500">${item.analysis_id}</span>`,
      showCancelButton: true,
      confirmButtonText: uiText("Sí, eliminar"),
      cancelButtonText: uiText("Cancelar"),
      confirmButtonColor: '#EF4444',
      cancelButtonColor: '#6B7280',
      focusCancel: true,
    });
    if (!confirm.isConfirmed) return;

    try {
      Swal.fire({
        title: uiText("Eliminando…"),
        allowOutsideClick: false,
        didOpen: () => Swal.showLoading(),
      });
      const result = await TricomponentService.deleteAnalysis(item.analysis_id);
      // Quitar de la lista local inmediatamente
      setAllItems(prev => prev.filter(x => x.object_id !== item.object_id));
      // Notificar a otros componentes (p.ej. ROIDataTable) para que recarguen
      // sus facetas y limpien la selección si estaban apuntando a este análisis.
      window.dispatchEvent(new CustomEvent('analysis-deleted', {
        detail: { analysis_id: item.analysis_id },
      }));
      Swal.fire({
        icon: 'success',
        title: uiText("Análisis eliminado"),
        html:
          uiText("DatosROI borrados: <b>{{0}}</b><br/>", result.parse.roi_deleted) +
          uiText("Carpeta del análisis: <b>{{0}}</b><br/>", result.disk_deleted ? uiText('eliminada') : uiText('sin archivos')) +
          uiText("Previews residuales eliminados: <b>{{0}}</b>", result.residual_previews_deleted),
        confirmButtonColor: '#422AFB',
        timer: 3000,
      });
    } catch (e) {
      Swal.fire({
        icon: 'error',
        title: uiText("Error al eliminar"),
        text: e instanceof Error ? uiText(e.message) : String(e),
        confirmButtonColor: '#422AFB',
      });
    }
  };

  // ── M9: recálculo de TODO el historial listado ──────────────────────────
  // Mismo contrato que el botón por ítem: priors del PERFIL ACTIVO (editables
  // en el diálogo), docs NUEVOS con batch propio, originales intactos.
  const [todoOpen, setTodoOpen] = useState(false);
  const [todoPriors, setTodoPriors] = useState<PriorsValores>({ ...PRIORS_DEFECTO });
  const [todoOrigen, setTodoOrigen] = useState<OrigenT2BM>('fijo');
  const [todoBusy, setTodoBusy] = useState(false);
  const [todoProg, setTodoProg] = useState<string | null>(null);
  // Rango del masivo: por fecha de CREACIÓN del análisis (createdAt), la
  // misma semántica que el export — vacío = todo el histórico.
  const [todoDesde, setTodoDesde] = useState('');
  const [todoHasta, setTodoHasta] = useState('');

  const abrirTodo = () => {
    setTodoPriors({ ...PRIORS_DEFECTO });
    setTodoOrigen('fijo');
    setTodoProg(null);
    setTodoOpen(true);
    TricomponentService.getPriorsProfile()
      .then(resp => {
        const valores = resp.valores as Record<string, unknown>;
        setTodoPriors(priorsDesdePerfil(valores));
        setTodoOrigen(valores.origen_t2_bm === 'roi_medula' ? 'roi_medula' : 'fijo');
      })
      .catch(() => { /* sin perfil guardado: quedan los defectos */ });
  };

  async function handleRecalcularTodo() {
    if (todoBusy) return;
    const rango = todoDesde || todoHasta
      ? ` (${todoDesde || '…'} → ${todoHasta || '…'}, por fecha de CREACIÓN)` : ' (histórico completo)';
    const confirm = await Swal.fire({
      icon: 'warning',
      title: uiText("¿Recalcular todo?"),
      html: uiText("Se lanzará un job en background que recalcula <b>todos los análisis</b> ")
        + uiText("del rango{{0}}, con las series ya extraídas y los priors del diálogo ", rango)
        + uiText("(perfil activo). Cada uno escribe un análisis <b>NUEVO</b>; los originales no se ")
        + uiText("tocan y los recálculos previos se excluyen.<br/>")
        + uiText("<span class=\"text-xs text-gray-500\">Secuencial (~2-4 s por análisis). El job sigue ")
        + uiText("en el servidor aunque cierres la página.</span>"),
      showCancelButton: true,
      confirmButtonText: uiText("Lanzar recálculo masivo"),
      cancelButtonText: uiText("Cancelar"),
      confirmButtonColor: '#7C3AED',
      cancelButtonColor: '#6B7280',
      focusCancel: true,
    });
    if (!confirm.isConfirmed) return;

    // Mismo guard que el Excel: rango invertido no lanza nada.
    if (todoDesde && todoHasta && todoDesde > todoHasta) {
      void Swal.fire({
        icon: 'warning',
        title: uiText("Rango de fechas invertido"),
        html: uiText("La fecha <b>desde</b> ({{0}}) es posterior a la <b>hasta</b> ({{1}}).", todoDesde, todoHasta),
        confirmButtonText: uiText("Entendido"),
      });
      return;
    }

    setTodoBusy(true);
    setTodoProg('lanzando…');
    try {
      const launch = await TricomponentService.recalcularMasivo({
        priors: { origen_t2_bm: todoOrigen, ...todoPriors },
        fecha_desde: todoDesde || undefined,
        fecha_hasta: todoHasta || undefined,
      });
      setTodoProg(`0/${launch.total}`);
      // Polling del job: el botón muestra avance y caídos en vivo.
      const poll = setInterval(async () => {
        try {
          const job = await TricomponentService.getRecalcMasivo(launch.job_id);
          setTodoProg(`${job.done}/${job.total}`
            + (job.fallidos.length ? ` · ${job.fallidos.length} fallidos` : ''));
          if (job.status === 'COMPLETED') {
            clearInterval(poll);
            setTodoBusy(false);
            setTodoOpen(false);
            setTodoProg(null);
            void Swal.fire({
              icon: job.fallidos.length ? 'warning' : 'success',
              title: job.fallidos.length
                ? uiText("Recálculo masivo: {{0}} ok, {{1}} fallaron", job.ok, job.fallidos.length)
                : uiText("Recalculados: {{0}}", job.ok),
              html: (job.avisos.length
                    ? `<span class="text-xs text-amber-600 text-left">${job.avisos.join('<br/>')}</span><br/>` : '')
                + (job.fallidos.length
                    ? uiText("<details class=\"text-xs text-left text-gray-500\"><summary>Ver fallidos</summary>")
                      + job.fallidos.map(f => `${f.analysis_id}: ${f.error}`).join('<br/>')
                      + `</details><br/>` : '')
                + uiText("<span class=\"text-xs text-gray-500\">Batch propio compartido; los nuevos llevan badge «recálculo».</span>"),
            });
            load();
          }
        } catch {
          /* poll fallido: reintenta en el próximo tick */
        }
      }, 2500);
    } catch (e) {
      setTodoBusy(false);
      setTodoProg(null);
      void Swal.fire({
        icon: 'error',
        title: uiText("No se pudo lanzar el recálculo masivo"),
        text: e instanceof Error ? uiText(e.message) : String(e),
        confirmButtonColor: '#7C3AED',
      });
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="font-semibold text-gray-700 dark:text-gray-200 text-base">
          {uiText("Historial de análisis")}
          <span className="ml-2 text-xs text-gray-400">
            ({methodFilter||filter.trim() ? uiText("{{0}} de {{1}}", filtered.length, allItems.length) : allItems.length})
          </span>
        </h2>
        <div className="flex gap-2 ml-auto items-center flex-wrap">
          <select aria-label={uiText("Reconstrucción del análisis")} value={methodFilter}
            className="rounded-lg border p-2 text-sm dark:bg-navy-900" onChange={e=>setMethodFilter(e.target.value)}>
            <option value="">{uiText("Todas las reconstrucciones")}</option>
            {[...new Set(allItems.map(i=>i.algoritmo))].sort().map(a=><option key={a} value={a}>{a.toUpperCase()}</option>)}
            <option value="m2_on">{uiText("M2 con corrección de fase")}</option>
            <option value="m2_off">{uiText("M2 sin corrección de fase")}</option>
          </select>
          <input
            type="text"
            placeholder={uiText("Filtrar por paciente…")}
            value={searchInput}
            onChange={e => { setSearchInput(e.target.value); setFilter(e.target.value); }}
            onKeyDown={e => e.key === 'Enter' && handleSearch()}
            className="rounded-lg border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-3 py-1.5 text-sm text-gray-700 dark:text-white focus:outline-none focus:border-brand-400 w-40"
          />
          <button
            onClick={handleSearch}
            className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm text-gray-600 hover:border-brand-400 dark:text-gray-300 dark:border-navy-600"
          >
            {uiText("Buscar")}
          </button>
          {/* Export masivo: rango de fechas + descarga del Excel con todos los análisis */}
          <input
            type="date"
            value={fechaDesde}
            onChange={e => setFechaDesde(e.target.value)}
            title={uiText("Export masivo: fecha desde (por fecha de CREACIÓN del análisis; vacío = sin límite)")}
            className="rounded-lg border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-2 py-1.5 text-sm text-gray-700 dark:text-white focus:outline-none focus:border-brand-400"
          />
          <span className="text-xs text-gray-400">→</span>
          <input
            type="date"
            value={fechaHasta}
            onChange={e => setFechaHasta(e.target.value)}
            title={uiText("Export masivo: fecha hasta (por fecha de CREACIÓN del análisis, inclusiva; vacío = sin límite)")}
            className="rounded-lg border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-2 py-1.5 text-sm text-gray-700 dark:text-white focus:outline-none focus:border-brand-400"
          />
          <button
            onClick={handleDescargarExcel}
            title={uiText("Descarga un Excel con TODOS los análisis del rango: una fila por análisis con fecha y hora (HH:MM:SS), métricas T2* (LSQ/MLE Short/Long/BM, fracciones, porosidad S/(S+L)), PI clásico dual-eco con los TEs objetivo, datos del registro del paciente y link al Preview ROIs. Incluye hoja Diccionario.")}
            className="flex items-center gap-1.5 rounded-lg bg-brand-500 hover:bg-brand-600 text-white px-3 py-1.5 text-sm font-medium transition-colors"
          >
            <MdDownload className="h-4 w-4" />
            {uiText("Excel (todos)")}
          </button>
          <button
            onClick={abrirTodo}
            disabled={todoBusy || loading}
            className="flex items-center gap-1.5 rounded-lg border border-purple-300 dark:border-purple-700 px-3 py-1.5 text-sm font-medium text-purple-600 dark:text-purple-300 hover:bg-purple-50 dark:hover:bg-purple-900/20 transition-colors disabled:opacity-40"
            title={uiText("M9: recalcula TODO el histórico (o el rango de fechas de análisis que elijas) con las series ya extraídas y los priors del diálogo — precargado del perfil activo. Job en background con progreso; los recálculos previos se excluyen y los originales no se tocan.")}
          >
            <MdAutorenew className="h-4 w-4" />
            {todoBusy ? (todoProg ?? '…') : uiText("Recalcular todo")}
          </button>
          {/* PI clásico del export masivo (M8): TEs elegidos de la LISTA de
              disponibles (unión del historial reciente, con nº de análisis por
              eco) — la MISMA elección se aplica a todos los del rango; cada
              análisis usa su eco más cercano y el Excel lleva los efectivos. */}
          <label className="flex items-center gap-1 text-xs text-gray-500 dark:text-gray-400"
                 title={uiText("PI clásico del export masivo: elección aplicada a TODOS los análisis del rango")}>
            PI
            <select
              value={piTeCorto}
              onChange={e => setPiTeCorto(Number(e.target.value))}
              title={uiText("TE corto (primer eco)")}
              className="rounded border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-1.5 py-1 text-xs"
            >
              {tesLista.length > 0
                ? tesLista.map(t => (
                    <option key={t.te_us} value={t.te_us}>
                      {t.te_us >= 1000 ? `${(t.te_us / 1000).toLocaleString(currentRegion(), { maximumFractionDigits: 3 })} ms` : `${t.te_us} µs`}
                    </option>
                  ))
                : <option value={piTeCorto}>{piTeCorto} µs</option>}
            </select>
            <span className="text-gray-300">→</span>
            <select
              value={piTeLargo}
              onChange={e => setPiTeLargo(Number(e.target.value))}
              title={uiText("TE largo (segundo eco); 12.200 µs = primer en-fase a 0,55 T")}
              className="rounded border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-1.5 py-1 text-xs"
            >
              {tesLista.length > 0
                ? tesLista.map(t => (
                    <option key={t.te_us} value={t.te_us}>
                      {t.te_us >= 1000 ? `${(t.te_us / 1000).toLocaleString(currentRegion(), { maximumFractionDigits: 3 })} ms` : `${t.te_us} µs`} ({t.n_analisis})
                    </option>
                  ))
                : <option value={piTeLargo}>{(piTeLargo / 1000).toFixed(3)} ms</option>}
            </select>
          </label>
          {piTeLargo <= piTeCorto && (
            <span className="text-[11px] text-red-500" title={uiText("El PI saldría > 100 %")}>
              ⚠
            </span>
          )}
          <select
            value={pageSize}
            onChange={e => setPageSize(Number(e.target.value))}
            className="rounded-lg border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-2 py-1.5 text-xs"
            title={uiText("Filas por página")}
          >
            {PAGE_SIZES_HIST.map(s => <option key={s} value={s}>{s} {uiText('/ pág')}</option>)}
          </select>
          <button
            onClick={handleReset}
            className="rounded-lg p-1.5 text-gray-400 hover:text-gray-600"
            title={uiText("Limpiar filtro y recargar")}
          >
            <MdRefresh className="h-5 w-5" />
          </button>
        </div>
      </div>

      {loading && (
        <div className="flex flex-col gap-2">
          {[1, 2, 3].map(i => (
            <div key={i} className="h-16 rounded-xl bg-gray-100 dark:bg-navy-800 animate-pulse" />
          ))}
        </div>
      )}
      {error && <p className="text-sm text-red-500">{uiText(error)}</p>}
      {!loading && !error && filtered.length === 0 && (
        <p className="text-sm text-gray-400">
          {filter.trim()
            ? uiText("Sin resultados para \"{{0}}\".", filter)
            : uiText("No hay análisis guardados aún.")}
        </p>
      )}

      {/* Info paginación superior */}
      {!loading && filtered.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-500 dark:text-gray-400">
          <span>
            {uiText("{{0}}–{{1}} de {{2}}", pageStart + 1, Math.min(pageStart + pageSize, filtered.length), filtered.length)}
          </span>
          <HistoryPagination currentPage={currentPage} totalPages={totalPages} onChange={setPage} />
        </div>
      )}

      <div className="flex flex-col gap-2">
        {pageItems.map(item => (
          <HistoryItem key={item.object_id} item={item} onDelete={handleDelete}
                          hermanosLote={item.batch_id ? allItems.filter(x => x.batch_id === item.batch_id) : undefined}
                          onRecalculated={load} />
        ))}
      </div>

      {/* Paginador inferior para listas largas */}
      {!loading && totalPages > 1 && (
        <div className="flex justify-center pt-2">
          <HistoryPagination currentPage={currentPage} totalPages={totalPages} onChange={setPage} />
        </div>
      )}

      {/* M9: diálogo de «Recalcular todo» */}
      {todoOpen && (
        <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto
                        bg-black/40 p-4"
             onClick={() => { if (!todoBusy) setTodoOpen(false); }}>
          <div className="mt-8 w-full max-w-xl rounded-2xl border border-gray-200
                          bg-white p-4 dark:border-navy-600 dark:bg-navy-800"
               onClick={e => e.stopPropagation()}>
            <div className="mb-2 flex items-center gap-2">
              <MdAutorenew className="h-5 w-5 text-purple-500" />
              <p className="text-sm font-bold text-gray-700 dark:text-gray-200">
                {uiText("Recalcular todo · histórico")}
              </p>
              <button type="button" onClick={() => setTodoOpen(false)} disabled={todoBusy}
                      className="ml-auto text-gray-400 hover:text-gray-600 disabled:opacity-40">✕</button>
            </div>
            <p className="mb-3 text-xs leading-snug text-gray-500 dark:text-gray-400">
              {uiText('Re-ajusta')} <b>{uiText("todo el histórico")}</b> {uiText("(sin el tope de 200 de la lista) con las series ya extraídas y estos priors (precargados del")} <b>{uiText("perfil activo")}</b>{uiText("). Cada análisis escribe uno NUEVO que copia paciente, recon y etiqueta — los originales no se tocan, los recálculos previos se excluyen y los nuevos comparten batch propio. Job en background: sigue en el servidor aunque cierres la página.")}
            </p>
            <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-gray-500 dark:text-gray-400">
              <span className="font-semibold">{uiText("Rango (fecha de ANÁLISIS):")}</span>
              <input type="date" value={todoDesde} onChange={e => setTodoDesde(e.target.value)}
                     title={uiText("Fecha de CREACIÓN del análisis desde (inclusiva; vacío = sin límite) — misma semántica que el export masivo")}
                     className="rounded-lg border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-2 py-1" />
              <span>→</span>
              <input type="date" value={todoHasta} onChange={e => setTodoHasta(e.target.value)}
                     title={uiText("Fecha de CREACIÓN hasta (inclusiva; vacío = sin límite)")}
                     className="rounded-lg border border-gray-200 dark:border-navy-700 bg-white dark:bg-navy-800 px-2 py-1" />
              <span className="text-gray-400">{uiText("(vacío = todo)")}</span>
            </div>
            <div className="max-h-[55vh] overflow-y-auto pr-1">
              <PriorsPanel valores={todoPriors} onChange={setTodoPriors}
                           origenT2bm={todoOrigen} />
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button type="button" onClick={handleRecalcularTodo}
                      disabled={todoBusy}
                      className="rounded-lg bg-purple-600 px-4 py-2 text-sm font-semibold
                                 text-white hover:bg-purple-700 disabled:opacity-40">
                {todoBusy ? (todoProg ?? uiText("Lanzando…")) : uiText("Recalcular todo")}
              </button>
              {todoBusy && todoProg && (
                <span className="text-xs font-mono text-gray-500">{todoProg}</span>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
