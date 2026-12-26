'use client';

import { useUiText } from 'components/Language';
import { UnifiedPanel } from './UnifiedPanel';
import { useMemo, useState } from 'react';
import { MdCheckCircle, MdContentCopy, MdDownload } from 'react-icons/md';

import PIEcoSelector, { cargarPIConfig, type PIConfig } from 'components/admin/tricomponent/PIEcoSelector';
import T2StarPlotlyChart from 'components/admin/tricomponent/T2StarPlotlyChart';
// Misma lectura del ancla que el reporte: la tarjeta BM dice si el ancla se midió o se declaró.
import { notaBmCongelado } from 'components/admin/reporte-t2/lecturaPools';
import { fmtSenal } from 'components/admin/tricomponent/formatSenal';
import { buildMetricasRow, buildMetricasTSV, calcPorosidad, fracAguaSobreTotal, piClasicoDesdeSenal, porosidadPreferida, tesDisponibles } from 'components/admin/tricomponent/metricasExport';
import { formatearPriors } from 'components/admin/tricomponent/priorsFormat';
import { explicarTope, indexarTopes, type TopeInfo } from 'components/admin/tricomponent/topes';
import type { T2StarPlotData, T2StarResults } from 'types/tricomponent.types';

// ── Helpers ───────────────────────────────────────────────────────────────────

function fmt(v: number | null | undefined, decimals = 2, unit = ''): string {
  if (v == null || !isFinite(v)) return '—';
  return `${(v / 1000).toFixed(decimals)} ms${unit ? ' ' + unit : ''}`;
}

function fmtUs(v: number | null | undefined, decimals = 1): string {
  if (v == null || !isFinite(v)) return '—';
  return `${v.toFixed(decimals)} µs`;
}

function fmtPct(v: number | null | undefined): string {
  if (v == null || !isFinite(v)) return '—';
  return `${v.toFixed(1)} %`;
}

function fmtR2(v: number | null | undefined): string {
  if (v == null || !isFinite(v)) return '—';
  return v.toFixed(4);
}


// ── Fila de tabla ─────────────────────────────────────────────────────────────

/**
 * Fila de la tabla de resultados.
 *
 * `tope` marca el valor cuando el parámetro que lo produjo quedó pegado a un
 * límite del espacio de búsqueda. La marca va PEGADA al número, no en una nota
 * al pie, porque el número es lo que se copia a una hoja o a una figura — el
 * aviso de tres párrafos más abajo no viaja con él.
 */
function Row({
  label,
  value,
  highlight = false,
  tope,
}: {
  label: string;
  value: string;
  highlight?: boolean;
  tope?: TopeInfo;
}) {
  const uiText = useUiText();
  return (
    <tr
      className={[
        tope ? 'bg-amber-50 dark:bg-amber-500/10' : highlight ? 'bg-brand-50 dark:bg-brand-900/10' : '',
      ].join(' ')}
    >
      <td className="py-1.5 px-3 text-sm text-gray-600 dark:text-gray-400 font-medium">
        {uiText(label)}
      </td>
      <td className="py-1.5 px-3 text-sm text-right font-mono text-gray-800 dark:text-white">
        {tope ? (
          <span
            title={explicarTope(tope)}
            className="cursor-help font-semibold text-amber-700 dark:text-amber-300"
          >
            {value}
            <span className="ml-1.5 rounded bg-amber-100 px-1 py-0.5 text-[10px] font-bold
                             uppercase tracking-wide text-amber-800
                             dark:bg-amber-500/25 dark:text-amber-200">
              {uiText("en el")} {tope.lado === 'min' ? uiText("mínimo") : uiText("máximo")}
            </span>
          </span>
        ) : (
          value
        )}
      </td>
    </tr>
  );
}

// ── Props ─────────────────────────────────────────────────────────────────────

interface Props {
  results: T2StarResults;
  plotData: T2StarPlotData | null;
  previewRoiUrl: string | null;
  parseObjectId: string | null;
  analysisId: string;
}

// ── Componente ────────────────────────────────────────────────────────────────

