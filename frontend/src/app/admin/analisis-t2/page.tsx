'use client';

import { useUiText } from 'components/Language';
import { useEffect, useRef, useState } from 'react';
import { MdAnalytics, MdPrint } from 'react-icons/md';

import Card from 'components/card';
import AlignSpaceBanner from 'components/admin/tricomponent/AlignSpaceBanner';
import PairedHistory from 'components/admin/tricomponent/PairedHistory';
import AnalysisHistoryPanel from 'components/admin/tricomponent/AnalysisHistoryPanel';
import MapaT2TejidoPanel from 'components/admin/tricomponent/MapaT2TejidoPanel';
import LineasRoiPanel from 'components/admin/tricomponent/LineasRoiPanel';
import {FieldPreparation} from 'components/admin/tricomponent/FieldPreparation';
import { RoiRuns } from 'components/admin/tricomponent/UnifiedPanel';
import PriorsPanel, { PRIORS_DEFECTO, type PriorsValores } from 'components/admin/tricomponent/PriorsPanel';
import { priorsDesdePerfil } from 'components/admin/tricomponent/priorsProfile';
import ReconstructionSelector from 'components/admin/tricomponent/ReconstructionSelector';
import SectorTissue from 'components/admin/tricomponent/SectorTissue';
import ROIDataTable from 'components/admin/tricomponent/ROIDataTable';
import T2StarResultsPanel from 'components/admin/tricomponent/T2StarResultsPanel';
import TriComponentROICanvas from 'components/admin/tricomponent/TriComponentROICanvas';
import TricomponentGuide from 'components/admin/tricomponent/TricomponentGuide';
import TricomponentLLMAnalysisCard from 'components/admin/tricomponent/TricomponentLLMAnalysisCard';

import { TricomponentService } from 'services/tricomponent.service';
import type {
  AnalysisBatchJobResponse,
  AnalysisBatchRequest,
  AnalysisJobResponse,
  BatchChildStatus,
  OrigenT2BM,
  ROICircle,
  ROINombre,
  ROIPolygon,
  ROISubmitPayload,
  ROIValidateRequest,
  ROIValidateResponse,
  TejidoMode,
} from 'types/tricomponent.types';
import { T2_BM_FIJO_US_DEFECTO } from 'types/tricomponent.types';
import type { ReconstructionConfig } from 'components/admin/tricomponent/ReconstructionSelector';

// ── Helpers de metadata desde el nombre de la carpeta ────────────────────────
// Formato típico: "HHMMSS_Paciente-{id}"  (ver convención en context-registro-paciente.md)

function extractPacienteId(folder: string): string | undefined {
  if (!folder) return undefined;
  const idx = folder.indexOf('_Paciente-');
  if (idx === -1) return folder;
  return folder.slice(idx + '_Paciente-'.length) || undefined;
}

function extractHora(folder: string): string | undefined {
  if (!folder) return undefined;
  const six = folder.slice(0, 6);
  if (!/^\d{6}$/.test(six)) return undefined;
  return `${six.slice(0, 2)}:${six.slice(2, 4)}:${six.slice(4, 6)}`;
}


// ── Stepper ───────────────────────────────────────────────────────────────────

const STEPS = [
  'Selección',
  'Vista previa',
  'ROI',
  'Procesando',
  'Resultados',
] as const;

