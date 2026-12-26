'use client';

import { useUiText } from 'components/Language';
import { useEffect, useRef, useState } from 'react';
import { MdCheckCircle, MdClose, MdRefresh, MdSearch } from 'react-icons/md';

import SeriesGalleryViewer from 'components/admin/tricomponent/SeriesGalleryViewer';
import { TricomponentService } from 'services/tricomponent.service';
import type {
  AlignJobResponse,
  AlignMetrics,
  ImageDimensions,
  ImageInfo,
  ReconstructionInfo,
  TipoTejido,
} from 'types/tricomponent.types';

// ── Tipos de selección ────────────────────────────────────────────────────────

export interface ReconstructionConfig {
  date: string;
  folder: string;
  /** Recon de REFERENCIA (la primera marcada): sobre ella se dibuja la ROI. */
  algorithm: string;
  /** Todas las marcadas, en orden de ejecución (la primera es `algorithm`). */
  algorithms: string[];
  imageType: string;
  tipoTejido: TipoTejido;
  usarAlineadas: boolean;
  /** Sitio anatómico del análisis (M7-A): '' = usar el del registro. */
  sitioAnatomico: string;
  images: ImageInfo[];
  dimensions: ImageDimensions;
  alignMetrics: AlignMetrics | null;
}

interface Props {
  onConfirm: (config: ReconstructionConfig) => void;
}

// ── Constantes ────────────────────────────────────────────────────────────────

const ALGO_LABELS: Record<string, string> = { cs: 'CS', rss: 'RSS', sense: 'SENSE' };
const TEJIDOS: { value: TipoTejido; label: string }[] = [
  { value: 'cortical', label: 'Hueso Cortical' },
  { value: 'medula',   label: 'Médula Ósea'   },
  { value: 'tejido',   label: 'Tejido Blando' },
  { value: 'grasa',    label: 'Grasa'         },
];
/** Sitios frecuentes del vocabulario del registro + libre (M7-A). */
const SITIOS_FRECUENTES = ['tibia', 'peroné'];

/** Normaliza para búsqueda libre: minúsculas + sin acentos. */
const normalizar = (s: string) =>
  s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');

/** Estado de alineación POR recon marcada. */
interface AlignState {
  jobId: string | null;
  status: 'idle' | 'aligning' | 'COMPLETED' | 'FAILED';
  metrics: AlignMetrics | null;
  error?: string;
}

// ── Componente ────────────────────────────────────────────────────────────────

