'use client';

import { useUiText } from 'components/Language';
/**
 * MapaT2TejidoPanel
 * =================
 * Sub-flujo del modo "Mapa T2 (decaimiento rápido)" para definir el TEJIDO del
 * análisis tri-componente como el P% de píxeles que decaen más rápido, en lugar
 * de una ROI clásica. Reutiliza:
 *   - CorticalSegmentationCanvas (mapas-t2)  → segmentar el anillo cortical.
 *   - MapasT2Service.pixel-analysis + select → T2 por píxel + selección por %.
 *   - TriComponentROICanvas (roiOrderOverride) → dibujar sólo MEDULA + RUIDO.
 *
 * Emite el MISMO `ROISubmitPayload` que el canvas clásico: un ROIPixelSet para
 * TEJIDO + las ROIs restantes (RUIDO, y MEDULA sólo si el prior sale de ella).
 * El backend fuerza `usar_alineadas`.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { MdBolt, MdCheckCircle } from 'react-icons/md';

import AlignSpaceBanner from 'components/admin/tricomponent/AlignSpaceBanner';
import SharedSegmentation from '../mapas-t2/SharedSegmentation';
import CorticalSegmentationCanvas from 'components/admin/mapas-t2/CorticalSegmentationCanvas';
import MetaheuristicSegmentPanel from 'components/admin/tricomponent/MetaheuristicSegmentPanel';
import TriComponentROICanvas from 'components/admin/tricomponent/TriComponentROICanvas';

import { MapasT2Service } from 'services/mapasT2.service';
import { TricomponentService } from 'services/tricomponent.service';
import type { AlignSpaceInfo, PixelMask, PixelSelectionResponse } from 'types/mapasT2.types';
import type { ROINombre, ROIPixelSet, ROISubmitPayload } from 'types/tricomponent.types';
import type { ReconstructionConfig } from 'components/admin/tricomponent/ReconstructionSelector';

type SubStep = 'segment' | 'analyzing' | 'select' | 'roi';

interface Props {
  config: ReconstructionConfig;
  onSubmit: (payload: ROISubmitPayload) => void;
  /**
   * Si el prior de médula se mide de una ROI. Cuando es false —el defecto del
   * flujo, con el T2* de médula fijado a un valor teórico— ese paso desaparece
   * y sólo se pide RUIDO.
   */
  pedirMedula?: boolean;
}

const DEFAULT_PERCENTILE = 20;

const ALGO_LABEL: Record<string, string> = { cs: 'CS', rss: 'RSS', sense: 'SENSE' };

type SegMethod = 'manual' | 'metaheuristic';

