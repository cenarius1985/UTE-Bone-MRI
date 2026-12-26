'use client';

import { useUiText } from 'components/Language';
/**
 * ReportResults
 * ==============
 * Sección de resultados T2* del reporte de un análisis. Aquí sólo se pinta:
 * lo que dice cada fila lo deciden funciones puras probadas con análisis
 * reales de la base —
 *
 *   filasReporte.ts   identificación, ajuste, priors, pools e índices
 *   filasPorEco.ts    la tabla de la señal eco a eco
 *
 * — con la misma lectura que hace el informe PDF del servidor, para que la web
 * y el PDF digan lo mismo del mismo documento.
 *
 *   - Metadatos del análisis: qué análisis es (original o recálculo y de cuál,
 *     lote, sitio, ROI del tejido) y cómo salió el ajuste (modelo, convergencia,
 *     fiabilidad, veredicto del criterio de información).
 *   - Métricas: los priors por lo que hicieron en este ajuste, los tres T2*
 *     con su fracción y su lectura, de dónde salió el de médula, porosidad, PI
 *     clásico y calidad. Robusta a impresión aunque Plotly no renderice bien.
 *   - Gráfico T2* (T2StarPlotlyChart, reutilizado del panel web) + sus tarjetas.
 *   - Preview de ROIs (JPEG superpuesto; en un recálculo, la de su análisis
 *     original, y se dice).
 *   - Tabla de la señal por TE.
 *
 * Las notas de una fila (podado, en el límite, congelado…) van en líneas propias
 * debajo del valor: el número queda legible y su lectura, al lado.
 *
 * Ver runbook: docs/runbooks/actualizacion-resultados-t2.md
 */

import T2StarPlotlyChart from 'components/admin/tricomponent/T2StarPlotlyChart';
import { fmtSenal } from 'components/admin/tricomponent/formatSenal';
import { columnasPorEco, filasPorEco, textoTe } from 'components/admin/reporte-t2/filasPorEco';
import { notaBmCongelado } from 'components/admin/reporte-t2/lecturaPools';
import {
  contextoPriors,
  DASH,
  filasDeIdentificacion,
  filasDeIndices,
  filasDePools,
  filasDePriors,
  filasDelAjuste,
  fmt1,
  type FilaReporte,
  textoVistaPreviaDelOrigen,
} from 'components/admin/reporte-t2/filasReporte';
import { TricomponentService } from 'services/tricomponent.service';
import type {
  AnalysisHistoryItem,
  AnalysisJobResponse,
  DatosROIItem,
} from 'types/tricomponent.types';

interface Props {
  job: AnalysisJobResponse | null;
  meta: AnalysisHistoryItem | null;
  roiData: DatosROIItem[];
}

const TH = 'border border-gray-300 px-2 py-1 text-left font-semibold text-gray-600 whitespace-nowrap';
const TD = 'border border-gray-300 px-2 py-1 font-mono text-gray-700';

