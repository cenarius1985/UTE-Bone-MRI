'use client';

import { useUiText } from 'components/Language';
/**
 * /admin/otras-reconstrucciones — Módulo LIBRE (PRD 09).
 *
 * Bloques:
 *   1. Subir k-space (+ trayectoria opcional) — npy/h5/mat
 *   2. Prompt libre + Analizar (huella) + Sugerir (asistente LLM)
 *   3. Configuración EDITABLE (dims por eje, orden, dtype, trayectoria,
 *      motor) — arranca con defaults o con la propuesta del asistente
 *   4. Recetas (semillas + guardadas; aplicar en un clic)
 *   5. Lanzar + estado del job
 *   6. Historial de jobs libres
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import Card from 'components/card';
import {
  MdUpload, MdAutoAwesome, MdPlayArrow, MdRefresh, MdCheckCircle, MdError,
  MdAccessTime, MdScience, MdBookmark, MdInfo, MdDelete,
} from 'react-icons/md';
import {
  OtrasReconstruccionesService as S,
  type ArchivoSubido, type JobLibre, type Propuesta, type Receta,
} from 'services/otras-reconstrucciones.service';

const ROLES = ['kx', 'ky', 'kz', 'bobina', 'slice', 'frame'] as const;
type Rol = typeof ROLES[number];

const DTYPES: Propuesta['dtype_interpretacion'][] = [
  'complex', 'real', 'real_imag_2up', 'real_imag_interleaved',
];
const TRAJ_TIPOS: Propuesta['trayectoria']['tipo'][] = [
  'cartesiana', 'radial', 'espiral', 'archivo', 'auto',
];
const ALGORITMOS: { id: Propuesta['motor']['algoritmo']; label: string; cart: boolean }[] = [
  { id: 'epi_full', label: 'EPI · Fourier completo', cart: true },
  { id: 'epi_pocs', label: 'EPI · Fourier parcial (POCS)', cart: true },
  { id: 'fft', label: 'FFT (IFFT + SoS · cartesiano)', cart: true },
  { id: 'sense', label: 'SENSE (Walsh + adaptado)', cart: true },
  { id: 'rss', label: 'RSS (adjoint NUFFT + SoS)', cart: false },
  { id: 'cs', label: 'CS (TV + ADMM)', cart: false },
];

const CONFIG_DEFECTO: Propuesta = {
  dims: {}, orden: 'C', dtype_interpretacion: 'complex',
  trayectoria: { tipo: 'cartesiana', params: {} },
  motor: { algoritmo: 'fft', im_size: 256, density: 'pipe', max_iter: 50 },
  confianza: 0, razonamiento: '', inciertos: [],
};

const inputCls = 'w-full rounded-lg border border-gray-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-2.5 py-1.5 text-sm text-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500';

export default function OtrasReconstruccionesPage() {
  const uiText = useUiText();
  // ── 1. Subidas ──
  const [subidos, setSubidos] = useState<ArchivoSubido[]>([]);
  const [uploadId, setUploadId] = useState('');
  const [ksName, setKsName] = useState('');
  const [trajName, setTrajName] = useState('');
  const [subiendo, setSubiendo] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  // ── 2. Huella + asistente ──
  const [prompt, setPrompt] = useState('');
  const [huella, setHuella] = useState<Record<string, unknown> | null>(null);
  const [analizando, setAnalizando] = useState(false);
  const [sugiriendo, setSugiriendo] = useState(false);
  const [msgIA, setMsgIA] = useState<string | null>(null);

  // ── 3. Config editable ──
  const [config, setConfig] = useState<Propuesta>(CONFIG_DEFECTO);
  const [ndim, setNdim] = useState(0);
  const [shape, setShape] = useState<number[]>([]);

  // ── 4. Recetas ──
  const [recetas, setRecetas] = useState<Receta[]>([]);
  const [nombreReceta, setNombreReceta] = useState('');
  const [recetaAplicada, setRecetaAplicada] = useState<string | null>(null);

  // ── 5. Job ──
  const [jobName, setJobName] = useState('');
  const [launching, setLaunching] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<{ status: string; progress: number; error_msg: string | null; algorithms_completed: string[] } | null>(null);

  // ── 6. Historial ──
  const [historial, setHistorial] = useState<JobLibre[]>([]);

  const cargarRecetas = useCallback(() => {
    S.recetas().then((r) => setRecetas(r.recetas)).catch(() => {});
  }, []);
  const cargarHistorial = useCallback(() => {
    S.historial().then((r) => setHistorial(r.jobs)).catch(() => {});
  }, []);
  useEffect(() => { cargarRecetas(); cargarHistorial(); }, [cargarRecetas, cargarHistorial]);

  // Polling del job
  useEffect(() => {
    if (!jobId) return;
    const t = setInterval(async () => {
      try {
        const j = await S.getJob(jobId);
        setJob(j);
        if (j.status === 'done' || j.status === 'error') {
          clearInterval(t);
          cargarHistorial();
        }
      } catch { clearInterval(t); }
    }, 4000);
    return () => clearInterval(t);
  }, [jobId, cargarHistorial]);

  // ── Acciones ──
  const subir = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setSubiendo(true); setMsgIA(null);
    try {
      const { archivos } = await S.upload(Array.from(files));
      setSubidos(archivos);
      setUploadId(archivos[0].upload_id);
      const ks = archivos.find((a) => /\.(npy|h5|hdf5|mat)$/i.test(a.name) && !/traj|ktraj/i.test(a.name))
        ?? archivos[0];
      setKsName(ks.name);
      const tr = archivos.find((a) => a.name !== ks.name && /traj|ktraj/i.test(a.name));
      setTrajName(tr ? tr.name : '');
      setHuella(null); setConfig(CONFIG_DEFECTO);
    } catch (e) {
      setMsgIA(`Error subiendo: ${e instanceof Error ? e.message : e}`);
    } finally { setSubiendo(false); }
  };

  const analizar = async () => {
    if (!uploadId || !ksName) return;
    setAnalizando(true); setMsgIA(null);
    try {
      const h = await S.analyze(uploadId, ksName, trajName || undefined);
      setHuella(h);
      setShape((h.shape as number[]) ?? []);
      setNdim((h.ndim as number) ?? 0);
      if (h.epi) {
        const epi = h.epi as { Nx: number; Ny: number; AcquiredLines: number };
        setConfig({ ...CONFIG_DEFECTO, dims: { frame: 0, slice: 1, ky: 2, kx: 3 },
          motor: { ...CONFIG_DEFECTO.motor, algoritmo: epi.AcquiredLines === epi.Ny ? 'epi_full' : 'epi_pocs',
            epi_nx: epi.Nx, epi_ny: epi.Ny, max_iter: 24 } });
        setTrajName('');
        setRecetaAplicada(null);
      }
    } catch (e) {
      setMsgIA(`Error analizando: ${e instanceof Error ? e.message : e}`);
    } finally { setAnalizando(false); }
  };

  const sugerir = async () => {
    if (!huella || !prompt.trim()) { setMsgIA('Sube y analiza el dato, y escribe un prompt.'); return; }
    setSugiriendo(true); setMsgIA(null);
    try {
      const r = await S.suggest(huella, prompt.trim());
      if (r.ok && r.propuesta) {
        setConfig(r.propuesta);
        setMsgIA(`Propuesta aplicada (confianza ${(r.propuesta.confianza * 100).toFixed(0)}%). Revísala y ajusta lo que quieras.`);
      } else {
        setMsgIA(`Asistente no disponible (${r.error ?? 'sin detalle'}) — configura manualmente, todo es editable.`);
      }
    } catch (e) {
      setMsgIA(`Asistente falló: ${e instanceof Error ? e.message : e} — modo manual.`);
    } finally { setSugiriendo(false); }
  };

  const lanzar = async () => {
    if (!uploadId || !ksName || !jobName.trim()) return;
    setLaunching(true); setMsgIA(null);
    try {
      const r = await S.launch({
        job_name: jobName.trim(), upload_id: uploadId, kspace: ksName,
        trayectoria: trajName || null, config,
        receta_id: recetaAplicada, prompt: prompt || null,
      });
      setJobId(r.job_id); setJob(null);
    } catch (e) {
      setMsgIA(`Error lanzando: ${e instanceof Error ? e.message : e}`);
    } finally { setLaunching(false); }
  };

  const aplicarReceta = (r: Receta) => {
    setConfig(r.config);
    setRecetaAplicada(r.id);
    setMsgIA(`Receta «${r.nombre}» aplicada — ajusta y lanza.`);
  };

  const guardarComoReceta = async () => {
    if (!nombreReceta.trim()) return;
    try {
      await S.guardarReceta(nombreReceta.trim(), config, 'manual', job?.status === 'done' ? 'acertó' : null);
      setNombreReceta('');
      cargarRecetas();
      setMsgIA('Receta guardada.');
    } catch (e) {
      setMsgIA(`Error guardando receta: ${e instanceof Error ? e.message : e}`);
    }
  };

  // Helpers de config
  const setDim = (eje: number, rol: Rol | '') => {
    setConfig((c) => {
      const dims = { ...c.dims };
      Object.keys(dims).forEach((k) => { if (dims[k] === eje) delete dims[k]; });
      if (rol) dims[rol] = eje;
      return { ...c, dims };
    });
  };
  const rolDe = (eje: number): Rol | '' => {
    const e = Object.entries(config.dims).find(([, v]) => v === eje);
    return e ? (e[0] as Rol) : '';
  };

  return (
    <div className="flex flex-col gap-5">
      <Card extra="p-5">
        <div className="flex items-center gap-2 mb-1">
          <MdScience className="h-6 w-6 text-brand-500" />
          <h1 className="text-xl font-bold text-navy-700 dark:text-white">{uiText("Otras Reconstrucciones")}</h1>
        </div>
        <p className="text-sm text-gray-500 dark:text-gray-400">
          {uiText("Reconstrucción libre: inyectá tu k-space (.npy/.h5/.mat) o un .dat Siemens cartesiano (se extrae automáticamente con el lector iterativo y el protocolo Phoenix alimenta al asistente), declará —o dejá que la IA proponga— dimensiones y trayectoria, y reconstruí con fft/SENSE (cartesiano) o RSS/CS (radial/espiral). Las configuraciones que funcionan se guardan como recetas.")}
        </p>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* ── 1+2. Datos + asistente ── */}
        <Card extra="p-5 flex flex-col gap-4">
          <h3 className="font-bold text-navy-700 dark:text-white text-sm uppercase tracking-wide">{uiText("1 · Datos")}</h3>
          <div
            onClick={() => fileRef.current?.click()}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => { e.preventDefault(); subir(e.dataTransfer.files); }}
            className="border-2 border-dashed border-gray-300 dark:border-navy-600 rounded-xl p-6 text-center cursor-pointer hover:border-brand-400 transition-colors"
          >
            <MdUpload className="h-8 w-8 mx-auto text-gray-400 mb-2" />
            <p className="text-sm text-gray-500 dark:text-gray-400">
              {subiendo ? uiText("Subiendo…") : uiText("Arrastrá o hacé clic para subir k-space o .dat (y trayectoria opcional)")}
            </p>
            <input ref={fileRef} type="file" multiple hidden
              accept=".npy,.h5,.hdf5,.mat,.npz,.dat"
              onChange={(e) => subir(e.target.files)} />
          </div>

          {subidos.length > 0 && (
            <div className="flex flex-col gap-2">
              <label className="text-xs font-medium text-gray-500">K-space</label>
              <select className={inputCls} value={ksName} onChange={(e) => setKsName(e.target.value)}>
                {subidos.map((a) => <option key={a.name} value={a.name}>{a.name} ({a.size_mb} MB)</option>)}
              </select>
              <label className="text-xs font-medium text-gray-500">{uiText("Trayectoria (opcional)")}</label>
              <select className={inputCls} value={trajName} onChange={(e) => setTrajName(e.target.value)}>
                <option value="">{uiText("— ninguna / generador —")}</option>
                {subidos.filter((a) => a.name !== ksName).map((a) => (
                  <option key={a.name} value={a.name}>{a.name}</option>
                ))}
              </select>
            </div>
          )}

          <div className="flex gap-2">
            <button onClick={analizar} disabled={!ksName || analizando}
              className="flex-1 rounded-lg bg-gray-100 dark:bg-navy-700 px-3 py-2 text-sm font-medium text-navy-700 dark:text-white disabled:opacity-40 hover:bg-gray-200 dark:hover:bg-navy-600">
              {analizando ? uiText("Analizando…") : uiText("Analizar dato")}
            </button>
            {huella && (
              <span className="flex items-center gap-1 text-xs text-gray-500 bg-gray-50 dark:bg-navy-800 rounded-lg px-2">
                <MdInfo className="h-3.5 w-3.5" />
                shape [{shape.join(' × ')}] · {String(huella.es_complejo ? 'complejo' : 'real')}
                {huella.trayectoria ? ` · traj: ${String((huella.trayectoria as Record<string, unknown>).tipo)}` : ''}
              </span>
            )}
          </div>

          <h3 className="font-bold text-navy-700 dark:text-white text-sm uppercase tracking-wide pt-2 border-t border-gray-100 dark:border-navy-700">
            {uiText("2 · Asistente IA")}
          </h3>
          <textarea className={inputCls + ' min-h-[70px]'} placeholder={uiText("Describí el dato: «creo que es un cine radial de corazón, 12 frames, no sé el orden de los ejes»…")}
            value={prompt} onChange={(e) => setPrompt(e.target.value)} />
          <button onClick={sugerir} disabled={!huella || sugiriendo}
            className="flex items-center justify-center gap-2 rounded-lg bg-brand-500 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40 hover:opacity-90">
            <MdAutoAwesome className="h-4 w-4" />
            {sugiriendo ? uiText("Consultando al modelo…") : uiText("Sugerir configuración")}
          </button>
          {msgIA && (
            <p className="text-xs text-brand-700 dark:text-brand-300 bg-brand-50 dark:bg-brand-900/20 rounded-lg px-3 py-2">{msgIA}</p>
          )}
          {config.razonamiento && (
            <div className="text-xs text-gray-500 bg-gray-50 dark:bg-navy-800 rounded-lg px-3 py-2">
              <p className="font-semibold mb-1">{uiText("Razonamiento del asistente (confianza")} {(config.confianza * 100).toFixed(0)}%):</p>
              <p>{config.razonamiento}</p>
              {config.inciertos?.length > 0 && (
                <p className="mt-1 text-amber-600">{uiText("A confirmar:")} {config.inciertos.join(' · ')}</p>
              )}
            </div>
          )}
        </Card>

        {/* ── 3. Config editable ── */}
        <Card extra="p-5 flex flex-col gap-4">
          <h3 className="font-bold text-navy-700 dark:text-white text-sm uppercase tracking-wide">
            {uiText("3 · Configuración")} {recetaAplicada && <span className="text-brand-500 normal-case font-normal">{uiText("(receta aplicada)")}</span>}
          </h3>

          {ndim === 0 ? (
            <p className="text-xs text-gray-400">{uiText("Analizá el dato (o aplicá una receta) para configurar.")}</p>
          ) : (
            <>
              <div>
                <p className="text-xs font-medium text-gray-500 mb-1">{uiText("Dimensiones — un rol por eje (puede quedar vacío)")}</p>
                <div className="grid grid-cols-2 gap-2">
                  {Array.from({ length: ndim }, (_, eje) => (
                    <label key={eje} className="flex items-center gap-2 text-xs">
                      <span className="font-mono w-20 text-gray-500">{uiText("eje")} {eje} <span className="text-gray-400">({shape[eje]})</span></span>
                      <select className={inputCls} value={rolDe(eje)} onChange={(e) => setDim(eje, e.target.value as Rol | '')}>
                        <option value="">—</option>
                        {ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
                      </select>
                    </label>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <label className="text-xs font-medium text-gray-500">{uiText("Orden del archivo")}
                  <select className={inputCls} value={config.orden} onChange={(e) => setConfig({ ...config, orden: e.target.value as 'C' | 'F' })}>
                    <option value="C">C (numpy)</option>
                    <option value="F">F (MATLAB)</option>
                  </select>
                </label>
                <label className="text-xs font-medium text-gray-500">dtype
                  <select className={inputCls} value={config.dtype_interpretacion}
                    onChange={(e) => setConfig({ ...config, dtype_interpretacion: e.target.value as Propuesta['dtype_interpretacion'] })}>
                    {DTYPES.map((d) => <option key={d} value={d}>{d}</option>)}
                  </select>
                </label>
              </div>

              <div>
                <label className="text-xs font-medium text-gray-500">{uiText("Trayectoria")}</label>
                <select className={inputCls} value={config.trayectoria.tipo}
                  onChange={(e) => setConfig({ ...config, trayectoria: { tipo: e.target.value as Propuesta['trayectoria']['tipo'], params: {} } })}>
                  {TRAJ_TIPOS.map((t) => <option key={t} value={t}>{t}{t === 'archivo' || t === 'auto' ? uiText(" (usa la subida)") : ''}</option>)}
                </select>
                {config.trayectoria.tipo === 'radial' && (
                  <div className="grid grid-cols-3 gap-2 mt-2">
                    <input type="number" className={inputCls} placeholder="spokes (64)" defaultValue={64}
                      onBlur={(e) => setConfig({ ...config, trayectoria: { ...config.trayectoria, params: { ...config.trayectoria.params, spokes: +e.target.value } } })} />
                    <input type="number" className={inputCls} placeholder={uiText("puntos (256)")} defaultValue={256}
                      onBlur={(e) => setConfig({ ...config, trayectoria: { ...config.trayectoria, params: { ...config.trayectoria.params, puntos: +e.target.value } } })} />
                    <select className={inputCls} defaultValue="true"
                      onChange={(e) => setConfig({ ...config, trayectoria: { ...config.trayectoria, params: { ...config.trayectoria.params, golden: e.target.value === 'true' } } })}>
                      <option value="true">golden-angle</option>
                      <option value="false">{uiText("equidistante")}</option>
                    </select>
                  </div>
                )}
                {config.trayectoria.tipo === 'espiral' && (
                  <div className="grid grid-cols-3 gap-2 mt-2">
                    <input type="number" className={inputCls} placeholder={uiText("vueltas (8)")} defaultValue={8}
                      onBlur={(e) => setConfig({ ...config, trayectoria: { ...config.trayectoria, params: { ...config.trayectoria.params, vueltas: +e.target.value } } })} />
                    <input type="number" className={inputCls} placeholder={uiText("puntos (1024)")} defaultValue={1024}
                      onBlur={(e) => setConfig({ ...config, trayectoria: { ...config.trayectoria, params: { ...config.trayectoria.params, puntos: +e.target.value } } })} />
                    <input type="number" className={inputCls} placeholder="interleaves (1)" defaultValue={1}
                      onBlur={(e) => setConfig({ ...config, trayectoria: { ...config.trayectoria, params: { ...config.trayectoria.params, interleaves: +e.target.value } } })} />
                  </div>
                )}
              </div>

              <div className="grid grid-cols-2 gap-2">
                <label className="text-xs font-medium text-gray-500">{uiText("Algoritmo")}
                  <select className={inputCls} value={config.motor.algoritmo}
                    onChange={(e) => setConfig({ ...config, motor: { ...config.motor, algoritmo: e.target.value as Propuesta['motor']['algoritmo'] } })}>
                    {ALGORITMOS.map((a) => (
                      <option key={a.id} value={a.id}>
                        {uiText(a.label)} {config.trayectoria.tipo === 'cartesiana' ? (a.cart ? '' : uiText("(⚠ no-cartesiano)")) : (a.cart ? uiText("(⚠ cartesiano)") : '')}
                      </option>
                    ))}
                  </select>
                </label>
                {config.motor.algoritmo.startsWith('epi_') ? (
                  <div className="col-span-2 space-y-2">
                    <p className="text-xs">{uiText("Sube epi_signal.h5 y analiza para leer la matriz y los ejes. Sin trayectoria externa. Para matrices complejas usa ky descendente y kx alterno, primero positivo.")}</p>
                    <div className="grid grid-cols-2 gap-2">
                      {(['epi_nx', 'epi_ny'] as const).map(key => (
                        <label key={key}>{key === 'epi_nx' ? 'Nx' : 'Ny'}
                          <input type="number" className={inputCls} min={2}
                            disabled={!!huella?.epi}
                            value={config.motor[key] ?? (key === 'epi_nx' ? 128 : 392)}
                            onChange={e => setConfig({...config, motor: {...config.motor, [key]: +e.target.value}})} />
                        </label>
                      ))}
                    </div>
                  </div>
                ) : (
                <label className="text-xs font-medium text-gray-500">{uiText("Matriz")}
                  <select className={inputCls} value={config.motor.im_size}
                    onChange={(e) => setConfig({ ...config, motor: { ...config.motor, im_size: +e.target.value } })}>
                    {[128, 256, 512].map((n) => <option key={n} value={n}>{n}×{n}</option>)}
                  </select>
                </label>
                )}
                {config.trayectoria.tipo !== 'cartesiana' && (
                  <label className="text-xs font-medium text-gray-500">{uiText("Motor NUFFT")}
                    <select className={inputCls} value={config.motor.engine ?? 'cuda'}
                      onChange={(e) => setConfig({ ...config, motor: { ...config.motor, engine: e.target.value as 'cuda' | 'mrireco' } })}>
                      <option value="cuda">NFFT.jl · CUDA</option>
                      <option value="mrireco">MRIReco.jl · CUDA</option>
                    </select>
                  </label>
                )}
                <label className="text-xs font-medium text-gray-500">{uiText("Densidad (no-cartesiano)")}
                  <select disabled={config.motor.algoritmo.startsWith('epi_')} className={inputCls} value={config.motor.density}
                    onChange={(e) => setConfig({ ...config, motor: { ...config.motor, density: e.target.value as 'pipe' | 'none' } })}>
                    <option value="pipe">Pipe-Menon</option>
                    <option value="none">{uiText("ninguna")}</option>
                  </select>
                </label>
                <label className="text-xs font-medium text-gray-500">{uiText(config.motor.algoritmo === 'epi_pocs' ? 'Iteraciones POCS' : 'Iteraciones (cs/sense)')}
                  <input type="number" disabled={config.motor.algoritmo === 'epi_full'} className={inputCls} value={config.motor.max_iter}
                    onChange={(e) => setConfig({ ...config, motor: { ...config.motor, max_iter: +e.target.value } })} />
                </label>
              </div>
            </>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* ── 4. Recetas ── */}
        <Card extra="p-5 flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-navy-700 dark:text-white text-sm uppercase tracking-wide flex items-center gap-1.5">
              <MdBookmark className="h-4 w-4 text-brand-500" /> {uiText("4 · Recetas")}
            </h3>
            <button onClick={cargarRecetas} className="text-brand-500 hover:opacity-70"><MdRefresh className="h-4 w-4" /></button>
          </div>
          <div className="flex flex-col gap-1.5 max-h-56 overflow-y-auto pr-1">
            {recetas.map((r) => (
              <div key={r.id} className="flex items-center gap-2 rounded-lg border border-gray-200 dark:border-navy-600 px-3 py-2">
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium text-navy-700 dark:text-white truncate">{r.nombre}</p>
                  <p className="text-[11px] text-gray-400">
                    {r.fuente === 'semilla' ? uiText("semilla") : `${r.fuente}${r.veredicto ? ` · ${r.veredicto}` : ''}`}
                    {r.usos ? uiText(" · {{0}} usos", r.usos) : ''}
                    {' · '}{r.config.motor.algoritmo} / {r.config.trayectoria.tipo}
                  </p>
                </div>
                <button onClick={() => aplicarReceta(r)}
                  className="text-xs px-2 py-1 rounded-md bg-brand-50 dark:bg-brand-900/30 text-brand-600 dark:text-brand-300 hover:bg-brand-100">
                  {uiText("Aplicar")}
                </button>
                {r.fuente !== 'semilla' && (
                  <button onClick={async () => { await S.borrarReceta(r.id); cargarRecetas(); }}
                    className="text-gray-400 hover:text-red-500"><MdDelete className="h-4 w-4" /></button>
                )}
              </div>
            ))}
          </div>
          <div className="flex gap-2">
            <input className={inputCls} placeholder={uiText("Nombre de la receta (config actual)")} value={nombreReceta} onChange={(e) => setNombreReceta(e.target.value)} />
            <button onClick={guardarComoReceta} disabled={!nombreReceta.trim()}
              className="rounded-lg bg-gray-100 dark:bg-navy-700 px-3 text-sm font-medium text-navy-700 dark:text-white disabled:opacity-40">
              {uiText("Guardar")}
            </button>
          </div>
        </Card>

        {/* ── 5. Lanzar + job ── */}
        <Card extra="p-5 flex flex-col gap-3">
          <h3 className="font-bold text-navy-700 dark:text-white text-sm uppercase tracking-wide">{uiText("5 · Lanzar")}</h3>
          <input className={inputCls} placeholder={uiText("Nombre del job (p.ej. cine_corazon_01)")} value={jobName} onChange={(e) => setJobName(e.target.value)} />
          <button onClick={lanzar} disabled={launching || !ksName || !jobName.trim()}
            className="flex items-center justify-center gap-2 rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40 hover:opacity-90">
            <MdPlayArrow className="h-5 w-5" />
            {launching ? uiText("Lanzando…") : uiText("Reconstruir")}
          </button>
          {jobId && (
            <div className="rounded-xl border border-gray-200 dark:border-navy-600 p-3 flex flex-col gap-2">
              {!job && <p className="text-xs text-gray-400 animate-pulse flex items-center gap-1"><MdAccessTime /> {uiText("esperando…")}</p>}
              {job && (
                <>
                  <div className="flex items-center gap-2 text-sm">
                    {job.status === 'done' && <MdCheckCircle className="h-5 w-5 text-green-500" />}
                    {job.status === 'error' && <MdError className="h-5 w-5 text-red-500" />}
                    {(job.status === 'running' || job.status === 'queued') && <MdAccessTime className="h-5 w-5 text-brand-500 animate-pulse" />}
                    <span className="font-medium">{uiText(job.status)}</span>
                    {job.status !== 'done' && job.status !== 'error' && (
                      <span className="ml-auto text-xs text-gray-400">{job.progress}%</span>
                    )}
                  </div>
                  <div className="h-2 bg-gray-100 dark:bg-navy-700 rounded-full overflow-hidden">
                    <div className="h-full bg-brand-500 transition-all" style={{ width: `${job.status === 'done' ? 100 : job.progress}%` }} />
                  </div>
                  {job.error_msg && <p className="text-xs text-red-600">{job.error_msg}</p>}
                  {job.status === 'done' && (
                    <p className="text-xs text-green-600">
                      {job.algorithms_completed.join(', ')} {uiText("— ver el resultado en")}
                      <a className="ml-1 underline" href={`/admin/reconstruccion-radial`} target="_blank" rel="noreferrer">{uiText("Reconstrucción MRI → Explorador")}</a>
                    </p>
                  )}
                </>
              )}
            </div>
          )}

          <h3 className="font-bold text-navy-700 dark:text-white text-sm uppercase tracking-wide pt-2 border-t border-gray-100 dark:border-navy-700 mt-2">{uiText("6 · Historial")}</h3>
          <div className="flex flex-col gap-1.5 max-h-44 overflow-y-auto pr-1">
            {historial.length === 0 && <p className="text-xs text-gray-400">{uiText("sin jobs libres aún")}</p>}
            {historial.map((j) => (
              <div key={j.job_id} className="flex items-center gap-2 text-xs rounded-lg bg-gray-50 dark:bg-navy-800 px-3 py-2">
                <span className="font-mono text-gray-400">{(j.created_at ?? '').slice(0, 16).replace('T', ' ')}</span>
                <span className="font-medium text-navy-700 dark:text-white truncate">{j.job_name}</span>
                <span className="ml-auto text-gray-400">{j.algorithms_completed.join(',')} · {j.n_slices ?? '?'} img</span>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