export default function MapaT2TejidoPanel({ config, onSubmit, pedirMedula = false }: Props) {
  const uiText = useUiText();
  // El último paso pide médula sólo si el prior sale de una ROI.
  const roiOrder: ROINombre[] = pedirMedula ? ['MEDULA', 'RUIDO'] : ['RUIDO'];

  // Multi-recon (M7-B): con varias marcadas, el pixel-analysis corre POR RECON
  // (misma máscara, mismo percentil) y cada recon aporta SU selección de
  // píxeles — nunca compartidos. La referencia manda en la vista previa.
  const multiRecon = config.algorithms.length > 1;

  const SUBSTEP_LABEL: Record<SubStep, string> = {
    segment:   'Segmentar cortical',
    analyzing: 'Calculando T2/píxel',
    select:    'Seleccionar % rápido',
    roi:       pedirMedula ? 'Médula + Ruido' : 'Ruido',
  };
  const [sharedId,setSharedId]=useState('');
  const [subStep, setSubStep] = useState<SubStep>('segment');
  const [segMethod, setSegMethod] = useState<SegMethod>('manual');
  const [error, setError] = useState<string | null>(null);

  const [pidPorAlgo, setPidPorAlgo]         = useState<Record<string, string>>({});
  const [jobDone, setJobDone]               = useState<Record<string, boolean>>({});
  const [selPorAlgo, setSelPorAlgo]         = useState<Record<string, PixelSelectionResponse | null>>({});
  const [percentile, setPercentile]         = useState(DEFAULT_PERCENTILE);
  const [selecting, setSelecting]           = useState(false);
  const [alignInfo, setAlignInfo]           = useState<AlignSpaceInfo | null>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // La selección de la REFERENCIA alimenta la UI (nº píxeles, umbral, overlay).
  const selection = selPorAlgo[config.algorithm] ?? null;

  // El espacio (crudo vs alineado) lo decide el usuario en el paso 1, igual que
  // en la ROI clásica. Funciona para cualquier reconstrucción (cs/rss/sense):
  // si se pidieron alineadas y existen, se usan; si no, las crudas. El backend
  // confirma el espacio efectivo en `align_info` tras el pixel-analysis.
  const refFilename = config.images[0]?.filename ?? '';
  const refImageType = config.usarAlineadas
    ? `${config.imageType}_alineadas`
    : config.imageType;
  // URL nginx de la serie efectiva (alineada o cruda) para segmentar/dibujar.
  const seriesUrl = config.usarAlineadas
    ? MapasT2Service.alignedImageUrl(
        config.date, config.folder, config.algorithm, config.imageType, refFilename,
      )
    : TricomponentService.getStaticImageUrl(
        config.date, config.folder, config.algorithm, config.imageType, refFilename,
      );

  // ── 1. Segmentación cortical → lanzar pixel-analysis POR RECON ─────────────
  //  Dos caminos que producen la misma máscara para el mismo pipeline:
  //   · Manual        → polígonos (CorticalSegmentationCanvas)
  //   · Metaheurístico → coords (MetaheuristicSegmentPanel → /mask/{id}/coords)
  //  La MISMA máscara alimenta el pixel-analysis de cada recon marcada.
  const launchPixels = useCallback(async (mask: PixelMask) => {
    setError(null);
    setSubStep('analyzing');
    setPidPorAlgo({});
    setJobDone({});
    setSelPorAlgo({});
    try {
      const lanzados: Record<string, string> = {};
      for (const algo of config.algorithms) {
        const launch = await MapasT2Service.launchPixelAnalysis({
          date: config.date,
          folder: config.folder,
          algorithm: algo,
          image_type: config.imageType,
          mask,
          modelo: 'mono',
          usar_alineadas: config.usarAlineadas,
        });
        lanzados[algo] = launch.pixel_analysis_id;
      }
      setPidPorAlgo(lanzados);
    } catch (e: any) {
      setError(e?.message ?? 'Error lanzando el análisis pixel-wise');
      setSubStep('segment');
    }
  }, [config]);

  const handleSegment = useCallback((poly: {
    polygon_external: [number, number][];
    polygon_internal: [number, number][];
  }) => {
    launchPixels({
      format: 'polygons',
      polygon_external: poly.polygon_external,
      polygon_internal: poly.polygon_internal,
    });
  }, [launchPixels]);

  const handleMetaConfirmed = useCallback((coords: [number, number][]) => {
    launchPixels({ format: 'coords', coords });
  }, [launchPixels]);

  // ── 2. Polling de los pixel-analysis (uno por recon marcada) ───────────────
  useEffect(() => {
    const pendientes = Object.entries(pidPorAlgo).filter(([a]) => !jobDone[a]);
    if (pendientes.length === 0 || subStep !== 'analyzing') return;
    const iv = setInterval(async () => {
      let fallo: string | null = null;
      let todosListos = true;
      const completados: Record<string, boolean> = {};
      for (const [algo, pid] of pendientes) {
        try {
          const job = await MapasT2Service.getPixelAnalysisJob(pid);
          if (job.status === 'COMPLETED') {
            completados[algo] = true;
            if (algo === config.algorithm) {
              setAlignInfo(job.align_info ?? null);  // espacio efectivo
              if ((job.n_pixels_total ?? 0) === 0) {
                fallo = 'La segmentación no produjo píxeles ajustables. Revisa el contorno.';
              }
            }
          } else if (job.status === 'FAILED') {
            fallo = job.error ?? `El análisis pixel-wise de ${ALGO_LABEL[algo] ?? algo} falló.`;
          } else {
            todosListos = false;
          }
        } catch { todosListos = false; }
      }
      if (fallo) {
        clearInterval(iv);
        setError(fallo);
        setSubStep('segment');
        return;
      }
      if (Object.keys(completados).length > 0) {
        setJobDone(prev => ({ ...prev, ...completados }));
      }
      if (todosListos) {
        clearInterval(iv);
        setSubStep('select');
      }
    }, 2500);
    return () => clearInterval(iv);
  }, [pidPorAlgo, jobDone, subStep, config.algorithm]);

  // ── 3. Selección por percentil (con debounce) — sobre TODAS las recons ────
  const runSelection = useCallback(async (p: number) => {
    setSelecting(true);
    try {
      const resultados: Record<string, PixelSelectionResponse | null> = {};
      for (const [algo, pid] of Object.entries(pidPorAlgo)) {
        resultados[algo] = await MapasT2Service.selectPixels(pid, p, 'asc');
      }
      setSelPorAlgo(resultados);
    } catch (e: any) {
      setError(e?.message ?? 'Error seleccionando píxeles');
    } finally {
      setSelecting(false);
    }
  }, [pidPorAlgo]);

  // Primera selección al entrar en 'select'
  useEffect(() => {
    if (subStep === 'select' && Object.keys(pidPorAlgo).length > 0 && !selection) {
      runSelection(percentile);
    }
  }, [subStep, pidPorAlgo, selection, percentile, runSelection]);

  const onPercentileChange = (p: number) => {
    const clamped = Math.min(100, Math.max(1, p));
    setPercentile(clamped);
    if (Object.keys(pidPorAlgo).length === 0) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => runSelection(clamped), 350);
  };

  // ── 4. ROIs MEDULA + RUIDO → emitir el payload final ────────────────────────
  const hacerSet = (algo: string): ROIPixelSet | null => {
    const pid = pidPorAlgo[algo];
    const sel = selPorAlgo[algo];
    if (!pid || !sel) return null;
    return {
      tipo: 'pixeles',
      nombre: 'TEJIDO',
      pixels: sel.pixels.map(px => [px.x, px.y] as [number, number]),
      source_pixel_analysis_id: pid,
      percentile: sel.percentile,
      threshold_t2_us: sel.threshold_t2_us ?? undefined,
    };
  };

  const handleRoiSubmit = (payload: ROISubmitPayload) => {
    if (multiRecon) {
      // Lote Mapa T2: cada recon viaja con SU selección (píxeles propios del
      // mapa de ESA recon); las ROIs compartidas van en `rois`.
      const porRecon: Record<string, ROIPixelSet> = {};
      for (const algo of config.algorithms) {
        const set = hacerSet(algo);
        if (!set) return;
        porRecon[algo] = set;
      }
      onSubmit({
        tipo_tejido: 'cortical',
        rois: payload.rois,
        pixeles_por_recon: porRecon,
        imagen_referencia: refFilename,
        escala_canvas: 1.0,
      });
      return;
    }
    const tejido = hacerSet(config.algorithm);
    if (!tejido) return;
    onSubmit({
      tipo_tejido: 'cortical',
      rois: [tejido, ...payload.rois],
      imagen_referencia: refFilename,
      escala_canvas: 1.0,
    });
  };

  // ── Render ──────────────────────────────────────────────────────────────────
  return (
    <div className="flex flex-col gap-4">
      {/* mini-stepper del modo */}
      <div className="flex flex-wrap items-center gap-1 text-xs text-gray-500">
        {(['segment', 'analyzing', 'select', 'roi'] as SubStep[]).map((s, i) => (
          <span key={s} className="flex items-center">
            <span className={subStep === s ? 'font-semibold text-brand-600' : ''}>
              {i + 1}. {uiText(SUBSTEP_LABEL[s])}
            </span>
            {i < 3 && <span className="mx-1 text-gray-300">›</span>}
          </span>
        ))}
      </div>

      {error && (
        <p className="rounded-lg bg-red-50 dark:bg-red-900/20 border border-red-200 p-2 text-sm text-red-600">
          {uiText(error)}
        </p>
      )}

      {/* Advertencia del espacio: crudo (intención) hasta que el backend confirme
          en `align_info` tras el pixel-analysis. */}
      <AlignSpaceBanner usarAlineadas={config.usarAlineadas} info={alignInfo} />

      {subStep === 'segment' && (
        <div className="flex flex-col gap-3">
          {/* Toggle del método de segmentación */}
          <div className="inline-flex w-fit rounded-xl border border-gray-200 p-1 dark:border-navy-600">
            {([
              { m: 'manual' as SegMethod, label: '✏️ Manual (2 polígonos)' },
              { m: 'metaheuristic' as SegMethod, label: '🧠 Metaheurístico (automático)' },
            ]).map(opt => (
              <button
                key={opt.m}
                onClick={() => setSegMethod(opt.m)}
                className={[
                  'rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors',
                  segMethod === opt.m ? 'bg-brand-500 text-white' : 'text-gray-500',
                ].join(' ')}
              >
                {uiText(opt.label)}
              </button>
            ))}
          </div>

          {segMethod === 'manual' ? (
            <div>
              <p className="mb-2 text-xs text-gray-400">
                {uiText("Dibuja el contorno")} <b>{uiText("externo")}</b> e <b>{uiText("interno")}</b> {uiText("del hueso cortical sobre la imagen")} {config.usarAlineadas ? uiText("alineada") : uiText("cruda")}{uiText(". El T2 se calculará por píxel dentro del anillo.")}
              </p>
              {config.usarAlineadas && config.algorithms.length===1 ?
              <SharedSegmentation date={config.date} folder={config.folder} algorithm={config.algorithm}
                width={config.dimensions.width} height={config.dimensions.height} imageUrl={seriesUrl}
                te={config.images[0]?.te_us??null} id={sharedId} select={setSharedId}
                useMap={async id=>{
                  try{
                    const data=await MapasT2Service.getSegmentation(id);
                    const polygons=data.polygons as Parameters<typeof handleSegment>[0];
                    if(!polygons?.polygon_external?.length||!polygons.polygon_internal?.length)throw Error('Faltan los contornos guardados.');
                    handleSegment(polygons);
                  }catch(e){setError(String(e));}
                }}/> :
              <CorticalSegmentationCanvas
                scope={{date:config.date, folder:config.folder, algorithm:config.algorithm, aligned:config.usarAlineadas, width:config.dimensions.width, height:config.dimensions.height}}
                imageUrl={seriesUrl}
                imageWidth={config.dimensions.width}
                imageHeight={config.dimensions.height}
                onSubmit={handleSegment}
                initialZoom={3}
              />}
            </div>
          ) : (
            <MetaheuristicSegmentPanel
              date={config.date}
              folder={config.folder}
              algorithm={config.algorithm}
              filename={refFilename}
              imageType={refImageType}
              imageUrl={seriesUrl}
              imageWidth={config.dimensions.width}
              imageHeight={config.dimensions.height}
              onConfirmed={handleMetaConfirmed}
            />
          )}
        </div>
      )}

      {subStep === 'analyzing' && (
        <div className="flex flex-col gap-3 py-6 text-sm text-gray-500">
          <div className="flex items-center gap-3">
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-brand-400 border-t-transparent" />
            {uiText("Ajustando T2 por píxel sobre el anillo cortical…")}
          </div>
          {multiRecon && (
            <div className="flex flex-wrap gap-2 text-xs">
              {config.algorithms.map(a => (
                <span key={a} className={
                  'rounded-full px-2.5 py-1 border ' + (jobDone[a]
                    ? 'border-green-300 bg-green-50 text-green-700'
                    : 'border-gray-200 bg-gray-50 text-gray-500 animate-pulse')
                }>
                  {jobDone[a] ? '✓' : '⟳'} {uiText(ALGO_LABEL[a]) ?? a.toUpperCase()}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {subStep === 'select' && (
        <div className="flex flex-col gap-3">
          <div className="flex items-center gap-2 text-sm">
            <MdBolt className="text-brand-500" />
            <span className="font-semibold text-gray-700 dark:text-gray-200">
              {uiText("Selecciona el % de píxeles que decaen más rápido")}
            </span>
          </div>
          <div className="flex items-center gap-3">
            <input
              type="range" min={1} max={100} step={1} value={percentile}
              onChange={e => onPercentileChange(Number(e.target.value))}
              className="w-64 accent-brand-500"
            />
            <span className="w-12 text-right font-mono text-sm">{percentile}%</span>
            <input
              type="number" min={1} max={100} value={percentile}
              onChange={e => onPercentileChange(Number(e.target.value))}
              className="w-16 rounded border border-gray-200 px-2 py-1 text-sm dark:border-navy-600 dark:bg-navy-800"
            />
          </div>
          {selection && (
            <div className="flex flex-wrap gap-4 text-xs text-gray-500">
              <span>{uiText("Seleccionados:")} <b>{selection.n_selected}</b> / {selection.n_total}</span>
              {selection.threshold_t2_us != null && (
                <span>{uiText("Umbral T2 ≤")} <b>{selection.threshold_t2_us.toFixed(0)}</b> µs</span>
              )}
              {selecting && <span className="text-brand-500">{uiText("actualizando…")}</span>}
            </div>
          )}
          {multiRecon && (
            <div className="rounded-lg border border-brand-100 dark:border-brand-900/40 bg-brand-50/50 dark:bg-brand-900/10 p-2 text-xs">
              <p className="text-brand-700 dark:text-brand-300 font-semibold">
                {uiText("Lote Mapa T2 · selección propia por recon, mismo percentil")}
              </p>
              <p className="text-gray-500 dark:text-gray-400 mt-0.5">
                {uiText("El P% se aplica al mapa de CADA recon (")}{config.algorithms.map(a => ALGO_LABEL[a] ?? a.toUpperCase()).join(' + ')}{uiText(") — los píxeles de cada una salen de su propio mapa, nunca transferidos.")}
              </p>
              <div className="mt-1 flex flex-wrap gap-3">
                {config.algorithms.map(a => {
                  const sel = selPorAlgo[a];
                  return (
                    <span key={a} className="text-gray-600 dark:text-gray-300">
                      {uiText(ALGO_LABEL[a]) ?? a.toUpperCase()}: {sel
                        ? <b>{sel.n_selected}</b>
                        : <span className="animate-pulse">…</span>}
                      {sel?.threshold_t2_us != null && (
                        <span className="text-gray-400"> (≤{sel.threshold_t2_us.toFixed(0)} µs)</span>
                      )}
                    </span>
                  );
                })}
              </div>
            </div>
          )}
          {selection?.overlay_url && (
            // Wrapper con scroll: el <img> se escala a 3× su ancho real (nítido con
            // pixelated), manteniendo proporción (height:auto). overflow-auto da
            // scroll si no cabe. Sacarlo del flex evita la deformación previa.
            <div className="overflow-auto">
              <img
                src={selection.overlay_url}
                alt={uiText("Píxeles seleccionados sobre la anatomía")}
                className="rounded border border-gray-200 dark:border-navy-600"
                style={{
                  imageRendering: 'pixelated',
                  display: 'block',
                  width: `${config.dimensions.width * 3}px`,
                  height: 'auto',
                }}
              />
            </div>
          )}
          <div className="flex gap-2">
            <button
              onClick={() => { setSelPorAlgo({}); setSubStep('segment'); }}
              className="rounded-lg border border-gray-200 px-3 py-1.5 text-xs text-gray-500 dark:border-navy-600"
            >
              {uiText("← Re-segmentar")}
            </button>
            <button
              disabled={!selection || selection.n_selected === 0}
              onClick={() => setSubStep('roi')}
              className="flex items-center gap-1.5 rounded-lg bg-brand-500 px-4 py-1.5 text-xs font-semibold text-white disabled:opacity-40"
            >
              <MdCheckCircle /> {uiText("Confirmar selección")}
            </button>
          </div>
        </div>
      )}

      {subStep === 'roi' && (
        <div>
          <p className="mb-2 text-xs text-gray-400">
            {uiText("El TEJIDO ya está definido por los")} <b>{selection?.n_selected}</b> {uiText("píxeles seleccionados. Ahora dibuja")} {pedirMedula
              ? <>{uiText("las ROIs de")} <b>{uiText("Médula")}</b> {uiText("y")} <b>{uiText("Ruido")}</b>.</>
              : <>{uiText("la ROI de")} <b>{uiText("Ruido")}</b>{uiText(". El T2* de médula está fijado a su valor teórico, así que no hace falta dibujarla.")}</>}
          </p>
          <TriComponentROICanvas study={config}
            // Igual que en el flujo manual: cambiar el prior cambia cuántas
            // ROIs se piden, y el canvas deriva "cuál toca" de rois.length.
            key={`roi-mapa-${pedirMedula ? 'medula' : 'sin-medula'}`}
            imageUrl={seriesUrl}
            imageWidth={config.dimensions.width}
            imageHeight={config.dimensions.height}
            imageFilename={refFilename}
            tipoTejido="cortical"
            roiOrderOverride={roiOrder}
            onSubmit={handleRoiSubmit}
          />
          <button
            onClick={() => setSubStep('select')}
            className="mt-2 rounded-lg border border-gray-200 px-3 py-1.5 text-xs text-gray-500 dark:border-navy-600"
          >
            {uiText("← Volver a la selección")}
          </button>
        </div>
      )}
    </div>
  );
}
