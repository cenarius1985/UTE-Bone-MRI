'use client';

import { useUiText } from 'components/Language';
/**
 * MetaheuristicSegmentPanel
 * =========================
 * Reutiliza el flujo metaheurístico de /admin/segmentacion (todas sus opciones)
 * DENTRO del modo "Mapa T2" de análisis-t2, replicando su presentación
 * (stepper Segmentar→Máscara→Refinar, sliders, vista grande). Segmenta el hueso
 * cortical sobre la imagen ALINEADA y devuelve la máscara como coords para
 * alimentar /pixel-analysis.
 */

import { useGeometry, pairs, vertices } from 'components/admin/segmentacion/useGeometry';
import { useCallback, useEffect, useState } from 'react';
import { MdCheckCircle, MdUndo } from 'react-icons/md';

import ImageCanvas from 'components/admin/segmentacion/ImageCanvas';
import RoiPolygonCanvas from 'components/admin/segmentacion/RoiPolygonCanvas';
import type { Vertex } from 'components/admin/segmentacion/RoiPolygonCanvas';

import { SegmentacionService } from 'services/segmentacion.service';
import type {
  FillResponse,
  MaskResponse,
  SegJobResponse,
  SegmentationOptions,
  SmoothResponse,
} from 'types/segmentacion.types';

type Phase = 'params' | 'running' | 'levels' | 'refine';

interface Props {
  date: string;
  folder: string;
  algorithm: string;
  filename: string;                              // primer TE de la serie efectiva
  /**
   * image_type de la serie a segmentar: `magnitude_alineadas` (alineada) o
   * `magnitude` (cruda), según lo decidido en el paso 1. Debe coincidir con el
   * espacio que usará el pixel-analysis para que la máscara case 1:1.
   */
  imageType: string;
  imageUrl: string;                              // URL de la imagen (cruda o alineada)
  imageWidth: number;
  imageHeight: number;
  onConfirmed: (coords: [number, number][]) => void;
}

// ── Helpers de presentación (mismo estilo que /admin/segmentacion) ────────────

function Slider({ label, value, set, min, max, step = 1 }: {
  label: string; value: number; set: (n: number) => void; min: number; max: number; step?: number;
}) {
  const uiText = useUiText();
  return (
    <label className="block text-sm">
      <span className="flex justify-between">{uiText(label)} <b>{value}</b></span>
      <input type="range" min={min} max={max} step={step} value={value}
        onChange={e => set(Number(e.target.value))} className="mt-1 w-full accent-brand-500" />
    </label>
  );
}

function StepBar({ current }: { current: number }) {
  const uiText = useUiText();
  const labels = ['Segmentar', 'Máscara', 'Refinar'];
  return (
    <ol className="flex items-center gap-0 text-xs">
      {labels.map((label, i) => (
        <li key={label} className="flex items-center">
          <span className={`flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-bold ${
            i === current ? 'bg-brand-500 text-white'
              : i < current ? 'bg-green-500 text-white'
                : 'bg-gray-200 text-gray-500 dark:bg-navy-700'
          }`}>{i + 1}</span>
          <span className="ml-1 mr-2 text-gray-700 dark:text-white">{uiText(label)}</span>
          {i < labels.length - 1 && <span className="mr-2 text-gray-300">›</span>}
        </li>
      ))}
    </ol>
  );
}

// ──────────────────────────────────────────────────────────────────────────────

