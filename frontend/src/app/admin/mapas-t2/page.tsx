'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * Página /admin/mapas-t2/
 *
 * Stepper de 6 pasos lineales (sin modos A/B):
 *   1. Selección de reconstrucción           (Etapa 2)
 *   2. Alineación obligatoria                (Etapa 3)
 *   3. Segmentación cortical                 (Etapa 4 — obligatoria)
 *   4. Cálculo de mapas T2 (Etapas 5/6/7)
 *   5. Visualización comparativa             (Etapa 8)
 *   6. Historial                             (panel paralelo siempre visible)
 */

import { useLabels } from 'components/Language';
import { useEffect, useMemo, useRef, useState } from 'react';
import { MdMap, MdCheckCircle, MdError, MdRefresh } from 'react-icons/md';

import Card from 'components/card';
import SharedSegmentation from 'components/admin/mapas-t2/SharedSegmentation';
import MapasT2Guide from 'components/admin/mapas-t2/MapasT2Guide';
import MapasT2HistoryPanel from 'components/admin/mapas-t2/MapasT2HistoryPanel';
import MapasT2PersistentHistory from 'components/admin/mapas-t2/MapasT2PersistentHistory';
import T2ComparisonTable from 'components/admin/mapas-t2/T2ComparisonTable';
import T2LLMAnalysisCard from 'components/admin/mapas-t2/T2LLMAnalysisCard';
import T2OverlayViewer from 'components/admin/mapas-t2/T2OverlayViewer';
import { idSujetoDe } from 'components/admin/mapas-t2/historyUtils';

import { MapasT2Service } from 'services/mapasT2.service';
import type {
  AlignJobResponse,
  ComparisonResponse,
  Encuadre,
  ImageInfo,
  ReconstructionInfo,
  T2MapJobResponse,
  T2SeriesInfo,
  T2WithSeparationStatus,
  WFJobResponse,
} from 'types/mapasT2.types';


// ── Helpers de metadata desde el nombre de la carpeta ────────────────────────
// Formato típico: "HHMMSS_Paciente-{id}" (convención de los cores).

function extractPacienteId(folder: string | undefined): string | undefined {
  if (!folder) return undefined;
  const idx = folder.indexOf('_Paciente-');
  if (idx === -1) return folder;
  return folder.slice(idx + '_Paciente-'.length) || undefined;
}

// ── Stepper ──────────────────────────────────────────────────────────────────

const STEPS = ['Selección', 'Alineación', 'Segmentación', 'Cálculo T2', 'Visualización'] as const;

function Stepper({ current }: { current: number }) {
  const uiText = useUiText();
  return (
    <ol className="flex items-center gap-0 text-xs">
      {STEPS.map((label, i) => (
        <li key={i} className="flex items-center">
          <span
            className={[
              'flex h-7 w-7 items-center justify-center rounded-full font-bold text-xs transition-colors',
              i < current
                ? 'bg-brand-500 text-white'
                : i === current
                  ? 'bg-brand-100 text-brand-600 ring-2 ring-brand-400 dark:bg-brand-900/40'
                  : 'bg-gray-100 text-gray-400 dark:bg-navy-700',
            ].join(' ')}
          >
            {i < current ? '✓' : i + 1}
          </span>
          <span
            className={`hidden sm:block mx-1.5 text-xs ${
              i === current ? 'font-semibold text-gray-700 dark:text-white' : 'text-gray-400'
            }`}
          >
            {uiText(label)}
          </span>
          {i < STEPS.length - 1 && (
            <span className={`mx-1 text-gray-200 dark:text-navy-600 ${i < current ? 'text-brand-300' : ''}`}>›</span>
          )}
        </li>
      ))}
    </ol>
  );
}

// ── Polling helpers ──────────────────────────────────────────────────────────

