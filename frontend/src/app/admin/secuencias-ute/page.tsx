'use client';

import { EpiGenerator } from 'components/admin/koma/EpiControls';
import { currentRegion, useUiText } from 'components/Language';
import type { JSX } from 'react';
import { useState, useEffect, useCallback, useMemo } from 'react';
import Swal from 'sweetalert2';
import Card from 'components/card';
import {
  MdBolt,
  MdCheckCircle,
  MdError,
  MdAccessTime,
  MdDownload,
  MdRefresh,
  MdPlayArrow,
  MdInfo,
  MdMenuBook,
  MdExpandMore,
  MdExpandLess,
  MdTune,
  MdList,
  MdWarning,
  MdTerminal,
  MdDelete,
} from 'react-icons/md';
import { SecuenciasUTEService } from 'services/secuencias-ute.service';
import ParametrosSecuenciaPanel from 'components/admin/secuencias-ute/parametrosSecuenciaPanel';
import type {
  SequenceJobResponse,
  SequenceFileInfo,
  ValidationResult,
  BatchSequenceResult,
  SeqParamCampo,
  SequenceMetadata,
} from 'types/sequence.types';

// ── Constantes ────────────────────────────────────────────────────────────────

const POLL_MS = 5000;

const NX0_OPTIONS = [100, 200, 300, 400, 500, 600] as const;

const CS_OPTIONS: { value: number; label: string }[] = [
  { value: 1.0, label: '100% — Sin aceleración (Nyquist completo)' },
  { value: 0.8, label: '80%  — Aceleración 1.25x' },
  { value: 0.5, label: '50%  — Aceleración 2x' },
  { value: 0.3, label: '30%  — Aceleración 3.33x' },
  { value: 0.2, label: '20%  — Aceleración 5x' },
];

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