export default function MetaheuristicSegmentPanel({
  date, folder, algorithm, filename, imageType, imageUrl, imageWidth, imageHeight, onConfirmed,
}: Props) {
  const uiText = useUiText();
  const [phase, setPhase] = useState<Phase>('params');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [options, setOptions] = useState<SegmentationOptions | null>(null);
  const [metaheuristic, setMetaheuristic] = useState('HBA');
  const [objective, setObjective] = useState('Kapur');
  const [dimension, setDimension] = useState(5);
  const [mode, setMode] = useState<'PROD' | 'TEST'>('PROD');
  const [roiPolygon, setRoiPolygon] = useState<Vertex[]>([]);
  const search = useGeometry({date, folder, algorithm, aligned:imageType.endsWith('_alineadas'),
    width:imageWidth, height:imageHeight}, 'BUSQUEDA', {points:pairs(roiPolygon)}, v => setRoiPolygon(vertices(v.points)));
  const [segSeed, setSegSeed] = useState('42');
  const [robustPct, setRobustPct] = useState('1');

  const [segId, setSegId] = useState<string | null>(null);
  const [segJob, setSegJob] = useState<SegJobResponse | null>(null);
  const [selectedLevel, setSelectedLevel] = useState(0);

  const [mask, setMask] = useState<MaskResponse | null>(null);
  const [overlay, setOverlay] = useState<string | null>(null);
  const [refineVersion, setRefineVersion] = useState(0);       // cache-bust del overlay
  const [fillResp, setFillResp] = useState<FillResponse | null>(null);
  const [smoothResp, setSmoothResp] = useState<SmoothResponse | null>(null);
  const [closeKernel, setCloseKernel] = useState(3);
  const [keepMarrow, setKeepMarrow] = useState(true);
  const [openKernel, setOpenKernel] = useState(3);
  const [blurKsize, setBlurKsize] = useState(5);
  const [approxEps, setApproxEps] = useState(0);

  const stepIndex = phase === 'levels' ? 1 : phase === 'refine' ? 2 : 0;

  useEffect(() => {
    SegmentacionService.getOptions()
      .then(o => {
        setOptions(o);
        setMetaheuristic(o.defaults.metaheuristic);
        setObjective(o.defaults.objective);
        setDimension(o.defaults.dimension);
      })
      .catch(e => setError(e?.message ?? 'No se pudieron cargar las opciones'));
  }, []);

  // ── 1. Ejecutar ─────────────────────────────────────────────────────────────
  const run = useCallback(async () => {
    setError(null); setBusy(true);
    try {
      if (roiPolygon.length >= 3 && !(await search.save())) return;
      const launch = await SegmentacionService.runSegmentation({
        source_type: 'reconstruction',
        date, folder, algorithm,
        image_type: imageType, filename,
        metaheuristic, objective, dimension,
        pop_size: options?.defaults.pop_size ?? 30,
        epochs: options?.defaults.epochs ?? 50,
        mode,
        roi_polygon: roiPolygon.length >= 3 ? roiPolygon.map(v => [v.x, v.y]) : null,
        seed: segSeed === '' ? 42 : Number(segSeed),
        robust_percentile: parseFloat(robustPct) || 0,
      } as any);
      setSegId(launch.seg_id);
      setPhase('running');
    } catch (e: any) {
      setError(e?.message ?? 'Error lanzando la segmentación');
    } finally { setBusy(false); }
  }, [date, folder, algorithm, filename, imageType, metaheuristic, objective, dimension, mode, roiPolygon, robustPct, segSeed, options, search]);

  // ── 2. Polling ──────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!segId || phase !== 'running') return;
    const iv = setInterval(async () => {
      try {
        const job = await SegmentacionService.getSegmentationJob(segId);
        setSegJob(job);
        if (job.status === 'COMPLETED') {
          clearInterval(iv);
          setSelectedLevel(Math.max(0, (job.n_levels ?? 1) - 1));
          setPhase('levels');
        } else if (job.status === 'FAILED') {
          clearInterval(iv);
          setError((job as any).error ?? 'La segmentación falló.');
          setPhase('params');
        }
      } catch { clearInterval(iv); }
    }, 2500);
    return () => clearInterval(iv);
  }, [segId, phase]);

  // ── 3. Nivel → máscara ──────────────────────────────────────────────────────
  const applyLevel = useCallback(async () => {
    if (!segId) return;
    setBusy(true); setError(null);
    setFillResp(null); setSmoothResp(null);
    try {
      const m = await SegmentacionService.selectMask({ seg_id: segId, level_index: selectedLevel });
      setMask(m); setOverlay(m.overlay_url); setRefineVersion(v => v + 1);
      setPhase('refine');
    } catch (e: any) { setError(e?.message ?? 'Error seleccionando el nivel'); }
    finally { setBusy(false); }
  }, [segId, selectedLevel]);

  // ── 4. Refinado ─────────────────────────────────────────────────────────────
  const applyFill = useCallback(async () => {
    if (!mask) return;
    setBusy(true);
    try {
      const r = await SegmentacionService.fillMask(mask.mask_id, closeKernel, keepMarrow);
      setFillResp(r); setOverlay(r.overlay_url); setRefineVersion(v => v + 1);
    } catch (e: any) { setError(e?.message ?? 'Error en el relleno'); }
    finally { setBusy(false); }
  }, [mask, closeKernel, keepMarrow]);

  const applySmooth = useCallback(async () => {
    if (!mask) return;
    setBusy(true);
    try {
      const r = await SegmentacionService.smoothMask(mask.mask_id, openKernel, blurKsize, approxEps / 100);
      setSmoothResp(r); setOverlay(r.overlay_url); setRefineVersion(v => v + 1);
    } catch (e: any) { setError(e?.message ?? 'Error en el suavizado'); }
    finally { setBusy(false); }
  }, [mask, openKernel, blurKsize, approxEps]);

  const resetRefine = useCallback(async () => {
    if (!segId) return;
    setBusy(true);
    setFillResp(null); setSmoothResp(null);
    try {
      const m = await SegmentacionService.selectMask({ seg_id: segId, level_index: selectedLevel });
      setMask(m); setOverlay(m.overlay_url); setRefineVersion(v => v + 1);
    } catch (e: any) { setError(e?.message ?? 'Error al deshacer'); }
    finally { setBusy(false); }
  }, [segId, selectedLevel]);

  // ── 5. Confirmar → coords ───────────────────────────────────────────────────
  const doConfirm = useCallback(async () => {
    if (!mask) return;
    setBusy(true); setError(null);
    try {
      await SegmentacionService.confirmMask(mask.mask_id);
      const c = await SegmentacionService.getMaskCoords(mask.mask_id, 'final');
      if (c.n_pixels === 0) { setError('La máscara está vacía. Elige otro nivel o ajusta parámetros.'); return; }
      onConfirmed(c.coords);
    } catch (e: any) { setError(e?.message ?? 'Error confirmando la máscara'); }
    finally { setBusy(false); }
  }, [mask, onConfirmed]);

  const selectClass = 'rounded border border-gray-200 px-2 py-1 text-sm dark:border-navy-600 dark:bg-navy-800';
  const btnGhost = 'rounded-lg border border-gray-200 px-3 py-1.5 text-sm text-gray-600 dark:border-navy-600 dark:text-gray-300 disabled:opacity-40';
  const btnPrimary = 'rounded-lg bg-brand-500 px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-40';

  return (
    <div className="flex flex-col gap-4">
      <StepBar current={stepIndex} />

      {error && (
        <p className="rounded-lg bg-red-50 dark:bg-red-900/20 border border-red-200 p-2 text-sm text-red-600">{uiText(error)}</p>
      )}

      {/* ── 1. Segmentar (params) ── */}
      {phase === 'params' && (
        <div className="flex flex-col gap-3">
          <h2 className="font-semibold text-navy-700 dark:text-white">{uiText("Segmentación metaheurística")}</h2>
          <div className="flex flex-wrap gap-3">
            <label className="flex flex-col gap-1 text-xs text-gray-500">{uiText("Metaheurística")}
              <select value={metaheuristic} onChange={e => setMetaheuristic(e.target.value)} className={selectClass}>
                {(options?.metaheuristics ?? ['HBA']).map(m => <option key={m} value={m}>{m}</option>)}
              </select></label>
            <label className="flex flex-col gap-1 text-xs text-gray-500">{uiText("Función objetivo")}
              <select value={objective} onChange={e => setObjective(e.target.value)} className={selectClass}>
                {(options?.objectives ?? ['Kapur']).map(o => <option key={o} value={o}>{o}</option>)}
              </select></label>
            <label className="flex flex-col gap-1 text-xs text-gray-500">{uiText("Dimensión (umbrales)")}
              <select value={dimension} onChange={e => setDimension(Number(e.target.value))} className={selectClass}>
                {(options?.dimensions ?? [5]).map(d => <option key={d} value={d}>{d}</option>)}
              </select></label>
            <label className="flex flex-col gap-1 text-xs text-gray-500">{uiText("Modo")}
              <select value={mode} onChange={e => setMode(e.target.value as 'PROD' | 'TEST')} className={selectClass}>
                <option value="PROD">{uiText("PROD (completo)")}</option>
                <option value="TEST">{uiText("TEST (rápido)")}</option>
              </select></label>
          </div>

          <div className="flex flex-col gap-4 lg:flex-row">
            <div>
              <div className="mb-1 text-xs font-medium text-gray-600 dark:text-gray-300">
                {uiText("Región de interés (recomendado en imágenes ruidosas)")}
              </div>
              {search.controls}
                <RoiPolygonCanvas roiId={search.selected} imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight}
                polygon={roiPolygon} onChange={setRoiPolygon} displayWidth={440} />
              <p className="mt-1 text-[11px] text-gray-400">{uiText("Click para añadir vértices (≥3). Vacío = imagen completa.")}</p>
            </div>
            <div className="max-w-[280px]">
              <label className="mb-3 block text-sm">{uiText("Semilla de segmentación")}
                <input type="number" min={0} max={4294967295} step={1} value={segSeed} placeholder="42"
                  onChange={e => setSegSeed(e.target.value)}
                  className="mt-1 w-full rounded border px-2 py-1 dark:bg-navy-800" />
              </label>
              <label className="text-xs text-gray-600 dark:text-gray-300">{uiText("Recorte robusto de límites (%)")}
                <input type="number" min={0} max={20} step={0.5} value={robustPct}
                  onChange={e => setRobustPct(e.target.value)}
                  className="mt-1 w-full rounded border border-gray-200 px-2 py-1 text-sm dark:border-navy-600 dark:bg-navy-800" />
              </label>
              <p className="mt-1 text-[11px] text-gray-400">
                {uiText("Descarta ese % de intensidades extremas al fijar el min/max del espacio de búsqueda — excluye píxeles aislados (spikes/artefactos radiales). 0 = crudo.")}
              </p>
            </div>
          </div>

          <button onClick={run} disabled={busy || !options} className={`w-fit ${btnPrimary} px-4 py-2`}>
            {busy ? uiText("Iniciando…") : uiText("Ejecutar segmentación")}
          </button>
        </div>
      )}

      {/* ── running ── */}
      {phase === 'running' && (
        <div className="flex items-center gap-3 py-6 text-sm text-gray-500">
          <span className="h-4 w-4 animate-spin rounded-full border-2 border-brand-400 border-t-transparent" />
          {uiText("Segmentando (")}{metaheuristic}/{objective}, {dimension} {uiText("umbrales,")} {mode})…
        </div>
      )}

      {/* ── 2. Máscara: elegir nivel ── */}
      {phase === 'levels' && segJob?.level_preview_urls && (
        <div className="flex flex-col gap-3">
          <h2 className="font-semibold text-navy-700 dark:text-white">{uiText("Selecciona el nivel del hueso")}</h2>
          <p className="text-sm text-gray-500">{uiText("Haz click en la imagen del nivel que corresponde al hueso cortical (normalmente el último).")}</p>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4">
            {segJob.level_preview_urls.map((url, i) => (
              <button key={i} onClick={() => setSelectedLevel(i)}
                className={`rounded-md border-2 p-1 text-center ${
                  selectedLevel === i ? 'border-brand-500 ring-2 ring-brand-300' : 'border-gray-200 dark:border-navy-600'
                }`}>
                <img src={url} alt={uiText("Nivel {{0}}", i)} className="w-full rounded object-contain" style={{ imageRendering: 'pixelated' }} />
                <div className="mt-1 text-xs font-medium text-gray-600 dark:text-gray-300">{uiText("Nivel")} {i}</div>
              </button>
            ))}
          </div>
          <button onClick={applyLevel} disabled={busy} className={`w-fit ${btnPrimary}`}>
            {busy ? uiText("Aplicando…") : uiText("Usar nivel {{0}} →", selectedLevel)}
          </button>
        </div>
      )}

      {/* ── 3. Refinar (mismo layout que /admin/segmentacion) ── */}
      {phase === 'refine' && mask && (
        <div className="space-y-3">
          <h2 className="font-semibold text-navy-700 dark:text-white">{uiText("Refinar la máscara")}</h2>
          <div className="flex flex-col gap-5 lg:flex-row">
            {/* Controles */}
            <div className="w-full max-w-[320px] space-y-4">
              <div className="rounded-md border border-gray-200 p-3 dark:border-navy-600">
                <div className="mb-2 text-sm font-semibold text-navy-700 dark:text-white">{uiText("Rellenar huecos")}</div>
                <Slider label={uiText("Cierre (kernel)")} value={closeKernel} set={setCloseKernel} min={1} max={11} step={2} />
                <label className="mt-2 flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={keepMarrow} onChange={e => setKeepMarrow(e.target.checked)} />
                  {uiText("Conservar cavidad medular")}
                </label>
                <div className="mt-2"><button onClick={applyFill} disabled={busy} className={btnGhost}>{uiText("Aplicar relleno")}</button></div>
                {fillResp && <div className="mt-1 text-xs text-gray-500">{uiText("Rellenados")} {fillResp.holes_filled} {uiText("px · médula")} {fillResp.kept_marrow ? `✔ (${fillResp.marrow_area_px}px)` : '—'}</div>}
              </div>

              <div className="rounded-md border border-gray-200 p-3 dark:border-navy-600">
                <div className="mb-2 text-sm font-semibold text-navy-700 dark:text-white">{uiText("Suavizar bordes")}</div>
                <Slider label={uiText("Apertura (kernel)")} value={openKernel} set={setOpenKernel} min={1} max={11} step={2} />
                <Slider label={uiText("Blur (mediana)")} value={blurKsize} set={setBlurKsize} min={1} max={11} step={2} />
                <Slider label="Simplificar contorno (ε×100)" value={approxEps} set={setApproxEps} min={0} max={5} step={1} />
                <div className="mt-2"><button onClick={applySmooth} disabled={busy} className={btnGhost}>{uiText("Aplicar suavizado")}</button></div>
                {smoothResp && <div className={`mt-1 text-xs ${(smoothResp as any).is_ring ? 'text-green-600' : 'text-amber-600'}`}>{(smoothResp as any).is_ring ? uiText("Anillo OK (borde interno + externo)") : uiText("Se cerró el agujero — baja los kernels")}</div>}
              </div>

              <div className="flex flex-wrap gap-2">
                <button onClick={resetRefine} disabled={busy} className={btnGhost}><MdUndo className="-mt-0.5 inline" /> {uiText("Deshacer")}</button>
                <button onClick={doConfirm} disabled={busy} className={btnPrimary}>{busy ? uiText("Confirmando…") : uiText("Confirmar máscara")}</button>
              </div>
            </div>

            {/* Vista grande del resultado actual */}
            <div className="flex-1">
              <div className="mb-1 text-xs text-gray-500">
                {uiText("Vista actual:")} {smoothResp ? uiText("suavizada") : fillResp ? uiText("rellenada") : uiText("cruda (nivel elegido)")} {uiText("— ajusta los valores y aplica para ver el efecto.")}
              </div>
              {overlay && (
                <ImageCanvas
                  imageUrl={`${overlay}?v=${refineVersion}`}
                  imageWidth={imageWidth} imageHeight={imageHeight} fitWidth={520} />
              )}
            </div>
          </div>
          <div className="flex justify-between">
            <button onClick={() => setPhase('levels')} className={btnGhost}>{uiText("← Otro nivel")}</button>
          </div>
        </div>
      )}
    </div>
  );
}
