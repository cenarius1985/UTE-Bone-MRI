'use client';

import { currentRegion, useUiText } from 'components/Language';
import type { JSX } from 'react';
import { useState, useEffect, useCallback } from 'react';
import Card from 'components/card';
import { MdWaves, MdCheckCircle, MdError, MdAccessTime, MdDownload, MdRefresh, MdPlayArrow, MdInfo, MdFolder, MdFolderOpen, MdWarning, MdMenuBook, MdExpandMore, MdExpandLess } from 'react-icons/md';
import { ReconstruccionRadialService } from 'services/reconstruccion-radial.service';
import type {
  DataFile,
  InputFolder,
  JobDetail,
  ParamCampo,
  ReconstructionDetail,
  ReconstructionMetadata,
  ReconstructionSummary,
} from 'types/reconstruction.types';
import ParametrosReconstruccionPanel from 'components/admin/reconstruccion-radial/parametrosReconstruccionPanel';

// ── Constantes ────────────────────────────────────────────────────────────────

const JOINT = ['control', 'm1', 'm2', 'm3', 'm4', 'w4d', 'uniform', 'weighted', 'fisher'] as const;
const ALGORITHMS = [...JOINT, 'cs', 'sense', 'rss', 'fft', 'mrireco', 'epi_full', 'epi_pocs'] as const;
type Algorithm = typeof ALGORITHMS[number];

const ALGO_LABELS: Record<Algorithm, string> = {
  control: 'Control sin registro',
  m1: 'M1 · Directa',
  m2: 'M2 · Toeplitz',
  m3: 'M3 · Uniforme directa (4)',
  m4: 'M4 · Ponderada Toeplitz (4)',
  w4d: 'W4D · Ponderada directa (4)',
  uniform: 'Uniforme · rango editable',
  weighted: 'Ponderada · rango editable',
  fisher: 'Fisher · 12 ecos UTE',
  cs:      'Compressed Sensing (CS)',
  sense:   'SENSE',
  rss:     'Root Sum of Squares (RSS)',
  fft:     'Cartesiana (IFFT + RMS)',
  epi_full: 'EPI · Fourier completo',
  epi_pocs: 'EPI · Fourier parcial (POCS)',
  mrireco: 'MRIReco.jl (Julia · contenedor Koma)',
};

const POLL_MS = 5000;

// ── Helpers de UI ─────────────────────────────────────────────────────────────

function StatusBadge({ status }: { status: string }) {
  const uiText = useUiText();
  const cfg: Record<string, { color: string; icon: JSX.Element; label: string }> = {
    ok:      { color: 'bg-green-100 text-green-700',  icon: <MdCheckCircle />, label: 'API Activa' },
    error:   { color: 'bg-red-100 text-red-700',      icon: <MdError />,       label: 'API Sin Respuesta' },
    loading: { color: 'bg-gray-100 text-gray-500',    icon: <MdAccessTime />,  label: 'Verificando…' },
  };
  const c = cfg[status] ?? cfg.loading;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-medium ${c.color}`}>
      {c.icon} {uiText(c.label)}
    </span>
  );
}

function ProgressBar({ value }: { value: number }) {
  return (
    <div className="w-full rounded-full bg-gray-200 dark:bg-navy-700 h-3 overflow-hidden">
      <div
        className="h-3 rounded-full bg-brand-500 transition-all duration-500"
        style={{ width: `${value}%` }}
      />
    </div>
  );
}

function JobStatusCard({ job }: { job: JobDetail }) {
  const uiText = useUiText();
  const statusCfg: Record<string, { color: string; label: string }> = {
    queued:  { color: 'text-yellow-600', label: 'En cola' },
    running: { color: 'text-blue-600',   label: 'Procesando…' },
    done:    { color: 'text-green-600',  label: 'Completado' },
    error:   { color: 'text-red-600',    label: 'Error' },
  };
  const s = statusCfg[job.status] ?? statusCfg.queued;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <span className={`font-bold text-lg ${s.color}`}>{uiText(s.label)}</span>
        <span className="text-sm text-gray-500">{job.progress}%</span>
      </div>
      <ProgressBar value={job.progress} />
      {job.status === 'running' && (
        <p className="text-sm text-gray-500 animate-pulse">
          {uiText("Ejecutando la reconstrucción…")}
        </p>
      )}
      {job.status === 'done' && (
        <p className="text-sm text-green-600 font-medium">
          {uiText("Algoritmos completados:")} {job.algorithms_completed.join(', ').toUpperCase()}
        </p>
      )}
      {job.status === 'error' && (
        <p className="text-sm text-red-600 bg-red-50 rounded p-2 font-mono">
          {job.error_msg}
        </p>
      )}
      <div className="text-xs text-gray-400 mt-1 space-y-0.5">
        <div>Job ID: <span className="font-mono">{job.job_id}</span></div>
        {job.finished_at && <div>{uiText("Finalizado:")} {new Date(job.finished_at).toLocaleString(currentRegion())}</div>}
      </div>
    </div>
  );
}

// ── Visor de imágenes ─────────────────────────────────────────────────────────

function ImageViewer({
  detail,
  date,
}: {
  detail: ReconstructionDetail;
  date: string;
}) {
  const uiText = useUiText();
  // Algoritmos DISPONIBLES en esta reconstrucción: del árbol de archivos,
  // no de la lista fija — un job cartesiano produce "fft" y un radial
  // cs/sense/rss; el selector se adapta solo a lo que existe.
  const disponibles = Object.keys(detail.files) as Algorithm[];
  const [selectedAlgo, setSelectedAlgo] = useState<Algorithm | null>(null);
  const [selectedSlice, setSelectedSlice] = useState(0);

  const algo: Algorithm =
    selectedAlgo && disponibles.includes(selectedAlgo)
      ? selectedAlgo
      : disponibles[0];
  const files = detail.files[algo];
  const magnitudes = files?.png?.magnitude ?? [];
  const currentFile = magnitudes[selectedSlice];
  const jointInfo = detail.reconstruction?.echoes?.[0]?.info[algo];

  return (
    <div className="flex flex-col gap-4">
      {detail.reconstruction?.echoes?.length && (
        <details className="rounded-lg bg-gray-50 p-3 text-xs dark:bg-navy-700 dark:text-gray-200">
          <summary className="cursor-pointer font-medium">
            {detail.reconstruction.engine} · {detail.reconstruction.echoes[0].device} · {detail.reconstruction.echoes.length} {uiText("ecos")}
          </summary>
          <p className="my-2">{uiText("Factor de magnitud NPY y DICOM ×")}{detail.reconstruction.magnitude_gain[algo]?.toPrecision(6)}</p>
          {jointInfo?.rank && (
            <p className="my-2">
              {uiText("Rango")} {jointInfo.rank} · {jointInfo.solve_seconds?.toFixed(2)} {uiText("s de resolución conjunta. Las iteraciones son el total de la serie y el tiempo por eco es un promedio.")}
              {jointInfo.reduced_rank && jointInfo.projection_error != null && (
                <strong> {uiText("La proyección temporal cambia la señal de entrada en un")} {(100 * jointInfo.projection_error).toFixed(2)} {uiText("% en norma relativa. Verifica el decaimiento frente a M2.")}</strong>
              )}
            </p>
          )}
          <table className="w-full text-left">
            <thead><tr><th>TE (ms)</th><th>{uiText("Iteraciones")}</th><th>{uiText("Tiempo (s)")}</th><th>Ganancia PNG</th></tr></thead>
            <tbody>{detail.reconstruction.echoes.map(e => (
              <tr key={e.filename}><td>{e.te_ms ?? '—'}</td><td>{e.info[algo]?.iterations}</td>
                <td>{e.info[algo]?.seconds.toFixed(3)}</td><td>×{e.png_gain[algo]?.toFixed(2)}</td></tr>
            ))}</tbody>
          </table>
        </details>
      )}
      {/* Selector de algoritmo */}
      <div className="flex gap-2 flex-wrap">
        {disponibles.map((a) => (
          <button
            key={a}
            onClick={() => { setSelectedAlgo(a); setSelectedSlice(0); }}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
              algo === a
                ? 'bg-brand-500 text-white'
                : 'bg-gray-100 text-gray-600 hover:bg-gray-200 dark:bg-navy-700 dark:text-gray-300'
            }`}
          >
            {a.toUpperCase()}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Panel imagen */}
        <div className="lg:col-span-2">
          {currentFile ? (
            <div className="flex flex-col gap-2">
              <img
                src={ReconstruccionRadialService.getImageUrl(
                  date, detail.reconstruction_id, algo, 'magnitude', currentFile
                )}
                alt={uiText("{{0}} magnitud {{1}}", algo, currentFile)}
                className="w-full rounded-xl border border-gray-200 dark:border-navy-600 bg-black"
              />
              <p className="text-xs text-center text-gray-400">
                {uiText(ALGO_LABELS[algo])} {uiText("— Magnitud —")} {currentFile}
              </p>
            </div>
          ) : (
            <div className="flex items-center justify-center h-48 bg-gray-50 dark:bg-navy-700 rounded-xl text-gray-400 text-sm">
              {uiText("Sin imágenes disponibles para")} {algo.toUpperCase()}
            </div>
          )}
        </div>

        {/* Lista de slices */}
        <div className="flex flex-col gap-2 min-w-0">
          <p className="text-sm font-medium text-navy-700 dark:text-white">
            Slices ({magnitudes.length})
          </p>
          <div className="max-h-[32rem] lg:max-h-[40rem] overflow-y-auto flex flex-col gap-1 pr-1">
            {magnitudes.map((f, i) => {
              const isSelected = i === selectedSlice;
              return (
                <button
                  key={f}
                  onClick={() => setSelectedSlice(i)}
                  title={f}
                  className={`text-left text-[11px] leading-snug px-2 py-1.5 rounded-lg transition-colors break-all flex gap-1.5 items-start ${
                    isSelected
                      ? 'bg-brand-500 text-white'
                      : 'bg-gray-50 hover:bg-gray-100 dark:bg-navy-700 dark:text-gray-300 dark:hover:bg-navy-600'
                  }`}
                >
                  <span
                    className={`flex-shrink-0 font-mono font-semibold tabular-nums w-6 text-right ${
                      isSelected ? 'text-white/90' : 'text-brand-500'
                    }`}
                  >
                    {i + 1}.
                  </span>
                  <span className="font-mono min-w-0 flex-1 break-all">
                    {f}
                  </span>
                </button>
              );
            })}
          </div>
          {/* Descargas */}
          <div className="mt-2 flex flex-col gap-1">
            <a
              href={ReconstruccionRadialService.getMetricsUrl(date, detail.reconstruction_id)}
              download
              className="flex items-center gap-1.5 text-xs text-brand-500 hover:underline"
            >
              <MdDownload /> {uiText("Métricas Excel")}
            </a>
            <a
              href={ReconstruccionRadialService.getMetadataUrl(date, detail.reconstruction_id)}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-1.5 text-xs text-brand-500 hover:underline"
            >
              <MdInfo /> metadata.json
            </a>
          </div>
        </div>
      </div>
    </div>
  );
}