function ValidationPanel({ v }: { v: ValidationResult }) {
  const uiText = useUiText();
  const [logOpen, setLogOpen] = useState(false);
  const hasIssues = !v.timing_ok || v.errors.length > 0 || v.warnings.length > 0;

  if (!hasIssues && !v.console_log) return null;

  return (
    <div className="flex flex-col gap-2 mt-1">
      {/* Errores de timing */}
      {v.errors.length > 0 && (
        <div className="rounded-lg bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 px-3 py-2">
          <p className="text-xs font-semibold text-red-700 dark:text-red-400 flex items-center gap-1.5 mb-1">
            <MdError className="h-3.5 w-3.5 flex-shrink-0" />
            {uiText("Errores de timing (")}{v.errors.length})
          </p>
          <ul className="flex flex-col gap-0.5">
            {v.errors.map((e, i) => (
              <li key={i} className="text-xs text-red-600 dark:text-red-300 font-mono leading-tight">
                • {e}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Warnings de hardware */}
      {v.warnings.length > 0 && (
        <div className="rounded-lg bg-yellow-50 dark:bg-yellow-900/20 border border-yellow-200 dark:border-yellow-700 px-3 py-2">
          <p className="text-xs font-semibold text-yellow-700 dark:text-yellow-400 flex items-center gap-1.5 mb-1">
            <MdWarning className="h-3.5 w-3.5 flex-shrink-0" />
            {uiText("Advertencias de hardware (")}{v.warnings.length})
          </p>
          <ul className="flex flex-col gap-0.5">
            {v.warnings.map((w, i) => (
              <li key={i} className="text-xs text-yellow-700 dark:text-yellow-300 leading-tight">
                • {w}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Límites del sistema */}
      {v.hardware_limits && (v.hardware_limits.max_grad_mT_m || v.hardware_limits.max_slew_T_m_s) && (
        <div className="flex gap-3 text-xs text-gray-500 dark:text-gray-400 font-mono px-1">
          <span>Grad: <strong className="text-navy-700 dark:text-gray-200">{v.hardware_limits.max_grad_mT_m} mT/m</strong></span>
          <span>Slew: <strong className="text-navy-700 dark:text-gray-200">{v.hardware_limits.max_slew_T_m_s} T/m/s</strong></span>
        </div>
      )}

      {/* Log de consola colapsable */}
      {v.console_log && (
        <div>
          <button
            onClick={() => setLogOpen((o) => !o)}
            className="flex items-center gap-1.5 text-xs text-gray-500 hover:text-brand-500 transition-colors"
          >
            <MdTerminal className="h-3.5 w-3.5" />
            {logOpen ? uiText("Ocultar log") : uiText("Ver log de consola")}
            {logOpen ? <MdExpandLess className="h-3.5 w-3.5" /> : <MdExpandMore className="h-3.5 w-3.5" />}
          </button>
          {logOpen && (
            <pre className="mt-1.5 max-h-40 overflow-y-auto rounded-lg bg-gray-900 text-green-400 text-xs font-mono px-3 py-2 leading-relaxed whitespace-pre-wrap">
              {v.console_log}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}

function BatchResultsPanel({ results }: { results: BatchSequenceResult[] }) {
  const uiText = useUiText();
  const [expanded, setExpanded] = useState<number | null>(null);

  const okCount   = results.filter((r) => r.validation?.timing_ok !== false && !r.validation?.warnings?.length).length;
  const warnCount = results.filter((r) => r.validation?.timing_ok !== false && (r.validation?.warnings?.length ?? 0) > 0).length;
  const errCount  = results.filter((r) => r.validation?.timing_ok === false).length;

  return (
    <div className="flex flex-col gap-2">
      {/* Resumen */}
      <div className="flex items-center gap-3 px-1 py-1.5 rounded-lg bg-gray-50 dark:bg-navy-700 text-xs font-medium flex-wrap">
        <span className="text-gray-500">{results.length} {uiText("secuencias:")}</span>
        <span className="flex items-center gap-1 text-green-600">
          <MdCheckCircle className="h-3.5 w-3.5" /> {okCount} OK
        </span>
        {warnCount > 0 && (
          <span className="flex items-center gap-1 text-yellow-600">
            <MdWarning className="h-3.5 w-3.5" /> {warnCount} {uiText("advertencia")}{warnCount !== 1 ? 's' : ''}
          </span>
        )}
        {errCount > 0 && (
          <span className="flex items-center gap-1 text-red-600">
            <MdError className="h-3.5 w-3.5" /> {errCount} error{errCount !== 1 ? 'es' : ''} timing
          </span>
        )}
      </div>

      {/* Filas por TE */}
      <div className="flex flex-col gap-1 max-h-80 overflow-y-auto pr-1">
        {results.map((r, i) => {
          const v = r.validation;
          const hasError = v?.timing_ok === false;
          const hasWarn  = !hasError && (v?.warnings?.length ?? 0) > 0;
          const isOpen   = expanded === i;

          const rowColor = hasError
            ? 'border-red-200 dark:border-red-800 bg-red-50/50 dark:bg-red-900/10'
            : hasWarn
              ? 'border-yellow-200 dark:border-yellow-800 bg-yellow-50/50 dark:bg-yellow-900/10'
              : 'border-gray-200 dark:border-navy-600';

          const icon = hasError
            ? <MdError className="h-3.5 w-3.5 text-red-500 flex-shrink-0" />
            : hasWarn
              ? <MdWarning className="h-3.5 w-3.5 text-yellow-500 flex-shrink-0" />
              : <MdCheckCircle className="h-3.5 w-3.5 text-green-500 flex-shrink-0" />;

          return (
            <div key={i} className={`rounded-lg border transition-colors ${rowColor}`}>
              {/* Fila compacta — siempre visible */}
              <button
                onClick={() => setExpanded(isOpen ? null : i)}
                className="w-full flex items-center gap-2 px-3 py-2 text-left"
              >
                {icon}
                <span className="font-mono text-xs font-semibold text-navy-700 dark:text-white w-24 flex-shrink-0">
                  TE {r.te_us.toLocaleString()} µs
                </span>
                {v?.hardware_limits && (
                  <span className="text-xs text-gray-400 font-mono flex-1 truncate">
                    {v.hardware_limits.max_grad_mT_m} mT/m · {v.hardware_limits.max_slew_T_m_s} T/m/s
                  </span>
                )}
                {(hasError || hasWarn) && (
                  <span className={`text-xs flex-shrink-0 ${hasError ? 'text-red-500' : 'text-yellow-600'}`}>
                    {hasError
                      ? `${v?.errors?.length} error${(v?.errors?.length ?? 0) !== 1 ? 'es' : ''}`
                      : uiText("{{0}} advert.", v?.warnings?.length)
                    }
                  </span>
                )}
                <span className="flex-shrink-0 text-gray-400">
                  {isOpen ? <MdExpandLess className="h-4 w-4" /> : <MdExpandMore className="h-4 w-4" />}
                </span>
              </button>

              {/* Detalle expandido */}
              {isOpen && (
                <div className="px-3 pb-3 flex flex-col gap-2 border-t border-gray-200 dark:border-navy-600 pt-2">
                  {/* Errores */}
                  {(v?.errors?.length ?? 0) > 0 && (
                    <div>
                      <p className="text-xs font-semibold text-red-600 mb-1">{uiText("Errores de timing")}</p>
                      {v!.errors.map((e, ei) => (
                        <p key={ei} className="text-xs text-red-500 font-mono leading-tight">• {e}</p>
                      ))}
                    </div>
                  )}
                  {/* Warnings */}
                  {(v?.warnings?.length ?? 0) > 0 && (
                    <div>
                      <p className="text-xs font-semibold text-yellow-700 mb-1">{uiText("Advertencias")}</p>
                      {v!.warnings.map((w, wi) => (
                        <p key={wi} className="text-xs text-yellow-600 leading-tight">• {w}</p>
                      ))}
                    </div>
                  )}
                  {/* Archivos */}
                  {r.files.length > 0 && (
                    <div className="flex flex-col gap-1">
                      {r.files.map((f) => <FileRow key={f.filename} file={f} />)}
                    </div>
                  )}
                  {/* Console log */}
                  {v?.console_log && (
                    <pre className="max-h-32 overflow-y-auto rounded-lg bg-gray-900 text-green-400 text-xs font-mono px-3 py-2 leading-relaxed whitespace-pre-wrap">
                      {v.console_log}
                    </pre>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function JobStatusCard({ job, motor }: { job: SequenceJobResponse; motor: 'pypulseq' | 'komamri' }) {
  const uiText = useUiText();
  const statusCfg: Record<string, { color: string; label: string }> = {
    PENDING:                  { color: 'text-yellow-600', label: 'En cola' },
    RUNNING:                  { color: 'text-blue-600',   label: 'Generando…' },
    COMPLETED:                { color: 'text-green-600',  label: 'Completado' },
    COMPLETED_WITH_WARNINGS:  { color: 'text-yellow-600', label: 'Completado con advertencias' },
    COMPLETED_WITH_ERRORS:    { color: 'text-orange-600', label: 'Completado con errores de timing' },
    FAILED:                   { color: 'text-red-600',    label: 'Error' },
  };
  const s = statusCfg[job.status] ?? statusCfg.PENDING;

  const seqFiles  = job.files.filter((f) => f.file_type === 'seq');
  const npzFiles  = job.files.filter((f) => f.file_type === 'npz');

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <span className={`font-bold text-lg ${s.color}`}>{uiText(s.label)}</span>
        <span className="text-xs text-gray-400 font-mono">{job.job_id}</span>
      </div>

      {job.status === 'RUNNING' && (
        <p className="text-sm text-gray-500 animate-pulse">
          {motor === 'komamri'
            ? uiText("Ejecutando motor KomaMRI (Julia)…")
            : uiText("Ejecutando pipeline PyPulseq…")}
        </p>
      )}

      {['COMPLETED', 'COMPLETED_WITH_WARNINGS', 'COMPLETED_WITH_ERRORS'].includes(job.status) && job.files.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <p className="text-sm text-green-600 font-medium">
            {seqFiles.length} {uiText("secuencia")}{seqFiles.length !== 1 ? 's' : ''} {uiText("generada")}{seqFiles.length !== 1 ? 's' : ''}
          </p>
          {/* Batch: acordeón por TE */}
          {job.batch_results && job.batch_results.length > 0 ? (
            <BatchResultsPanel results={job.batch_results} />
          ) : (
            /* Secuencia única: lista simple */
            <div className="max-h-40 overflow-y-auto flex flex-col gap-1 pr-1">
              {seqFiles.map((f) => <FileRow key={f.filename} file={f} />)}
              {npzFiles.map((f) => <FileRow key={f.filename} file={f} />)}
            </div>
          )}
        </div>
      )}

      {job.status === 'FAILED' && (
        <p className="text-sm text-red-600 bg-red-50 rounded p-2 font-mono text-xs">
          {uiText(job.error) ?? uiText("Error desconocido")}
        </p>
      )}

      {/* Panel de validación */}
      {job.validation && <ValidationPanel v={job.validation} />}

      <div className="text-xs text-gray-400 space-y-0.5">
        <div>{uiText("Creado:")} {new Date(job.created_at).toLocaleString(currentRegion())}</div>
        {job.completed_at && (
          <div>{uiText("Finalizado:")} {new Date(job.completed_at).toLocaleString(currentRegion())}</div>
        )}
      </div>
    </div>
  );
}

function FileRow({ file }: { file: SequenceFileInfo }) {
  const isSeq = file.file_type === 'seq';
  const kb = (file.size_bytes / 1024).toFixed(0);
  const mb = (file.size_bytes / (1024 * 1024)).toFixed(1);
  const sizeLabel = file.size_bytes > 1_000_000 ? `${mb} MB` : `${kb} KB`;

  return (
    <a
      href={file.download_url}
      download
      className="flex items-center gap-2 rounded-lg border border-gray-200 dark:border-navy-600 px-3 py-2 text-xs hover:border-brand-400 transition-colors group"
    >
      <MdDownload className="h-4 w-4 text-brand-500 flex-shrink-0 group-hover:scale-110 transition-transform" />
      <span className="flex-1 font-mono truncate text-navy-700 dark:text-gray-200">
        {file.filename}
      </span>
      <span className={`flex-shrink-0 px-1.5 py-0.5 rounded text-xs font-medium ${
        isSeq
          ? 'bg-brand-100 text-brand-700 dark:bg-brand-500/20 dark:text-brand-300'
          : 'bg-gray-100 text-gray-600 dark:bg-navy-700 dark:text-gray-400'
      }`}>
        {file.file_type.toUpperCase()}
      </span>
      <span className="flex-shrink-0 text-gray-400">{sizeLabel}</span>
    </a>
  );
}

// ── Página principal ──────────────────────────────────────────────────────────



export default function SecuenciasUTEPage() {
  const uiText = useUiText();
  const [apiStatus, setApiStatus] = useState<'loading' | 'ok' | 'error'>('loading');
  const [docsOpen, setDocsOpen]   = useState(false);

  // Modo: secuencia única vs batch
  const [batchMode, setBatchMode] = useState(false);

  // Motor de compilación (PRD 16): pypulseq = clásico (dwell uniforme);
  // komamri = core Julia en koma-api con ramp sampling REAL en el .seq
  const [motor, setMotor] = useState<'pypulseq' | 'komamri'>('pypulseq');

  // Parámetros comunes
  // FOV abre en 180 mm = default del schema (S1: antes abría en 160 y el
  // usuario que no tocaba nada mandaba 160 por la UI y 180 por curl).
  const [fovMm, setFovMm]                   = useState(180);
  const [Nx0, setNx0]                       = useState(500);
  const [alpha, setAlpha]                   = useState(20);
  const [sliceMm, setSliceMm]               = useState(10);
  const [trMs, setTrMs]                     = useState(60);
  const [csFactor, setCsFactor]             = useState(1.0);

  // Modo único
  const [teUs, setTeUs]                     = useState(12200);

  // Modo batch
  const [teStartUs, setTeStartUs]           = useState(100);
  const [teEndUs, setTeEndUs]               = useState(12200);
  const [teStepUs, setTeStepUs]             = useState(1000);

  const [launching, setLaunching]           = useState(false);
  const [launchError, setLaunchError]       = useState<string | null>(null);

  // Job activo
  const [jobId, setJobId]                   = useState<string | null>(null);
  const [job, setJob]                       = useState<SequenceJobResponse | null>(null);
  const [polling, setPolling]               = useState(false);

  // Explorador de jobs
  const [allJobs, setAllJobs]               = useState<SequenceJobResponse[]>([]);
  const [historyError, setHistoryError] = useState(false);
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const matches = useMemo(() => {
    const terms = query.trim().toLowerCase().split(/\s+/);
    if (!query.trim()) return allJobs;
    return allJobs.filter(job => {
      const pf = (job.params as Record<string, unknown>).pfEighths;
      const text = [
        job.job_id, job.created_at, new Date(job.created_at).toLocaleDateString('es-CL'),
        pf == null ? 'UTE' : 'EPI Blipped ' + pf + '/8 ' + (pf === 8 ? 'FFT' : 'POCS'),
        ...job.files.map(file => file.filename), job.files.length ? 'metadata.json' : '',
      ].join(' ').toLowerCase();
      return terms.every(term => text.includes(term));
    });
  }, [allJobs, query]);
  const pages = Math.max(1, Math.ceil(matches.length / pageSize));
  const currentPage = Math.min(page, pages);
  const offset = (currentPage - 1) * pageSize;
  const visibleJobs = matches.slice(offset, offset + pageSize);
  const [loadingJobs, setLoadingJobs]       = useState(false);
  const [selectedJob, setSelectedJob]       = useState<string | null>(null);

  // ── Calcular número de secuencias en batch ────────────────────────────────
  const batchCount = batchMode
    ? Math.max(0, Math.floor((teEndUs - teStartUs) / teStepUs) + 1)
    : 1;

  const fovValid = fovMm >= 140 && fovMm <= 200;

  const batchValid = (batchMode
    ? teStartUs > 0 && teEndUs > teStartUs && teStepUs > 0 &&
      teEndUs <= 25000 && batchCount <= 50
    : teUs > 0 && teUs <= 25000) && fovValid;

  // ── Parámetros avanzados (S4): catálogo + valores + perfil base ──────────
  const [paramCampos, setParamCampos] = useState<SeqParamCampo[]>([]);
  const [paramDefectos, setParamDefectos] = useState<Record<string, number>>({});
  const [parametros, setParametros] = useState<Record<string, number>>({});
  const [paramBase, setParamBase] = useState<Record<string, number>>({});
  // Metadata de jobs del explorador (para el visor de parámetros usados)
  const [jobMetas, setJobMetas] = useState<Record<string, SequenceMetadata>>({});

  // El CATÁLOGO viene en unidades de display (ms/µs/mT/m) pero los VALORES
  // del backend (defectos, perfil, metadata) están en unidades internas (s).
  // Factor por clave = defecto_display / defecto_interno; sin mezclar escalas
  // el panel mostraría "0.0005 ms" y el backend recibiría 500 ms.
  const factoresDisplay = useMemo(() => {
    const f: Record<string, number> = {};
    for (const c of paramCampos) {
      const interno = paramDefectos[c.clave];
      f[c.clave] = interno ? c.defecto / interno : 1;
    }
    return f;
  }, [paramCampos, paramDefectos]);

  const aDisplay = useCallback((vals: Record<string, number>) =>
    Object.fromEntries(Object.entries(vals).map(([k, v]) => [k, v * (factoresDisplay[k] ?? 1)])),
    [factoresDisplay]);
  const aInterno = useCallback((vals: Record<string, number>) =>
    Object.fromEntries(Object.entries(vals).map(([k, v]) => [k, v / (factoresDisplay[k] ?? 1)])),
    [factoresDisplay]);

  // ── Health check + catálogo de parámetros al montar ─────────────────────
  useEffect(() => {
    SecuenciasUTEService.healthCheck()
      .then(() => {
        setApiStatus('ok');
        loadAllJobs();
        // Catálogo (defectos/rangos/notas) + perfil guardado como valores
        // iniciales del panel. Si algo falla, el panel no se renderiza y el
        // launch va sin params = defectos.
        SecuenciasUTEService.getParametrosDefaults()
          .then(({ defectos, campos }) => {
            setParamDefectos(defectos);
            setParamCampos(campos);
            // A display una vez conocido el factor (defectos sirve de ancla)
            const enDisplay = Object.fromEntries(
              Object.entries(defectos).map(([k, v]) => {
                const c = campos.find(x => x.clave === k);
                const f = v ? (c?.defecto ?? v) / v : 1;
                return [k, v * f];
              }));
            setParametros(prev => (Object.keys(prev).length ? prev : enDisplay));
            SecuenciasUTEService.getParametrosProfile()
              .then(resp => {
                const vals = Object.fromEntries(
                  Object.entries(resp.valores).map(([k, v]) => {
                    const c = campos.find(x => x.clave === k);
                    const interno = defectos[k];
                    const f = interno ? (c?.defecto ?? interno) / interno : 1;
                    return [k, v * f];
                  }));
                setParametros(vals);
                setParamBase(vals);
              })
              .catch(() => setParamBase(enDisplay));
          })
          .catch(() => {});
      })
      .catch(() => setApiStatus('error'));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadAllJobs = useCallback(() => {
    setHistoryError(false);
    setLoadingJobs(true);
    SecuenciasUTEService.listJobs()
      .then(({ jobs }) => setAllJobs(jobs))
      .catch(() => setHistoryError(true))
      .finally(() => setLoadingJobs(false));
  }, []);

  // ── Polling del job activo ────────────────────────────────────────────────
  const fetchJob = useCallback(async () => {
    if (!jobId) return;
    try {
      const data = await SecuenciasUTEService.getJob(jobId);
      setJob(data);
      if (['COMPLETED', 'COMPLETED_WITH_WARNINGS', 'COMPLETED_WITH_ERRORS', 'FAILED'].includes(data.status)) {
        setPolling(false);
        loadAllJobs();
      }
    } catch {
      setPolling(false);
    }
  }, [jobId, loadAllJobs]);

  useEffect(() => {
    if (!jobId || !polling) return;
    fetchJob();
    const interval = setInterval(fetchJob, POLL_MS);
    return () => clearInterval(interval);
  }, [jobId, polling, fetchJob]);

  // ── Lanzar generación ─────────────────────────────────────────────────────
  const handleLaunch = async () => {
    setLaunchError(null);
    setLaunching(true);
    setJob(null);
    try {
      const commonParams = {
        motor,
        fov:                    fovMm / 1000,
        Nx0,
        oversamplingRadial:     1.0,
        cs_undersampling_factor: csFactor,
        alpha,
        sliceThickness:         sliceMm / 1000,
        TR:                     trMs / 1000,
      };
      // Parámetros avanzados EXPLÍCITOS siempre que el catálogo cargó:
      // el backend aplicaría defaults igual, pero mandarlos deja registro
      // exacto de lo pedido (mismo criterio que priors T2* / reconstrucción).
      // Se envían en unidades INTERNAS (el panel trabaja en display).
      const avanzados = paramCampos.length > 0 ? { params: aInterno(parametros) } : {};

      let res;
      if (batchMode) {
        res = await SecuenciasUTEService.generateBatch({
          ...commonParams,
          te_start_us: teStartUs,
          te_end_us:   teEndUs,
          te_step_us:  teStepUs,
          ...avanzados,
        });
      } else {
        res = await SecuenciasUTEService.generate({
          ...commonParams,
          minRF_to_ADC_time_us: teUs,
          ...avanzados,
        });
      }

      setJobId(res.job_id);
      setPolling(true);
      // Sticky (S4): lo usado pasa a ser el default del SIGUIENTE lanzamiento.
      // Fire-and-forget: si falla, el job ya salió bien.
      if (paramCampos.length > 0) {
        SecuenciasUTEService.putParametrosProfile(aInterno(parametros)).catch(() => {});
      }
    } catch (err: unknown) {
      setLaunchError(err instanceof Error ? err.message : 'Error al lanzar la generación');
    } finally {
      setLaunching(false);
    }
  };

  // ── Render ─────────────────────────────────────────────────────────────────
  return (
    <div className="flex flex-col gap-5 mt-3">

      {/* ── Header ──────────────────────────────────────────────────────────── */}
      <Card extra="w-full p-5">
        <div className="flex items-start justify-between gap-4 flex-wrap">
          <div className="flex items-center gap-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-brand-500 text-white flex-shrink-0">
              <MdBolt className="h-7 w-7" />
            </div>
            <div>
              <h2 className="text-xl font-bold text-navy-700 dark:text-white">
                {uiText("Generación de Secuencias UTE-2D")}
              </h2>
              <p className="text-sm text-gray-500 mt-0.5">
                Radial-Out · Compressed Sensing ·{' '}
                {motor === 'komamri'
                  ? 'KomaMRI 0.15 (Julia) · ramp sampling t² real'
                  : 'PyPulseq 1.4'}{' '}
                · Siemens 0.55 T
              </p>
            </div>
          </div>
          <StatusBadge status={apiStatus} />
        </div>
      </Card>

      <Card extra="w-full p-5">
        <details>
          <summary className="cursor-pointer font-semibold">EPI Blipped · Julia/KomaMRI · FFT / POCS</summary>
          <EpiGenerator onSaved={id => {
            setQuery('');
            setPage(1);
            setSelectedJob(id);
            loadAllJobs();
          }} />
        </details>
      </Card>

      {/* ── Guía de uso (colapsable) ──────────────────────────────────────── */}
      <Card extra="w-full overflow-hidden">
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
              {uiText("— Parámetros, restricciones, barrido TE y estructura de archivos")}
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

        {docsOpen && (
          <div className="px-5 pb-5 border-t border-gray-100 dark:border-navy-600">
            <ol className="flex flex-col gap-4 mt-4">
              {[
                {
                  paso: '1',
                  titulo: 'Parámetros principales',
                  desc: 'Configura los parámetros físicos de la secuencia UTE:\n• FOV: 140–200 mm — ambos límites inclusive (típico clínico 160–180 mm, por defecto 180 mm).\n  · Fuera de 140–200 mm la API rechaza el job (HTTP 422).\n  · Fuera de 160–180 mm el job se ejecuta pero la UI marca advertencia.\n• Nx0: resolución base, múltiplo de 100\n• Alpha: ángulo de inversión (°), típico 20°\n• Grosor corte: en mm, típico 10 mm\n• TR: tiempo de repetición en ms, típico 60 ms\n• Factor CS: porcentaje de rayos Nyquist a adquirir (1.0 = sin aceleración)',
                  code: 'FOV = 180 mm  | Nx0 = 500   (rango FOV: 140–200 mm)\nAlpha = 20°  | Grosor = 10 mm\nTR = 60 ms   | CS = 100% (sin aceleración)',
                },
                {
                  paso: '2',
                  titulo: 'Tiempo de eco (TE) — restricción crítica',
                  desc: 'El TE (minRF_to_ADC_time) define el tiempo mínimo desde el pulso RF hasta el inicio del ADC. Se expresa siempre en microsegundos (µs).\n\nRestricciones:\n• Mínimo: > 0 µs\n• Máximo: ≤ 25 000 µs (25 ms)\n• Valores típicos UTE: 100–12 200 µs\n\nPara secuencia única: un valor de TE.\nPara batch: rango TE_inicio → TE_fin con paso (todos en µs).',
                  code: 'Secuencia única: TE = 12 200 µs\nBatch (10 sec): TE 1000 → 10000 µs, paso 1000 µs',
                },
                {
                  paso: '3',
                  titulo: 'Lanzar y hacer polling',
                  desc: 'El endpoint retorna inmediatamente con status PENDING (202 Accepted). La generación ocurre en background con el motor seleccionado (PyPulseq o KomaMRI/Julia). El estado se actualiza automáticamente cada 5 s hasta COMPLETED o FAILED.',
                  code: 'POST /api/sequences/api/v1/generate\n→ { job_id: "20260323_143025_a1b2c3", status: "PENDING" }\n\nGET /api/sequences/api/v1/jobs/{job_id}\n→ { status: "COMPLETED", files: [...] }',
                },
                {
                  paso: '4',
                  titulo: 'Descargar archivos generados',
                  desc: 'Cada secuencia genera dos archivos:\n• .seq  → archivo Pulseq para el escáner Siemens\n• _ktraj.npz → trayectoria k-space para la reconstrucción (ktraj_adc_x/y, ktraj_x/y, t_adc, etc.)\n\nnginx sirve estos archivos DIRECTAMENTE desde el volumen ./secuencias/ sin pasar por FastAPI.',
                  code: 'secuencias/2026-03-23/143025_a1b2c3/\n  UTE2DCS_..._FOV180mm_Nx501_a20deg_TR60ms_TE12200us_CS100pct_acc1.0x.seq\n  UTE2DCS_..._ktraj.npz\n  metadata.json',
                },
              ].map(({ paso, titulo, desc, code }) => (
                <li key={paso} className="flex gap-4">
                  <div className="flex-shrink-0 flex h-8 w-8 items-center justify-center rounded-full bg-brand-500 text-white text-sm font-bold">
                    {paso}
                  </div>
                  <div className="flex flex-col gap-1.5 pt-0.5">
                    <p className="font-semibold text-navy-700 dark:text-white text-sm">{uiText(titulo)}</p>
                    <p className="text-sm text-gray-500 leading-relaxed whitespace-pre-line">{uiText(desc)}</p>
                    <pre className="bg-gray-50 dark:bg-navy-700 rounded-lg px-3 py-2 text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed">
                      {uiText(code)}
                    </pre>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        )}
      </Card>

      {/* ── Panel de generación ───────────────────────────────────────────────── */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">

        {/* Formulario de parámetros */}
        <Card extra="p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-base font-bold text-navy-700 dark:text-white flex items-center gap-2">
              <MdTune className="h-5 w-5 text-brand-500" />
              {uiText("Parámetros de la secuencia")}
            </h3>
            {/* Toggle single / batch */}
            <div className="flex rounded-lg border border-gray-200 dark:border-navy-600 overflow-hidden text-xs font-medium">
              <button
                onClick={() => setBatchMode(false)}
                className={`px-3 py-1.5 transition-colors ${
                  !batchMode
                    ? 'bg-brand-500 text-white'
                    : 'bg-white dark:bg-navy-700 text-gray-600 dark:text-gray-300 hover:bg-gray-50'
                }`}
              >
                {uiText("Única")}
              </button>
              <button
                onClick={() => setBatchMode(true)}
                className={`px-3 py-1.5 transition-colors ${
                  batchMode
                    ? 'bg-brand-500 text-white'
                    : 'bg-white dark:bg-navy-700 text-gray-600 dark:text-gray-300 hover:bg-gray-50'
                }`}
              >
                {uiText("Batch TE")}
              </button>
            </div>
          </div>

          <div className="flex flex-col gap-3">

            {/* Fila FOV / Nx0 */}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">
                  FOV (mm) <span className="text-gray-400 font-normal">{uiText("— rango 140–200 mm")}</span>
                </label>
                <input
                  type="number" min={140} max={200} step={1}
                  value={fovMm || ''}
                  onChange={(e) => {
                    const raw = e.target.value;
                    if (raw === '') { setFovMm(0); return; }
                    const n = parseInt(raw, 10);
                    setFovMm(Number.isFinite(n) ? n : 0);
                  }}
                  className={`w-full rounded-xl border px-3 py-2 text-sm text-navy-700 dark:text-white bg-white dark:bg-navy-700 focus:outline-none focus:ring-2 focus:ring-brand-500 ${
                    fovMm < 140 || fovMm > 200
                      ? 'border-red-400'
                      : (fovMm < 160 || fovMm > 180)
                        ? 'border-yellow-400'
                        : 'border-gray-200 dark:border-navy-600'
                  }`}
                />
                {(fovMm < 140 || fovMm > 200) && (
                  <p className="text-xs text-red-500 mt-1">
                    {uiText("FOV fuera de rango: debe estar entre 140 y 200 mm (ambos inclusive).")}
                  </p>
                )}
                {fovMm >= 140 && fovMm <= 200 && (fovMm < 160 || fovMm > 180) && (
                  <p className="text-xs text-yellow-600 mt-1">
                    {uiText("Advertencia: FOV fuera del rango clínico típico (160–180 mm). Permitido, pero verifique resolución y gradientes.")}
                  </p>
                )}
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">{uiText("Nx0 (resolución)")}</label>
                <select
                  value={Nx0}
                  onChange={(e) => setNx0(Number(e.target.value))}
                  className="w-full rounded-xl border border-gray-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-3 py-2 text-sm text-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
                >
                  {NX0_OPTIONS.map((v) => (
                    <option key={v} value={v}>{v}</option>
                  ))}
                </select>
              </div>
            </div>

            {/* Fila Alpha / Grosor */}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">Alpha (°)</label>
                <input
                  type="number" min={1} max={90} step={1}
                  value={alpha}
                  onChange={(e) => setAlpha(Number(e.target.value))}
                  className="w-full rounded-xl border border-gray-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-3 py-2 text-sm text-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">{uiText("Grosor corte (mm)")}</label>
                <input
                  type="number" min={1} max={50} step={1}
                  value={sliceMm}
                  onChange={(e) => setSliceMm(Number(e.target.value))}
                  className="w-full rounded-xl border border-gray-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-3 py-2 text-sm text-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
                />
              </div>
            </div>

            {/* TR / CS factor */}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">TR (ms)</label>
                <input
                  type="number" min={1} max={500} step={1}
                  value={trMs}
                  onChange={(e) => setTrMs(Number(e.target.value))}
                  className="w-full rounded-xl border border-gray-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-3 py-2 text-sm text-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">{uiText("Factor CS")}</label>
                <select
                  value={csFactor}
                  onChange={(e) => setCsFactor(Number(e.target.value))}
                  className="w-full rounded-xl border border-gray-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-3 py-2 text-sm text-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
                >
                  {CS_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{uiText(o.label)}</option>
                  ))}
                </select>
              </div>
            </div>

            {/* Motor de compilación (PRD 16) — aditivo: pypulseq queda intacto */}
            <div>
              <label className="block text-xs font-medium text-gray-500 mb-1">
                {uiText("Motor de compilación del .seq")}
              </label>
              <select
                value={motor}
                onChange={(e) => setMotor(e.target.value as 'pypulseq' | 'komamri')}
                className="w-full rounded-xl border border-gray-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-3 py-2 text-sm text-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
              >
                <option value="pypulseq">{uiText("PyPulseq — clásico (dwell uniforme)")}</option>
                <option value="komamri">{uiText("KomaMRI (Julia) — ramp sampling real")}</option>
              </select>
              {motor === 'komamri' && (
                <p className="mt-1.5 text-[11px] leading-snug text-amber-600 dark:text-amber-400">
                  {uiText("Un evento ADC por muestra de rampa con su dwell exacto: el patrón cuadrático (Δk constante) viaja REALMENTE en el .seq. El archivo crece (~decenas de MB a Nx 500) y el .seq no lo relee PyPulseq.")}
                </p>
              )}
            </div>

            {/* TE — único o batch */}
            <div className="rounded-xl border border-gray-200 dark:border-navy-600 p-3 flex flex-col gap-2.5">
              <p className="text-xs font-semibold text-navy-700 dark:text-white">
                {uiText("Tiempo de eco (TE) — máx 25 000 µs")}
              </p>

              {!batchMode ? (
                <div>
                  <label className="block text-xs font-medium text-gray-500 mb-1">TE (µs)</label>
                  <input
                    type="number" min={1} max={25000} step={100}
                    value={teUs}
                    onChange={(e) => setTeUs(Number(e.target.value))}
                    className={`w-full rounded-xl border px-3 py-2 text-sm text-navy-700 dark:text-white bg-white dark:bg-navy-700 focus:outline-none focus:ring-2 focus:ring-brand-500 ${
                      teUs > 25000 ? 'border-red-400' : 'border-gray-200 dark:border-navy-600'
                    }`}
                  />
                  {teUs > 25000 && (
                    <p className="text-xs text-red-500 mt-1">{uiText("TE supera el máximo de 25 000 µs")}</p>
                  )}
                </div>
              ) : (
                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label className="block text-xs font-medium text-gray-500 mb-1">{uiText("TE inicio (µs)")}</label>
                    <input
                      type="number" min={1} max={25000} step={100}
                      value={teStartUs}
                      onChange={(e) => setTeStartUs(Number(e.target.value))}
                      className="w-full rounded-xl border border-gray-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-3 py-2 text-sm text-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-gray-500 mb-1">{uiText("TE fin (µs)")}</label>
                    <input
                      type="number" min={1} max={25000} step={100}
                      value={teEndUs}
                      onChange={(e) => setTeEndUs(Number(e.target.value))}
                      className="w-full rounded-xl border border-gray-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-3 py-2 text-sm text-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-gray-500 mb-1">{uiText("Paso (µs)")}</label>
                    <input
                      type="number" min={1} max={25000} step={100}
                      value={teStepUs}
                      onChange={(e) => setTeStepUs(Number(e.target.value))}
                      className="w-full rounded-xl border border-gray-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-3 py-2 text-sm text-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500"
                    />
                  </div>
                  <div className="col-span-3 flex items-center justify-between text-xs">
                    <span className={`font-medium ${batchCount > 50 ? 'text-red-500' : 'text-gray-500'}`}>
                      {batchCount} {uiText("secuencia")}{batchCount !== 1 ? 's' : ''} {uiText("a generar")}
                      {batchCount > 50 && uiText(" (máx 50)")}
                    </span>
                    {batchCount > 0 && batchCount <= 50 && (
                      <span className="text-gray-400 font-mono">
                        {teStartUs} → {teEndUs} µs
                      </span>
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Parámetros avanzados de la secuencia (S4): colapsable,
                abre con el perfil guardado */}
            {paramCampos.length > 0 && (
              <ParametrosSecuenciaPanel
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
              disabled={launching || !batchValid || apiStatus !== 'ok'}
              className="flex items-center justify-center gap-2 rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <MdPlayArrow className="h-5 w-5" />
              {launching
                ? uiText("Lanzando…")
                : batchMode
                  ? uiText("Generar {{0}} secuencia{{1}}", batchCount, batchCount !== 1 ? 's' : '')
                  : uiText("Generar secuencia")
              }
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
              <MdBolt className="h-10 w-10 mb-2 opacity-30" />
              {uiText("Lanza una generación para ver el estado aquí.")}
            </div>
          )}

          {jobId && !job && (
            <div className="flex items-center gap-2 text-sm text-gray-500 animate-pulse">
              <MdAccessTime /> {uiText("Esperando respuesta…")}
            </div>
          )}

          {job && <JobStatusCard job={job} motor={motor} />}
        </Card>
      </div>

      {/* ── Explorador de jobs ────────────────────────────────────────────────── */}
      <Card extra="p-5">
        <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
          <h3 id="history" className="scroll-mt-24 text-base font-bold text-navy-700 dark:text-white flex items-center gap-2">
            <MdList className="h-5 w-5 text-brand-500" />
            {uiText("Historial de generaciones")}
          </h3>
          <button
            onClick={loadAllJobs}
            className="flex items-center gap-1 text-xs text-brand-500 hover:underline"
          >
            <MdRefresh className={`h-4 w-4 ${loadingJobs ? 'animate-spin' : ''}`} /> {uiText("Refrescar")}
          </button>
        </div>

        <div className="mb-4 flex flex-wrap items-center gap-3 text-sm text-navy-700 dark:text-white">
          <input type="search" value={query}
            placeholder={uiText("Buscar por archivo, ID, fecha o secuencia")}
            aria-label={uiText("Buscar por archivo, ID, fecha o secuencia")}
            className="min-w-0 grow basis-72 rounded-lg border px-3 py-2 dark:border-navy-600 dark:bg-navy-900"
            onChange={e => { setQuery(e.target.value); setPage(1); }} />
          <label>{uiText("Por página")}
            <select value={pageSize} className="ml-2 rounded-lg border p-2 dark:bg-navy-900"
              onChange={e => { setPageSize(Number(e.target.value)); setPage(1); }}>
              {[10, 25, 50].map(n => <option key={n}>{n}</option>)}
            </select>
          </label>
          <span aria-live="polite">{matches.length ? offset + 1 : 0}–{offset + visibleJobs.length} / {matches.length}</span>
          <button type="button" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}
            className="rounded-lg border px-3 py-2 disabled:opacity-40">{uiText("Anterior")}</button>
          <span>{currentPage} / {pages}</span>
          <button type="button" disabled={currentPage === pages} onClick={() => setPage(currentPage + 1)}
            className="rounded-lg border px-3 py-2 disabled:opacity-40">{uiText("Siguiente")}</button>
        </div>
        {historyError && <p role="alert" className="text-red-500">{uiText("No se pudo cargar el historial. Vuelve a intentarlo.")}</p>}
        {!loadingJobs && !historyError && allJobs.length > 0 && matches.length === 0 &&
          <p className="py-6 text-center text-sm text-gray-500">{uiText("Sin coincidencias")}</p>}
        {loadingJobs && (
          <p className="text-sm text-gray-400 animate-pulse py-4 text-center">{uiText("Cargando jobs…")}</p>
        )}

        {!loadingJobs && !historyError && allJobs.length === 0 && (
          <p className="text-sm text-gray-400 text-center py-6">
            {uiText("No hay generaciones registradas todavía.")}
          </p>
        )}

        {!loadingJobs && allJobs.length > 0 && (
          <div className="flex flex-col gap-2">
            {visibleJobs.map((j) => {
              const statusCfg: Record<string, string> = {
                PENDING:                 'bg-yellow-100 text-yellow-700',
                RUNNING:                 'bg-blue-100 text-blue-700',
                COMPLETED:               'bg-green-100 text-green-700',
                COMPLETED_WITH_WARNINGS: 'bg-yellow-100 text-yellow-700',
                COMPLETED_WITH_ERRORS:   'bg-orange-100 text-orange-700',
                FAILED:                  'bg-red-100 text-red-700',
              };
              const statusLabel: Record<string, string> = {
                PENDING:                 'Pendiente',
                RUNNING:                 'Ejecutando',
                COMPLETED:               'Completado',
                COMPLETED_WITH_WARNINGS: 'Con advertencias',
                COMPLETED_WITH_ERRORS:   'Errores timing',
                FAILED:                  'Error',
              };

              const seqCount = j.files.filter((f) => f.file_type === 'seq').length;
              const p = j.params as Record<string, unknown>;

              return (
                <div key={j.job_id}>
                  <div
                    role="button"
                    aria-expanded={selectedJob === j.job_id}
                    tabIndex={0}
                    onClick={() => {
                      const nuevo = selectedJob === j.job_id ? null : j.job_id;
                      setSelectedJob(nuevo);
                      // Visor (S4): metadata del job — de aquí salen los
                      // parámetros con los que se generó. Fire-and-forget.
                      if (nuevo && j.files.length > 0 && !jobMetas[j.job_id]) {
                        fetch(SecuenciasUTEService.getMetadataUrl(j.files[0].download_url))
                          .then(r => (r.ok ? r.json() : Promise.reject(new Error('404'))))
                          .then((m: SequenceMetadata) =>
                            setJobMetas(prev => ({ ...prev, [j.job_id]: m })))
                          .catch(() => {});
                      }
                    }}
                    onKeyDown={(e) => { if (e.key === 'Enter') setSelectedJob(selectedJob === j.job_id ? null : j.job_id); }}
                    className={`w-full text-left p-3 rounded-xl border transition-colors cursor-pointer ${
                      selectedJob === j.job_id
                        ? 'border-brand-500 bg-brand-50 dark:bg-brand-500/10'
                        : 'border-gray-200 hover:border-brand-300 dark:border-navy-600 dark:hover:border-brand-400'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-3 flex-wrap">
                      <div className="min-w-0">
                        <p className="text-sm font-mono text-navy-700 dark:text-white truncate">
                          {j.job_id}
                        </p>
                        {j.files.length > 0 && (
                          <p className="mt-1 break-all text-xs text-brand-500">
                            {selectedJob === j.job_id ? uiText("Ocultar archivos") : uiText("Mostrar archivos")} ({j.files.length})
                            {' · '}{j.files.find(f => f.file_type === 'seq')?.filename ?? j.files[0].filename}
                          </p>
                        )}
                        <p className="text-xs text-gray-400 mt-0.5">
                          {new Date(j.created_at).toLocaleString(currentRegion())}
                          {seqCount > 0 && (
                            <span className="ml-2 text-brand-500">
                              {seqCount} .seq
                            </span>
                          )}
                          {p.pfEighths !== undefined && <span> · EPI Blipped {String(p.pfEighths)}/8</span>}
                          {p.minRF_to_ADC_time_us !== undefined && (
                            <span className="ml-2 font-mono">
                              TE {String(p.minRF_to_ADC_time_us)} µs
                            </span>
                          )}
                        </p>
                      </div>
                      <div className="flex items-center gap-2 flex-shrink-0">
                        <span className={`text-xs font-medium px-2 py-0.5 rounded-full ${statusCfg[j.status] ?? ''}`}>
                          {uiText(statusLabel[j.status]) ?? uiText(j.status)}
                        </span>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            Swal.fire({
                              title: uiText("Eliminar secuencia"),
                              text: uiText("Se eliminara esta generacion y sus archivos del servidor."),
                              icon: 'warning',
                              showCancelButton: true,
                              confirmButtonColor: '#E31A1A',
                              cancelButtonColor: '#6B7280',
                              confirmButtonText: uiText("Eliminar"),
                              cancelButtonText: uiText("Cancelar"),
                            }).then((result) => {
                              if (result.isConfirmed) {
                                SecuenciasUTEService.deleteJob(j.job_id)
                                  .then(() => { loadAllJobs(); Swal.fire({ icon: 'success', title: uiText("Eliminado"), timer: 1500, showConfirmButton: false }); })
                                  .catch((err) => Swal.fire({ icon: 'error', title: 'Error', text: uiText(err.message) }));
                              }
                            });
                          }}
                          className="p-1.5 rounded-lg text-gray-400 hover:text-red-600 hover:bg-red-100 dark:hover:bg-red-500/20 transition-colors"
                          title={uiText("Eliminar del historial")}
                        >
                          <MdDelete className="h-5 w-5" />
                        </button>
                      </div>
                    </div>
                  </div>

                  {/* Archivos del job seleccionado */}
                  {selectedJob === j.job_id && j.files.length > 0 && (
                    <div className="mt-1 ml-3 flex flex-col gap-1 border-l-2 border-brand-200 pl-3">
                      {j.files.map((f) => (
                        <FileRow key={f.filename} file={f} />
                      ))}
                      <a
                        href={SecuenciasUTEService.getMetadataUrl(
                          j.files[0].download_url,
                        )}
                        target="_blank"
                        rel="noreferrer"
                        className="flex items-center gap-1.5 text-xs text-brand-500 hover:underline mt-1"
                      >
                        <MdInfo className="h-3.5 w-3.5" /> metadata.json
                      </a>

                      {/* Parámetros avanzados con los que se generó ESTA
                          secuencia (S4) — del metadata.json (nginx), en
                          unidades de display. Jobs previos a S1 no los
                          tienen: el bloque simplemente no aparece. */}
                      {jobMetas[j.job_id]?.params?.rf_duration != null && (
                        <div className="mt-2 rounded-lg bg-gray-50 p-2 dark:bg-navy-800">
                          <p className="mb-1 text-[11px] font-semibold text-gray-600 dark:text-gray-300">
                            {uiText("Parámetros de esta secuencia")}
                          </p>
                          <ul className="flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-gray-500 dark:text-gray-400">
                            {paramCampos
                              .filter(c => {
                                const v = (jobMetas[j.job_id]!.params as unknown as Record<string, number | undefined>)[c.clave];
                                return v != null;
                              })
                              .map(c => {
                                const interno = (jobMetas[j.job_id]!.params as unknown as Record<string, number>)[c.clave];
                                return (
                                  <li key={c.clave}>
                                    {c.etiqueta}:{' '}
                                    <b className="font-mono">
                                      {+(interno * (factoresDisplay[c.clave] ?? 1)).toFixed(4)}
                                      {c.unidad ? ` ${c.unidad}` : ''}
                                    </b>
                                  </li>
                                );
                              })}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Card>

    </div>
  );
}