/** Una tabla etiqueta → valor, con las notas del valor en líneas debajo. */
function TablaFilas({ filas }: { filas: FilaReporte[] }) {
  const uiText = useUiText();
  return (
    <table className="w-full border-collapse text-xs">
      <tbody>
        {filas.map((f, i) => {
          const aviso = f.valor.startsWith('⚠');
          return (
            <tr key={`${i}-${uiText(f.etiqueta)}`} className={i % 2 === 0 ? 'bg-gray-50' : ''}>
              <th scope="row" className="w-[34%] border border-gray-300 px-3 py-1.5 text-left align-top font-semibold text-gray-600">
                {uiText(f.etiqueta)}
              </th>
              <td className="border border-gray-300 px-3 py-1.5 align-top text-gray-800 break-words">
                {f.enlace ? (
                  <a
                    href={f.enlace}
                    target="_blank"
                    rel="noopener noreferrer"
                    title={uiText("Abrir el reporte de ese análisis en una pestaña nueva")}
                    className="font-mono text-[11px] text-blue-700 underline-offset-2 hover:underline"
                  >
                    {["Tipo de análisis", "Tipo de tejido", "Imágenes alineadas"].includes(f.etiqueta) ? uiText(f.valor) : f.valor}
                  </a>
                ) : (
                  <span className={f.valor === DASH ? 'text-gray-400' : aviso ? 'text-amber-800' : undefined}>
                    {["Tipo de análisis", "Tipo de tejido", "Imágenes alineadas"].includes(f.etiqueta) ? uiText(f.valor) : f.valor}
                  </span>
                )}
                {f.notas.length > 0 && (
                  <ul className={`mt-1 space-y-0.5 border-l-2 pl-2 ${aviso ? 'border-amber-300' : 'border-gray-200'}`}>
                    {f.notas.map((nota) => (
                      <li key={nota} className="text-[11px] leading-snug text-gray-500">
                        {uiText(nota)}
                      </li>
                    ))}
                  </ul>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

// ── Componente ────────────────────────────────────────────────────────────────

export default function ReportResults({ job, meta, roiData }: Props) {
  const uiText = useUiText();
  const results = job?.results ?? null;
  const plot = job?.plot_data ?? null;
  const metrics = plot?.metrics ?? null;
  const analysisId = job?.analysis_id ?? null;
  const showPreview = Boolean(analysisId && job?.preview_roi_url);

  // Qué análisis es y cómo salió su ajuste.
  const metadatos = [...filasDeIdentificacion(meta), ...filasDelAjuste(results, meta, metrics)];

  // Con qué supuestos se ajustó, qué salió y qué se lee de cada número.
  const metricas = results
    ? [
        ...filasDePriors(results, contextoPriors(results, meta, metrics)),
        ...filasDePools(results, metrics, meta),
        ...filasDeIndices(results, metrics, meta),
      ]
    : [];

  // La señal eco a eco: de las filas de ROI o, cuando el análisis no las
  // guardó, de la serie propia (ver filasPorEco.ts).
  const porEco = filasPorEco(roiData, results, plot);
  const columnas = columnasPorEco(porEco.filas);
  const conSnr = porEco.filas.some((r) => r.snrDb !== null);
  const n = porEco.filas.length;

  // En un recálculo la vista previa es la de su análisis original: se dice.
  const notaVista = textoVistaPreviaDelOrigen(meta);

  return (
    <section className="flex flex-col gap-5">
      <h2 className="text-sm font-bold uppercase tracking-wide text-gray-700">
        {uiText("Resultados T2*")}
      </h2>

      {/* ── Metadatos ── */}
      <div>
        <h3 className="report-avoid-break-after mb-1.5 text-xs font-semibold text-gray-500">
          {uiText("Metadatos del análisis")}
        </h3>
        <TablaFilas filas={metadatos} />
      </div>

      {/* ── Métricas resumen ── */}
      <div>
        <h3 className="report-avoid-break-after mb-1.5 text-xs font-semibold text-gray-500">{uiText("Métricas")}</h3>
        {metricas.length > 0 ? (
          <TablaFilas filas={metricas} />
        ) : (
          <p className="text-xs text-gray-400">
            {uiText("Sin")} <code>results</code> {uiText("persistidos para este análisis.")}
          </p>
        )}
      </div>

      {/* ── Gráfico T2* (+ tarjetas de métricas del propio componente) ──
          Más alto que una hoja: no se evita el corte del bloque (dejaría un
          hueco al pie); cada gráfico y cada tarjeta se evitan por separado en
          el CSS de impresión. */}
      {plot && (
        <div>
          <h3 className="report-avoid-break-after mb-1.5 text-xs font-semibold text-gray-500">{uiText("Gráfico T2*")}</h3>
          {/* La tarjeta BM dice de dónde salió el ancla, como la tabla de más arriba. */}
          <T2StarPlotlyChart data={plot} hojaAngosta notaAncla={notaBmCongelado(results, plot?.metrics)} />
        </div>
      )}

      {/* ── Preview de ROIs ── */}
      {showPreview && analysisId && (
        <div className="report-avoid-break">
          <h3 className="mb-1.5 text-xs font-semibold text-gray-500">{uiText("Preview de ROIs")}</h3>
          {notaVista && (
            <p className="mb-1.5 text-[11px] italic text-gray-500">{notaVista}</p>
          )}
          {/* A tamaño de tarjeta los títulos de los tres ecos quedan chicos: un clic
              abre la imagen sola, a tamaño completo. */}
          <a
            href={TricomponentService.getPreviewRoiUrl(analysisId)}
            target="_blank"
            rel="noopener noreferrer"
            title={uiText("Abrir la vista previa a tamaño completo")}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={TricomponentService.getPreviewRoiUrl(analysisId)}
              alt={uiText("Preview de ROIs superpuestas (clic para abrir a tamaño completo)")}
              className="max-h-72 w-full rounded-lg border border-gray-300 object-contain"
              onError={e => { (e.target as HTMLImageElement).style.display = 'none'; }}
            />
          </a>
        </div>
      )}

      {/* ── Tabla de la señal por TE ── */}
      <div>
        <h3 className="report-avoid-break-after mb-1.5 text-xs font-semibold text-gray-500">
          {porEco.origen === 'roi'
            ? uiText("Datos ROI por TE ({{0}} {{1}})", n, n === 1 ? 'imagen' : 'imágenes')
            : uiText("Datos por TE ({{0}} {{1}})", n, n === 1 ? 'eco' : 'ecos')}
        </h3>
        {n > 0 ? (
          <>
            {porEco.origen === 'serie' && (
              <p className="mb-1.5 text-[11px] italic text-gray-500">
                {meta?.recalculo_de
                  ? uiText("Este análisis es un recálculo y no guarda filas de ROI por eco: las filas se armaron con la serie que guardó el propio análisis.")
                  : uiText("Este análisis no tiene filas de ROI por eco guardadas: las filas se armaron con la serie que guardó el propio análisis.")}
              </p>
            )}
            <table className="w-full border-collapse text-[10px]">
              <thead>
                <tr className="bg-gray-100">
                  <th className={TH}>TE (µs)</th>
                  <th className={TH}>{uiText("Señal tejido")}</th>
                  {columnas.stdTejido && <th className={TH}>{uiText("STD tejido")}</th>}
                  {conSnr && <th className={TH}>SNR (dB)</th>}
                  {columnas.stdRuido && <th className={TH}>{uiText("STD ruido")}</th>}
                  {columnas.promRuido && <th className={TH}>{uiText("Prom. ruido")}</th>}
                  {columnas.medula && <th className={TH}>{uiText("Médula")}</th>}
                  {columnas.stdMedula && <th className={TH}>{uiText("STD médula")}</th>}
                </tr>
              </thead>
              <tbody>
                {porEco.filas.map((r, i) => (
                  <tr key={`${porEco.origen}-${r.teUs}-${i}`} className={i % 2 === 0 ? 'bg-gray-50' : ''}>
                    {/* TE (µs) y SNR (dB) no escalan con la señal. El resto son
                        magnitudes de señal en unidades arbitrarias y van por
                        fmtSenal, o salen como "0.0" con datos de numpy/complex. */}
                    <td className={TD}>{textoTe(r.teUs)}</td>
                    <td className={TD}>{fmtSenal(r.senal)}</td>
                    {columnas.stdTejido && <td className={TD}>{fmtSenal(r.stdTejido)}</td>}
                    {conSnr && <td className={TD}>{fmt1(r.snrDb)}</td>}
                    {columnas.stdRuido && <td className={TD}>{fmtSenal(r.stdRuido, 2)}</td>}
                    {columnas.promRuido && <td className={TD}>{fmtSenal(r.promRuido)}</td>}
                    {columnas.medula && <td className={TD}>{fmtSenal(r.medula)}</td>}
                    {columnas.stdMedula && <td className={TD}>{fmtSenal(r.stdMedula)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        ) : (
          <p className="text-xs text-gray-400">
            {uiText("Sin datos por eco para este análisis.")}
          </p>
        )}
      </div>
    </section>
  );
}