// ── Página principal ──────────────────────────────────────────────────────────

export default function ReconstruccionRadialPage() {
  const uiText = useUiText();
  const [apiStatus, setApiStatus] = useState<'loading' | 'ok' | 'error'>('loading');
  const [docsOpen, setDocsOpen] = useState(false);

  // Carpetas de datos
  const [dataDir, setDataDir]         = useState<string>('');
  const [hostDataDir, setHostDataDir]       = useState<string>('');
  const [hostResultsDir, setHostResultsDir] = useState<string>('');
  const [copied, setCopied]                 = useState(false);
  const [copiedRecon, setCopiedRecon]       = useState<string | null>(null);
  const [folders, setFolders]       = useState<InputFolder[]>([]);
  const [loadingFolders, setLoadingFolders] = useState(false);

  // Form
  const [inputPath, setInputPath] = useState('');
  const [jobName, setJobName]     = useState('');
  const [launching, setLaunching] = useState(false);
  const [launchError, setLaunchError] = useState<string | null>(null);

  // ── Tipo de reconstrucción: radial (UTE multi-eco, CUDA.jl) o cartesiana
  // (localizer 2D multi-stack / 3D MPRAGE, numpy puro — puerto de
  // SIEMENSFile). El tipo decide catálogo de parámetros, validaciones del
  // formulario y (en cartesiana) el selector de UN archivo .dat.
  const [tipoRecon, setTipoRecon] = useState<'radial' | 'cartesiana'>('radial');
  const [methods, setMethods] = useState({
    radial: ['cs', 'sense', 'rss'],
    cartesiana: ['fft', 'sense'],
  });
  const [datFiles, setDatFiles]       = useState<DataFile[]>([]);
  const [loadingDats, setLoadingDats] = useState(false);
  const [datFile, setDatFile]         = useState('');

  // ── Parámetros editables (R4): catálogo + valores + perfil base ──────────
  // El catálogo viene del backend (único origen); los valores abren con el
  // perfil guardado y viajan EXPLÍCITOS en cada launch — reproducibilidad.
  const [paramCampos, setParamCampos] = useState<ParamCampo[]>([]);
  const [paramDefectos, setParamDefectos] = useState<Record<string, number | string>>({});
  const [parametros, setParametros] = useState<Record<string, number | string>>({});
  const [paramBase, setParamBase] = useState<Record<string, number | string>>({});

  // Job en progreso
  const [jobId, setJobId]     = useState<string | null>(null);
  const [job, setJob]         = useState<JobDetail | null>(null);
  const [polling, setPolling] = useState(false);

  // Explorador de resultados
  const [dates, setDates]                           = useState<string[]>([]);
  const [selectedDate, setSelectedDate]             = useState<string>('');
  const [reconstructions, setReconstructions]       = useState<ReconstructionSummary[]>([]);
  const [selectedRecon, setSelectedRecon]           = useState<string>('');
  const [detail, setDetail]                         = useState<ReconstructionDetail | null>(null);
  const [loadingDetail, setLoadingDetail]           = useState(false);

  // ── Health check + carpetas al montar ──────────────────────────────────────
  useEffect(() => {
    ReconstruccionRadialService.healthCheck()
      .then(() => {
        setApiStatus('ok');
        loadFolders();
        // El catálogo de parámetros lo carga el efecto de [tipoRecon, apiStatus]
        // (cada tipo tiene su catálogo); el perfil persistido sólo aplica al
        // radial y se aplica ahí.
      })
      .catch(() => setApiStatus('error'));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadFolders = useCallback(() => {
    setLoadingFolders(true);
    ReconstruccionRadialService.listInputFolders()
      .then(({ data_dir, host_data_dir, host_results_dir, folders: f }) => {
        setDataDir(data_dir);
        setHostDataDir(host_data_dir ?? '');
        setHostResultsDir(host_results_dir ?? '');
        setFolders(f);
      })
      .catch(() => {})
      .finally(() => setLoadingFolders(false));
  }, []);

  // ── Catálogo de parámetros SEGÚN EL TIPO ───────────────────────────────────
  // Radial y cartesiana tienen catálogos distintos (backend: parametros.py /
  // parametros_cartesiana.py). Al cambiar el tipo se recarga el panel; el
  // perfil persistido sólo aplica al radial (la cartesiana tiene 3 campos).
  useEffect(() => {
    if (apiStatus !== 'ok') return;
    ReconstruccionRadialService.getParametrosDefaults(tipoRecon)
      .then(({ defectos, campos }) => {
        setParamDefectos(defectos);
        setParamCampos(campos);
        setParametros({ ...defectos });
        setParamBase({ ...defectos });
        if (tipoRecon === 'radial') {
          ReconstruccionRadialService.getParametrosProfile()
            .then(resp => {
              setParametros({ ...resp.valores });
              setParamBase({ ...resp.valores });
            })
            .catch(() => {});
        }
      })
      .catch(() => {});
  }, [tipoRecon, apiStatus]);

  // ── Archivos .dat de la carpeta (sólo cartesiana) ──────────────────────────
  useEffect(() => {
    setDatFile('');
    if (tipoRecon !== 'cartesiana' || !inputPath) {
      setDatFiles([]);
      return;
    }
    setLoadingDats(true);
    ReconstruccionRadialService.listDataFiles(inputPath)
      .then(({ files }) => setDatFiles(files))
      .catch(() => setDatFiles([]))
      .finally(() => setLoadingDats(false));
  }, [tipoRecon, inputPath]);

  // ── Cargar fechas disponibles ──────────────────────────────────────────────
  useEffect(() => {
    if (apiStatus !== 'ok') return;
    ReconstruccionRadialService.listDates()
      .then(setDates)
      .catch(() => {});
  }, [apiStatus]);

  // ── Polling del job activo ─────────────────────────────────────────────────
  const fetchJob = useCallback(async () => {
    if (!jobId) return;
    try {
      const data = await ReconstruccionRadialService.getJob(jobId);
      setJob(data);
      if (data.status === 'done' || data.status === 'error') {
        setPolling(false);
        // refrescar lista de fechas para que aparezca el nuevo resultado
        ReconstruccionRadialService.listDates().then(setDates).catch(() => {});
      }
    } catch {
      setPolling(false);
    }
  }, [jobId]);

  useEffect(() => {
    if (!jobId || !polling) return;
    fetchJob();
    const interval = setInterval(fetchJob, POLL_MS);
    return () => clearInterval(interval);
  }, [jobId, polling, fetchJob]);

  // ── Cargar reconstrucciones de la fecha seleccionada ───────────────────────
  useEffect(() => {
    if (!selectedDate) return;
    setSelectedRecon('');
    setDetail(null);
    ReconstruccionRadialService.listByDate(selectedDate)
      .then(setReconstructions)
      .catch(() => setReconstructions([]));
  }, [selectedDate]);

  // ── Cargar detalle de la reconstrucción seleccionada ──────────────────────
  const [detailMeta, setDetailMeta] = useState<ReconstructionMetadata | null>(null);
  useEffect(() => {
    if (!selectedDate || !selectedRecon) return;
    setLoadingDetail(true);
    setDetail(null);
    setDetailMeta(null);
    ReconstruccionRadialService.getDetail(selectedDate, selectedRecon)
      .then(setDetail)
      .catch(() => setDetail(null))
      .finally(() => setLoadingDetail(false));
    // metadata.json lo sirve nginx directamente: de aquí sale el bloque
    // "parámetros de esta reconstrucción" (parametros_usados).
    ReconstruccionRadialService.getMetadata(selectedDate, selectedRecon)
      .then(setDetailMeta)
      .catch(() => setDetailMeta(null));
  }, [selectedDate, selectedRecon]);

  // ── Lanzar reconstrucción ──────────────────────────────────────────────────
  const handleLaunch = async () => {
    if (!inputPath.trim() || !jobName.trim()) return;
    if (tipoRecon === 'cartesiana' && !datFile) {
      setLaunchError('Selecciona el archivo .dat a reconstruir (la cartesiana trabaja sobre UN archivo).');
      return;
    }
    setLaunchError(null);
    setLaunching(true);
    setJob(null);
    try {
      const res = await ReconstruccionRadialService.launch({
        input_path: inputPath.trim(),
        job_name:   jobName.trim(),
        reconstruction_type: tipoRecon,
        algorithms: methods[tipoRecon],
        // Sólo la cartesiana necesita el archivo; el radial consume la carpeta.
        ...(tipoRecon === 'cartesiana' ? { dat_file: datFile } : {}),
        // Params explícitos SIEMPRE (reproducibilidad): sin el dict, el
        // backend igual aplicaría el default, pero mandarlo deja el registro
        // exacto de lo que se pidió — mismo criterio que los priors T2*.
        ...(paramCampos.length > 0 ? { params: parametros } : {}),
      });
      setJobId(res.job_id);
      setPolling(true);
      // Sticky (R4): lo usado pasa a ser el default del SIGUIENTE lanzamiento.
      // Fire-and-forget: si falla, el job ya salió bien. (Sólo radial: el
      // perfil persistido es del catálogo radial.)
      if (paramCampos.length > 0 && tipoRecon === 'radial') {
        ReconstruccionRadialService.putParametrosProfile(parametros).catch(() => {});
      }
    } catch (err: unknown) {
      setLaunchError(err instanceof Error ? err.message : 'Error al lanzar la reconstrucción');
    } finally {
      setLaunching(false);
    }
  };

  // ── Render ─────────────────────────────────────────────────────────────────
  return (
    <div className="flex flex-col gap-5 mt-3">

      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <Card extra="w-full p-5">
        <div className="flex items-start justify-between gap-4 flex-wrap">
          <div className="flex items-center gap-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-brand-500 text-white flex-shrink-0">
              <MdWaves className="h-7 w-7" />
            </div>
            <div>
              <h2 className="text-xl font-bold text-navy-700 dark:text-white">
                {uiText("Reconstrucción Radial MRI")}
              </h2>
              <p className="text-sm text-gray-500 mt-0.5">
                CS · SENSE · RSS — CUDA.jl + NFFT.jl
              </p>
            </div>
          </div>
          <StatusBadge status={apiStatus} />
        </div>
      </Card>

      {/* ── Guía de uso (colapsable) ─────────────────────────────────────── */}
      <Card extra="w-full overflow-hidden">
        {/* Header — siempre visible, actúa como botón */}
        <button
          onClick={() => setDocsOpen((v) => !v)}
          className="w-full flex items-center justify-between px-5 py-4 text-left hover:bg-gray-50 dark:hover:bg-navy-700 transition-colors"
        >
          <div className="flex items-center gap-2.5">
            <MdMenuBook className="h-5 w-5 text-brand-500 flex-shrink-0" />
            <span className="text-base font-bold text-navy-700 dark:text-white">
              {uiText("Documentación de uso")}
            </span>
            <span className="text-xs text-gray-400 font-normal hidden sm:inline">
              {uiText("— Guía paso a paso, patrones de archivos y estructura de resultados")}
            </span>
          </div>
          <div className="flex items-center gap-1.5 flex-shrink-0 text-brand-500">
            <span className="text-xs font-medium">{docsOpen ? uiText("Ocultar") : uiText("Ver guía")}</span>
            {docsOpen
              ? <MdExpandLess className="h-5 w-5" />
              : <MdExpandMore className="h-5 w-5" />
            }
          </div>
        </button>

        {/* Contenido colapsable */}
        {docsOpen && (
          <div className="px-5 pb-5 border-t border-gray-100 dark:border-navy-600 flex flex-col gap-6 mt-4">

            {/* ── Pipeline overview ─────────────────────────────────────── */}
            <section>
              <h4 className="text-sm font-bold text-navy-700 dark:text-white mb-2">
                {uiText("Pipeline de reconstrucción (8 etapas)")}
              </h4>
              <p className="text-sm text-gray-500 mb-3 leading-relaxed">
                {uiText("El módulo toma")} <span className="font-mono">.dat</span> {uiText("crudos de Siemens (un archivo por tiempo de eco) más trayectorias radiales 2D, y produce magnitudes/fases por algoritmo en PNG 16-bit + DICOM + arrays NumPy + métricas Excel. Implementado sobre")}
                {' '}
                <a href="https://cuda.juliagpu.org/stable/" target="_blank" rel="noreferrer" className="text-brand-500 hover:underline font-medium">CUDA.jl</a>
                {' '}+{' '}
                <a href="https://github.com/JuliaMath/NFFT.jl" target="_blank" rel="noreferrer" className="text-brand-500 hover:underline font-medium">NFFT.jl</a>.
              </p>
              <ol className="grid grid-cols-1 md:grid-cols-2 gap-2 text-sm">
                {[
                  ['1', 'Lectura .dat',          'Julia lee Siemens VD/VE y verifica el orden de las bobinas. Otros formatos usan twixtools.'],
                  ['2', 'Trayectoria k-space',   'Carga ktraj_data.npz, escala a [-0.5, 0.5], aplana a (muestras, 2).'],
                  ['3', 'Densidad de muestreo',  'Pipe-Menon iterativo (NFFTTools.sdc, method="pipe").'],
                  ['4', 'Sensibilidades',        'Walsh sobre imagen low-res (Hann ×5 + adjunto NUFFT).'],
                  ['5', 'Normalización global',  'Máximo común de todos los ecos por algoritmo en magnitud NPY y DICOM.'],
                  ['6', 'RSS + SENSE + CS',      'Tres algoritmos por archivo, mismo escalado para comparar entre ecos.'],
                  ['7', 'Métricas',              'TV, Entropy, SNR, Sharpness, Artifact-Index, Uniformity → score multi-perfil.'],
                  ['8', 'Persistencia',          'PNG 16-bit (uint16) + DICOM + NumPy + Excel, organizados por fecha/job.'],
                ].map(([n, titulo, desc]) => (
                  <li key={n} className="flex gap-2 items-start bg-gray-50 dark:bg-navy-700 rounded-lg px-3 py-2">
                    <span className="flex-shrink-0 inline-flex h-5 w-5 items-center justify-center rounded-full bg-brand-500 text-white text-xs font-bold">{n}</span>
                    <span className="text-sm">
                      <span className="font-semibold text-navy-700 dark:text-white">{uiText(titulo)}.</span>{' '}
                      <span className="text-gray-500">{uiText(desc)}</span>
                    </span>
                  </li>
                ))}
              </ol>
            </section>

            {/* ── Pasos de uso ──────────────────────────────────────────── */}
            <section>
              <h4 className="text-sm font-bold text-navy-700 dark:text-white mb-2">
                {uiText("Guía paso a paso")}
              </h4>
              <ol className="flex flex-col gap-4">
                {[
                  {
                    paso: '1',
                    titulo: 'Preparar los datos de entrada',
                    desc: 'Copia la carpeta del paciente dentro de ./reconstruccion_radial/data/ en el host. Debe contener uno o más archivos .dat de Siemens (un archivo por tiempo de eco) y el archivo de trayectorias ktraj_data.npz (o .mat — se convierte automáticamente con scipy.io.loadmat).\n\nPatrón obligatorio del nombre de los .dat:\n  meas_MID#####_FID#####_<SECUENCIA>_TE<valor>us.dat\n  • MID##### → ID de medición del escáner\n  • FID##### → ID de archivo del escáner\n  • <SECUENCIA> → nombre del protocolo (ej: UTE2DCS)\n  • TE<valor>us → tiempo de eco en microsegundos (regex prioritario: TE(\\d+)us)\n\nLos archivos se ordenan por TE creciente. El primer eco solo sirve de referencia para la ganancia opcional del PNG.',
                    code: 'reconstruccion_radial/data/\n  paciente_11111111/\n    meas_MID00021_FID00938_UTE2DCS_TE20us.dat\n    meas_MID00022_FID00939_UTE2DCS_TE50us.dat\n    meas_MID00023_FID00940_UTE2DCS_TE100us.dat\n    meas_MID00024_FID00941_UTE2DCS_TE200us.dat\n    ...  (un .dat por tiempo de eco)\n    ktraj_data.npz   (o ktraj_data.mat — se convierte auto)',
                  },
                  {
                    paso: '2',
                    titulo: 'Seleccionar carpeta y nombrar el job',
                    desc: 'En el formulario, selecciona la carpeta del paciente del listado (se actualiza automáticamente desde ./reconstruccion_radial/data/) y escribe un nombre descriptivo. La sub-carpeta de salida será {HH}{MM}{SS}_{job_name} dentro de la fecha actual.',
                    code: 'Carpeta seleccionada: paciente_11111111\nNombre del job:       Estudio_20260322\n→ resultados/2026-03-22/143025_Estudio_20260322/',
                  },
                  {
                    paso: '3',
                    titulo: 'Lanzar la reconstrucción',
                    desc: 'La API retorna inmediatamente con un job_id (202 Accepted). El procesamiento corre en segundo plano: Twix → extracción → CS + SENSE + RSS por archivo con normalización global → exportación. El tamaño de imagen es 256×256 por defecto.',
                    code: 'POST /api/reconstruct/api/v1/reconstruct\nbody: { input_path: "paciente_11111111", job_name: "Estudio_20260322" }\n→ { job_id: "uuid", status: "queued", output_path: "..." }',
                  },
                  {
                    paso: '4',
                    titulo: 'Seguir el progreso',
                    desc: 'Polling cada 5 s al endpoint /api/v1/jobs/{job_id}. El proceso puede tardar varios minutos: Julia compila los operadores en el primer trabajo y reutiliza el plan entre ecos.',
                    code: 'Progreso:  22% → Extrayendo rawdata con twixtools…\nProgreso:  30% → Iniciando CS + SENSE + RSS…\nProgreso:  60% → 4/8 archivos procesados\nProgreso: 100% → Completado: cs, sense, rss',
                  },
                  {
                    paso: '5',
                    titulo: 'Ver y descargar los resultados',
                    desc: 'En el Explorador de Resultados, elige fecha → reconstrucción → algoritmo (CS/SENSE/RSS) → slice. Descargables: PNG 16-bit por eco, DICOM (.dcm), NumPy (.npy complex64), metadata.json y Excel con métricas por archivo y por algoritmo.',
                    code: 'resultados/2026-03-22/143025_paciente_11111111/\n  cs/    png/magnitude/  png/phase/  npy/  dcm/\n  sense/ png/magnitude/  png/phase/  npy/  dcm/\n  rss/   png/magnitude/  png/phase/  npy/  dcm/\n  metrics_summary.xlsx\n  metadata.json',
                  },
                ].map(({ paso, titulo, desc, code }) => (
                  <li key={paso} className="flex gap-4">
                    <div className="flex-shrink-0 flex h-8 w-8 items-center justify-center rounded-full bg-brand-500 text-white text-sm font-bold">
                      {paso}
                    </div>
                    <div className="flex flex-col gap-1.5 pt-0.5 min-w-0 flex-1">
                      <p className="font-semibold text-navy-700 dark:text-white text-sm">{uiText(titulo)}</p>
                      <p className="text-sm text-gray-500 leading-relaxed whitespace-pre-line">{uiText(desc)}</p>
                      <pre className="bg-gray-50 dark:bg-navy-700 rounded-lg px-3 py-2 text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed overflow-x-auto">
                        {uiText(code)}
                      </pre>
                    </div>
                  </li>
                ))}
              </ol>
            </section>

            {/* ── Modelo y fórmulas ─────────────────────────────────────── */}
            <section>
              <h4 className="text-sm font-bold text-navy-700 dark:text-white mb-2">
                {uiText("Modelo de adquisición y fórmulas")}
              </h4>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">

                {/* Forward operator */}
                <div className="bg-gray-50 dark:bg-navy-700 rounded-lg p-3">
                  <p className="text-sm font-semibold text-navy-700 dark:text-white mb-1">
                    {uiText("Operador forward (MRI multibobina)")}
                  </p>
                  <pre className="text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed">
{uiText("y_c(k) = ∫ S_c(r) · m(r) · e^(−j·2π·k·r) dr  +  η_c(k)\n\nA : ℂ^N → ℂ^M ,   A · m = (F_NU · S_c · m)_c=1..Nc\n\n• m(r)   imagen compleja a reconstruir (N = 256² píxeles)\n• S_c    sensibilidad de la bobina c\n• F_NU   NUFFT no-cartesiana en muestras radiales k\n• η_c    ruido gaussiano complejo i.i.d.")}
                  </pre>
                </div>

                {/* NUFFT */}
                <div className="bg-gray-50 dark:bg-navy-700 rounded-lg p-3">
                  <p className="text-sm font-semibold text-navy-700 dark:text-white mb-1">
                    NUFFT — NFFT.jl
                  </p>
                  <pre className="text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed">
{uiText("(F_NU · m)(k_j) = Σ_r m(r) · e^(−j·2π·k_j·r)\n\nImplementación: gridding kernel Kaiser-Bessel\n                +  IFFT cartesiana sobre grilla 2×oversampleada\n                +  de-apodización\nPrecisión ComplexF32, m = 2")}
                  </pre>
                </div>

                {/* Density compensation */}
                <div className="bg-gray-50 dark:bg-navy-700 rounded-lg p-3">
                  <p className="text-sm font-semibold text-navy-700 dark:text-white mb-1">
                    {uiText("Compensación de densidad (Pipe-Menon)")}
                  </p>
                  <pre className="text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed">
{uiText("Iteración punto fijo:\n  W_{n+1}(k) = W_n(k) / ( (PSF * W_n)(k) )\n\ndonde PSF = F_NU · F_NU^H · 1\n\nNFFTTools.sdc(plan, iters=iteraciones)")}
                  </pre>
                </div>

                {/* Coil sens */}
                <div className="bg-gray-50 dark:bg-navy-700 rounded-lg p-3">
                  <p className="text-sm font-semibold text-navy-700 dark:text-white mb-1">
                    {uiText("Sensibilidades de bobina (Walsh 2000)")}
                  </p>
                  <pre className="text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed">
{uiText("R(r) = E[ I_c(r) · I_c*(r) ]    matriz Nc×Nc\nS(r) = eigenvector dominante de R(r)\n\nPre-filtrado: Hann(5·k) sobre k-space →\n  F_NU^H → imagen low-res →  estimate_sensitivities(method=\"walsh\")")}
                  </pre>
                </div>

                {/* RSS */}
                <div className="bg-gray-50 dark:bg-navy-700 rounded-lg p-3">
                  <p className="text-sm font-semibold text-navy-700 dark:text-white mb-1">
                    RSS — Root Sum of Squares
                  </p>
                  <pre className="text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed">
{uiText("I_rss(r) = sqrt( Σ_c | F_NU^H · y_c |² )\n\nSin regularización, sin estimar S_c.\nSesga la magnitud por ruido\n(estimador biased — Noll 1986).")}
                  </pre>
                </div>

                {/* SENSE */}
                <div className="bg-gray-50 dark:bg-navy-700 rounded-lg p-3">
                  <p className="text-sm font-semibold text-navy-700 dark:text-white mb-1">
                    SENSE — Tikhonov + CG
                  </p>
                  <pre className="text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed">
{uiText("m̂ = argmin_m  ½ · ‖A·m − y‖₂²  +  λ/2 · ‖m‖₂²\n\nValores predeterminados:\n  • λ_tikhonov = 0.2\n  • optimizer  = Conjugate Gradient\n  • max_iter   = 20\n  • filter_corners = True")}
                  </pre>
                </div>

                {/* CS */}
                <div className="bg-gray-50 dark:bg-navy-700 rounded-lg p-3 lg:col-span-2">
                  <p className="text-sm font-semibold text-navy-700 dark:text-white mb-1">
                    Compressed Sensing — Total Variation + ADMM
                  </p>
                  <pre className="text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed">
{uiText("m̂ = argmin_m  ½ · ‖A·m − y‖₂²  +  α · TV(m)\n\nTV anisotrópica:  TV(m) = Σ_r ( |∇_x m(r)| + |∇_y m(r)| )\n\nParámetros usados (editables en el panel de arriba):\n  • α (scale)         = 1e-4    (ConvexFunctionTotalVariation)\n  • optimizer         = ADMM    (la TV no es diferenciable en 0; L-BFGS no resolvía el problema)\n  • max_iterations    = 50\n  • filter_corners    = True    (descarta esquinas fuera del FOV circular)\n  • dtype             = complex64")}
                  </pre>
                </div>

                {/* Métricas */}
                <div className="bg-gray-50 dark:bg-navy-700 rounded-lg p-3 lg:col-span-2">
                  <p className="text-sm font-semibold text-navy-700 dark:text-white mb-1">
                    {uiText("Métricas de calidad por imagen")}
                  </p>
                  <pre className="text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed">
{uiText("TV          = Σ_r ‖∇m(r)‖  / N            (suavidad — menor = más suave)\nEntropy     = −Σ_b p_b · log₂(p_b)         (información — mayor = más estructura)\nSNR         = μ_objeto / σ_fondo           (relación señal/ruido)\nSharpness   = Σ_r ‖∇m(r)‖² / N             (gradiente cuadrado medio)\nArtifact-IX = energía espectral fuera de banda fisiológica\nUniformity  = 1 − σ_local / μ_local         (filtro uniforme 7×7)\n\nScore multi-perfil (research):\n  S = 0.25·entropy  + 0.20·SNR  + 0.15·sharpness·100\n    + 0.25·uniformity  + 0.10·(1−TV)  + 0.05·(1−artifact_ix)")}
                  </pre>
                </div>

              </div>
            </section>

            {/* ── Parámetros por defecto (tabla) ──────────────────────── */}
            <section>
              <h4 className="text-sm font-bold text-navy-700 dark:text-white mb-2">
                {uiText("Parámetros por defecto del pipeline")}
              </h4>
              <div className="overflow-x-auto">
                <table className="w-full text-xs border-collapse">
                  <thead>
                    <tr className="bg-gray-50 dark:bg-navy-700 text-navy-700 dark:text-white text-left">
                      <th className="px-3 py-1.5 border border-gray-200 dark:border-navy-600">{uiText("Parámetro")}</th>
                      <th className="px-3 py-1.5 border border-gray-200 dark:border-navy-600">{uiText("Valor")}</th>
                      <th className="px-3 py-1.5 border border-gray-200 dark:border-navy-600">{uiText("Dónde")}</th>
                    </tr>
                  </thead>
                  <tbody className="text-gray-600 dark:text-gray-300 font-mono">
                    {[
                      ['image_shape',            '[256, 256]',                     'coordinador.py — im_size (editable)'],
                      ['dtype',                  'complex64',                      'todos los algoritmos'],
                      ['n_coils',                'deducido del .dat',    'reshape según tamaño de archivo'],
                      ['k-space normalization',  '[-0.5, 0.5]',                        'división por 2 max(|kx|,|ky|)'],
                      ['density method',         'pipe (Pipe-Menon)',              'NFFTTools.sdc'],
                      ['coil sens method',       'walsh',                          'walsh'],
                      ['low-res filter',         'Hann(5·k)',                      'geometry'],
                      ['CS regularizer',         'TotalVariation (α=1e-4)',        'grad / gradH'],
                      ['CS optimizer',           'ADMM, 50 iter',                  'iterative.jl'],
                      ['SENSE regularizer',      'Tikhonov (λ=0.2)',                'normal + λI'],
                      ['SENSE optimizer',        'Conjugate Gradient, 20 iter',    'iterative.jl'],
                      ['filter_corners',         'True',                           'CS y SENSE'],
                      ['normalización entre ecos','global por algoritmo',        'coordinador.py'],
                      ['PNG output bit-depth',   '16-bit (uint16)',                'guardar.py'],
                      ['perfil de score',        'research',                       'utils.calculate_score_with_profile'],
                      ['campo DICOM',            '0.55 T (antes 3.0 — bug corregido)', 'guardar.py'],
                    ].map(([k, v, d]) => (
                      <tr key={k} className="border border-gray-200 dark:border-navy-600">
                        <td className="px-3 py-1 border border-gray-200 dark:border-navy-600 text-navy-700 dark:text-white">{uiText(k)}</td>
                        <td className="px-3 py-1 border border-gray-200 dark:border-navy-600 text-brand-500">{uiText(v)}</td>
                        <td className="px-3 py-1 border border-gray-200 dark:border-navy-600">{uiText(d)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {/* ── Referencias ──────────────────────────────────────────── */}
            <section>
              <h4 className="text-sm font-bold text-navy-700 dark:text-white mb-2">
                {uiText("Referencias y bibliotecas")}
              </h4>
              <ul className="text-sm text-gray-500 space-y-1.5 list-disc list-inside">
                <li>
                  <a href="https://cuda.juliagpu.org/stable/" target="_blank" rel="noreferrer" className="text-brand-500 hover:underline font-medium">
                    {uiText("CUDA.jl — documentación oficial")}
                  </a>
                  {' '}{uiText("— gestión de memoria, kernels y cuFFT.")}
                </li>
                <li>
                  <a href="https://github.com/JuliaGPU/CUDA.jl" target="_blank" rel="noreferrer" className="text-brand-500 hover:underline font-medium">
                    github.com/JuliaGPU/CUDA.jl
                  </a>
                  {' '}{uiText("— código fuente y versiones.")}
                </li>
                <li>
                  <a href="https://github.com/JuliaMath/NFFT.jl" target="_blank" rel="noreferrer" className="text-brand-500 hover:underline font-medium">
                    github.com/JuliaMath/NFFT.jl
                  </a>
                  {' '}{uiText("— operador NUFFT sobre GPU con sobremuestreo 2×.")}
                </li>
                <li>
                  <span className="text-navy-700 dark:text-white font-medium">Pruessmann et al.</span>
                  {' '}<em>SENSE: Sensitivity Encoding for Fast MRI</em> — MRM 42(5), 1999.
                </li>
                <li>
                  <span className="text-navy-700 dark:text-white font-medium">Pipe &amp; Menon.</span>
                  {' '}<em>Sampling density compensation in MRI</em> — MRM 41, 1999.
                </li>
                <li>
                  <span className="text-navy-700 dark:text-white font-medium">Walsh et al.</span>
                  {' '}<em>{uiText("Adaptive reconstruction of phased array MR imagery")}</em> — MRM 43(5), 2000.
                </li>
                <li>
                  <span className="text-navy-700 dark:text-white font-medium">Lustig, Donoho, Pauly.</span>
                  {' '}<em>{uiText("Sparse MRI: Compressed Sensing for rapid MR imaging")}</em> — MRM 58(6), 2007.
                </li>
                <li>
                  <span className="text-navy-700 dark:text-white font-medium">twixtools</span>
                  {' '}{uiText("— lectura de archivos crudos Siemens TWIX (.dat):")}
                  {' '}<a href="https://github.com/pehses/twixtools" target="_blank" rel="noreferrer" className="text-brand-500 hover:underline">github.com/pehses/twixtools</a>.
                </li>
              </ul>
            </section>

          </div>
        )}
      </Card>

      {/* ── Panel de reconstrucción ─────────────────────────────────────────── */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">

        {/* Formulario de lanzamiento */}
        <Card extra="p-5">
          <h3 className="text-base font-bold text-navy-700 dark:text-white mb-1">
            {uiText("Lanzar reconstrucción")}
          </h3>

          {/* Ruta de la carpeta en el host */}
          <div className="flex items-start gap-2 mb-4 px-3 py-2 rounded-xl bg-gray-50 dark:bg-navy-700 border border-gray-200 dark:border-navy-600">
            <MdFolder className="h-4 w-4 text-brand-500 flex-shrink-0 mt-0.5" />
            <div className="min-w-0 flex-1">
              <p className="text-xs text-gray-400 leading-none mb-0.5">{uiText("Carpeta de datos (host)")}</p>
              <p className="text-xs font-mono text-navy-700 dark:text-gray-200 break-all">
                {hostDataDir || './reconstruccion_radial/data'}
              </p>
            </div>
            <div className="flex items-center gap-1 flex-shrink-0">
              {hostDataDir && (
                <button
                  onClick={() => {
                    navigator.clipboard.writeText(hostDataDir);
                    setCopied(true);
                    setTimeout(() => setCopied(false), 2000);
                  }}
                  title={uiText("Copiar ruta al portapapeles")}
                  className={`text-xs px-2 py-0.5 rounded transition-colors ${
                    copied
                      ? 'bg-green-100 text-green-600'
                      : 'bg-brand-50 text-brand-500 hover:bg-brand-100'
                  }`}
                >
                  {copied ? uiText("✓ Copiado") : uiText("Copiar")}
                </button>
              )}
              <button
                onClick={loadFolders}
                title={uiText("Refrescar carpetas")}
                className="text-brand-500 hover:opacity-70"
              >
                <MdRefresh className={`h-4 w-4 ${loadingFolders ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>

          <div className="flex flex-col gap-3">

            {/* Selector de tipo de reconstrucción */}
            <div>
              <label className="block text-sm font-medium text-navy-700 dark:text-white mb-1">
                {uiText("Tipo de reconstrucción")}
              </label>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setTipoRecon('radial')}
                  className={`rounded-xl border px-3 py-2.5 text-left transition-colors ${
                    tipoRecon === 'radial'
                      ? 'border-brand-500 bg-brand-50 dark:bg-brand-500/10'
                      : 'border-gray-200 hover:border-brand-300 dark:border-navy-600 dark:hover:border-brand-400'
                  }`}
                >
                  <p className="text-sm font-medium text-navy-700 dark:text-white">
                    {uiText("Radial · UTE multi-eco")}
                  </p>
                  <p className="text-xs text-gray-400 mt-0.5">
                    {uiText("Carpeta con un .dat por eco + trayectorias. CS/SENSE/RSS con CUDA.jl.")}
                  </p>
                </button>
                <button
                  type="button"
                  onClick={() => setTipoRecon('cartesiana')}
                  className={`rounded-xl border px-3 py-2.5 text-left transition-colors ${
                    tipoRecon === 'cartesiana'
                      ? 'border-brand-500 bg-brand-50 dark:bg-brand-500/10'
                      : 'border-gray-200 hover:border-brand-300 dark:border-navy-600 dark:hover:border-brand-400'
                  }`}
                >
                  <p className="text-sm font-medium text-navy-700 dark:text-white">
                    {uiText("Cartesiana · 2D multi-stack / 3D")}
                  </p>
                  <p className="text-xs text-gray-400 mt-0.5">
                    {uiText("UN .dat (localizer, MPRAGE…). CUDA.jl: fft (IFFT+RMS) y sense (Walsh + filtro adaptado); opcional mrireco (Julia).")}
                  </p>
                </button>
              </div>
            </div>

            {/* Selector de carpeta */}
            <div>
              <label className="block text-sm font-medium text-navy-700 dark:text-white mb-1">
                {uiText("Paso 1 — Seleccionar carpeta de datos")}
              </label>
              {folders.length === 0 && !loadingFolders ? (
                <div className="flex items-center gap-2 text-sm text-amber-600 bg-amber-50 dark:bg-amber-900/20 rounded-xl px-3 py-2.5">
                  <MdWarning className="h-4 w-4 flex-shrink-0" />
                  <span>
                    {uiText("No hay carpetas en")} <span className="font-mono">./reconstruccion_radial/data/</span>{uiText(". Copia la carpeta del paciente ahí primero.")}
                  </span>
                </div>
              ) : (
                <div className="flex flex-col gap-1.5 max-h-48 overflow-y-auto pr-1">
                  {loadingFolders && (
                    <p className="text-xs text-gray-400 animate-pulse px-1">{uiText("Cargando carpetas…")}</p>
                  )}
                  {folders.map((f) => (
                    <button
                      key={f.name}
                      onClick={() => {
                        setInputPath(f.name);
                        setJobName(f.name);
                      }}
                      className={`flex items-center gap-3 rounded-xl border px-3 py-2.5 text-left transition-colors ${
                        inputPath === f.name
                          ? 'border-brand-500 bg-brand-50 dark:bg-brand-500/10'
                          : 'border-gray-200 hover:border-brand-300 dark:border-navy-600 dark:hover:border-brand-400'
                      }`}
                    >
                      {inputPath === f.name
                        ? <MdFolderOpen className="h-5 w-5 text-brand-500 flex-shrink-0" />
                        : <MdFolder className={`h-5 w-5 flex-shrink-0 ${f.ready ? 'text-green-500' : 'text-amber-400'}`} />
                      }
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium text-navy-700 dark:text-white truncate">{f.name}</p>
                        <p className="text-xs text-gray-400 mt-0.5">
                          {f.dat_files} .dat
                          {f.has_npz && <span className="ml-2 text-green-600">● ktraj.npz</span>}
                          {!f.has_npz && f.has_mat && <span className="ml-2 text-amber-500">{uiText("● ktraj.mat (se convertirá)")}</span>}
                          {!f.has_npz && !f.has_mat && <span className="ml-2 text-red-500">{uiText("✗ sin trayectorias")}</span>}
                        </p>
                      </div>
                      {!f.ready && (
                        <MdWarning className="h-4 w-4 text-amber-400 flex-shrink-0" title={uiText("Carpeta incompleta")} />
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Selector de archivo .dat (sólo cartesiana: UN archivo por job) */}
            {tipoRecon === 'cartesiana' && (
              <div>
                <label className="block text-sm font-medium text-navy-700 dark:text-white mb-1">
                  {uiText("Paso 1b — Archivo .dat a reconstruir")}
                </label>
                {!inputPath ? (
                  <p className="text-xs text-gray-400 px-1">
                    {uiText("Selecciona primero la carpeta de datos.")}
                  </p>
                ) : loadingDats ? (
                  <p className="text-xs text-gray-400 animate-pulse px-1">{uiText("Cargando archivos…")}</p>
                ) : datFiles.length === 0 ? (
                  <p className="text-xs text-amber-600 bg-amber-50 dark:bg-amber-900/20 rounded-lg px-3 py-2">
                    {uiText("La carpeta")} <span className="font-mono">{inputPath}</span> {uiText("no tiene archivos .dat.")}
                  </p>
                ) : (
                  <div className="flex flex-col gap-1.5 max-h-48 overflow-y-auto pr-1">
                    {datFiles.map((f) => (
                      <button
                        key={f.name}
                        type="button"
                        onClick={() => setDatFile(f.name)}
                        className={`flex items-center gap-3 rounded-xl border px-3 py-2 text-left transition-colors ${
                          datFile === f.name
                            ? 'border-brand-500 bg-brand-50 dark:bg-brand-500/10'
                            : 'border-gray-200 hover:border-brand-300 dark:border-navy-600 dark:hover:border-brand-400'
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          <p className="text-xs font-mono text-navy-700 dark:text-white truncate">
                            {f.name}
                          </p>
                          <p className="text-[11px] text-gray-400 mt-0.5">{f.size_mb} MB</p>
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Nombre del job */}
            <div>
              <label className="block text-sm font-medium text-navy-700 dark:text-white mb-1">
                {uiText("Paso 2 — Nombre del job")}
              </label>
              <input
                type="text"
                value={jobName}
                onChange={(e) => setJobName(e.target.value)}
                placeholder="Estudio_20260322"
                className="w-full rounded-xl border border-gray-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-3 py-2 text-sm text-navy-700 dark:text-white placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-brand-500"
              />
            </div>

            {/* Confirmación de selección */}
            {inputPath && (
              <div className="flex items-center gap-2 text-xs text-gray-500 bg-gray-50 dark:bg-navy-700 rounded-lg px-3 py-2 font-mono">
                <MdInfo className="h-3.5 w-3.5 flex-shrink-0" />
                input_path: <span className="text-brand-500 font-semibold">{inputPath}</span>
              </div>
            )}

            <fieldset>
              <legend className="mb-2 text-sm font-medium dark:text-white">{uiText("Algoritmos")}</legend>
              <div className="flex flex-wrap gap-4">
                {(tipoRecon === 'radial' ? ['cs', 'sense', 'rss', ...JOINT] : ['fft', 'sense', 'mrireco']).map(key => {
                  const selected = methods[tipoRecon];
                  const checked = selected.includes(key);
                  return (
                    <label key={key} className="flex items-center gap-2 text-sm dark:text-white">
                      <input type="checkbox" checked={checked} disabled={checked && selected.length === 1}
                        onChange={() => setMethods({ ...methods, [tipoRecon]: checked
                          ? selected.filter(m => m !== key) : [...selected, key] })} />
                      {uiText(ALGO_LABELS[key as Algorithm])}
                    </label>
                  );
                })}
              </div>
              {tipoRecon === 'radial' && (
                <p className="mt-2 text-xs text-gray-500 dark:text-gray-300">
                  {uiText("Los métodos conjuntos son experimentales. M3, M4 y W4D necesitan cuatro ecos como mínimo. El rango reducido puede modificar la curva de decaimiento. El motor NUFFT se configura en Parámetros. Cada algoritmo usa la misma escala para todos sus ecos en NPY y DICOM. El percentil y la amplificación por eco solo cambian los PNG.")}
                </p>
              )}
            </fieldset>

            {/* Parámetros de reconstrucción (R4): colapsable, abre con el perfil */}
            {paramCampos.length > 0 && (
              <ParametrosReconstruccionPanel
                campos={paramCampos}
                valores={parametros}
                defectos={paramDefectos}
                base={paramBase}
                onChange={setParametros}
              />
            )}

            {launchError && (
              <p className="text-sm text-red-600 bg-red-50 rounded-lg px-3 py-2">
                {launchError}
              </p>
            )}

            <button
              onClick={handleLaunch}
              disabled={launching || !inputPath.trim() || !jobName.trim()
                || (tipoRecon === 'cartesiana' && !datFile)
                || apiStatus !== 'ok'}
              className="flex items-center justify-center gap-2 rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <MdPlayArrow className="h-5 w-5" />
              {launching ? uiText("Lanzando…") : uiText("Paso 3 — Lanzar reconstrucción")}
            </button>
          </div>
        </Card>

        {/* Estado del job */}
        <Card extra="p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-base font-bold text-navy-700 dark:text-white">
              {uiText("Estado del job")}
            </h3>
            {jobId && (
              <button
                onClick={fetchJob}
                className="flex items-center gap-1 text-xs text-brand-500 hover:underline"
              >
                <MdRefresh className="h-4 w-4" /> {uiText("Actualizar")}
              </button>
            )}
          </div>

          {!jobId && (
            <div className="flex flex-col items-center justify-center h-32 text-gray-400 text-sm">
              <MdWaves className="h-10 w-10 mb-2 opacity-30" />
              {uiText("Lanza una reconstrucción para ver el progreso aquí.")}
            </div>
          )}

          {jobId && !job && (
            <div className="flex items-center gap-2 text-sm text-gray-500 animate-pulse">
              <MdAccessTime /> {uiText("Esperando respuesta…")}
            </div>
          )}

          {job && <JobStatusCard job={job} />}
        </Card>
      </div>

      {/* ── Explorador de resultados ──────────────────────────────────────── */}
      <Card extra="p-5">
        <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
          <h3 className="text-base font-bold text-navy-700 dark:text-white">
            {uiText("Explorador de resultados")}
          </h3>
          <button
            onClick={() => ReconstruccionRadialService.listDates().then(setDates).catch(() => {})}
            className="flex items-center gap-1 text-xs text-brand-500 hover:underline"
          >
            <MdRefresh className="h-4 w-4" /> {uiText("Refrescar fechas")}
          </button>
        </div>

        {dates.length === 0 ? (
          <p className="text-sm text-gray-400 text-center py-6">
            {uiText("No hay resultados disponibles todavía.")}
          </p>
        ) : (
          <div className="flex flex-col gap-5">

            {/* Selector de fecha */}
            <div className="flex flex-wrap gap-2">
              {dates.map((d) => (
                <button
                  key={d}
                  onClick={() => setSelectedDate(d)}
                  className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
                    selectedDate === d
                      ? 'bg-brand-500 text-white'
                      : 'bg-gray-100 text-gray-600 hover:bg-gray-200 dark:bg-navy-700 dark:text-gray-300'
                  }`}
                >
                  {d}
                </button>
              ))}
            </div>

            {/* Lista de reconstrucciones */}
            {selectedDate && reconstructions.length > 0 && (
              <div className="flex flex-col gap-2">
                <p className="text-sm font-medium text-gray-500">
                  {uiText("Reconstrucciones del")} {selectedDate}
                </p>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  {reconstructions.map((r) => {
                    const reconHostPath = hostResultsDir
                      ? `${hostResultsDir}/${selectedDate}/${r.reconstruction_id}`
                      : '';
                    const isCopied = copiedRecon === r.reconstruction_id;
                    return (
                      <div
                        key={r.reconstruction_id}
                        className={`rounded-xl border transition-colors ${
                          selectedRecon === r.reconstruction_id
                            ? 'border-brand-500 bg-brand-50 dark:bg-brand-500/10'
                            : 'border-gray-200 dark:border-navy-600'
                        }`}
                      >
                        <button
                          onClick={() => setSelectedRecon(r.reconstruction_id)}
                          className="w-full text-left p-3"
                        >
                          <p className="font-semibold text-sm text-navy-700 dark:text-white truncate">
                            {r.job_name}
                          </p>
                          <p className="text-xs text-gray-400 font-mono mt-0.5 truncate">
                            {r.reconstruction_id}
                          </p>
                          <div className="flex gap-1 mt-1.5 flex-wrap">
                            {r.algorithms_completed.map((a) => (
                              <span key={a} className="px-1.5 py-0.5 rounded bg-green-100 text-green-700 text-xs font-medium">
                                {a.toUpperCase()}
                              </span>
                            ))}
                          </div>
                        </button>
                        {reconHostPath && (
                          <div className="flex items-center gap-2 px-3 pb-2.5 border-t border-gray-100 dark:border-navy-600 pt-2">
                            <p className="text-xs font-mono text-gray-400 truncate flex-1" title={reconHostPath}>
                              {reconHostPath}
                            </p>
                            <button
                              onClick={() => {
                                navigator.clipboard.writeText(reconHostPath);
                                setCopiedRecon(r.reconstruction_id);
                                setTimeout(() => setCopiedRecon(null), 2000);
                              }}
                              className={`flex-shrink-0 text-xs px-2 py-0.5 rounded transition-colors ${
                                isCopied
                                  ? 'bg-green-100 text-green-600'
                                  : 'bg-brand-50 text-brand-500 hover:bg-brand-100'
                              }`}
                            >
                              {isCopied ? uiText("✓ Copiado") : uiText("Copiar")}
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Visor de imágenes */}
            {loadingDetail && (
              <div className="text-sm text-gray-400 animate-pulse py-4 text-center">
                {uiText("Cargando archivos…")}
              </div>
            )}

            {detail && !loadingDetail && (
              <div>
                <p className="text-sm font-medium text-gray-500 mb-3">
                  {uiText("Imágenes —")} {detail.job_name}
                </p>
                <ImageViewer detail={detail} date={selectedDate} />

                {/* Parámetros con los que se produjo ESTA reconstrucción (R4).
                    Del metadata.json que sirve nginx — sin esto, dos salidas
                    del mismo input serían indistinguibles. */}
                {detailMeta?.parametros_usados && (
                  <div className="mt-4 rounded-xl border border-gray-200 bg-gray-50 p-3 dark:border-navy-600 dark:bg-navy-800">
                    <p className="text-xs font-semibold text-gray-600 dark:text-gray-300">
                      {uiText("Parámetros de esta reconstrucción")}
                    </p>
                    <ul className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-500 dark:text-gray-400">
                      {paramCampos
                        .filter(c => detailMeta.parametros_usados![c.clave] != null)
                        .map(c => (
                          <li key={c.clave}>
                            {c.etiqueta}:{' '}
                            <b className="font-mono">{String(detailMeta.parametros_usados![c.clave])}{c.unidad}</b>
                          </li>
                        ))}
                    </ul>
                    {detailMeta.created_at && (
                      <p className="mt-1.5 text-[11px] text-gray-400">
                        {uiText("Generada el")} {new Date(detailMeta.created_at).toLocaleString(currentRegion())}
                      </p>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </Card>

    </div>
  );
}