export default function ReconstructionSelector({ onConfirm }: Props) {
  const uiText = useUiText();
  const [reconstructions, setReconstructions] = useState<ReconstructionInfo[]>([]);
  const [loadingList, setLoadingList]   = useState(true);
  const [listError, setListError]       = useState<string | null>(null);
  /** Búsqueda libre sobre carpeta / id de paciente / fecha (el folder lleva
   * el código del sujeto TIBIA-…: es lo que se busca a mano hoy). */
  const [busqueda, setBusqueda]         = useState('');

  const [selected, setSelected]         = useState<ReconstructionInfo | null>(null);
  // Multi-select ORDENADO: la primera marcada es la referencia. Min. 1.
  const [algorithms, setAlgorithms]     = useState<string[]>([]);
  const [imageType]                     = useState('magnitude');
  const [tipoTejido, setTipoTejido]     = useState<TipoTejido>('cortical');
  const [sitioAnatomico, setSitioAnatomico] = useState('');

  const [loadingImages, setLoadingImages] = useState(false);
  const [images, setImages]               = useState<ImageInfo[]>([]);
  const [dimensions, setDimensions]       = useState<ImageDimensions | null>(null);
  /** Dimensiones por recon marcada — deben COINCIDIR con la referencia. */
  const [dimsPorAlgo, setDimsPorAlgo]     = useState<Record<string, ImageDimensions | null>>({});
  const [imgError, setImgError]           = useState<string | null>(null);

  const [aligning, setAligning]           = useState(false);
  const [alignPorAlgo, setAlignPorAlgo]   = useState<Record<string, AlignState>>({});
  const [usarAlineadas, setUsarAlineadas] = useState(false);

  const referencia = algorithms[0] ?? null;

  // Cargar lista de reconstrucciones
  useEffect(() => {
    TricomponentService.listPatients()
      .then(r => setReconstructions(r.reconstructions))
      .catch(e => setListError(e.message))
      .finally(() => setLoadingList(false));
  }, []);

  // Cargar imágenes de la REFERENCIA (galería + canvas van sobre ella)
  useEffect(() => {
    if (!selected || !referencia) return;
    setLoadingImages(true);
    setImgError(null);
    setImages([]);
    setDimensions(null);
    Promise.all([
      TricomponentService.listImages(selected.date, selected.folder, referencia, imageType),
      TricomponentService.getImageDimensions(selected.date, selected.folder, referencia, imageType),
    ])
      .then(([list, dims]) => { setImages(list.images); setDimensions(dims); })
      .catch(e => setImgError(e.message))
      .finally(() => setLoadingImages(false));
  }, [selected, referencia, imageType]);

  // Dimensiones de TODAS las marcadas (la ROI se replica: deben coincidir)
  useEffect(() => {
    if (!selected || algorithms.length === 0) { setDimsPorAlgo({}); return; }
    let vivo = true;
    Promise.all(
      algorithms.map(async a => {
        const d = await TricomponentService.getImageDimensions(
          selected.date, selected.folder, a, imageType);
        return [a, d] as const;
      }),
    ).then(pares => { if (vivo) setDimsPorAlgo(Object.fromEntries(pares)); })
     .catch(() => { if (vivo) setDimsPorAlgo({}); });
    return () => { vivo = false; };
  }, [selected, algorithms, imageType]);

  /** true si alguna marcada difiere de la referencia en dimensions. */
  const dimsInconsistentes = algorithms.length > 1 && dimensions !== null &&
    algorithms.some(a => {
      const d = dimsPorAlgo[a];
      return !d || d.width !== dimensions.width || d.height !== dimensions.height;
    });

  // Polling de alineación — un interval que barre los jobs pendientes por recon
  const hayPendientes = Object.values(alignPorAlgo).some(s => s.status === 'aligning');
  useEffect(() => {
    if (!hayPendientes) return;
    const activeGeneration=generation.current;
    const interval = setInterval(async () => {
      for (const [algo, state] of Object.entries(alignPorAlgo)) {
        if (state.status !== 'aligning' || !state.jobId) continue;
        try {
          const job: AlignJobResponse = await TricomponentService.getAlignmentJob(state.jobId);
          if(activeGeneration!==generation.current) return;
          if (job.status === 'COMPLETED' || job.status === 'FAILED') {
            setAlignPorAlgo(prev => ({
              ...prev,
              [algo]: job.status === 'COMPLETED'
                ? { jobId: state.jobId, status: 'COMPLETED', metrics: job.metrics }
                : { jobId: state.jobId, status: 'FAILED', metrics: null,
                    error: job.error ?? 'Falló la alineación' },
            }));
          }
        } catch {
          if(activeGeneration!==generation.current)return;
          setAlignPorAlgo(prev => ({ ...prev, [algo]: { ...prev[algo], status: 'FAILED', error: 'Consulta de job falló' } }));
        }
      }
    }, 3000);
    return () => clearInterval(interval);
  }, [hayPendientes, alignPorAlgo]);

  // Cuando ya no queda nada pendiente, soltar el flag global
  useEffect(() => {
    if (!hayPendientes) setAligning(false);
  }, [hayPendientes]);

  const toggleAlgorithm = (name: string) => {
    setAlgorithms(prev => {
      if (prev.includes(name)) {
        // No quitar la última — siempre hay una recon de referencia
        return prev.length > 1 ? prev.filter(a => a !== name) : prev;
      }
      return [...prev, name];   // el orden de marcado = orden de ejecución
    });
    setUsarAlineadas(false);
    setAlignPorAlgo(prev => (Object.keys(prev).length ? {} : prev));
  };

  /**
   * Alinear marcadas: POST /align SIN force por recon. El backend no
   * recalcula lo ya alineado (retorna COMPLETED al instante con las métricas
   * previas) — sólo las faltantes corren de verdad.
   */
  const generation = useRef(0);
  const handleAlign = async () => {
    if (!selected || !algorithms.length) return;
    const current=++generation.current;
    setAligning(true);
    setAlignPorAlgo(Object.fromEntries(algorithms.map(a => [a, {
      jobId: null, status: 'aligning', metrics: null } as AlignState])));
    await Promise.all(algorithms.map(async algo=>{
      try {
        const launch=await TricomponentService.launchAlignment({
          date:selected.date,folder:selected.folder,algorithm:algo,image_type:imageType,
        });
        const job=await TricomponentService.getAlignmentJob(launch.job_id);
        if(current!==generation.current)return;
        const state:AlignState={jobId:launch.job_id,metrics:job.metrics,
          status:job.status==='COMPLETED'||job.status==='FAILED'?job.status:'aligning',
          error:job.error??undefined};
        setAlignPorAlgo(prev=>({...prev,[algo]:state}));
      } catch {
        if(current===generation.current)setAlignPorAlgo(prev=>({...prev,[algo]:{
          status:'FAILED',jobId:null,metrics:null,error:'No se pudo verificar la alineación'}}));
      }
    }));
  };
  useEffect(()=>{
    const timer=setTimeout(()=>{if(selected&&algorithms.length&&imageType==='magnitude')void handleAlign();},300);
    return ()=>{clearTimeout(timer);generation.current++;};
  },[selected,algorithms,imageType]);

  const alineadasCompletas = algorithms.length > 0 &&
    algorithms.every(a => alignPorAlgo[a]?.status === 'COMPLETED');
  const algunaAlineada = algorithms.some(a => alignPorAlgo[a]?.status === 'COMPLETED');

  const spacePreference=JSON.stringify(['roi-aligned',selected?.date,selected?.folder,referencia,imageType]);
  useEffect(()=>{
    try{setUsarAlineadas(alineadasCompletas && localStorage.getItem(spacePreference)==='true');}
    catch{setUsarAlineadas(false);}
  },[alineadasCompletas,spacePreference]);

  const handleConfirm = () => {
    if (!selected || !dimensions || !referencia || images.length === 0) return;
    try{localStorage.setItem(spacePreference,String(usarAlineadas));}catch{ /* private browsing */ }
    onConfirm({
      date: selected.date, folder: selected.folder,
      algorithm: referencia, algorithms: [...algorithms],
      imageType, tipoTejido, usarAlineadas, sitioAnatomico,
      images, dimensions,
      alignMetrics: alignPorAlgo[referencia]?.metrics ?? null,
    });
  };

  const firstImage = images[0];
  const previewUrl = firstImage && selected && referencia
    ? TricomponentService.getImageUrl(selected.date, selected.folder, referencia, imageType, firstImage.filename)
    : null;

  const q = normalizar(busqueda.trim());
  const reconsFiltradas = q
    ? reconstructions.filter(r =>
        normalizar(`${r.folder} ${r.patient_id ?? ''} ${r.date}`).includes(q))
    : reconstructions;

  if (loadingList) return <p className="text-gray-500 text-sm animate-pulse">{uiText("Cargando reconstrucciones…")}</p>;
  if (listError)   return <p className="text-red-500 text-sm">{listError}</p>;

  return (
    <div className="flex flex-col gap-6">

      {/* ── Paso 1: Selección de reconstrucción ── */}
      <div>
        <h3 className="font-semibold text-gray-700 dark:text-gray-200 mb-2 text-sm uppercase tracking-wide">
          {uiText("1 · Selecciona una reconstrucción")}
        </h3>

        {/* Búsqueda libre: carpeta (código sujeto TIBIA-…), id de paciente o fecha */}
        <div className="flex items-center gap-2 mb-2">
          <div className="relative flex-1">
            <MdSearch className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
            <input
              type="text"
              value={busqueda}
              onChange={e => setBusqueda(e.target.value)}
              placeholder={uiText("Buscar por sujeto, código (TIBIA-…) o fecha…")}
              className="w-full rounded-lg border border-gray-300 bg-white pl-9 pr-8 py-2 text-sm dark:border-navy-600 dark:bg-navy-800 dark:text-gray-200 focus:border-brand-400 outline-none"
            />
            {busqueda && (
              <button
                onClick={() => setBusqueda('')}
                title={uiText("Limpiar búsqueda")}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-200"
              >
                <MdClose className="h-4 w-4" />
              </button>
            )}
          </div>
          {q && (
            <span className="text-xs text-gray-400 whitespace-nowrap">
              {reconsFiltradas.length} {uiText("de")} {reconstructions.length}
            </span>
          )}
        </div>

        <div className="flex flex-col gap-2 max-h-56 overflow-y-auto pr-1">
          {reconstructions.length === 0 && (
            <p className="text-gray-400 text-sm">{uiText("No hay reconstrucciones disponibles.")}</p>
          )}
          {reconstructions.length > 0 && reconsFiltradas.length === 0 && (
            <p className="text-gray-400 text-sm">
              {uiText("Sin resultados para «")}{busqueda.trim()}».
            </p>
          )}
          {reconsFiltradas.map(r => (
            <button
              key={`${r.date}-${r.folder}`}
              onClick={() => {
                setSelected(r);
                setAlignPorAlgo({});
                setUsarAlineadas(false);
                // Preseleccionar el primer algoritmo con imágenes
                const primero = r.algorithms.find(a => a.image_count > 0);
                setAlgorithms(primero ? [primero.name] : []);
              }}
              className={[
                'flex items-center justify-between rounded-xl border px-4 py-3 text-left text-sm transition-colors',
                selected?.folder === r.folder && selected?.date === r.date
                  ? 'border-brand-500 bg-brand-50 dark:bg-brand-900/20'
                  : 'border-gray-200 hover:border-brand-300 dark:border-navy-600',
              ].join(' ')}
            >
              <div>
                <p className="font-medium text-gray-800 dark:text-white">{r.folder}</p>
                <p className="text-xs text-gray-400">{r.date} · {r.algorithms.map(a => a.name).join(', ').toUpperCase()}</p>
              </div>
              {selected?.folder === r.folder && selected?.date === r.date && (
                <MdCheckCircle className="text-brand-500 h-5 w-5 shrink-0" />
              )}
            </button>
          ))}
        </div>
      </div>

      {/* ── Paso 2: Opciones ── */}
      {selected && (
        <div className="flex flex-col gap-4 border-t pt-4 dark:border-navy-700">
          <h3 className="font-semibold text-gray-700 dark:text-gray-200 text-sm uppercase tracking-wide">
            {uiText("2 · Opciones")}
          </h3>

          {/* Algoritmos — multi-select; la primera marcada es la REFERENCIA */}
          <div>
            <label className="text-xs text-gray-500 dark:text-gray-400 mb-1.5 block">
              {uiText("Algoritmo — marca 1–3 (la primera marcada es la")} <b>{uiText("referencia")}</b> {uiText("sobre la que se dibuja la ROI)")}
            </label>
            <div className="flex gap-2">
              {selected.algorithms.map(a => {
                const marcado = algorithms.includes(a.name);
                const esRef = marcado && algorithms[0] === a.name;
                const sinImagenes = a.image_count === 0;
                const align = alignPorAlgo[a.name];
                return (
                  <button
                    key={a.name}
                    onClick={() => toggleAlgorithm(a.name)}
                    disabled={sinImagenes}
                    title={sinImagenes ? uiText("Sin imágenes en esta carpeta") : undefined}
                    className={[
                      'flex flex-col items-start rounded-lg px-4 py-1.5 text-sm font-medium transition-colors',
                      marcado
                        ? 'bg-brand-500 text-white'
                        : 'bg-gray-100 text-gray-600 hover:bg-gray-200 dark:bg-navy-700 dark:text-gray-300',
                      sinImagenes ? 'opacity-40 cursor-not-allowed' : '',
                    ].join(' ')}
                  >
                    <span className="flex items-center gap-1.5">
                      {marcado && <span className="text-xs">✓</span>}
                      {uiText(ALGO_LABELS[a.name]) ?? a.name.toUpperCase()}
                      <span className="text-xs opacity-70">({a.image_count})</span>
                      {esRef && <span className="rounded bg-white/25 px-1 text-[10px] font-bold uppercase">ref</span>}
                    </span>
                    {/* Estado de alineación propio de esta recon */}
                    {align?.status === 'aligning' && (
                      <span className="text-[10px] animate-pulse">{uiText("⟳ alineando…")}</span>
                    )}
                    {align?.status === 'COMPLETED' && align.metrics && (
                      <span className="text-[10px]">✓ {align.metrics.desplazamiento_promedio.toFixed(1)} px</span>
                    )}
                    {align?.status === 'FAILED' && (
                      <span className="text-[10px] text-red-200">{uiText("✗ falló")}</span>
                    )}
                  </button>
                );
              })}
            </div>
            {algorithms.length > 1 && (
              <p className="mt-1 text-xs text-gray-400">
                {uiText("Lote: el mismo análisis en")} {algorithms.length} recons
                {algunaAlineada && !alineadasCompletas && uiText(" — las no alineadas correrán con crudas (queda registrado)")}
              </p>
            )}
          </div>

          {/* Tipo de tejido + sitio anatómico del análisis */}
          <div className="flex flex-wrap gap-4">
            <div>
              <label className="text-xs text-gray-500 dark:text-gray-400 mb-1.5 block">{uiText("Tipo de tejido")}</label>
              <div className="flex flex-wrap gap-2">
                {TEJIDOS.map(t => (
                  <button
                    key={t.value}
                    onClick={() => setTipoTejido(t.value)}
                    className={`rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                      tipoTejido === t.value
                        ? 'bg-indigo-500 text-white'
                        : 'bg-gray-100 text-gray-600 hover:bg-gray-200 dark:bg-navy-700 dark:text-gray-300'
                    }`}
                  >
                    {uiText(t.label)}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <label className="text-xs text-gray-500 dark:text-gray-400 mb-1.5 block">
                {uiText("Sitio anatómico del análisis")}
              </label>
              <div className="flex items-center gap-2">
                <select
                  value={SITIOS_FRECUENTES.includes(sitioAnatomico) || sitioAnatomico === '' ? sitioAnatomico : 'otro'}
                  onChange={e => setSitioAnatomico(e.target.value === 'otro' ? ' ' : e.target.value)}
                  className="rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-sm dark:border-navy-600 dark:bg-navy-800 dark:text-gray-200"
                >
                  <option value="">{uiText("— usar el del registro —")}</option>
                  {SITIOS_FRECUENTES.map(s => <option key={s} value={s}>{s}</option>)}
                  <option value="otro">{uiText("otro…")}</option>
                </select>
                {!SITIOS_FRECUENTES.includes(sitioAnatomico) && sitioAnatomico !== '' && (
                  <input
                    type="text"
                    value={sitioAnatomico.trim()}
                    onChange={e => setSitioAnatomico(e.target.value)}
                    placeholder={uiText("escribir sitio…")}
                    className="w-32 rounded-lg border border-gray-300 bg-white px-2 py-1.5 text-sm dark:border-navy-600 dark:bg-navy-800 dark:text-gray-200"
                  />
                )}
              </div>
              <p className="mt-1 text-[11px] text-gray-400">
                {uiText("Sobre qué hueso cayó el análisis. El vacío hereda el sitio del registro del paciente; una sección puede declarar el suyo más adelante y pisa este.")}
              </p>
            </div>
          </div>

          {/* Alineación + miniatura */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="flex flex-col gap-2">
              <label className="text-xs text-gray-500 dark:text-gray-400">{uiText("Alineación ECC (por recon)")}</label>
              <button
                onClick={handleAlign}
                disabled={aligning || algorithms.length === 0}
                className="flex items-center gap-2 rounded-lg border border-gray-300 px-3 py-2 text-sm hover:border-brand-400 disabled:opacity-60 dark:border-navy-600"
              >
                {aligning ? <span className="animate-spin">⟳</span> : <MdRefresh className="h-4 w-4" />}
                {aligning ? uiText("Comprobando alineación…") : uiText("Verificar alineación")}
              </button>
              <p className="text-[11px] text-gray-400">
                {uiText("Reutiliza las series completas y repara las que tengan ecos ausentes.")}
              </p>

              {alineadasCompletas && alignPorAlgo[referencia!]?.metrics && (
                <div className="rounded-lg bg-green-50 dark:bg-green-900/20 border border-green-200 p-2 text-xs text-green-800 dark:text-green-300">
                  <p className="font-semibold">
                    {uiText("✓ Alineadas (")}{alignPorAlgo[referencia!].metrics!.n_imagenes} imgs · desp. {alignPorAlgo[referencia!].metrics!.desplazamiento_promedio.toFixed(2)} px)
                  </p>
                  <label className="mt-1 flex items-center gap-1.5 cursor-pointer">
                    <input type="checkbox" checked={usarAlineadas} onChange={e => setUsarAlineadas(e.target.checked)} />
                    {uiText("Usar imágenes alineadas")}
                  </label>
                </div>
              )}
              {algunaAlineada && !alineadasCompletas && (
                <p className="text-xs text-yellow-600 dark:text-yellow-400">
                  {uiText("⚠ Algunas marcadas no están alineadas.")}
                </p>
              )}
              {Object.entries(alignPorAlgo).map(([algo, s]) => s.status === 'FAILED' && (
                <p key={algo} className="text-xs text-red-500">{uiText(ALGO_LABELS[algo]) ?? algo.toUpperCase()}: {uiText(s.error)}</p>
              ))}
            </div>

            {previewUrl && (
              <div className="flex flex-col gap-1">
                <label className="text-xs text-gray-500 dark:text-gray-400">{uiText("Vista previa · serie completa (")}{uiText(ALGO_LABELS[referencia!]) ?? referencia?.toUpperCase()})</label>
                {loadingImages
                  ? <div className="h-64 rounded-lg bg-gray-100 dark:bg-navy-700 animate-pulse" />
                  : (
                    <SeriesGalleryViewer
                      images={images}
                      urlFor={fn => TricomponentService.getImageUrl(selected!.date, selected!.folder, referencia!, imageType, fn)}
                    />
                  )
                }
                {dimensions && (
                  <p className="text-xs text-gray-400">{dimensions.width}×{dimensions.height} px · {dimensions.count} {uiText("imágenes")}</p>
                )}
              </div>
            )}
          </div>

          {imgError && <p className="text-xs text-red-500">{imgError}</p>}
          {dimsInconsistentes && (
            <p className="rounded-lg bg-red-50 dark:bg-red-900/20 border border-red-200 p-2 text-xs text-red-600 dark:text-red-300">
              {uiText("⚠ Las recons marcadas NO comparten dimensiones — el lote exige la misma grilla (la ROI se replica tal cual). Verifica la carpeta de resultados.")}
            </p>
          )}

          <button
            onClick={handleConfirm}
            disabled={!dimensions || images.length === 0 || dimsInconsistentes || aligning || (usarAlineadas&&!alineadasCompletas)}
            className="self-start rounded-xl bg-brand-500 px-6 py-2 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-40"
          >
            {uiText("Continuar → Seleccionar ROI")}
          </button>
        </div>
      )}
    </div>
  );
}