export default function T2StarResultsPanel({ results, plotData, previewRoiUrl, parseObjectId, analysisId }: Props) {
  const uiText = useUiText();
  const isCortical = results.modelo_principal === '3-Comp-CS';

  // Topes indexados por parámetro, para marcar la fila donde vive el número.
  // Las fracciones se marcan por su AMPLITUD: `fraccion_bw` sale de `S_bw`, así
  // que un S_bw pegado a un límite hace que ese porcentaje tampoco sea una
  // medida — aunque el porcentaje en sí no toque ningún borde.
  const topes = indexarTopes(results.params_en_tope);

  // Fracciones renormalizadas al TOTAL de la señal y porosidad — la matemática
  // y el porqué viven en metricasExport.ts (única fuente de verdad, compartida
  // con el copy/Excel). El backend reporta Short/Long sobre la señal de agua y
  // BM sobre el total; acá se homogeniza para que las tres sumen 100.
  const fracShortTotal = fracAguaSobreTotal(results.fraccion_bw, results.fraccion_bm);
  const fracLongTotal = fracAguaSobreTotal(results.fraccion_pw, results.fraccion_bm);
  // Porosidad: DIRECTO desde las intensidades del ajuste (S_bw/(S_bw+S_pw)·100)
  // cuando las amplitudes viajan en plot_data.metrics (análisis nuevos);
  // prefiero MLE igual que _extract_results elige el modelo principal. Sin
  // amplitudes (análisis viejos sin plot_data) cae a la razón de fracciones de
  // results — numéricamente idéntica.
  const porosidad =
    porosidadPreferida(plotData?.metrics) ??
    calcPorosidad(results.fraccion_bw, results.fraccion_pw);

  // ── Exportación de métricas (copiar TSV / descargar .xlsx) ─────────────────
  //
  // Los valores viven en `plotData.metrics`, que ya está en memoria (no hace
  // falta pedirlos al backend). Sólo tienen sentido cuando hay gráfico: un
  // análisis restaurado sin plot_data_json no trae métricas, y en ese caso los
  // botones simplemente no se renderizan (más abajo hay una guarda).
  const metrics = plotData?.metrics;
  const hasMetrics = !!(metrics && metrics.length > 0);
  const [copiado, setCopiado] = useState(false);

  // PI clásico dual-eco (M8): rejilla de TEs del PROPIO análisis, TEs
  // elegibles por estudio (sticky), cálculo desde las señales por eco.
  const tes = useMemo(() => tesDisponibles(results.datos_te_us ?? []), [results.datos_te_us]);
  const [piCfg, setPiCfg] = useState<PIConfig | null>(() => cargarPIConfig(results.datos_te_us ?? []));
  const piRes = useMemo(
    () => (piCfg && tes.length >= 2
      ? piClasicoDesdeSenal(
          results.datos_te_us ?? [],
          results.datos_promedio_tejido ?? [],
          piCfg.teCortoUs, piCfg.teLargoUs)
      : null),
    [piCfg, tes, results.datos_te_us, results.datos_promedio_tejido],
  );

  async function handleCopyMetricas() {
    if (!metrics) return;
    const tsv = buildMetricasTSV(metrics, piRes ?? undefined);
    // navigator.clipboard requiere contexto seguro (HTTPS / localhost). Si no
    // está disponible o el permiso falla, caemos al path legacy con textarea.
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
    if (!metrics) return;
    const XLSX = await import('xlsx');
    const row = buildMetricasRow(metrics, piRes ?? undefined);
    const ws = XLSX.utils.json_to_sheet([row]);
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, 'Métricas');
    XLSX.writeFile(wb, `metricas_${analysisId}.xlsx`);
  }

  return (
    <div className="flex flex-col gap-6">

      {results.unified && <UnifiedPanel fit={results.unified} />}
      {/* ── Confirmación de guardado ── */}
      {parseObjectId ? (
        <div className="flex items-center gap-2 rounded-xl border border-green-300 bg-green-50 dark:bg-green-900/20 px-4 py-2 text-sm text-green-700 dark:text-green-300">
          <MdCheckCircle className="h-5 w-5 shrink-0" />
          <span>{uiText("Guardado en Parse Server ·")} <span className="font-mono text-xs">{parseObjectId}</span></span>
        </div>
      ) : (
        <div className="rounded-xl border border-gray-200 dark:border-navy-700 bg-gray-50 dark:bg-navy-800 px-4 py-2 text-sm text-gray-400">
          {uiText("Parse Server no configurado — resultados solo en memoria.")}
        </div>
      )}

      {/* ── Gráfico Plotly interactivo ── */}
      {plotData ? (
        <T2StarPlotlyChart data={plotData} notaAncla={notaBmCongelado(results, plotData.metrics)} />
      ) : (
        <div className="flex h-48 items-center justify-center rounded-xl border border-dashed border-gray-200 text-sm text-gray-400">
          {uiText("Datos del gráfico no disponibles (análisis restaurado desde Parse sin plot_data).")}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">

        {/* ── Tabla de resultados ── */}
        <div>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <h3 className="font-semibold text-gray-700 dark:text-gray-200 text-sm uppercase tracking-wide">
              {uiText("Resumen ·")} {results.modelo_principal}
              {results.estimador_tricomp === 'MAP' && results.sigma_ancla_us != null &&
                uiText(" · MAP (σ prior medular {{0}} ms)", (results.sigma_ancla_us / 1000).toFixed(2))}
            </h3>
            {/*
              Modo del ajuste (chip): fijo / ROI médula / libre. Hasta ahora
              el modo sólo se veía en el sufijo de la fila de T2* BM; dos
              análisis que difieren SOLO en el modo eran indistinguibles de
              un vistazo — y el modo cambia qué significa cada número.
            */}
            {isCortical && results.origen_t2_bm && (
              <span
                className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                  results.origen_t2_bm === 'libre'
                    ? 'bg-purple-100 text-purple-700 dark:bg-purple-500/20 dark:text-purple-300'
                    : results.origen_t2_bm === 'fijo'
                      ? 'bg-slate-200 text-slate-700 dark:bg-slate-600/40 dark:text-slate-200'
                      : 'bg-sky-100 text-sky-700 dark:bg-sky-500/20 dark:text-sky-300'
                }`}
                title={uiText("Modo del pool de médula (T2_bm) con el que corrió el ajuste")}
              >
                T2_bm: {results.origen_t2_bm === 'roi_medula' ? uiText("ROI médula") : results.origen_t2_bm}
              </span>
            )}
          </div>
          {/*
            El AICc no respalda el tricomp: la tabla de arriba mira al modelo
            principal con sus highlights, pero el criterio de información dice
            que estos datos no sostienen 3 pools. El borde ámbar (+ la cajita
            de comparación de más abajo) hace visible el desacuerdo ANTES de
            que alguien copie los números.
          */}
          {isCortical && results.modelo_recomendado && results.modelo_recomendado !== '3-Comp-CS' && (
            <p className="mb-2 rounded-lg bg-amber-50 dark:bg-amber-500/10 border border-amber-200 dark:border-amber-500/30 px-3 py-1.5 text-xs text-amber-700 dark:text-amber-300">
              {uiText("⚠ El AICc recomienda")} <b className="font-mono">{results.modelo_recomendado}</b> {uiText("para estos datos — la tabla de abajo muestra el tricomponente porque es el modelo principal del protocolo. Ver «Comparación de modelos».")}
            </p>
          )}

          {/*
            Exportar métricas T2* de todos los modelos (LSQ + MLE + Marrow) en
            formato ancho: una fila, una columna por valor. "Copiar" pone los
            valores separados por tab en el portapapeles para pegar directo en
            una hoja; "Descargar .xlsx" hace lo mismo como archivo. Sólo aparecen
            cuando hay métricas (i.e. hay gráfico con plot_data).
          */}
          {hasMetrics && (
            <div className="mb-3 flex flex-col gap-2">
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
              </div>
              {/* PI clásico dual-eco (M8): TEs elegibles por estudio + valor.
                  Viaja al Excel/TSV con sus intensidades y TEs efectivos. */}
              {piCfg && (
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg bg-gray-50 dark:bg-navy-800 px-3 py-2">
                  <PIEcoSelector tes={tes} config={piCfg} onChange={setPiCfg} />
                  {piRes?.pi != null && (
                    <span className="ml-auto rounded-lg bg-brand-100 dark:bg-brand-900/30 px-2.5 py-1 text-xs font-bold text-brand-700 dark:text-brand-300">
                      {uiText("PI clásico:")} {piRes.pi.toFixed(2)} %
                      <span className="ml-1 font-mono font-normal opacity-70">
                        ({piRes.teCortoEfectivoUs} µs → {(piRes.teLargoEfectivoUs! / 1000).toFixed(2)} ms)
                      </span>
                    </span>
                  )}
                </div>
              )}
            </div>
          )}
          <div
            className={`overflow-hidden rounded-xl border ${
              isCortical && results.modelo_recomendado && results.modelo_recomendado !== '3-Comp-CS'
                ? 'border-amber-300 dark:border-amber-500/40'
                : 'border-gray-200 dark:border-navy-700'
            }`}
          >
            <table className="w-full">
              <tbody className="divide-y divide-gray-100 dark:divide-navy-700">
                {isCortical ? (
                  <>
                    <Row label={uiText("T2* Short")}             value={fmt(results.t2_bw_us)} highlight tope={topes.get('T2_bw')} />
                    <Row label={uiText("T2* Long")}              value={fmt(results.t2_pw_us)} tope={topes.get('T2_pw')} />
                    {/*
                      El T2* de médula va SIEMPRE etiquetado con su origen. Sin
                      la etiqueta, un valor medido en el sujeto y un valor
                      asumido se leen igual — y son cosas distintas: uno es un
                      dato, el otro una decisión de quien lanzó el análisis.
                      Los análisis previos al 2026-07-22 no traen el campo; en
                      todos ellos el origen fue la ROI.
                    */}
                    <Row
                      label={uiText("T2* Bone Marrow")}
                      value={
                        results.origen_t2_bm === 'fijo'
                          ? `${fmt(results.t2_bm_us)} · fijado`
                          : results.origen_t2_bm === 'libre'
                            ? `${fmt(results.t2_bm_us)} · ajustado libre (P7)`
                            : `${fmt(results.t2_bm_us)} · medido en ROI`
                      }
                      tope={topes.get('T2_bm')}
                    />
                    {/*
                      El ancla MEDIDO en la ROI de médula (modo roi_medula).
                      Distinto de T2* Bone Marrow: ése es el pool del ajuste
                      cortical; ésta es la medición independiente en la ROI de
                      referencia que acotó su ventana. El modelo que la midió
                      importa: el bi-comp lleva la oscilación de la grasa, el
                      mono (legado) la absorbe como decaimiento y sale sesgado.
                    */}
                    {results.modelo_prior_medula && (
                      <Row
                        label={uiText("T2* médula medido (ancla)")}
                        value={`${fmt(results.t2_medula_medido_us)} · ${results.modelo_prior_medula}`
                          + (results.r2_prior_medula != null ? ` · R² ${fmtR2(results.r2_prior_medula)}` : '')
                          + (results.aviso_prior_medula ? ` · ⚠ ${results.aviso_prior_medula}` : '')}
                      />
                    )}
                    {/*
                      Fracciones sobre el TOTAL de la señal: Short+Long+BM suma
                      100. El backend reporta Short/Long sobre la señal de agua
                      (suman 100 entre sí) y BM sobre el total — por eso antes
                      "17.8 + 82.2 + 15.7" daba 115.7. La conversión exacta está
                      en metricasExport.ts (fracAguaSobreTotal); BM ya venía
                      sobre el total y no cambia.
                    */}
                    <Row label={uiText("Fracción Short (total)")} value={fmtPct(fracShortTotal)} highlight tope={topes.get('S_bw')} />
                    <Row label={uiText("Fracción Long (total)")}  value={fmtPct(fracLongTotal)} tope={topes.get('S_pw')} />
                    <Row label={uiText("Contaminación BM")}       value={fmtPct(results.fraccion_bm)} tope={topes.get('S_bm')} />
                    {/*
                      Índice de porosidad = S_short/(S_short+S_long)·100: agua
                      ligada respecto al agua total, sin contaminación. También
                      viaja en el copy/Excel (columnas "Porosidad %").
                    */}
                    <Row label={uiText("Índice de porosidad (S/(S+L))")} value={fmtPct(porosidad)} highlight tope={topes.get('S_bw')} />
                    <Row label="R² (3-Comp-CS)"        value={fmtR2(results.r2_tricomp)} highlight />
                    <Row label="RMSE"                  value={fmtSenal(results.rmse_tricomp, 2)} />
                  </>
                ) : (
                  <>
                    <Row label={uiText("T2* mono-exponencial")}  value={fmt(results.t2_mono_us)} highlight />
                    <Row label="R²"                    value={fmtR2(results.r2_mono)} />
                    <Row label="RMSE"                  value={fmtSenal(results.rmse_mono, 2)} />
                  </>
                )}
                <Row label={uiText("Imágenes procesadas")}       value={String(results.n_imagenes)} />
                <Row label={uiText("Convergió")}                 value={results.converged ? 'Sí' : 'No'} />
              </tbody>
            </table>
          </div>

          {/*
            Con qué supuestos se ajustó.

            Va junto a los resultados, no en una pestaña aparte: son editables,
            así que dos análisis del mismo sujeto pueden diferir sólo en esto y
            no habría forma de saberlo mirando los números.
          */}
          {isCortical && results.priors_usados && (
            <div className="mt-3 rounded-xl border border-gray-200 bg-gray-50 p-3
                            dark:border-navy-700 dark:bg-navy-800">
              <p className="text-xs font-semibold text-gray-600 dark:text-gray-300">
                {uiText("Priors usados en este ajuste")}
              </p>
              {/*
                Lista COMPLETA (P4): el formateo vive en priorsFormat.ts — un
                solo sitio para panel, reporte, PDF e historial. Los análisis
                previos al 2026-08-15 sólo traen los 3 primeros; el resto no
                se muestra, no se inventa.
              */}
              <ul className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-500 dark:text-gray-400">
                {formatearPriors(results.priors_usados).map(pr => (
                  <li key={pr.clave}>
                    {pr.etiqueta}:{' '}
                    <b className="font-mono">{pr.valor}</b>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/*
            Aviso de parámetros en el límite.

            Un ajuste puede "converger" con parámetros pegados a los bordes del
            espacio de búsqueda: el optimizador termina bien y el R² sale alto,
            pero el valor devuelto es el límite fijado en el código, no una
            medida. Mostrar sólo "Convergió: Sí" daba a esos números una
            autoridad que no tienen.
          */}
          {/*
            La serie no decae. Va ANTES —y en rojo— que el aviso de topes porque
            es la CAUSA, no el síntoma: si los datos no son un decaimiento, los
            parámetros pegados al límite son la consecuencia de que el modelo no
            tiene nada que ajustar. Sin esto, la UI señalaba "S_bw@min(0)" y no
            había forma de llegar a "los primeros ecos están mal".
          */}
          {results.serie_monotona === false && (
            <div className="mt-3 rounded-xl border border-red-300 bg-red-50 p-3
                            dark:border-red-500/40 dark:bg-red-500/10">
              <p className="text-sm font-semibold text-red-800 dark:text-red-300">
                {uiText("⛔ Los datos no son un decaimiento")}
              </p>
              {results.aviso_decaimiento && (
                <p className="mt-1 text-xs text-red-700 dark:text-red-200/80">
                  {results.aviso_decaimiento}
                </p>
              )}
              <p className="mt-1.5 text-xs text-red-700 dark:text-red-200/80">
                {uiText("Un T2* es por definición monótono decreciente, así que una subida en los ecos cortos es físicamente imposible y apunta a los datos, no al ajuste: el eco más corto perdiendo señal (retardos de gradiente, ringdown de RF, errores de trayectoria — todos peores en el TE más corto de una UTE), movimiento o cambio de ganancia entre ecos, o una normalización por eco.")}
                <br />
                <b>{uiText("Consecuencia:")}</b> {uiText("el agua ligada vive en T2* ≈ 0.3–0.5 ms, o sea que su firma está justo en esos primeros ecos. Si ahí la señal sube, el ajuste no puede verla y su fracción se va a cero. Ese 0 % describe los datos, no el hueso.")}
              </p>
            </div>
          )}

          {/*
            La condición NO lleva `&& params_en_tope.length > 0`.

            `fiable` es falso por dos motivos distintos: parámetros en el límite
            O una serie que no decae. Exigir además que la lista tuviera algo
            dejaba un hueco silencioso — un ajuste marcado como no fiable sin
            topes no decía absolutamente nada, y "no fiable" es justo lo que no
            puede quedarse sin decir.
          */}
          {results.fiable === false && (
            <div className="mt-3 rounded-xl border border-amber-300 bg-amber-50 p-3
                            dark:border-amber-500/40 dark:bg-amber-500/10">
              <p className="text-sm font-semibold text-amber-800 dark:text-amber-300">
                ⚠ {results.unified?uiText("Revisar criterio combinado"):uiText("Ajuste no fiable")}
                {(results.params_en_tope ?? []).length > 0 && uiText(": hay parámetros en el límite")}
              </p>
              {(results.params_en_tope ?? []).length > 0 ? (
                <>
                  <p className="mt-1 text-xs text-amber-700 dark:text-amber-200/80">
                    {uiText("El optimizador terminó, pero estos parámetros quedaron pegados al borde del rango permitido. Su valor es ese límite, no una medida — van marcados en la tabla de arriba:")}
                  </p>
                  <ul className="mt-1.5 flex flex-wrap gap-1.5">
                    {(results.params_en_tope ?? []).map((p) => (
                      <li
                        key={p}
                        className="rounded-md bg-amber-100 px-2 py-0.5 font-mono text-xs
                                   text-amber-900 dark:bg-amber-500/20 dark:text-amber-200"
                      >
                        {p}
                      </li>
                    ))}
                  </ul>
                </>
              ) : null}
              {results.motivos_fiabilidad?.map(reason => (
                <p key={reason} className="mt-1 text-xs">{reason}</p>
              ))}
              {results.serie_monotona === false && <p>{uiText("La señal no decrece de forma monótona.")}</p>}
            </div>
          )}

          {/*
            Comparación 3-comp vs 2-comp.

            El R² del tricomponente siempre será ≥ al del bicomponente: tiene dos
            parámetros libres más. Por eso la elección se hace por AICc, que
            penaliza esa libertad — y con 12 ecos la penalización es grande.
          */}
          {results.veredicto_modelos && (
            <div
              className={`mt-3 rounded-xl border p-3 ${
                results.modelo_recomendado === '2-Comp-CS'
                  ? 'border-amber-300 bg-amber-50 dark:border-amber-500/40 dark:bg-amber-500/10'
                  : 'border-emerald-300 bg-emerald-50 dark:border-emerald-500/40 dark:bg-emerald-500/10'
              }`}
            >
              <p className="text-sm font-semibold text-gray-800 dark:text-gray-100">
                {uiText("Comparación de modelos · recomendado:")}{' '}
                <span className="font-mono">{results.modelo_recomendado ?? '—'}</span>
              </p>
              <p className="mt-1 text-xs text-gray-600 dark:text-gray-300">
                {results.veredicto_modelos}
              </p>
              {results.delta_aicc != null && (
                <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
                  ΔAICc (3-comp − 2-comp) = {results.delta_aicc.toFixed(2)}
                  {results.delta_aicc > 0 && uiText(" · el tricomponente no compensa sus 2 parámetros extra")}
                </p>
              )}
              {results.r2_bicomp != null && (
                <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
                  R² 2-comp = {results.r2_bicomp.toFixed(4)}
                  {results.t2_w_us != null &&
                    uiText(" · T2* agua = {{0}} ms", (results.t2_w_us / 1000).toFixed(3))}
                  {/*
                    T2* BM del 2-comp: viaja desde siempre pero no se mostraba
                    — y es justo el número relevante cuando el veredicto es
                    2-comp (el pool largo que el tricomp parte en pw+bm).
                  */}
                  {results.t2_bm_2comp_us != null &&
                    ` · T2* BM = ${(results.t2_bm_2comp_us / 1000).toFixed(2)} ms`}
                </p>
              )}
              {/*
                Poda por parsimonia (modo libre): los pools de acá abajo con
                fracción 0 no "salieron" vacíos — el AICc los eliminó. Las
                cards del gráfico llevan la nota por pool; acá el resumen.
              */}
              {(results.pool_podado ?? []).length > 0 && (
                <p className="mt-1 text-xs text-amber-600 dark:text-amber-400">
                  Pool{results.pool_podado!.length > 1 ? 's' : ''} {uiText("podado")}{results.pool_podado!.length > 1 ? 's' : ''} {uiText("por AICc (parsimonia):")} {results.pool_podado!.join(', ')}
                </p>
              )}
            </div>
          )}

          <p className="text-xs text-gray-400 mt-2">
            {uiText("ID de análisis:")} <span className="font-mono">{analysisId}</span>
          </p>
        </div>

        {/* ── Preview de ROIs ── */}
        <div className="flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-gray-700 dark:text-gray-200 text-sm uppercase tracking-wide">
              {uiText("Verificación de ROIs")}
            </h3>
            {previewRoiUrl && (
              <a
                href={previewRoiUrl}
                download={`preview_rois_${analysisId}.jpg`}
                className="flex items-center gap-1 rounded-lg border border-gray-300 px-3 py-1 text-xs text-gray-600 hover:border-brand-400 dark:text-gray-300"
              >
                <MdDownload className="h-4 w-4" /> {uiText("Descargar")}
              </a>
            )}
          </div>
          {previewRoiUrl ? (
            <img
              src={previewRoiUrl}
              alt="Preview ROIs"
              className="rounded-xl border border-gray-200 dark:border-navy-700 w-full object-contain bg-black"
            />
          ) : (
            <div className="flex h-48 items-center justify-center rounded-xl border border-dashed border-gray-200 text-sm text-gray-400">
              {uiText("Preview de ROIs no disponible")}
            </div>
          )}
        </div>
      </div>

      {/* ── Datos de señal (compactos) ── */}
      {results.datos_te_us.length > 0 && (
        <details className="rounded-xl border border-gray-200 dark:border-navy-700">
          <summary className="cursor-pointer px-4 py-2 text-sm font-medium text-gray-600 dark:text-gray-300 select-none">
            {uiText("Datos de señal (")}{results.datos_te_us.length} {uiText("puntos TE)")}
          </summary>
          <div className="overflow-x-auto px-4 pb-4 pt-2">
            <table className="text-xs font-mono">
              <thead>
                <tr className="text-gray-400 uppercase">
                  <th className="pr-4 text-right">TE (µs)</th>
                  <th className="pr-4 text-right">{uiText("Señal")}</th>
                  {results.datos_std_ruido && <th className="pr-4 text-right">{uiText("STD Ruido")}</th>}
                  {results.datos_promedio_medula && <th className="text-right">{uiText("Médula")}</th>}
                </tr>
              </thead>
              <tbody>
                {results.datos_te_us.map((te, i) => (
                  <tr key={i} className="border-t border-gray-100 dark:border-navy-700">
                    <td className="pr-4 text-right text-gray-500">{te.toFixed(0)}</td>
                    <td className="pr-4 text-right">{fmtSenal(results.datos_promedio_tejido[i])}</td>
                    {results.datos_std_ruido && <td className="pr-4 text-right text-gray-400">{fmtSenal(results.datos_std_ruido[i], 2)}</td>}
                    {results.datos_promedio_medula && <td className="text-right text-gray-400">{fmtSenal(results.datos_promedio_medula[i])}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </div>
  );
}