function Stepper({ current }: { current: number }) {
  const uiText = useUiText();
  return (
    <ol className="flex items-center gap-0 text-xs">
      {STEPS.map((label, i) => (
        <li key={i} className="flex items-center">
          <span
            className={[
              'flex h-7 w-7 items-center justify-center rounded-full font-bold text-xs transition-colors',
              i < current  ? 'bg-brand-500 text-white'
              : i === current ? 'bg-brand-100 text-brand-600 ring-2 ring-brand-400 dark:bg-brand-900/40'
              : 'bg-gray-100 text-gray-400 dark:bg-navy-700',
            ].join(' ')}
          >
            {i < current ? '✓' : i + 1}
          </span>
          <span className={`hidden sm:block mx-1.5 text-xs ${i === current ? 'font-semibold text-gray-700 dark:text-white' : 'text-gray-400'}`}>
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

// ── Barra de progreso de análisis ─────────────────────────────────────────────

const PROGRESS_MESSAGES: Record<string, string[]> = {
  PENDING:   ['Iniciando pipeline…'],
  RUNNING:   [
    'Cargando imágenes PNG…',
    'Extrayendo ROIs…',
    'Ajustando modelo Rician…',
    'Calculando T2* tri-componente…',
    'Generando gráfico…',
    'Guardando resultados…',
  ],
  COMPLETED: ['Análisis completado.'],
  FAILED:    ['El análisis falló.'],
};

function ProgressBar({ value }: { value: number }) {
  return (
    <div className="w-full rounded-full bg-gray-200 dark:bg-navy-700 h-3">
      <div
        className="h-3 rounded-full bg-brand-500 transition-all duration-700"
        style={{ width: `${value}%` }}
      />
    </div>
  );
}

// ── Componente principal ──────────────────────────────────────────────────────

export default function AnalisisT2Page() {
  const uiText = useUiText();
  const [step, setStep] = useState(0);

  // Configuración de reconstrucción (pasos 1-2)
  const [config, setConfig] = useState<ReconstructionConfig | null>(null);

  // Modo de definición del TEJIDO: ROI clásica vs Mapa T2 (decaimiento rápido)
  const [tejidoMode, setTejidoMode] = useState<TejidoMode>('roi');

  // Origen del T2* de médula. Decide si el flujo pide 2 ROIs o 3.
  const [origenT2bm, setOrigenT2bm] = useState<OrigenT2BM>('roi_medula');

  // Priors del modelo. Editables porque cambiarlos cambia el resultado; se
  // envían siempre y se guardan con el análisis.
  const [priors, setPriors] = useState<PriorsValores>({ ...PRIORS_DEFECTO });

  // Trazabilidad de la selección (modo Mapa T2) para el pre-análisis con IA
  const [tejidoSeleccion, setTejidoSeleccion] = useState<{
    modo: string;
    percentil: number | null;
    nPixeles: number | null;
    umbralT2Us: number | null;
  } | null>(null);

  // Análisis job (single)
  const [analysisId, setAnalysisId]   = useState<string | null>(null);
  const [analysisJob, setAnalysisJob] = useState<AnalysisJobResponse | null>(null);

  // Lote multi-recon × multi-sección: el estado del lote y de sus hijos
  const [batchId, setBatchId]             = useState<string | null>(null);
  const [batchJob, setBatchJob]           = useState<AnalysisBatchJobResponse | null>(null);
  const [childJobs, setChildJobs]         = useState<Record<string, AnalysisJobResponse>>({});
  const [activeTab, setActiveTab]         = useState<string | null>(null);
  // El último payload confirmado: de ahí salen las ROIs exactas al reintento
  const [lastSubmit, setLastSubmit]       = useState<ROISubmitPayload | null>(null);

  const [launching, setLaunching]     = useState(false);
  const [launchError, setLaunchError] = useState<string | null>(null);

  // «¿Usar líneas de la región de interés?» (PRD 11 v3): tras dibujar las ROIs
  // del flujo clásico se CONSULTA; si el usuario acepta, marca los extremos y
  // las líneas toman sólo los píxeles dentro de SU ROI del TEJIDO.
  const [preguntaLineas, setPreguntaLineas] = useState<ROISubmitPayload | null>(null);
  const [lineasRoi, setLineasRoi] = useState<ROISubmitPayload | null>(null);

  // Progreso visual animado
  const [progress, setProgress]       = useState(0);
  const [msgIdx, setMsgIdx]           = useState(0);
  const msgTimer = useRef<ReturnType<typeof setInterval> | null>(null);

  // ── Perfil de priors persistente (Etapa P2/P3) ─────────────────────────────
  // Al montar: cargar el último perfil guardado como defaults del panel. El
  // análisis SIGUE mandando valores explícitos (reproducibilidad); el perfil
  // sólo decide con qué arranca el panel — "hasta que lo vuelva a cambiar".
  // `perfilBase` guarda la referencia cargada: la marca de "modificado" del
  // panel compara contra ELLA, no contra los defectos canónicos (P3).
  const [perfilBase, setPerfilBase] = useState<PriorsValores | null>(null);

  useEffect(() => {
    let vivo = true;
    const repeatId=new URLSearchParams(window.location.search).get('repetir');
    if(repeatId){
      setRestoreMessage('Recuperando las ROI guardadas…');
      TricomponentService.batchSelection(repeatId).then(async b=>{
        const {date,folder,algorithm,payload}=b;
        const [list,dimensions]=await Promise.all([TricomponentService.listImages(date,folder,algorithm,'magnitude'),
          TricomponentService.getImageDimensions(date,folder,algorithm,'magnitude')]);
        if(!vivo)return;
        setConfig({date,folder,algorithm,algorithms:[algorithm],tipoTejido:payload.tipo_tejido,
          imageType:'magnitude',usarAlineadas:b.aligned,sitioAnatomico:'',images:list.images,dimensions,alignMetrics:null});
        setLastSubmit(payload);setVariation(true);setStep(4);setRestoreMessage('');
        setPriors(priorsDesdePerfil(b.priors));
        setOrigenT2bm(b.priors.origen_t2_bm==='fijo'?'fijo':'roi_medula');
      }).catch(e=>{if(vivo)setRestoreMessage(String(e));});
      return ()=>{vivo=false;};
    }
    TricomponentService.getPriorsProfile()
      .then((resp) => {
        if (!vivo || resp.origen !== 'guardado') return;
        const cargado = priorsDesdePerfil(resp.valores as Record<string, unknown>);
        setPriors(cargado);
        setPerfilBase(cargado);
        const o = resp.valores.origen_t2_bm;
        if (o === 'roi_medula' || o === 'fijo') {
          setOrigenT2bm(o as OrigenT2BM);
        }
      })
      .catch(() => { /* sin perfil o sin Parse: quedan los defectos */ });
    return () => { vivo = false; };
  }, []);

  // ── Polling del análisis ──────────────────────────────────────────────────

  useEffect(() => {
    if (!analysisId) return;
    const iv = setInterval(async () => {
      try {
        const job = await TricomponentService.getAnalysisJob(analysisId);
        setAnalysisJob(job);
        if (job.status === 'COMPLETED') {
          clearInterval(iv);
          setProgress(100);
          if (msgTimer.current) clearInterval(msgTimer.current);
          setLaunching(false);setStep(4);
        }
        if (job.status === 'FAILED') {
          clearInterval(iv);
          if (msgTimer.current) clearInterval(msgTimer.current);
          setLaunchError(job.error ?? 'Error desconocido');
          setLaunching(false);
        }
      } catch (err) { clearInterval(iv);setLaunching(false);setLaunchError(String(err)); }
    }, 3000);
    return () => clearInterval(iv);
  }, [analysisId]);

  // ── Polling del LOTE (multi-recon × multi-sección) ────────────────────────
  // Un solo polling agregado; al llegar a estado terminal se traen los jobs
  // hijos completados (results + plot_data viajan por hijo) para los tabs.

  useEffect(() => {
    if (!batchId) return;
    let cancelado = false;
    const iv = setInterval(async () => {
      try {
        const batch = await TricomponentService.getAnalysisBatch(batchId);
        if (cancelado) return;
        setBatchJob(batch);
        if (batch.status === 'PENDING' || batch.status === 'RUNNING') return;
        clearInterval(iv);
        if (msgTimer.current) clearInterval(msgTimer.current);
        setProgress(100);
        // Hijos completados → sus jobs completos para los tabs de resultados
        const completados = batch.jobs.filter(j => j.status === 'COMPLETED' && j.analysis_id);
        const jobs: Record<string, AnalysisJobResponse> = {};
        for (const hijo of completados) {
          const key = `${hijo.algorithm}#${hijo.roi_indice ?? 0}`;
          try { jobs[key] = await TricomponentService.getAnalysisJob(hijo.analysis_id); }
          catch { /* el hijo completó pero no se pudo traer: el tab mostrará el error del lote */ }
        }
        setChildJobs(jobs);
        if (Object.keys(jobs).length === 0) {
          // Nada completó: no hay tabs que mostrar
          setLaunchError([...new Set(batch.jobs.map(j=>j.error).filter(Boolean))].join(' · ') || batch.message || 'El lote falló por completo.');
          setLaunching(false);
          return;
        }
        const primera = completados[0];
        if (primera) setActiveTab(`${primera.algorithm}#${primera.roi_indice ?? 0}`);
        setLaunching(false);setStep(4);
      } catch (err) { clearInterval(iv);setLaunching(false);setLaunchError(String(err)); }
    }, 3000);
    return () => { cancelado = true; clearInterval(iv); };
  }, [batchId]);

  // Animar progreso mientras RUNNING
  useEffect(() => {
    if (step !== 3) return;
    setProgress(5);
    msgTimer.current = setInterval(() => {
      setProgress(p => Math.min(p + 8, 90));
      setMsgIdx(i => (i + 1) % (PROGRESS_MESSAGES.RUNNING.length));
    }, 4000);
    return () => { if (msgTimer.current) clearInterval(msgTimer.current); };
  }, [step]);

  // ── Handlers ─────────────────────────────────────────────────────────────

  const handleSelectConfig = (cfg: ReconstructionConfig) => {
    setConfig(cfg);
    setStep(2); // steps 1+2 are inside ReconstructionSelector; go straight to ROI
  };

  const handleROIValidate = async (rois: ROICircle[]): Promise<ROIValidateResponse> => {
    if (!config) throw new Error('Sin configuración');
    const firstImg = config.images[0];
    const req: ROIValidateRequest = {
      date:       config.date,
      folder:     config.folder,
      algorithm:  config.algorithm,
      image_type: config.imageType,
      filename:   firstImg.filename,
      tipo_tejido: config.tipoTejido,
      rois,
      escala_canvas: 1.0,
    };
    return TricomponentService.validateROI(req);
  };

  /** Priors que viajan con el análisis — sólo cortical (el único que corre el
   *  tricomponente). Enviárselos a un mono sería declarar supuestos que no usa. */
  const priorsPayload = (tipo: string) =>
    tipo === 'cortical'
      ? {
          origen_t2_bm: origenT2bm,
          engine: priors.engine,
          t2_bm_fijo_us: priors.t2_bm_fijo_us,
          t2_bw_pw_split_us: priors.t2_bw_pw_split_us,
          delta_f_hz: priors.delta_f_hz,
          // ── Priors extendidos (2026-08-15): ex-bounds hardcodeados.
          //    Defaults = valores históricos → no cambian ningún ajuste.
          t2_bw_suelo_us: priors.t2_bw_suelo_us,
          t2_pw_techo_factor: priors.t2_pw_techo_factor,
          sigma_prior_bm_relativa: priors.sigma_prior_bm_relativa,
          ventana_prior_relativa: priors.ventana_prior_relativa,
          t2_bm_rango_fisiologico_us: priors.t2_bm_rango_fisiologico_us,
          t2_mono_factor_techo: priors.t2_mono_factor_techo,
          t2_mono_factor_suelo: priors.t2_mono_factor_suelo,
          t2_mono_techo_absoluto_us: priors.t2_mono_techo_absoluto_us,
          // ── P6: tope explícito del pool largo + rango edición frontera ──
          t2_pw_techo_us: priors.t2_pw_techo_us,
          t2_bw_pw_split_rango_edicion_us: priors.t2_bw_pw_split_rango_edicion_us,
          // ── P7: modo de bandas + rango libre ──
          modo_bandas_t2: priors.modo_bandas_t2,
          t2_libre_suelo_us: priors.t2_libre_suelo_us,
          t2_libre_techo_us: priors.t2_libre_techo_us,
          // ── Congelar T2_bm en el ancla medido por el bi-comp (roi_medula) ──
          congelar_ancla_medida: priors.congelar_ancla_medida,
        }
      : {};

  const handleROISubmit = async (payload: ROISubmitPayload) => {
    if (!config) return;
    const retry=step===4;
    if(priors.engine && payload.tipo_tejido==='cortical'){
      const engine=priors.engine;
      const issue=!payload.rois.some(r=>r.nombre==='MEDULA') ? 'El motor complejo requiere una ROI de médula. Añádela desde la biblioteca.'
        : !Number.isInteger(engine.repeats)||engine.repeats<1||engine.repeats>50||engine.repeats*engine.starts>256
        ? 'Elige de 1 a 50 ejecuciones y hasta 256 arranques acumulados por ROI.' : '';
      if(issue){setLaunchError(issue);return;}
    }
    setAnalysisId(null);setAnalysisJob(null);setBatchId(null);setBatchJob(null);setChildJobs({});setActiveTab(null);
    setVariation(false);
    setLastSubmit(payload);
    setLaunchError(null);
    setLaunching(true);
    setStep(3);
    setProgress(5);

    // ¿Lote? Multi-recon (más de una marcada), multi-sección (varias
    // corticales) o modo Mapa T2 con varias recons (píxeles propios por recon).
    const nSecciones = payload.rois_tejido?.length ?? 0;
    const esMapaLote = !!payload.pixeles_por_recon;
    const esLote = config.algorithms.length > 1 || nSecciones > 1 || esMapaLote ||
      payload.rois_tejido?.some(r => r.tipo === 'pixeles' && ['capas_t2','reloj_t2','franjas_t2'].includes(r.origen??''));

    // Capturar la trazabilidad del TEJIDO para el pre-análisis con IA: si viene
    // un ROIPixelSet (modo Mapa T2) guardamos percentil/umbral/nº píxeles.
    const pixelSet = payload.rois.find(r => (r as any).tipo === 'pixeles') as any;
    setTejidoSeleccion(
      pixelSet
        ? {
            modo: 'pixeles',
            percentil: pixelSet.percentile ?? null,
            nPixeles: Array.isArray(pixelSet.pixels) ? pixelSet.pixels.length : null,
            umbralT2Us: pixelSet.threshold_t2_us ?? null,
          }
        : { modo: 'roi', percentil: null, nPixeles: null, umbralT2Us: null },
    );
    try {
      if (!esLote) {
        // ── Single: flujo histórico. Con una sola sección, el TEJIDO va
        //    dentro de rois (el endpoint single no conoce rois_tejido).
        const roisSingle = nSecciones === 1
          ? [...payload.rois, payload.rois_tejido![0]]
          : payload.rois;
        const launch = await TricomponentService.launchAnalysis({
          date:          config.date,
          folder:        config.folder,
          algorithm:     config.algorithm,
          image_type:    config.imageType,
          usar_alineadas: config.usarAlineadas,
          tipo_tejido:   payload.tipo_tejido,
          rois:          roisSingle,
          usar_mle_rician: true,
          // Sitio del análisis (M7-A); con secciones, pisa el de la sección 1
          sitio_anatomico: (nSecciones === 1 && payload.sitios_tejido?.[0]?.trim())
            || config.sitioAnatomico.trim()
            || undefined,
          ...priorsPayload(payload.tipo_tejido),
        });
        setAnalysisId(launch.analysis_id);
      } else {
        // ── Lote: un análisis por (recon × sección) — o por recon en modo
        //    Mapa T2 (SU pixel set) — en secuencia. Las ROIs compartidas van
        //    en rois; en modo clásico las secciones en rois_tejido.
        const comunes = payload.rois.filter(r => r.nombre !== 'TEJIDO');
        const tejidoClasico = payload.rois.find(r => r.nombre === 'TEJIDO');
        const roisTejido = esMapaLote
          ? undefined
          : (nSecciones > 0
              ? payload.rois_tejido!
              : (tejidoClasico ? [tejidoClasico] : []));
        const batchRequest: AnalysisBatchRequest = {
          date:          config.date,
          folder:        config.folder,
          algorithms:    config.algorithms,
          image_type:    config.imageType,
          usar_alineadas: config.usarAlineadas,
          tipo_tejido:   payload.tipo_tejido,
          rois:          comunes,
          rois_tejido:   roisTejido,
          etiquetas_tejido: !esMapaLote && nSecciones > 0 ? payload.etiquetas_tejido : undefined,
          // Sitio: por sección si se declaró; si no, el del análisis (M7-A).
          sitios_tejido: !esMapaLote && nSecciones > 0 ? payload.sitios_tejido : undefined,
          sitio_anatomico: config.sitioAnatomico.trim() || undefined,
          pixeles_por_recon: payload.pixeles_por_recon,
          usar_mle_rician: true,
          ...priorsPayload(payload.tipo_tejido),
        };
        const launch = await TricomponentService.launchAnalysisBatch(batchRequest);
        setBatchId(launch.batch_id);
      }
      // Sticky (Etapa P2): lo usado pasa a ser el default del SIGUIENTE
      // análisis. Fire-and-forget: si falla, el análisis ya salió bien y el
      // panel simplemente arrancará con los defaults anteriores.
      if (payload.tipo_tejido === 'cortical') {
        TricomponentService.putPriorsProfile({
          origen_t2_bm: origenT2bm,
          ...priors,
        }).catch(() => {});
      }
    } catch (e: any) {
      setLaunchError(e.message);
      setLaunching(false);
      if(retry){setVariation(true);setStep(4);}else setStep(2);
    }
  };

  /**
   * Intercepción del submit clásico del canvas: en cortical, cuando el TEJIDO
   * son ROI(s) dibujadas (círculo/polígono — el canvas clásico las manda como
   * secciones), se CONSULTA primero «¿usar líneas de la región de interés?»
   * en vez de lanzar directo (PRD 11 v3).
   */
  const handleCanvasSubmit = (payload: ROISubmitPayload) => {
    const secciones = payload.rois_tejido ?? [];
    const tejidoEnRois = payload.rois.find(r => r.nombre === 'TEJIDO');
    const clasicas = secciones.length > 0
      && secciones.every(r => r.tipo === 'circulo' || r.tipo === 'libre');
    const clasicoLegacy = !secciones.length && tejidoEnRois
      && (tejidoEnRois.tipo === 'circulo' || tejidoEnRois.tipo === 'libre');
    if (config?.tipoTejido === 'cortical' && !payload.pixeles_por_recon
        && (clasicas || clasicoLegacy)) {
      setPreguntaLineas(payload);
      return;
    }
    handleROISubmit(payload);
  };

  /** Confirmó las líneas: el TEJIDO pasa a ser los píxeles por grupo; las ROIs
   *  compartidas (RUIDO[, MEDULA]) del dibujo original viajan intactas. */
  const confirmarLineas = (payloadLineas: ROISubmitPayload) => {
    const origen = lineasRoi;
    const comunes = (origen?.rois ?? []).filter(r => r.nombre !== 'TEJIDO');
    setPreguntaLineas(null);
    setLineasRoi(null);
    handleROISubmit({ ...payloadLineas, rois: comunes });
  };

  const [restoreMessage,setRestoreMessage]=useState('');
  const [variation,setVariation]=useState(false);
  const handleReset = () => {
    setVariation(false);setRestoreMessage('');
    if(window.location.search.includes('repetir='))window.history.replaceState(null,'',window.location.pathname);
    setStep(0);
    setConfig(null);
    setTejidoMode('roi');
    setTejidoSeleccion(null);
    setAnalysisId(null);
    setAnalysisJob(null);
    setBatchId(null);
    setBatchJob(null);
    setChildJobs({});
    setActiveTab(null);
    setLastSubmit(null);
    setPreguntaLineas(null);
    setLineasRoi(null);
    setLaunching(false);
    setLaunchError(null);
    setProgress(0);
  };

  /**
   * Reintento de un hijo fallido del lote: se relanza como análisis SINGLE con
   * SU recon y SU sección (mismas ROIs del payload original). Queda como
   * análisis nuevo fuera del lote — reinsertarlo al batch original sería
   * reescribir historia.
   */
  const reintentarHijo = async (j: BatchChildStatus) => {
    if (!config || !lastSubmit) return;
    const comunes = lastSubmit.rois.filter(r => r.nombre !== 'TEJIDO');
    const secciones = lastSubmit.rois_tejido && lastSubmit.rois_tejido.length > 0
      ? lastSubmit.rois_tejido
      : lastSubmit.rois.filter(r => r.nombre === 'TEJIDO');
    const seccion = secciones[j.roi_indice ?? 0];
    if (!seccion) return;
    setBatchId(null);
    setBatchJob(null);
    setChildJobs({});
    setActiveTab(null);
    setLaunchError(null);
    setLaunching(true);
    setStep(3);
    setProgress(5);
    try {
      const launch = await TricomponentService.launchAnalysis({
        date:           config.date,
        folder:         config.folder,
        algorithm:      j.algorithm,
        image_type:     config.imageType,
        usar_alineadas: config.usarAlineadas,
        tipo_tejido:    lastSubmit.tipo_tejido,
        rois:           [...comunes, seccion],
        usar_mle_rician: true,
        ...priorsPayload(lastSubmit.tipo_tejido),
      });
      setAnalysisId(launch.analysis_id);
    } catch (e: any) {
      setLaunchError(e.message);
      setLaunching(false);
      setStep(2);
    }
  };

  // ── Canvas URL ────────────────────────────────────────────────────────────

  const canvasImageUrl = config
    ? TricomponentService.getImageUrl(
        config.date, config.folder, config.algorithm,
        config.imageType, config.images[0]?.filename ?? '',
      )
    : '';

  const fieldPreparation=config?.tipoTejido==='cortical'&&priors.engine?.use_fieldmap
    ? <FieldPreparation series={config} tesla={priors.engine.tesla}/> : null;
  const currentStatus = analysisJob?.status ?? (launching ? 'RUNNING' : 'PENDING');
  const statusMsg = (PROGRESS_MESSAGES[currentStatus] ?? PROGRESS_MESSAGES.PENDING)[msgIdx % (PROGRESS_MESSAGES[currentStatus]?.length ?? 1)];

  // ── Render ────────────────────────────────────────────────────────────────

  return (
    <div className="mt-3 flex flex-col gap-5">

      {/* Header */}
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-500 text-white">
          <MdAnalytics className="h-6 w-6" />
        </div>
        <div>
          <h1 className="text-xl font-bold text-navy-700 dark:text-white">{uiText("Análisis T2*")}</h1>
          <p className="text-sm text-gray-500">{uiText("ROI y segmentación compartida · Magnitud Rician y señal compleja en Julia")}</p>
        </div>
        {step > 0 && (
          <button
            onClick={handleReset}
            className="ml-auto rounded-lg border border-gray-200 px-3 py-1.5 text-xs text-gray-500 hover:border-gray-400 dark:border-navy-600"
          >
            {uiText("↩ Nuevo análisis")}
          </button>
        )}
      </div>

      {restoreMessage&&<p role="status">{restoreMessage}</p>}
      {step===4&&config&&lastSubmit&&<Card extra="p-4">
        <button type="button" className="rounded border px-4 py-2" onClick={()=>setVariation(v=>!v)}>{uiText("Variar parámetros con las mismas ROI")}</button>
        {variation&&<>
          <p className="my-2 font-semibold">{config.folder} · {config.algorithm.toUpperCase()} · {lastSubmit.etiquetas_tejido?.join(' · ')}</p>
          <p>{uiText("Se conservarán las coordenadas exactas del último envío, incluso si cambió la biblioteca. Se creará un análisis nuevo.")}</p>
          {config.tipoTejido==='cortical'&&<PriorsPanel valores={priors} onChange={setPriors} origenT2bm={origenT2bm} base={perfilBase}/>}
          {fieldPreparation}
          {launchError&&<p role="alert" className="text-red-600">{launchError}</p>}
          <button type="button" disabled={launching} className="rounded bg-brand-500 px-4 py-2 text-white" onClick={()=>{

            void handleROISubmit(lastSubmit);
          }}>{uiText("Ejecutar con las mismas ROI")}{priors.engine?' · '+priors.engine.repeats+' por ROI':''}</button>
        </>}
      </Card>}

      {/* Guía de uso (colapsable) */}
      <TricomponentGuide />

      {/* Stepper */}
      <Card extra="p-4">
        <Stepper current={step > 1 ? step : (step === 1 ? 1 : 0)} />
      </Card>

      {/* ── Paso 1+2: Selección + opciones ── */}
      {step <= 1 && (
        <Card extra="p-5">
          <ReconstructionSelector onConfirm={handleSelectConfig} />
        </Card>
      )}

      {/* ── Paso 3: ROI canvas ── */}
      {step === 2 && config && (
        <Card extra="p-5">
          <div className="mb-4">
            <h2 className="font-semibold text-gray-700 dark:text-gray-200">
              {uiText("Paso 3 · Selección del TEJIDO")}
            </h2>
            <p className="text-xs text-gray-400 mt-0.5">
              {config.folder} · {config.algorithms.map(a => a.toUpperCase()).join(' + ')} · {config.tipoTejido}
              {config.usarAlineadas && uiText(" · imágenes alineadas")}
            </p>
          </div>

          {/* Selector de método del TEJIDO — sólo cortical soporta el modo Mapa T2.
              Y el Mapa T2 es de UNA recon: sus coordenadas de píxeles pertenecen
              a la imagen alineada de una recon específica (el lote lo rechaza). */}
          {config.tipoTejido === 'cortical' && (
            <div className="mb-5">
              <p className="mb-2 text-xs font-bold uppercase tracking-wide text-brand-600 dark:text-brand-400">
                {uiText("Método de selección del TEJIDO")}
              </p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {([
                  {
                    mode: 'roi' as TejidoMode,
                    title: 'ROI clásica',
                    icon: '🎯',
                    desc: 'Dibuja una ROI (círculo o polígono) sobre el hueso. Método habitual.',
                  },
                  {
                    mode: 'capas' as TejidoMode,
                    title: 'Capas corticales',
                    icon: '◎',
                    desc: 'Del periostio al endostio siguiendo el contorno de la cortical. Un ajuste por capa.',
                  },
                  {
                    mode: 'sectores' as TejidoMode,
                    title: 'Sectores S0–S7 · Mapas T2',
                    icon: '◷',
                    desc: 'Selecciona una o varias regiones de la segmentación cortical para analizarlas por separado.',
                  },
                  {
                    mode: 'mapa_t2' as TejidoMode,
                    title: 'Mapa T2 · decaimiento rápido',
                    icon: '⚡',
                    desc: config.algorithms.length > 1
                      ? 'Con varias recons: misma máscara y percentil, selección de píxeles PROPIA por recon (lote).'
                      : 'Segmenta el cortical, calcula T2 por píxel y usa solo el % que decae más rápido como TEJIDO.',
                  },
                ]).map(opt => {
                  const active = tejidoMode === opt.mode;
                  return (
                    <button
                      key={opt.mode}
                      onClick={() => setTejidoMode(opt.mode)}
                      className={[
                        'flex flex-col items-start gap-1 rounded-2xl border-2 p-4 text-left transition-all',
                        active
                          ? 'border-brand-500 bg-brand-50 shadow-md ring-2 ring-brand-200 dark:border-brand-400 dark:bg-brand-900/20 dark:ring-brand-900/40'
                          : 'border-gray-200 bg-white hover:border-brand-300 hover:bg-brand-50/30 dark:border-navy-600 dark:bg-navy-800 dark:hover:border-brand-700',
                      ].join(' ')}
                    >
                      <span className="flex w-full items-center gap-2">
                        <span className="text-lg">{opt.icon}</span>
                        <span className={`text-sm font-bold ${active ? 'text-brand-700 dark:text-brand-300' : 'text-gray-700 dark:text-gray-200'}`}>
                          {uiText(opt.title)}
                        </span>
                        {active && <span className="ml-auto text-brand-500">✓</span>}
                      </span>
                      <span className="text-xs leading-snug text-gray-500 dark:text-gray-400">
                        {uiText(opt.desc)}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Origen del T2* de médula — decide si se piden 2 ROIs o 3.
              Sólo cortical: es el único tejido que corre el tricomponente. */}
          {config.tipoTejido === 'cortical' && (
            <div className="mb-5">
              <p className="mb-2 text-xs font-bold uppercase tracking-wide text-brand-600 dark:text-brand-400">
                {uiText("T2* de médula (prior del modelo)")}
              </p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {([
                  {
                    mode: 'fijo' as OrigenT2BM,
                    title: 'Valor teórico fijo · 50 ms',
                    icon: '📌',
                    desc: 'No se dibuja ROI de médula. T2* se congela y el ajuste queda con 5 parámetros libres en vez de 6.',
                    rois: '2 ROIs: TEJIDO + RUIDO',
                  },
                  {
                    mode: 'roi_medula' as OrigenT2BM,
                    title: 'Medir de ROI de médula',
                    icon: '🎯',
                    desc: 'Se mide en la médula del sujeto y acota T2* a ±50 %. Útil sólo si la médula se ve bien.',
                    rois: '3 ROIs: TEJIDO + MÉDULA + RUIDO',
                  },
                ]).map(opt => {
                  const active = origenT2bm === opt.mode;
                  return (
                    <button
                      key={opt.mode}
                      onClick={() => setOrigenT2bm(opt.mode)}
                      className={[
                        'flex flex-col items-start gap-1 rounded-2xl border-2 p-4 text-left transition-all',
                        active
                          ? 'border-brand-500 bg-brand-50 shadow-md ring-2 ring-brand-200 dark:border-brand-400 dark:bg-brand-900/20 dark:ring-brand-900/40'
                          : 'border-gray-200 bg-white hover:border-brand-300 hover:bg-brand-50/30 dark:border-navy-600 dark:bg-navy-800 dark:hover:border-brand-700',
                      ].join(' ')}
                    >
                      <span className="flex w-full items-center gap-2">
                        <span className="text-lg">{opt.icon}</span>
                        <span className={`text-sm font-bold ${active ? 'text-brand-700 dark:text-brand-300' : 'text-gray-700 dark:text-gray-200'}`}>
                          {uiText(opt.title)}
                        </span>
                        {active && <span className="ml-auto text-brand-500">✓</span>}
                      </span>
                      <span className="text-xs leading-snug text-gray-500 dark:text-gray-400">
                        {uiText(opt.desc)}
                      </span>
                      <span className="mt-1 rounded-md bg-gray-100 px-2 py-0.5 text-[11px] font-semibold text-gray-600 dark:bg-navy-700 dark:text-gray-300">
                        {opt.rois}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {config.tipoTejido === 'cortical' && (
            <PriorsPanel valores={priors} onChange={setPriors} origenT2bm={origenT2bm} base={perfilBase} />
          )}

          {fieldPreparation}
          {config.tipoTejido === 'cortical' && priors.engine?.use_fieldmap && !config.usarAlineadas &&
            <p role="alert" className="my-2 text-amber-700">{uiText("Para usar B₀ activa las imágenes alineadas en la selección de serie o desactiva la corrección por píxel.")}</p>}
          {config.tipoTejido === 'cortical' && (tejidoMode === 'sectores' || tejidoMode === 'capas') ? (
            <SectorTissue depth={tejidoMode==='capas'} key={JSON.stringify([tejidoMode,config.date,config.folder,config.algorithms,config.usarAlineadas])}
              config={config} imageUrl={canvasImageUrl} onSubmit={handleROISubmit}
              pedirMedula={!!priors.engine || origenT2bm === 'roi_medula'} />
          ) : config.tipoTejido === 'cortical' && tejidoMode === 'mapa_t2' ? (
            <MapaT2TejidoPanel
              config={config}
              onSubmit={handleROISubmit}
              pedirMedula={!!priors.engine || origenT2bm === 'roi_medula'}
            />
          ) : preguntaLineas ? (
            /* ¿Usar líneas de la región de interés? (PRD 11 v3) */
            <div className="rounded-xl border-2 border-brand-200 bg-brand-50/40 p-4 dark:border-brand-800 dark:bg-brand-900/10">
              <p className="text-sm font-semibold text-navy-700 dark:text-white">
                {uiText("📏 ¿Quieres dividir la ROI en franjas?")}
              </p>
              <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
                {uiText("En Franjas, elige una sola ROI por barrido. Cada ROI conserva su ángulo, sus dos límites y el número de franjas mientras el panel esté abierto. Solo se envía la ROI activa. Cada zona conectada se ajusta por separado.")}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  disabled={config.algorithms.length!==1} onClick={() => { setLineasRoi(preguntaLineas); setPreguntaLineas(null); }}
                  className="rounded-lg bg-brand-500 px-4 py-1.5 text-xs font-semibold text-white"
                >
                  {uiText("📏 Barrido por franjas")}
                </button>
                <button
                  onClick={() => {
                    const p = preguntaLineas;
                    setPreguntaLineas(null);
                    if (p) handleROISubmit(p);
                  }}
                  className="rounded-lg border border-gray-300 px-4 py-1.5 text-xs font-semibold text-gray-600 dark:border-navy-600 dark:text-gray-300"
                >
                  {uiText("Analizar la ROI completa")}
                </button>
                <button
                  onClick={() => setPreguntaLineas(null)}
                  className="rounded-lg px-3 py-1.5 text-xs text-gray-400"
                >
                  {uiText("← Volver a las ROIs")}
                </button>
              </div>
            </div>
          ) : lineasRoi ? (
            <LineasRoiPanel
              labels={lineasRoi.etiquetas_tejido} sites={lineasRoi.sitios_tejido}
              imageUrl={canvasImageUrl}
              imageWidth={config.dimensions.width}
              imageHeight={config.dimensions.height}
              roisTejido={(lineasRoi.rois_tejido ?? []).length > 0
                ? (lineasRoi.rois_tejido as Array<ROICircle | ROIPolygon>)
                : ([lineasRoi.rois.find(r => r.nombre === 'TEJIDO')].filter(Boolean) as Array<ROICircle | ROIPolygon>)}
              tipoTejido={lineasRoi.tipo_tejido}
              refFilename={config.images[0]?.filename ?? ''}
              onConfirm={confirmarLineas}
              onCancelar={() => {setPreguntaLineas(lineasRoi);setLineasRoi(null);}}
            />
          ) : (
            <>
              {/* Advertencia del espacio (crudo/alineado) — el modo Mapa T2 muestra
                  el suyo (con datos del backend) dentro del panel. */}
              <AlignSpaceBanner usarAlineadas={config.usarAlineadas} className="mb-3" />
              <TriComponentROICanvas study={config}
                runsControl={config.tipoTejido==='cortical' ? count=><RoiRuns count={count} value={priors.engine}
                  change={engine=>setPriors(prev=>({...prev,engine,modo_bandas_t2:'libre'}))}/> : undefined}
                // Cambiar el prior cambia CUÁNTAS ROIs se piden, y el canvas
                // deriva "cuál toca ahora" de rois.length. Sin remontar, unas
                // ROIs ya dibujadas quedarían emparejadas con otros nombres:
                // dibujar TEJIDO+MÉDULA y luego pasar a modo fijo daría por
                // completo un par TEJIDO+MÉDULA sin RUIDO. La key lo resetea.
                key={`roi-${config.tipoTejido}-${config.date}-${config.folder}-${config.algorithm}-${config.usarAlineadas}-${origenT2bm==='roi_medula'||!!priors.engine}`}
                imageUrl={canvasImageUrl}
                imageWidth={config.dimensions.width}
                imageHeight={config.dimensions.height}
                imageFilename={config.images[0]?.filename ?? ''}
                tipoTejido={config.tipoTejido}
                onSubmit={handleCanvasSubmit}
                onValidate={handleROIValidate}
                // Multi-sección: sólo en el flujo clásico cortical (el modo
                // Mapa T2 define el TEJIDO por píxeles de una sola recon).
                permitirSecciones={config.tipoTejido === 'cortical' && tejidoMode === 'roi'}
                roiOrderOverride={
                  // En cortical el orden depende del prior elegido; en el resto
                  // de tejidos no hay tricomponente y manda el orden por defecto.
                  config.tipoTejido === 'cortical'
                    ? (!!priors.engine || origenT2bm === 'roi_medula'
                        ? (['TEJIDO', 'MEDULA', 'RUIDO'] as ROINombre[])
                        : (['TEJIDO', 'RUIDO'] as ROINombre[]))
                    : undefined
                }
              />
            </>
          )}
          {launchError && (
            <p className="mt-3 text-sm text-red-500">{launchError}</p>
          )}
        </Card>
      )}

      {/* ── Paso 4: Procesando ── */}
      {step === 3 && (
        <Card extra="p-6">
          <h2 className="font-semibold text-gray-700 dark:text-gray-200 mb-4">
            {uiText("Paso 4 · Procesando…")}
          </h2>

          {batchId ? (
            /* Lote: una fila por hijo (recon × sección), en el orden pedido */
            <div className="flex flex-col gap-3 max-w-xl">
              <p className="text-sm text-gray-500">
                {batchJob?.jobs.length ?? '…'} {uiText("análisis en secuencia — lote")} <span className="font-mono text-xs">{batchId}</span>
              </p>
              <div className="flex flex-col gap-1.5">
                {(batchJob?.jobs ?? []).map((j) => (
                  <div key={`${j.algorithm}-${j.roi_indice ?? 0}-${j.analysis_id}`}
                       className="flex items-center gap-2 rounded-lg border border-gray-200 px-3 py-1.5 text-sm dark:border-navy-600">
                    <span className="w-24 font-semibold text-gray-700 dark:text-gray-200">{j.algorithm.toUpperCase()}</span>
                    {j.etiqueta && <span className="text-xs text-gray-500 dark:text-gray-400">{j.etiqueta}</span>}
                    <span className="ml-auto text-xs font-medium">
                      {j.status === 'PENDING'   && <span className="text-gray-400">{uiText("en cola")}</span>}
                      {j.status === 'RUNNING'   && <span className="animate-pulse text-brand-500">{uiText("⟳ ajustando…")}</span>}
                      {j.status === 'COMPLETED' && <span className="text-green-600">{uiText("✓ completado")}</span>}
                      {j.status === 'FAILED'    && <span className="text-red-500" >{uiText("✗ falló ·")} {uiText(j.error)}</span>}
                    </span>
                  </div>
                ))}
              </div>
              <p className="text-xs text-gray-400">{uiText(batchJob?.message)}</p>
              {launchError && (
                <div className="rounded-xl bg-red-50 dark:bg-red-900/20 border border-red-200 p-3 text-sm text-red-600">
                  {launchError}
                  <button onClick={() => setStep(2)} className="ml-2 underline text-xs">{uiText("Reintentar")}</button>
                </div>
              )}
            </div>
          ) : (
            <div className="flex flex-col gap-4 max-w-lg">
              <ProgressBar value={progress} />
              <p className="text-sm text-gray-500 animate-pulse">{statusMsg}</p>
              {analysisId && (
                <p className="text-xs text-gray-400 font-mono">ID: {analysisId}</p>
              )}
              {launchError && (
                <div className="rounded-xl bg-red-50 dark:bg-red-900/20 border border-red-200 p-3 text-sm text-red-600">
                  {launchError}
                  <button onClick={() => setStep(2)} className="ml-2 underline text-xs">{uiText("Reintentar")}</button>
                </div>
              )}
            </div>
          )}
        </Card>
      )}

      {/* ── Paso 5: Resultados ── */}
      {step === 4 && batchJob && batchJob.jobs.length > 0 && (
        <Card extra="p-5">
          <div className="mb-4 flex items-start justify-between gap-3">
            <div>
              <h2 className="font-semibold text-gray-700 dark:text-gray-200">
                {uiText("Paso 5 · Resultados T2* · lote (")}{uiText(batchJob.status)})
              </h2>
              <p className="text-xs text-gray-400 mt-0.5">
                {config?.folder} · {config?.algorithms.map(a => a.toUpperCase()).join(' + ')} · {config?.tipoTejido}
                {' '}· {batchJob.jobs.filter(j => j.status === 'COMPLETED').length}/{batchJob.jobs.length} {uiText("completados")}
              </p>
            </div>
          </div>

          {/* Tabs por (recon × sección) — sólo los completados tienen tab */}
          <div className="mb-4 flex flex-wrap gap-1.5">
            {batchJob.jobs.filter(j => j.status === 'COMPLETED' && childJobs[`${j.algorithm}#${j.roi_indice ?? 0}`]).map(j => {
              const key = `${j.algorithm}#${j.roi_indice ?? 0}`;
              const activo = activeTab === key;
              return (
                <button
                  key={key}
                  onClick={() => setActiveTab(key)}
                  className={[
                    'rounded-lg px-3 py-1.5 text-sm font-semibold transition-colors',
                    activo
                      ? 'bg-brand-500 text-white'
                      : 'bg-gray-100 text-gray-600 hover:bg-gray-200 dark:bg-navy-700 dark:text-gray-300',
                  ].join(' ')}
                >
                  {j.algorithm.toUpperCase()}{j.etiqueta ? ` · ${j.etiqueta}` : ''}
                </button>
              );
            })}
          </div>

          {/* Avisos de los hijos que no llegaron — a la vista, no al olvido */}
          {batchJob.jobs.some(j => j.status === 'FAILED') && (
            <div className="mb-4 rounded-xl bg-yellow-50 dark:bg-yellow-900/20 border border-yellow-200 p-3 text-sm text-yellow-800 dark:text-yellow-300">
              <p className="font-semibold">{uiText("⚠ Secciones/recons que no corrieron:")}</p>
              {batchJob.jobs.filter(j => j.status === 'FAILED').map(j => (
                <div key={`${j.algorithm}-f-${j.roi_indice ?? 0}`}
                     className="mt-1 flex flex-wrap items-center gap-2 text-xs">
                  <span>
                    {j.algorithm.toUpperCase()}{j.etiqueta ? ` · ${j.etiqueta}` : ''}: {uiText(j.error) ?? uiText("falló")}
                  </span>
                  <button
                    onClick={() => reintentarHijo(j)}
                    disabled={!lastSubmit}
                    title={lastSubmit
                      ? uiText("Relanza este (recon, sección) como análisis single con las mismas ROIs")
                      : uiText("Sin payload original en memoria — relanza a mano")}
                    className="rounded border border-yellow-400 bg-white/60 px-2 py-0.5 font-semibold text-yellow-800 hover:bg-yellow-100 disabled:opacity-40 dark:bg-transparent dark:text-yellow-200"
                  >
                    {uiText("↻ Reintentar")} {j.algorithm.toUpperCase()}{j.etiqueta ? ` · ${j.etiqueta}` : ''}
                  </button>
                </div>
              ))}
              <p className="mt-1 text-xs opacity-80">
                {uiText("El reintento queda como análisis nuevo (fuera del lote): reinsertarlo reescribiría la historia.")}
              </p>
            </div>
          )}

          {(() => {
            const hijo: BatchChildStatus | undefined =
              batchJob.jobs.find(j => `${j.algorithm}#${j.roi_indice ?? 0}` === activeTab);
            const job = activeTab ? childJobs[activeTab] : undefined;
            if (!job || !job.results) return null;
            return (
              <>
                <T2StarResultsPanel
                  results={job.results}
                  plotData={job.plot_data}
                  previewRoiUrl={job.preview_roi_url
                    ? TricomponentService.getPreviewRoiUrl(job.analysis_id)
                    : null}
                  parseObjectId={job.parse_object_id}
                  analysisId={job.analysis_id}
                />
                <div className="mt-3 flex justify-end">
                  <button
                    onClick={() => window.open(`/admin/reporte-t2/${job.analysis_id}`, '_blank', 'noopener')}
                    className="flex items-center gap-1.5 rounded-lg border border-brand-300 px-3 py-1.5 text-xs font-semibold text-brand-600 hover:bg-brand-50 dark:border-brand-800 dark:hover:bg-brand-900/20"
                  >
                    <MdPrint className="h-4 w-4" /> {uiText("Imprimir reporte (")}{hijo?.algorithm.toUpperCase()}{hijo?.etiqueta ? ` · ${hijo.etiqueta}` : ''})
                  </button>
                </div>
              </>
            );
          })()}
        </Card>
      )}

      {step === 4 && !batchJob && analysisJob?.results && (
        <Card extra="p-5">
          <div className="mb-4 flex items-start justify-between gap-3">
            <div>
              <h2 className="font-semibold text-gray-700 dark:text-gray-200">
                {uiText("Paso 5 · Resultados T2*")}
              </h2>
              <p className="text-xs text-gray-400 mt-0.5">
                {config?.folder} · {config?.algorithm.toUpperCase()} · {config?.tipoTejido}
              </p>
            </div>
            <button
              onClick={() => window.open(`/admin/reporte-t2/${analysisJob.analysis_id}`, '_blank', 'noopener')}
              title="Abrir reporte imprimible (PDF)"
              className="flex shrink-0 items-center gap-1.5 rounded-lg border border-brand-300 px-3 py-1.5 text-xs font-semibold text-brand-600 hover:bg-brand-50 dark:border-brand-800 dark:hover:bg-brand-900/20 transition-colors"
            >
              <MdPrint className="h-4 w-4" /> {uiText("Imprimir reporte")}
            </button>
          </div>
          <T2StarResultsPanel
            results={analysisJob.results}
            plotData={analysisJob.plot_data}
            previewRoiUrl={analysisJob.preview_roi_url
              ? TricomponentService.getPreviewRoiUrl(analysisJob.analysis_id)
              : null}
            parseObjectId={analysisJob.parse_object_id}
            analysisId={analysisJob.analysis_id}
          />

          {/* Pre-análisis con LLM local (ver context-llm-analisis-t2.md) */}
          <div className="mt-6">
            <TricomponentLLMAnalysisCard
              analysisId={analysisJob.analysis_id}
              results={analysisJob.results}
              plotData={analysisJob.plot_data}
              tipoTejido={config?.tipoTejido ?? 'cortical'}
              pacienteId={config ? extractPacienteId(config.folder) : undefined}
              fecha={config?.date}
              hora={config ? extractHora(config.folder) : undefined}
              algoritmo={config?.algorithm}
              modoTejido={tejidoSeleccion?.modo}
              seleccionPercentil={tejidoSeleccion?.percentil}
              seleccionNPixeles={tejidoSeleccion?.nPixeles}
              seleccionUmbralT2Us={tejidoSeleccion?.umbralT2Us}
              usarAlineadas={config?.usarAlineadas}
            />
          </div>
        </Card>
      )}

      {/* ── Historial ── */}
      <Card extra="p-5">
        <AnalysisHistoryPanel />
        <PairedHistory />
      </Card>

      {/* ── Datos ROI por TE ── */}
      <Card extra="p-5">
        <div className="mb-4">
          <h2 className="font-semibold text-gray-700 dark:text-gray-200 text-base">
            {uiText("Datos ROI por TE")}
          </h2>
          <p className="text-xs text-gray-400 mt-0.5">
            {uiText("Tabla completa con señal, ruido, SNR y médula por cada imagen. Filtrable por análisis o paciente.")}
          </p>
        </div>
        <ROIDataTable
          fixedAnalysisId={
            step === 4 && analysisJob?.analysis_id ? analysisJob.analysis_id : undefined
          }
        />
      </Card>
    </div>
  );
}