function RepeatSummary({id,title}:{id:string;title:string}){
  const uiText = useUiText();
  const base='/api/mapas-t2/api/v1/t2-map/'+encodeURIComponent(id)+'/repetitions/';
  const [data,setData]=useState<{quartiles_us:number[]|null;runs:{usable:number;median_us:number|null}[];seed:number}>();
  const [error,setError]=useState(false);
  useEffect(()=>{
    let live=true;
    fetch(base+'summary').then(r=>{if(!r.ok)throw Error();return r.json();})
      .then(v=>{if(live)setData(v);}).catch(()=>{if(live)setError(true);});
    return ()=>{live=false;};
  },[base]);
  if(error)return <p>{uiText(title)} {uiText("· No se pudo recuperar el resumen.")}</p>;
  if(!data)return <p>{uiText("Recuperando repeticiones…")}</p>;
  const ms=(v:number|null)=>v==null?'sin datos':(v/1000).toFixed(3);
  const q=data.quartiles_us;
  return <details className="my-2 rounded border p-3 text-sm">
    <summary>{uiText(title)} · {data.runs.length} {uiText("ejecuciones ·")} {q?'Mediana '+ms(q[1])+' ms [Q1 '+ms(q[0])+', Q3 '+ms(q[2])+']':uiText("Sin píxeles fiables")}</summary>
    <p>{uiText("Medianas de la máscara cortical sobre píxeles fiables · semilla")} {data.seed}{uiText(". El mapa principal conserva el primer ajuste.")}</p>
    {data.runs.map((r,i)=><p key={i}>#{i+1} · {ms(r.median_us)} ms · {r.usable} {uiText("píxeles")}</p>)}
    {['summary','runs','median','q25','q75','count'].map((key,i)=><a key={key} className="mr-3 underline" href={base+key} download>{['Resumen','Ajustes','Mediana','Q1','Q3','Conteo'][i]}</a>)}
  </details>;
}

function usePollingT2Job(jobId: string | null, intervalMs = 1500) {
  const [job, setJob] = useState<T2MapJobResponse | null>(null);
  useEffect(() => {
    if (!jobId) return;
    const iv = setInterval(async () => {
      try {
        const j = await MapasT2Service.getT2Job(jobId);
        setJob(j);
        if (j.status === 'COMPLETED' || j.status === 'FAILED') clearInterval(iv);
      } catch { /* keep polling */ }
    }, intervalMs);
    return () => clearInterval(iv);
  }, [jobId, intervalMs]);
  return job;
}

// ── Página ───────────────────────────────────────────────────────────────────

export default function MapasT2Page() {
  const uiText = useUiText();
  const tr = useLabels();
  const [step, setStep] = useState(0);

  // 1. Selección de reconstrucción
  const [recs, setRecs] = useState<ReconstructionInfo[]>([]);
  const [selRec, setSelRec] = useState<ReconstructionInfo | null>(null);
  const [selAlgo, setSelAlgo] = useState<string>('cs');
  const [seriesInfo, setSeriesInfo] = useState<T2SeriesInfo | null>(null);

  // 2. Alineación
  const [alignJob, setAlignJob] = useState<AlignJobResponse | null>(null);
  const [alignError, setAlignError] = useState<string | null>(null);

  // 3. Segmentación
  const [refImageUrl, setRefImageUrl] = useState<string | null>(null);
  const [refImageInfo, setRefImageInfo] = useState<ImageInfo | null>(null);
  const [segId, setSegId] = useState<string | null>(null);


  // 4. Cálculo T2
  const [repeats,setRepeats]=useState(1);
  const [seed,setSeed]=useState(42);
  const [totalModel, setTotalModel] = useState<'mono' | 'mono-fat'>('mono');
  const [engine, setEngine] = useState<'julia_cpu' | 'julia_cuda'>('julia_cpu');
  const [graphEngine, setGraphEngine] = useState<'hmrgc_python' | 'julia_cpu' | 'julia_cuda'>('hmrgc_python');
  const [smooth, setSmooth] = useState(1);
  const [comparison, setComparison] = useState('');
  const [testing, setTesting] = useState(false);
  async function compareDixon(id: string) {
    setTesting(true);
    setComparison('');
    try {
      const r = await MapasT2Service.compareDixon(id, engine, smooth);
      const summary = Object.entries(r.regions).map(([name, m]) =>
        `${name} · T2* ${m.t2_mae_ms?.toFixed(3) ?? 'sin pares'} ms · PI agua ${m.water_pi_mae_pp.toFixed(2)} pp`);
      setComparison([`${engine} · factor ${smooth} · ${r.seconds.toFixed(3)} s · TE ${r.te_us.join('/')} µs`, ...summary].join(' | '));
    } catch (error) {
      setComparison(error instanceof Error ? error.message : 'Error de comparación');
    } finally {
      setTesting(false);
    }
  }
  const [includeSeparation, setIncludeSeparation] = useState(true);
  const [t2Id, setT2Id] = useState<string | null>(null);
  const [wfId, setWfId] = useState<string | null>(null);
  const [t2WaterId, setT2WaterId] = useState<string | null>(null);
  const [t2FatId, setT2FatId] = useState<string | null>(null);
  const [pipelineError, setPipelineError] = useState<string | null>(null);
  const [pipelineStatus, setPipelineStatus] = useState<string>('');

  const t2Job = usePollingT2Job(t2Id);
  const [wfJob, setWfJob] = useState<WFJobResponse | null>(null);
  // Collage de la separación: la URL de su último rehacer (si se rehizo por el
  // encuadre) y un número que cambia con cada versión — el servidor deja el PNG
  // una hora en la caché del navegador.
  const [collageUrl, setCollageUrl] = useState<string | null>(null);
  const [collageTick, setCollageTick] = useState(0);
  const [sepStatus, setSepStatus] = useState<T2WithSeparationStatus | null>(null);

  // 6. Historial
  const [history, setHistory] = useState<
    Array<{ id: string; label: string; kind: 't2'|'wf'|'seg'|'t2w'|'t2f'; created_at: string }>
  >([]);

  // 7. Comparison data publicada por T2ComparisonTable — la consume T2LLMAnalysisCard
  //    para armar el prompt sin re-fetchear.
  const [comparisonData, setComparisonData] = useState<ComparisonResponse | null>(null);

  // ── Cargar reconstrucciones ─────────────────────────────────────────────────

  useEffect(() => {
    MapasT2Service.listReconstructions()
      .then((r) => setRecs(r.reconstructions))
      .catch(() => setRecs([]));
  }, []);

  // ── Series-info cuando cambia selRec o algoritmo ───────────────────────────

  useEffect(() => {
    if (!selRec) { setSeriesInfo(null); return; }
    MapasT2Service.getSeriesInfo(selRec.date, selRec.folder, selAlgo, 'magnitude')
      .then(setSeriesInfo)
      .catch(() => setSeriesInfo(null));
  }, [selRec, selAlgo]);

  // ── Helpers para historial ─────────────────────────────────────────────────

  function pushHistory(kind: 't2'|'wf'|'seg'|'t2w'|'t2f', id: string, label: string) {
    setHistory((h) => [{ id, label, kind, created_at: new Date().toLocaleTimeString(currentRegion()) }, ...h]);
  }

  // ── Acción: lanzar alineación ──────────────────────────────────────────────

  const alignmentEpoch=useRef(0);
  const [checking,setChecking]=useState(false);
  useEffect(()=>{
    if(step!==1||!selRec||!selAlgo)return;
    const timer=setTimeout(()=>void startAlignment(),250);
    return ()=>{clearTimeout(timer);alignmentEpoch.current++;};
  },[step,selRec,selAlgo]);

  async function startAlignment() {
    if (!selRec) return;
    const current=++alignmentEpoch.current;
    setSegId(null); setChecking(true); setAlignJob(null); setAlignError(null);
    try {
      const launch = await MapasT2Service.launchAlignment({
        date: selRec.date, folder: selRec.folder, algorithm: selAlgo, image_type: 'magnitude',
      });
      while(current===alignmentEpoch.current){
        const j=await MapasT2Service.getAlignmentJob(launch.job_id);
        if(current!==alignmentEpoch.current)return;
        setAlignJob(j);
        if(j.status==='FAILED')throw Error(j.error??'Falló la alineación');
        if(j.status==='COMPLETED'){
          const imgs=await MapasT2Service.listImages(selRec.date,selRec.folder,selAlgo,'magnitude');
          if(current!==alignmentEpoch.current)return;
          const first=imgs.images[0];
          if(!first)throw Error('Falta el primer eco');
          setRefImageInfo(first);
          setRefImageUrl(MapasT2Service.alignedImageUrl(selRec.date,selRec.folder,selAlgo,'magnitude',first.filename));
          setStep(2);return;
        }
        await new Promise(resolve=>setTimeout(resolve,1500));
      }
    }catch(e){
      if(current===alignmentEpoch.current){setAlignJob(null);setAlignError(String(e));}
    }finally{if(current===alignmentEpoch.current)setChecking(false);}
  }

  // ── Acción: confirmar segmentación ─────────────────────────────────────────

  async function startT2Pipeline() {
    if (!selRec || !segId) return;
    setPipelineError(null);
    setPipelineStatus('Lanzando T2 total…');
    try {
      // 1. T2 total
      const t2 = await MapasT2Service.launchT2NoSeparation({
        date: selRec.date, folder: selRec.folder, algorithm: selAlgo, image_type: 'magnitude',
        segmentation_id: segId, modelo: totalModel, threshold_snr: 5.0, repeats,seed,
      });
      setT2Id(t2.job_id);
      pushHistory('t2', t2.job_id, 'T2 Total (sin separación)');

      if (includeSeparation) {
        setPipelineStatus('Lanzando separación agua/grasa (hmrGC)…');
        // 2. WF separation
        const wf = await MapasT2Service.launchWfSeparation({
          date: selRec.date, folder: selRec.folder, algorithm: selAlgo, image_type: 'magnitude',
          segmentation_id: segId, graph_engine: graphEngine,
        });
        setComparison('');
        setWfId(wf.job_id);
        pushHistory('wf', wf.job_id, 'Separación A/G hmrGC');

        // Esperar a que termine WF para lanzar Etapa 7
        const iv = setInterval(async () => {
          try {
            const j = await MapasT2Service.getWfJob(wf.job_id);
            setWfJob(j);
            if (j.status === 'COMPLETED') {
              clearInterval(iv);
              setPipelineStatus('WF completada — lanzando T2 sobre water/fat…');
              const sep = await MapasT2Service.launchT2WithSeparation({
                wf_id: wf.job_id, segmentation_id: segId, modelo: 'mono', repeats,seed,
              });
              setT2WaterId(sep.t2_water_id);
              setT2FatId(sep.t2_fat_id);
              pushHistory('t2w', sep.t2_water_id, 'T2 Water');
              pushHistory('t2f', sep.t2_fat_id, 'T2 Fat');

              // Polling combinado water+fat
              const iv2 = setInterval(async () => {
                const st = await MapasT2Service.getT2WithSeparationStatus(sep.t2_water_id, sep.t2_fat_id);
                setSepStatus(st);
                if (st.overall_status === 'COMPLETED' || st.overall_status === 'FAILED'
                    || st.overall_status === 'PARTIAL') {
                  clearInterval(iv2);
                  setPipelineStatus('Listo. Avanzando a visualización…');
                  setStep(4);
                }
              }, 1500);
            }
            if (j.status === 'FAILED') {
              clearInterval(iv);
              setPipelineError(j.error ?? 'WF separation falló');
            }
          } catch {/* keep polling */}
        }, 1500);
      } else {
        // Sólo T2 total — pasar a visualización cuando complete
        setPipelineStatus('Esperando T2 total…');
      }
    } catch (e) {
      setPipelineError(String(e));
    }
  }

  // Detectar T2 total completado para avanzar (caso sin separación)
  useEffect(() => {
    if (!includeSeparation && t2Job?.status === 'COMPLETED') {
      setStep(4);
    }
  }, [t2Job?.status, includeSeparation]);

  // ── Render ──────────────────────────────────────────────────────────────────

  const overlaysSlots = useMemo(() => {
    // Pasa las URLs reales del backend (jerárquicas) — evita hardcodear paths
    // que asumían el layout plano antiguo.
    const slots: Array<{
      id: string;
      label: string;
      overlayUrl?: string | null;
    }> = [];
    if (t2Id) {
      slots.push({ id: t2Id, label: 'T2 Total', overlayUrl: t2Job?.overlay_url });
    }
    if (t2WaterId) {
      slots.push({ id: t2WaterId, label: 'T2 Water', overlayUrl: sepStatus?.water?.overlay_url });
    }
    if (t2FatId) {
      slots.push({ id: t2FatId, label: 'T2 Fat', overlayUrl: sepStatus?.fat?.overlay_url });
    }
    return slots;
  }, [t2Id, t2WaterId, t2FatId, t2Job?.overlay_url, sepStatus?.water?.overlay_url, sepStatus?.fat?.overlay_url]);

  const collageSrc = collageUrl ?? wfJob?.collage_url ?? null;

  /** El collage de la separación sigue el encuadre que tomaron los overlays T2*
   *  de su misma sesión (zoom en la máscara o imagen completa). */
  function seguirEncuadre(encuadre: Encuadre) {
    if (!wfId) return;
    MapasT2Service.regenerateCollage(wfId, encuadre)
      .then((r) => {
        setCollageUrl(r.collage_url);
        setCollageTick((t) => t + 1);
      })
      .catch(() => { /* el collage se queda como estaba */ });
  }

  return (
    <div className="space-y-4 p-4">
      {/* Header */}
      <div className="flex flex-wrap items-center gap-3">
        <MdMap className="text-3xl text-brand-500" />
        <h1 className="text-xl font-bold text-gray-800 dark:text-white">
          {uiText("Mapas T2 — Hueso Cortical (con/sin separación agua/grasa)")}
        </h1>
        <div className="ml-auto"><Stepper current={step} /></div>
      </div>

      {/* Guía de uso (colapsable) */}
      <MapasT2Guide />

      {/* Historial persistente de TODOS los análisis previos (disco/Parse) */}
      <MapasT2PersistentHistory refreshKey={history.length} />

      {/* Layout: contenido principal + historial de sesión */}
      <div className="grid grid-cols-1 lg:grid-cols-4 gap-4">
        <div className="lg:col-span-3 space-y-4">

          {/* ── Paso 1: Selección ─────────────────────────────────────── */}
          {step === 0 && (
            <Card extra="p-4">
              <h2 className="mb-3 text-lg font-bold text-gray-800 dark:text-white">
                {uiText("1. Selecciona la reconstrucción")}
              </h2>
              <div className="max-h-[50vh] overflow-y-auto rounded border border-gray-200 dark:border-navy-600">
                <table className="min-w-full text-sm">
                  <thead className="bg-gray-50 dark:bg-navy-700">
                    <tr className="text-left text-xs text-gray-600 dark:text-gray-300">
                      <th className="px-3 py-2">{uiText("Fecha")}</th>
                      <th className="px-3 py-2">{uiText("Paciente")}</th>
                      <th className="px-3 py-2">{uiText("Folder")}</th>
                      <th className="px-3 py-2">{uiText("Algoritmos")}</th>
                      <th className="px-3 py-2">{uiText("Imágenes")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100 dark:divide-navy-700">
                    {recs.map((r) => (
                      <tr
                        key={`${r.date}/${r.folder}`}
                        onClick={() => { setSelRec(r); setSelAlgo(r.algorithms[0]?.name ?? 'cs'); }}
                        className={`cursor-pointer ${
                          selRec === r ? 'bg-brand-50 dark:bg-brand-900/30' : ''
                        } hover:bg-gray-50 dark:hover:bg-navy-700`}
                      >
                        <td className="px-3 py-1.5">{r.date}</td>
                        <td className="px-3 py-1.5 font-mono">{r.patient_id}</td>
                        <td className="px-3 py-1.5 font-mono text-xs">{r.folder}</td>
                        <td className="px-3 py-1.5">
                          {r.algorithms.map((a) => a.name.toUpperCase()).join(' / ')}
                        </td>
                        <td className="px-3 py-1.5 text-right">{r.total_images}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {selRec && (
                <div className="mt-3 space-y-3">
                  <div className="flex gap-2">
                    {selRec.algorithms.map((a) => (
                      <button
                        key={a.name}
                        onClick={() => setSelAlgo(a.name)}
                        className={`px-3 py-1 text-xs rounded border ${
                          selAlgo === a.name
                            ? 'bg-brand-500 text-white border-brand-500'
                            : 'bg-white text-gray-700 border-gray-200 dark:bg-navy-800 dark:text-gray-300 dark:border-navy-600'
                        }`}
                      >
                        {a.name.toUpperCase()} ({a.image_count} PNGs)
                      </button>
                    ))}
                  </div>

                  {seriesInfo && (
                    <div className={`rounded p-3 text-sm ${
                      seriesInfo.validation.eligible
                        ? 'bg-emerald-50 text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-300'
                        : 'bg-amber-50 text-amber-800 dark:bg-amber-900/30 dark:text-amber-300'
                    }`}>
                      <p className="flex items-center gap-2">
                        {seriesInfo.validation.eligible ? <MdCheckCircle /> : <MdError />}
                        <strong>
                          {seriesInfo.validation.eligible ? uiText("Serie elegible para T2*") : uiText("Serie NO elegible")}
                        </strong>
                      </p>
                      <p className="text-xs mt-1">
                        bit-depth: {seriesInfo.bit_depth} ({seriesInfo.image_mode}) ·
                        TEs: {seriesInfo.te_count} {uiText("· rango")} {seriesInfo.te_us_min}–{seriesInfo.te_us_max} µs
                      </p>
                      {seriesInfo.validation.reasons.map((r, i) => (
                        <p key={i} className="text-xs mt-1">• {r}</p>
                      ))}
                    </div>
                  )}

                  <button
                    onClick={() => setStep(1)}
                    disabled={!seriesInfo?.validation.eligible}
                    className="rounded bg-brand-500 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-50"
                  >
                    {uiText("Continuar → Alineación")}
                  </button>
                </div>
              )}
            </Card>
          )}

          {/* ── Paso 2: Alineación ────────────────────────────────────── */}
          {step === 1 && selRec && (
            <Card extra="p-4">
              <h2 className="mb-3 text-lg font-bold text-gray-800 dark:text-white">
                {uiText("2. Alineación obligatoria (ECC rígido)")}
              </h2>
              <p className="mb-3 text-xs text-gray-500">
                {uiText("Se comprueban los ecos y se reutiliza la alineación existente. Si está incompleta se repara sin tocar los originales. Preserva bit-depth uint16.")}
              </p>
              {!alignJob ? (
                <button
                  disabled={checking} onClick={startAlignment}
                  className="rounded bg-brand-500 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-600"
                >
                  {checking?uiText("Verificando alineación…"):uiText("Reintentar comprobación")}
                </button>
              ) : (
                <div className="space-y-2">
                  <p className="text-sm">
                    <strong>{tr('Estado:')}</strong> {uiText(alignJob.status)} — {uiText(alignJob.message)}
                  </p>
                  {alignJob.metrics && (
                    <p className="text-xs text-gray-600 dark:text-gray-300">
                      {uiText("Desplazamiento promedio:")} {alignJob.metrics.desplazamiento_promedio.toFixed(2)} {uiText("px · máximo:")} {alignJob.metrics.desplazamiento_max.toFixed(2)} {uiText("px · N imágenes:")} {alignJob.metrics.n_imagenes}
                    </p>
                  )}
                  {alignJob.error && <p className="text-sm text-red-500">{uiText(alignJob.error)}</p>}
                </div>
              )}
              {alignError && <p className="text-sm text-red-500 mt-2">{alignError}</p>}
            </Card>
          )}

          {/* ── Paso 3: Segmentación ──────────────────────────────────── */}
          {step === 2 && refImageUrl && refImageInfo && (
            <Card extra="p-4">
              <h2 className="mb-3 text-lg font-bold text-gray-800 dark:text-white">
                {uiText("3. Segmentación cortical")}
              </h2>
              <SharedSegmentation key={selRec!.date+selRec!.folder+selAlgo}
                date={selRec!.date} folder={selRec!.folder} algorithm={selAlgo}
                imageUrl={refImageUrl} te={refImageInfo.te_us} width={refImageInfo.width} height={refImageInfo.height}
                id={segId??''} select={setSegId} useMap={id=>{setSegId(id);pushHistory('seg',id,'Segmentación cortical');setStep(3);}}/>
            </Card>
          )}

          {/* ── Paso 4: Cálculo T2 ────────────────────────────────────── */}
          {step === 3 && segId && (
            <Card extra="p-4">
              <h2 className="mb-3 text-lg font-bold text-gray-800 dark:text-white">
                {uiText("4. Cálculo de mapas T2*")}
              </h2>
              <label className="mb-3 block text-sm">
                {uiText("Ejecuciones por píxel de la ROI (1–50)")}
                <input className="mx-2 w-20 rounded border p-1 dark:bg-navy-800" type="number" min={1} max={50} disabled={!!t2Id} value={repeats} onChange={e=>setRepeats(+e.target.value)}/>
              </label>
              <label>{uiText("Semilla")} <input className="mx-2 w-28 rounded border p-1 dark:bg-navy-800" type="number" min={0} max={2147483647} disabled={!!t2Id} value={seed} onChange={e=>setSeed(+e.target.value)}/></label>
              <p className="my-2 text-xs">{uiText("Se conservan los ecos y se varía el T2* inicial en los ajustes de señal total, agua y grasa.")}</p>
              <label className="mb-3 block text-sm">
                {uiText("Modelo para la magnitud total")}
                <select value={totalModel} disabled={!!t2Id}
                  onChange={e => setTotalModel(e.target.value as 'mono' | 'mono-fat')}
                  className="ml-2 rounded border px-2 py-1 dark:bg-navy-800">
                  <option value="mono">Mono Rician</option>
                  <option value="mono-fat">{uiText("Mono Rician con grasa (0,55 T)")}</option>
                </select>
              </label>
              <label className="mb-3 inline-flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={includeSeparation}
                  onChange={(e) => setIncludeSeparation(e.target.checked)}
                />
                {uiText("Incluir separación agua/grasa (hmrGC + T2 water + T2 fat)")}
              </label>
              {includeSeparation && (
                <label className="block mb-3 text-sm">{uiText("Graph Cuts multirresolución")}
                  <select className="ml-2" value={graphEngine} disabled={!!t2Id}
                    onChange={e => setGraphEngine(e.target.value as typeof graphEngine)}>
                    <option value="hmrgc_python">{uiText("hmrGC · referencia")}</option>
                    <option value="julia_cpu">Julia CPU</option>
                    <option value="julia_cuda">Julia CUDA</option>
                  </select>
                </label>
              )}
              <button
                onClick={startT2Pipeline}
                disabled={!!t2Id}
                className="block rounded bg-brand-500 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-50"
              >
                {uiText("Iniciar pipeline")}
              </button>
              {pipelineStatus && (
                <p className="mt-3 text-sm text-gray-700 dark:text-gray-300">{pipelineStatus}</p>
              )}
              {t2Job && (
                <p className="text-xs text-gray-500 mt-1">
                  Total: {uiText(t2Job.status)} {t2Job.n_pixels_fit !== null && `· n_fitted=${t2Job.n_pixels_fit}`}
                </p>
              )}
              {wfJob && (
                <p className="text-xs text-gray-500">
                  WF: {uiText(wfJob.status)} {wfJob.n_echoes !== null && uiText("· {{0}} ecos", wfJob.n_echoes)}
                </p>
              )}
              {wfId && wfJob?.status === 'COMPLETED' && (
                <fieldset disabled={testing} className="my-3 rounded border p-3 text-sm">
                  <legend>{uiText("Comparación de Graph Cuts")}</legend>
                  <p>{uiText("Compara el error absoluto medio frente a la separación actual sin reemplazar mapas.")}</p>
                  <label>{uiText("Motor")} <select value={engine} onChange={e => setEngine(e.target.value as typeof engine)}>
                    <option value="julia_cpu">Julia CPU</option>
                    <option value="julia_cuda">Julia CUDA</option>
                  </select></label>
                  <label className="mx-2">{uiText("Factor de regularización")} <input type="number" className="w-20"
                    min={0.001} max={10} step={0.001} value={smooth}
                    onChange={e => setSmooth(Number(e.target.value))} /></label>
                  <button type="button" className="underline" disabled={smooth <= 0 || smooth > 10}
                    onClick={() => compareDixon(wfId)}>{testing ? uiText("Calculando…") : uiText("Comparar")}</button>
                  <p aria-live="polite">{comparison}</p>
                </fieldset>
              )}
              {sepStatus && (
                <p className="text-xs text-gray-500">
                  {uiText("Sep T2: water=")}{uiText(sepStatus.water.status)} · {uiText("Grasa")}={uiText(sepStatus.fat.status)} · {uiText("Estado:")} {uiText(sepStatus.overall_status)}
                </p>
              )}
              {pipelineError && <p className="text-sm text-red-500 mt-2">{pipelineError}</p>}
            </Card>
          )}

          {/* ── Paso 5: Visualización ────────────────────────────────── */}
          {step===4&&repeats>1&&<Card extra="p-4">
            {t2Id&&<RepeatSummary id={t2Id} title={uiText("Total")}/>}
            {t2WaterId&&<RepeatSummary id={t2WaterId} title={uiText("Agua")}/>}
            {t2FatId&&<RepeatSummary id={t2FatId} title={uiText("Grasa")}/>}
          </Card>}
          {step === 4 && overlaysSlots.length > 0 && (
            <Card extra="p-4">
              <h2 className="mb-3 text-lg font-bold text-gray-800 dark:text-white">
                {uiText("5. Visualización comparativa")}
              </h2>
              <T2OverlayViewer
                slots={overlaysSlots}
                baseTeUs={refImageInfo?.te_us ?? null}
                onAplicar={seguirEncuadre}
              />
              <div className="mt-4">
                <T2ComparisonTable
                  t2Id={t2Id ?? undefined}
                  t2WaterId={t2WaterId ?? undefined}
                  t2FatId={t2FatId ?? undefined}
                  idSujeto={idSujetoDe({ carpeta_reconstruccion: selRec?.folder }) || undefined}
                  onComparisonLoaded={setComparisonData}
                />
              </div>

              {/* Pre-análisis con LLM local (ver context-llm-mapas-t2.md) */}
              <div className="mt-4">
                <T2LLMAnalysisCard
                  t2Id={t2Id ?? undefined}
                  t2WaterId={t2WaterId ?? undefined}
                  t2FatId={t2FatId ?? undefined}
                  comparison={comparisonData}
                  segmentationId={segId ?? undefined}
                  pacienteId={extractPacienteId(selRec?.folder)}
                  date={selRec?.date}
                  folder={selRec?.folder}
                  algoritmo={selAlgo}
                />
              </div>

              {collageSrc && (
                <div className="mt-4 rounded border border-gray-200 dark:border-navy-600 p-2">
                  <p className="mb-1 text-sm font-semibold text-gray-700 dark:text-gray-200">
                    {uiText("Collage diagnóstico hmrGC (Etapa 6.b)")}
                  </p>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={`${collageSrc}?v=${collageTick}`}
                    alt="Collage WF"
                    className="block max-w-full"
                  />
                </div>
              )}
            </Card>
          )}
        </div>

        {/* ── Panel lateral: historial ──────────────────────────────────── */}
        <div className="lg:col-span-1">
          <Card extra="p-4">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-gray-700 dark:text-gray-200">{uiText("Historial sesión")}</h3>
              <button
                onClick={() => setHistory([])}
                title={uiText("Limpiar historial visible")}
                className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-200"
              >
                <MdRefresh />
              </button>
            </div>
            <MapasT2HistoryPanel items={history} />
          </Card>
        </div>
      </div>
    </div>
  );
}
