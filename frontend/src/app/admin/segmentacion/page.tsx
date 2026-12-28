'use client';

import { useLocale, useUiText } from 'components/Language';
/**
 * Página /admin/segmentacion/ — Segmentación ósea con algoritmos metaheurísticos.
 *
 * Stepper de 6 pasos:
 *   1. Reconstrucción / imagen (primera de la serie)
 *   2. ROI + segmentación metaheurística (límites robustos auto-ajustados)
 *   3. Selección del nivel del hueso (imágenes clickeables, sin collage)
 *   4. Refinar: rellenar + suavizar (interactivo, con preview / deshacer)
 *   5. Medición de grosor: cruz (FOV/Nx → mm), tramo o perfiles perpendiculares al borde
 *   6. Historial
 */

import { useLabels } from 'components/Language';
import { useGeometry, pairs, vertices } from 'components/admin/segmentacion/useGeometry';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { MdGrain, MdCheckCircle, MdError, MdDownload, MdUndo } from 'react-icons/md';

import Card from 'components/card';
import SegmentacionGuide from 'components/admin/segmentacion/SegmentacionGuide';
import ImageCanvas from 'components/admin/segmentacion/ImageCanvas';
import ThicknessBandCanvas from 'components/admin/segmentacion/ThicknessBandCanvas';
import ThicknessCrossCanvas from 'components/admin/segmentacion/ThicknessCrossCanvas';
import ThicknessResultCanvas from 'components/admin/segmentacion/ThicknessResultCanvas';
import RoiPolygonCanvas, { Vertex } from 'components/admin/segmentacion/RoiPolygonCanvas';
import ManualSegmentationCanvas from 'components/admin/segmentacion/ManualSegmentationCanvas';
import { SourceSearch, useSourceSearch } from 'components/admin/segmentacion/SourceSearch';
import DicomSubjectSelector from 'components/admin/segmentacion/DicomSubjectSelector';
import DicomSliceSelector from 'components/admin/segmentacion/DicomSliceSelector';
import AreaPanel from 'components/admin/segmentacion/AreaPanel';
import PerpendicularMeasurePanel from 'components/admin/segmentacion/PerpendicularMeasurePanel';
import SegmentacionHistoryPanel from 'components/admin/segmentacion/SegmentacionHistoryPanel';
import { SegmentacionService } from 'services/segmentacion.service';
import type {
  AreaResponse,
  Center,
  ConfirmResponse,
  DicomFile,
  DicomFileInfo,
  FillResponse,
  ImageInfo,
  MaskResponse,
  MaterializeResponse,
  ReconstructionInfo,
  SegJobResponse,
  SegmentationOptions,
  SmoothResponse,
  SourceType,
  ThicknessResponse,
  TramoResponse,
} from 'types/segmentacion.types';

type SegMode = 'metaheuristic' | 'manual';

/** Modos de medición del paso 5. Punto (cruz) y Tramo miden sobre la máscara;
 *  Perpendicular mide sobre la imagen original (perfiles al borde cortical). */
type MedMode = 'punto' | 'tramo' | 'perpendicular';
const MED_MODES: Record<MedMode, { label: string; hint: string }> = {
  punto: { label: 'Punto (cruz)', hint: 'Una medición en un punto.' },
  tramo: { label: 'Tramo (promedio)', hint: 'Promedio de un segmento: dos líneas con rotación compartida.' },
  perpendicular: {
    label: 'Perpendicular (Ct.Th)',
    hint: 'Perfiles al borde cortical, sobre la imagen original.',
  },
};

const STEPS_META = ['Selección', 'Segmentar', 'Máscara', 'Refinar', 'Grosor'] as const;
const STEPS_MANUAL = ['Selección', 'Dibujar', 'Máscara', 'Refinar', 'Grosor'] as const;

function Stepper({ current, go, steps }: { current: number; go: (i: number) => void; steps: readonly string[] }) {
  const uiText = useUiText();
  return (
    <ol className="mb-4 flex flex-wrap items-center gap-1 text-xs">
      {steps.map((label, i) => (
        <li key={label} className="flex items-center">
          <button
            onClick={() => i <= current && go(i)}
            className={`flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-bold ${
              i === current ? 'bg-brand-500 text-white'
                : i < current ? 'bg-green-500 text-white'
                : 'bg-gray-200 text-gray-500 dark:bg-navy-700'
            }`}
          >
            {i + 1}
          </button>
          <span className="ml-1 mr-2 text-gray-700 dark:text-white">{uiText(label)}</span>
          {i < steps.length - 1 && <span className="mr-2 text-gray-300">→</span>}
        </li>
      ))}
    </ol>
  );
}

function Btn({ children, onClick, disabled, kind = 'primary' }: {
  children: React.ReactNode; onClick?: () => void; disabled?: boolean; kind?: 'primary' | 'ghost';
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className={`rounded-md px-3 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${
        kind === 'primary' ? 'bg-brand-500 text-white hover:bg-brand-600'
          : 'border border-gray-300 text-gray-700 hover:bg-gray-50 dark:border-navy-600 dark:text-white'
      }`}
    >
      {children}
    </button>
  );
}

function Slider({ label, value, set, min, max, step = 1 }: {
  label: string; value: number; set: (n: number) => void; min: number; max: number; step?: number;
}) {
  const uiText = useUiText();
  return (
    <label className="block text-sm">
      <span className="flex justify-between">{uiText(label)} <b>{value}</b></span>
      <input type="range" min={min} max={max} step={step} value={value}
        onChange={(e) => set(Number(e.target.value))} className="mt-1 w-full" />
    </label>
  );
}

export default function SegmentacionPage() {
  const uiText = useUiText();
  const tr = useLabels();
  const [step, setStep] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [segMode, setSegMode] = useState<SegMode>('metaheuristic');
  const steps = segMode === 'manual' ? STEPS_MANUAL : STEPS_META;

  // Paso 1 — fuente de imagen
  const [sourceType, setSourceType] = useState<SourceType>('reconstruction');
  const [recs, setRecs] = useState<ReconstructionInfo[]>([]);
  const recSearch = useSourceSearch(recs, r =>
    [r.patient_id, r.date, r.folder, ...r.algorithms.map(a => a.name)].join(' '));
  const [rec, setRec] = useState<ReconstructionInfo | null>(null);
  const [algorithm, setAlgorithm] = useState('cs');
  const [image, setImage] = useState<ImageInfo | null>(null);
  const [analysisId, setAnalysisId] = useState<string | null>(null);
  const [sujetoId, setSujetoId] = useState<string | null>(null);
  // Fuente DICOM (T1 3D / localizer 2D)
  const [dicomFile, setDicomFile] = useState<DicomFile | null>(null);
  const [dicomInfo, setDicomInfo] = useState<DicomFileInfo | null>(null);
  const [dicomSrc, setDicomSrc] = useState<MaterializeResponse | null>(null);

  const langCt = useLocale();
  const [resumable,setResumable] = useState<Awaited<ReturnType<typeof SegmentacionService.confirmedForSlice>>>([]);
  const [checking,setChecking] = useState(false);
  const [resumeError,setResumeError] = useState(false);
  const src = sourceType==='dicom' && step===0 ? dicomSrc?.src_id : null;
  useEffect(()=>{
    let active=true;
    setResumable([]); setResumeError(false); setChecking(!!src);
    if (src) SegmentacionService.confirmedForSlice(src)
      .then(rows=>{ if(active) setResumable(rows); })
      .catch(()=>{ if(active) setResumeError(true); })
      .finally(()=>{ if(active) setChecking(false); });
    return ()=>{active=false;};
  },[src]);

  // Paso 2
  const [options, setOptions] = useState<SegmentationOptions | null>(null);
  // Valores iniciales alineados con los defaults del backend (GWO / Otsu / 2)
  // para no mostrar un parpadeo con la combinación vieja mientras cargan las
  // opciones. La fuente de verdad sigue siendo `o.defaults` (efecto de abajo).
  const [metaheuristic, setMetaheuristic] = useState('GWO');
  const [objective, setObjective] = useState('Otsu');
  const [dimension, setDimension] = useState(2);
  const [mode, setMode] = useState<'PROD' | 'TEST'>('PROD');
  const [roiPolygon, setRoiPolygon] = useState<Vertex[]>([]);
  const [segSeed, setSegSeed] = useState('42');
  const [robustPct, setRobustPct] = useState('1');
  const [segJob, setSegJob] = useState<SegJobResponse | null>(null);
  const [polling, setPolling] = useState(false);

  // Paso 3
  const [selectedLevel, setSelectedLevel] = useState(0);
  const [mask, setMask] = useState<MaskResponse | null>(null);

  // Paso 4 — refinamiento interactivo
  const [closeKernel, setCloseKernel] = useState(3);
  const [keepMarrow, setKeepMarrow] = useState(true);
  const [openKernel, setOpenKernel] = useState(3);
  const [blurKsize, setBlurKsize] = useState(5);
  const [approxEps, setApproxEps] = useState(0);
  const [fillResp, setFillResp] = useState<FillResponse | null>(null);
  const [smoothResp, setSmoothResp] = useState<SmoothResponse | null>(null);
  const [confirmResp, setConfirmResp] = useState<ConfirmResponse | null>(null);

  // Paso 5
  const [center, setCenter] = useState<Center | null>(null);
  const [thickness, setThickness] = useState<ThicknessResponse | null>(null);
  const [fovMm, setFovMm] = useState('140');   // default FOV (mm) — editable
  const [nx, setNx] = useState('500');          // default Nx (puntos por rayo) — editable
  const [areaResp, setAreaResp] = useState<AreaResponse | null>(null);
  const [areaBusy, setAreaBusy] = useState(false);
  const [rotationDeg, setRotationDeg] = useState(0);   // rotación — cruz Y líneas del tramo (compartida)

  // Paso 5, modos TRAMO (runbook grosor-cortical-tramo.md) y PERPENDICULAR
  // (perfiles al borde; su estado vive en PerpendicularMeasurePanel): la cruz
  // sigue intacta.
  const [medMode, setMedMode] = useState<MedMode>('punto');
  const [tramoStart, setTramoStart] = useState<Center | null>(null);
  const [tramoEnd, setTramoEnd] = useState<Center | null>(null);
  const [tramo, setTramo] = useState<TramoResponse | null>(null);

  // Paso 6 — historial (el panel se autocarga; este tick lo fuerza a recargar)
  const [historyTick, setHistoryTick] = useState(0);
  const bumpHistory = () => setHistoryTick((t) => t + 1);

  const guard = useCallback(async (fn: () => Promise<void>) => {
    setError(null);
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }, []);

  // Imagen activa UNIFICADA (reconstrucción UTE o corte DICOM materializado). Los
  // lienzos y los pasos siguientes la consumen sin saber de qué fuente vino.
  const activeImage = useMemo<{ url: string; width: number; height: number } | null>(() => {
    if (sourceType === 'dicom') {
      if (!dicomSrc) return null;
      const [hh, ww] = dicomSrc.image_shape ?? [0, 0];
      // Para MOSTRAR se usa el preview 8-bit normalizado (el image.png 16-bit crudo,
      // con intensidades DICOM bajas, se vería casi negro). Mismas dimensiones 1:1, así
      // que las coords de ROI/cruz/polígonos no cambian. El backend segmenta sobre el
      // image.png 16-bit (fuente de verdad) vía el src_id, no sobre esta URL.
      return { url: dicomSrc.preview_url, width: ww, height: hh };
    }
    if (rec && image) {
      return {
        url: SegmentacionService.imageUrl(rec.date, rec.folder, algorithm, 'magnitude', image.filename),
        width: image.width, height: image.height,
      };
    }
    return null;
  }, [sourceType, dicomSrc, rec, image, algorithm]);

  const roiScope = activeImage && (sourceType === 'dicom' ? dicomSrc && dicomFile : rec) ? {
    date: sourceType === 'dicom' ? 'dicom' : rec!.date,
    folder: sourceType === 'dicom'
      ? JSON.stringify([dicomFile!.file_id, dicomSrc!.corte?.eje, dicomSrc!.corte?.indice])
      : rec!.folder,
    algorithm: sourceType === 'dicom' ? 'dicom' : algorithm,
    aligned: false, width: activeImage.width, height: activeImage.height,
  } : undefined;
  const search = useGeometry(roiScope, 'BUSQUEDA', { points: pairs(roiPolygon) },
    v => setRoiPolygon(vertices(v.points)));
  const cross = medMode === 'punto';
  const measure = useGeometry(medMode === 'perpendicular' ? undefined : roiScope, cross ? 'CRUZ' : 'TRAMO', {
    points: cross ? (center ? pairs([center]) : []) : (tramoStart && tramoEnd ? pairs([tramoStart,tramoEnd]) : []),
    angle: rotationDeg,
  }, v => {
    const [first, last] = vertices(v.points);
    if (cross) setCenter(first || null);
    else { setTramoStart(first || null); setTramoEnd(last || null); }
    setRotationDeg(v.angle || 0);
  });

  // Parámetros de fuente para los requests de segmentación (run / manual).
  const buildSourceParams = useCallback(() =>
    sourceType === 'dicom'
      ? { source_type: 'dicom' as const, src_id: dicomSrc?.src_id }
      : {
          source_type: 'reconstruction' as const,
          date: rec?.date, folder: rec?.folder, algorithm,
          image_type: 'magnitude', filename: image?.filename,
        },
  [sourceType, dicomSrc, rec, algorithm, image]);

  // Mintea/recupera el analysis_id según la fuente (DICOM agrupa por codigo_estudio).
  const ensureAnalysisId = useCallback(async (): Promise<string> => {
    if (analysisId) return analysisId;
    const a = sourceType === 'dicom'
      ? await SegmentacionService.startAnalysis('dicom', dicomFile?.codigo_estudio ?? dicomSrc?.src_id ?? 'dicom')
      : await SegmentacionService.startAnalysis(rec!.date, rec!.folder);
    setAnalysisId(a.analysis_id);
    return a.analysis_id;
  }, [analysisId, sourceType, dicomFile, dicomSrc, rec]);

  // ── Handlers de la fuente DICOM ──
  const onDicomPicked = (f: DicomFile, info: DicomFileInfo) => {
    setError(null); setDicomFile(f); setDicomInfo(info); setDicomSrc(null);
  };
  const onDicomMaterialized = (res: MaterializeResponse) => {
    setDicomSrc(res);
    setSujetoId(dicomFile?.codigo_estudio ?? null);
    setAnalysisId(null);
    // reset de la cadena posterior
    setSegJob(null); setMask(null); setConfirmResp(null);
    setFillResp(null); setSmoothResp(null); setAreaResp(null); setThickness(null);
  };

  useEffect(() => {
    guard(async () => {
      const [r, o] = await Promise.all([
        SegmentacionService.listReconstructions(),
        SegmentacionService.getOptions(),
      ]);
      setRecs(r.reconstructions);
      setOptions(o);
      setMetaheuristic(o.defaults.metaheuristic);
      setObjective(o.defaults.objective);
      setDimension(o.defaults.dimension);
    });
  }, [guard]);

  // Polling del job de segmentación
  const segIdRef = useRef<string | null>(null);
  useEffect(() => {
    if (!polling || !segIdRef.current) return;
    const id = setInterval(() => {
      guard(async () => {
        const j = await SegmentacionService.getSegmentationJob(segIdRef.current as string);
        setSegJob(j);
        if (j.status === 'COMPLETED' || j.status === 'FAILED') {
          setPolling(false);
          if (j.status === 'COMPLETED' && j.n_levels) setSelectedLevel(j.n_levels - 1);
        }
      });
    }, 2500);
    return () => clearInterval(id);
  }, [polling, guard]);

  const loadImages = (r: ReconstructionInfo, algo: string) =>
    guard(async () => {
      const imgs = await SegmentacionService.listImages(r.date, r.folder, algo, 'magnitude');
      setImage(imgs.images[0] ?? null);   // SÓLO la primera imagen (como mapas_t2)
    });

  const selectRec = (r: ReconstructionInfo) => {
    setRec(r); setSujetoId(r.patient_id);
    const algo = r.algorithms[0]?.name ?? 'cs';
    setAlgorithm(algo); loadImages(r, algo);
  };
  const changeAlgorithm = (algo: string) => { setAlgorithm(algo); if (rec) loadImages(rec, algo); };

  const startAndRun = () =>
    guard(async () => {
      if (!activeImage) return;
      const aId = await ensureAnalysisId();
      if (roiPolygon.length >= 3 && !(await search.save())) return;
      const launch = await SegmentacionService.runSegmentation({
        ...buildSourceParams(),
        metaheuristic, objective, dimension,
        pop_size: options?.defaults.pop_size ?? 30, epochs: options?.defaults.epochs ?? 50,
        mode, analysis_id: aId,
        roi_polygon: roiPolygon.length >= 3 ? roiPolygon.map((v) => [v.x, v.y]) : null,
        seed: segSeed === '' ? 42 : Number(segSeed),
        robust_percentile: parseFloat(robustPct) || 0,
      });
      segIdRef.current = launch.seg_id;
      setSegJob(null); setPolling(true);
    });

  const doSelectMask = () =>
    guard(async () => {
      if (!segJob) return;
      const m = await SegmentacionService.selectMask({ seg_id: segJob.seg_id, level_index: selectedLevel });
      setMask(m);
      setFillResp(null); setSmoothResp(null); setConfirmResp(null); setAreaResp(null);
      setStep(3);
    });

  // ── Modo manual (Etapa 8) — 2 polígonos → máscara confirmada ──
  const [manualBusy, setManualBusy] = useState(false);
  const doManualSegment = (payload: {
    polygon_external: number[][]; polygon_internal: number[][]; escala_canvas: number;
  }) =>
    guard(async () => {
      if (!activeImage) return;
      setManualBusy(true);
      try {
        const aId = await ensureAnalysisId();
        const conf = await SegmentacionService.segmentManual({
          ...buildSourceParams(),
          polygon_external: payload.polygon_external,
          polygon_internal: payload.polygon_internal,
          escala_canvas: payload.escala_canvas,
          analysis_id: aId, sujeto_id: sujetoId,
        });
        setMask(null); setFillResp(null); setSmoothResp(null); setAreaResp(null);
        setConfirmResp(conf);
        bumpHistory();
      } finally {
        setManualBusy(false);
      }
    });

  const applyFill = () =>
    guard(async () => {
      if (!mask) return;
      const r = await SegmentacionService.fillMask(mask.mask_id, closeKernel, keepMarrow);
      setFillResp(r); setConfirmResp(null);
    });
  const applySmooth = () =>
    guard(async () => {
      if (!mask) return;
      // El slider expresa ε×100 (0..5) → epsilon real 0..0.05 (fracción del perímetro)
      const r = await SegmentacionService.smoothMask(mask.mask_id, openKernel, blurKsize, approxEps / 100);
      setSmoothResp(r); setConfirmResp(null);
    });
  const resetRefine = () => { setFillResp(null); setSmoothResp(null); setConfirmResp(null); };
  const doConfirm = () =>
    guard(async () => {
      if (!mask) return;
      setAreaResp(null);
      setConfirmResp(await SegmentacionService.confirmMask(mask.mask_id));
    });

  const nxValue = nx ? parseInt(nx, 10) : 500;
  const fovValue = parseFloat(fovMm);
  const pixelSpacing = fovValue > 0 && nxValue > 0 ? fovValue / nxValue : null;

  // Para DICOM el spacing sale del header (no se fuerza FOV/Nx); para UTE se requiere FOV/Nx.
  const isDicom = sourceType === 'dicom';
  const doComputeArea = () =>
    guard(async () => {
      if (!confirmResp || (!isDicom && !pixelSpacing)) return;
      setAreaBusy(true);
      try {
        const a = isDicom
          ? await SegmentacionService.computeArea(confirmResp.mask_id)
          : await SegmentacionService.computeArea(confirmResp.mask_id, fovValue, nxValue);
        setAreaResp(a);
        bumpHistory();   // el área persistida viaja al historial
      } finally {
        setAreaBusy(false);
      }
    });

  const doMeasure = () =>
    guard(async () => {
      if (!confirmResp || !center) return;
      if (!(await measure.save())) return;
      const t = await SegmentacionService.measureThickness({
        mask_id: confirmResp.mask_id, center,
        fov_mm: isDicom ? null : fovValue, nx: isDicom ? null : nxValue,
        rotation_deg: rotationDeg,
        analysis_id: analysisId, sujeto_id: sujetoId,
      });
      setThickness(t);
      bumpHistory();   // refresca el panel persistente con la nueva medición
    });

  // Modo tramo: mismo origen de spacing que la cruz (FOV/Nx o DICOM del header)
  const doMeasureTramo = () =>
    guard(async () => {
      if (!confirmResp || !tramoStart || !tramoEnd) return;
      if (!(await measure.save())) return;
      const t = await SegmentacionService.measureTramo({
        mask_id: confirmResp.mask_id,
        center_start: tramoStart, center_end: tramoEnd,
        fov_mm: isDicom ? null : fovValue, nx: isDicom ? null : nxValue,
        rotation_deg: rotationDeg,
        analysis_id: analysisId, sujeto_id: sujetoId,
      });
      setTramo(t);
      bumpHistory();
    });

  // overlay actual del refinamiento (suavizado > relleno > cruda)
  const refineOverlay = smoothResp?.overlay_url || fillResp?.overlay_url || mask?.overlay_url || '';

  // Tamaño de píxel que la máscara trae del .dcm ([fila, columna] mm/px); null
  // si la imagen no lo trae (UTE). Es el que usa por defecto el método
  // perpendicular; para esas imágenes se ingresa a mano.
  const headerSpacing: [number, number] | null = confirmResp?.pixel_spacing_mm?.length === 2
    ? [confirmResp.pixel_spacing_mm[0], confirmResp.pixel_spacing_mm[1]]
    : null;

  // Panel de área: común a los tres modos de medición (sólo se renderiza con
  // una máscara confirmada).
  const panelArea = confirmResp && (
    <AreaPanel
      fovMm={fovMm} nx={nx} onFovChange={setFovMm} onNxChange={setNx}
      corticalPx={confirmResp.area_px} marrowPx={confirmResp.area_marrow_px}
      onCompute={doComputeArea} area={areaResp} busy={areaBusy}
      dicomSpacing={isDicom ? (dicomSrc?.pixel_spacing_mm ?? null) : null}
    />
  );

  return (
    <div className="mt-3">
      <div className="mb-2 flex items-center gap-2">
        <MdGrain className="h-7 w-7 text-brand-500" />
        <h1 className="text-xl font-bold text-navy-700 dark:text-white">{uiText("Segmentación Ósea (Metaheurística)")}</h1>
      </div>

      <SegmentacionGuide />

      <Card extra="p-4">
        <Stepper current={step} go={i=>setStep(!mask && step===4 && (i===2 || i===3) ? 0 : i)} steps={steps} />
        {error && (
          <div className="mb-3 flex items-center gap-2 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
            <MdError /> {uiText(error)}
          </div>
        )}

        {/* Paso 1 — Fuente de imagen */}
        {step === 0 && (
          <div className="space-y-3">
            <h2 className="font-semibold text-navy-700 dark:text-white">{uiText("1. Fuente de imagen")}</h2>

            {/* Toggle de fuente: Reconstrucción UTE vs Imagen DICOM (paciente) */}
            <div className="inline-flex rounded-md border border-gray-300 p-0.5 dark:border-navy-600">
              {([
                ['reconstruction', 'Reconstrucción UTE'],
                ['dicom', 'Imagen DICOM (paciente)'],
              ] as const).map(([val, label]) => (
                <button
                  key={val}
                  onClick={() => { if (sourceType!==val) { setConfirmResp(null); setAreaResp(null); setAnalysisId(null); } setSourceType(val); }}
                  className={`rounded px-4 py-1.5 text-sm font-medium transition ${
                    sourceType === val
                      ? 'bg-brand-500 text-white'
                      : 'text-gray-600 hover:bg-gray-50 dark:text-gray-300 dark:hover:bg-navy-700'
                  }`}
                >
                  {uiText(label)}
                </button>
              ))}
            </div>
            <p className="text-xs text-gray-500">
              {sourceType === 'reconstruction'
                ? uiText("Imagen de magnitud de la reconstrucción radial UTE.")
                : uiText("Localizer 2D o secuencia T1 3D cargada en registro-paciente (categoría «Imágenes»). El T1 3D requiere elegir el corte.")}
            </p>

            {/* Reconstrucción UTE */}
            {sourceType === 'reconstruction' && (
              <>
                {recs.length > 0 && <SourceSearch {...recSearch.controls} lang={langCt}
                  label={langCt==='es' ? 'Buscar por sujeto, fecha, carpeta o algoritmo' : 'Search by subject, date, folder or algorithm'}
                  selected={rec && `${rec.patient_id} · ${rec.date} · ${rec.folder}`} />}
                <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
                  {recSearch.rows.map((r) => (
                    <button key={`${r.date}/${r.folder}`} onClick={() => selectRec(r)}
                      className={`rounded-md border p-2 text-left text-sm ${rec?.date === r.date && rec?.folder === r.folder ? 'border-brand-500 bg-brand-50' : 'border-gray-200 dark:border-navy-600'}`}>
                      <div className="font-medium text-navy-700 dark:text-white">{r.patient_id}</div>
                      <div className="text-xs text-gray-500">{r.date} · {r.folder}</div>
                      <div className="text-xs text-gray-400">{r.total_images} img · {r.algorithms.map((a) => a.name).join(', ')}</div>
                    </button>
                  ))}
                  {recs.length === 0 && <p className="text-sm text-gray-500">{uiText("No hay reconstrucciones disponibles.")}</p>}
                </div>
                {rec && (
                  <div className="flex items-center gap-2">
                    <label className="text-sm text-gray-600">{uiText("Algoritmo:")}</label>
                    <select value={algorithm} onChange={(e) => changeAlgorithm(e.target.value)} className="rounded border px-2 py-1 text-sm dark:bg-navy-800">
                      {rec.algorithms.map((a) => <option key={a.name} value={a.name}>{a.name}</option>)}
                    </select>
                  </div>
                )}
              </>
            )}

            {/* Imagen DICOM: sujeto/archivo (Etapa 8) + selección de corte (Etapa 9) */}
            {sourceType === 'dicom' && (
              <>
                <DicomSubjectSelector onPicked={onDicomPicked} selectedFileId={dicomFile?.file_id} onError={setError} />
                {dicomFile && dicomInfo && (
                  <DicomSliceSelector file={dicomFile} info={dicomInfo} onMaterialized={onDicomMaterialized} onError={setError} />
                )}
              </>
            )}

            {/* Preview de la imagen activa (común a ambas fuentes) */}
            {activeImage && (
              <div>
                <div className="mb-1 text-xs text-gray-500">{uiText("Imagen a segmentar")}</div>
                <ImageCanvas
                  imageUrl={activeImage.url}
                  imageWidth={activeImage.width} imageHeight={activeImage.height} fitWidth={460} />
              </div>
            )}

            {activeImage && (
              <div>
                <div className="mb-1 text-sm font-medium text-navy-700 dark:text-white">{uiText("Modo de segmentación")}</div>
                <div className="inline-flex rounded-md border border-gray-300 p-0.5 dark:border-navy-600">
                  {([
                    ['metaheuristic', 'Metaheurístico', 'Algoritmos + refinado automático'],
                    ['manual', 'Manual', 'Dibujar 2 polígonos (externo + interno)'],
                  ] as const).map(([val, label, hint]) => (
                    <button
                      key={val}
                      onClick={() => setSegMode(val)}
                      title={uiText(hint)}
                      className={`rounded px-4 py-1.5 text-sm font-medium transition ${
                        segMode === val
                          ? 'bg-brand-500 text-white'
                          : 'text-gray-600 hover:bg-gray-50 dark:text-gray-300 dark:hover:bg-navy-700'
                      }`}
                    >
                      {uiText(label)}
                    </button>
                  ))}
                </div>
                <p className="mt-1 text-xs text-gray-500">
                  {segMode === 'metaheuristic'
                    ? uiText("Segmenta el hueso con una metaheurística sobre la ROI y luego refina la máscara.")
                    : uiText("Traza el contorno externo del hueso y el interno (frontera con la médula) directamente sobre la imagen.")}
                </p>
              </div>
            )}

            {src && checking && <p role="status">{langCt==='es'?'Buscando máscaras confirmadas…':'Looking for confirmed masks…'}</p>}
            {src && resumeError && <p role="alert">{langCt==='es'?'No se pudo consultar el historial del corte.':'Could not load the slice history.'}</p>}
            {src && resumable.map(({confirmation:m,area,analysis_id,created_at})=>(
              <div key={m.mask_id} className="flex flex-wrap items-center gap-3 rounded-lg border border-blue-200 p-3 text-sm">
                <strong>{langCt==='es'?'Máscara confirmada':'Confirmed mask'}</strong>
                <span>{m.area_px} px · {created_at.slice(0,19).replace('T',' ')}</span>
                <button type="button" className="ml-auto rounded bg-blue-700 px-4 py-2 text-white" onClick={()=>{
                  setConfirmResp(m); setAreaResp(area); setAnalysisId(analysis_id);
                  setSegJob(null); setMask(null); setFillResp(null); setSmoothResp(null);
                  setThickness(null); setTramo(null); setCenter(null); setTramoStart(null); setTramoEnd(null);
                  setError(null); setMedMode('perpendicular'); setStep(4);
                }}>
                  {langCt==='es'?'Usar máscara y medir Ct.Th':'Use mask and measure Ct.Th'}
                </button>
              </div>
            ))}

            <div className="flex justify-end">
              <Btn onClick={() => setStep(1)} disabled={!activeImage}>{uiText("Continuar →")}</Btn>
            </div>
          </div>
        )}

        {/* Paso 2 (manual) — lienzo de 2 polígonos → máscara confirmada (Etapa 8) */}
        {step === 1 && segMode === 'manual' && activeImage && (
          <div className="space-y-3">
            <h2 className="font-semibold text-navy-700 dark:text-white">{uiText("2. Segmentación manual (2 polígonos)")}</h2>
            <ManualSegmentationCanvas scope={roiScope}
              imageUrl={activeImage.url}
              imageWidth={activeImage.width} imageHeight={activeImage.height}
              onSubmit={doManualSegment} busy={manualBusy}
            />
            {confirmResp && confirmResp.modo === 'manual' && (
              <div className="flex items-center gap-1 text-sm text-green-700">
                <MdCheckCircle /> {uiText("Máscara manual creada · cortical")} {confirmResp.area_px} px
                {confirmResp.area_mm2 != null && ` (${confirmResp.area_mm2} mm²)`}
                {confirmResp.area_marrow_px != null && uiText(" · médula {{0}} px", confirmResp.area_marrow_px)}
              </div>
            )}
            <div className="flex justify-between">
              <Btn kind="ghost" onClick={() => setStep(0)}>{uiText("← Atrás")}</Btn>
              <Btn onClick={() => setStep(4)} disabled={!confirmResp}>{uiText("Ir a medir grosor →")}</Btn>
            </div>
          </div>
        )}

        {/* Paso 2 (metaheurístico) */}
        {step === 1 && segMode === 'metaheuristic' && (
          <div className="space-y-3">
            <h2 className="font-semibold text-navy-700 dark:text-white">{uiText("2. ROI + segmentación metaheurística")}</h2>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <label className="text-sm">{uiText("Metaheurística")}
                <select value={metaheuristic} onChange={(e) => setMetaheuristic(e.target.value)} className="mt-1 w-full rounded border px-2 py-1 dark:bg-navy-800">
                  {options?.metaheuristics.map((m) => <option key={m}>{m}</option>)}
                </select>
              </label>
              <label className="text-sm">{uiText("Función objetivo")}
                <select value={objective} onChange={(e) => setObjective(e.target.value)} className="mt-1 w-full rounded border px-2 py-1 dark:bg-navy-800">
                  {options?.objectives.map((o) => <option key={o}>{o}</option>)}
                </select>
              </label>
              <label className="text-sm">{uiText("Dimensión (umbrales)")}
                <select value={dimension} onChange={(e) => setDimension(Number(e.target.value))} className="mt-1 w-full rounded border px-2 py-1 dark:bg-navy-800">
                  {options?.dimensions.map((d) => <option key={d}>{d}</option>)}
                </select>
              </label>
              <label className="text-sm">{uiText("Modo")}
                <select value={mode} onChange={(e) => setMode(e.target.value as 'PROD' | 'TEST')} className="mt-1 w-full rounded border px-2 py-1 dark:bg-navy-800">
                  <option value="PROD">{uiText("PROD (completo)")}</option>
                  <option value="TEST">{uiText("TEST (rápido)")}</option>
                </select>
              </label>
            </div>

            {activeImage && (
              <div className="flex flex-col gap-4 lg:flex-row">
                <div>
                  <div className="mb-1 text-sm font-medium text-navy-700 dark:text-white">{uiText("Región de interés (recomendado en imágenes ruidosas)")}</div>
                  {search.controls}
                <RoiPolygonCanvas roiId={search.selected}
                    imageUrl={activeImage.url}
                    imageWidth={activeImage.width} imageHeight={activeImage.height}
                    polygon={roiPolygon} onChange={setRoiPolygon} displayWidth={440} />
                </div>
                <div className="max-w-[280px]">
                  <label className="mb-3 block text-sm">{uiText("Semilla de segmentación")}
                <input type="number" min={0} max={4294967295} step={1} value={segSeed} placeholder="42"
                  onChange={e => setSegSeed(e.target.value)}
                  className="mt-1 w-full rounded border px-2 py-1 dark:bg-navy-800" />
              </label>
              <label className="text-sm">{uiText("Recorte robusto de límites (%)")}
                    <input type="number" min={0} max={20} step={0.5} value={robustPct}
                      onChange={(e) => setRobustPct(e.target.value)} className="mt-1 w-full rounded border px-2 py-1 dark:bg-navy-800" />
                  </label>
                  <p className="mt-1 text-xs text-gray-500">
                    {uiText("Descarta ese % de intensidades extremas al fijar el min/max del espacio de búsqueda — excluye píxeles aislados (spikes/artefactos radiales). 0 = min/max crudos.")}
                  </p>
                </div>
              </div>
            )}

            <div className="flex items-center gap-2">
              <Btn onClick={startAndRun} disabled={polling}>{polling ? uiText("Segmentando…") : uiText("Segmentar")}</Btn>
              {segJob && <span className="text-sm text-gray-600">{uiText("Estado:")} <b>{uiText(segJob.status)}</b> {uiText(segJob.message)}</span>}
            </div>

            {segJob?.status === 'COMPLETED' && (
              <div className="space-y-2">
                <div className="text-sm text-gray-600">{segJob.n_levels} {uiText("niveles · fitness")} {segJob.metrics?.best_fitness} · PSNR {segJob.metrics?.psnr} · SSIM {segJob.metrics?.ssim} · {segJob.elapsed_s}s</div>
                {segJob.bounds && (
                  <div className="rounded-md bg-gray-50 px-3 py-2 text-xs text-gray-700 dark:bg-navy-800 dark:text-gray-200">
                    <div className="font-medium">{uiText("Espacio de búsqueda (auto-ajustado, robusto):")}</div>
                    <div>min/max usados (16-bit): <b>{segJob.bounds.search_min_16bit}</b> – <b>{segJob.bounds.search_max_16bit}</b> {uiText("· rango crudo:")} {segJob.bounds.raw_min_16bit} – {segJob.bounds.raw_max_16bit} {uiText("· recorte:")} {segJob.bounds.robust_percentile}%</div>
                    {segJob.thresholds_16bit && <div>{uiText("umbrales (16-bit):")} {segJob.thresholds_16bit.join(', ')}</div>}
                    {segJob.roi_area_px != null && <div>ROI: {segJob.roi_area_px} px</div>}
                  </div>
                )}
              </div>
            )}
            <div className="flex justify-between">
              <Btn kind="ghost" onClick={() => setStep(0)}>{uiText("← Atrás")}</Btn>
              <Btn onClick={() => setStep(2)} disabled={segJob?.status !== 'COMPLETED'}>{uiText("Continuar →")}</Btn>
            </div>
          </div>
        )}

        {/* Paso 3 — Selección del nivel del hueso por IMÁGENES */}
        {step === 2 && segJob?.status === 'COMPLETED' && (
          <div className="space-y-3">
            <h2 className="font-semibold text-navy-700 dark:text-white">{uiText("3. Selecciona el nivel del hueso")}</h2>
            <p className="text-sm text-gray-500">{uiText("Haz click en la imagen del nivel que corresponde al hueso cortical.")}</p>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4">
              {(segJob.level_preview_urls ?? []).map((url, i) => (
                <button key={i} onClick={() => setSelectedLevel(i)}
                  className={`rounded-md border-2 p-1 text-center ${selectedLevel === i ? 'border-brand-500 ring-2 ring-brand-300' : 'border-gray-200 dark:border-navy-600'}`}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={url} alt={uiText("Nivel {{0}}", i)} className="w-full rounded object-contain" />
                  <div className="mt-1 text-xs font-medium text-gray-600 dark:text-gray-300">{uiText("Nivel")} {i}</div>
                </button>
              ))}
            </div>
            <div className="flex items-center justify-between">
              <Btn kind="ghost" onClick={() => setStep(1)}>{uiText("← Atrás")}</Btn>
              <Btn onClick={doSelectMask}>{uiText("Usar nivel")} {selectedLevel} →</Btn>
            </div>
          </div>
        )}

        {/* Paso 4 — Refinar INTERACTIVO */}
        {step === 3 && mask && (
          <div className="space-y-3">
            <h2 className="font-semibold text-navy-700 dark:text-white">{uiText("4. Refinar la máscara")}</h2>
            <div className="flex flex-col gap-5 lg:flex-row">
              {/* Controles */}
              <div className="w-full max-w-[320px] space-y-4">
                <div className="rounded-md border border-gray-200 p-3 dark:border-navy-600">
                  <div className="mb-2 text-sm font-semibold text-navy-700 dark:text-white">{uiText("Rellenar huecos")}</div>
                  <Slider label={uiText("Cierre (kernel)")} value={closeKernel} set={setCloseKernel} min={1} max={11} step={2} />
                  <label className="mt-2 flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={keepMarrow} onChange={(e) => setKeepMarrow(e.target.checked)} />
                    {uiText("Conservar cavidad medular")}
                  </label>
                  <div className="mt-2"><Btn kind="ghost" onClick={applyFill}>{uiText("Aplicar relleno")}</Btn></div>
                  {fillResp && <div className="mt-1 text-xs text-gray-500">{uiText("Rellenados")} {fillResp.holes_filled} {uiText("px · médula")} {fillResp.kept_marrow ? `✔ (${fillResp.marrow_area_px}px)` : '—'}</div>}
                </div>

                <div className="rounded-md border border-gray-200 p-3 dark:border-navy-600">
                  <div className="mb-2 text-sm font-semibold text-navy-700 dark:text-white">{uiText("Suavizar bordes")}</div>
                  <Slider label={uiText("Apertura (kernel)")} value={openKernel} set={setOpenKernel} min={1} max={11} step={2} />
                  <Slider label={uiText("Blur (mediana)")} value={blurKsize} set={setBlurKsize} min={1} max={11} step={2} />
                  <Slider label="Simplificar contorno (ε×100)" value={approxEps} set={setApproxEps} min={0} max={5} step={1} />
                  <div className="mt-2"><Btn kind="ghost" onClick={applySmooth}>{uiText("Aplicar suavizado")}</Btn></div>
                  {smoothResp && <div className={`mt-1 text-xs ${smoothResp.is_ring ? 'text-green-600' : 'text-amber-600'}`}>{smoothResp.is_ring ? uiText("Anillo OK (borde interno + externo)") : uiText("Se cerró el agujero — baja los kernels")}</div>}
                </div>

                <div className="flex flex-wrap gap-2">
                  <Btn kind="ghost" onClick={resetRefine}><MdUndo className="-mt-0.5 inline" /> {uiText("Deshacer")}</Btn>
                  <Btn onClick={doConfirm}>{uiText("Confirmar máscara")}</Btn>
                </div>
                {confirmResp && (
                  <div className="flex items-center gap-1 text-sm text-green-700">
                    <MdCheckCircle /> {uiText("Confirmada ·")} {confirmResp.area_px} px
                    {confirmResp.area_mm2 != null && ` (${confirmResp.area_mm2} mm²)`}
                  </div>
                )}
              </div>

              {/* Vista grande del resultado actual */}
              <div className="flex-1">
                <div className="mb-1 text-xs text-gray-500">
                  {uiText("Vista actual:")} {smoothResp ? uiText("suavizada") : fillResp ? uiText("rellenada") : uiText("cruda (nivel elegido)")} {uiText("— ajusta los valores y aplica para ver el efecto.")}
                </div>
                {refineOverlay && activeImage && (
                  <ImageCanvas
                    imageUrl={`${refineOverlay}?t=${fillResp?.holes_filled ?? 0}-${smoothResp?.area_px_final ?? 0}`}
                    imageWidth={activeImage.width} imageHeight={activeImage.height} fitWidth={520} />
                )}
              </div>
            </div>
            <div className="flex justify-between">
              <Btn kind="ghost" onClick={() => setStep(2)}>{uiText("← Atrás")}</Btn>
              <Btn onClick={() => setStep(4)} disabled={!confirmResp}>{uiText("Continuar →")}</Btn>
            </div>
          </div>
        )}

        {/* Paso 5 — Grosor (vista mejorada: cruz rotable + grosor medio destacado;
            tramo; perfiles perpendiculares al borde) */}
        {step === 4 && confirmResp && activeImage && (
          <div className="space-y-4">
            <h2 className="font-semibold text-navy-700 dark:text-white">{uiText("5. Medición de grosor cortical")}</h2>

            {/* Toggle de modo: PUNTO (cruz, intacto) | TRAMO (promedio de un segmento)
                | PERPENDICULAR (perfiles al borde sobre la imagen original) */}
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold uppercase tracking-wide text-gray-500">{uiText("Modo:")}</span>
              {(Object.keys(MED_MODES) as MedMode[]).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setMedMode(m)}
                  title={uiText(MED_MODES[m].hint)}
                  className={[
                    'rounded-lg px-3 py-1.5 text-sm font-medium transition-colors',
                    medMode === m
                      ? 'bg-brand-500 text-white'
                      : 'border border-gray-200 dark:border-navy-600 text-gray-600 dark:text-gray-300 hover:border-brand-400',
                  ].join(' ')}
                >
                  {uiText(MED_MODES[m].label)}
                </button>
              ))}
              <span className="text-xs text-gray-400">{uiText(MED_MODES[medMode].hint)}</span>
            </div>

            {medMode === 'perpendicular' ? (
              <PerpendicularMeasurePanel key={confirmResp.mask_id} scope={roiScope}
                imageUrl={activeImage.url}
                imageWidth={activeImage.width} imageHeight={activeImage.height}
                maskId={confirmResp.mask_id}
                headerSpacing={headerSpacing}
                fovMm={fovMm} nx={nx} onFovMm={setFovMm} onNx={setNx}
                analysisId={analysisId} sujetoId={sujetoId}
                onMedidaGuardada={bumpHistory}
              >
                {panelArea}
              </PerpendicularMeasurePanel>
            ) : (
              <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                {/* Columna izquierda: canvas (cruz o banda del tramo) + rotación */}
                <div className="space-y-3">
                  {measure.controls}
                  {medMode === 'punto' ? (
                    <ThicknessCrossCanvas roiId={measure.selected}
                      imageUrl={confirmResp.overlay_url} imageWidth={activeImage.width} imageHeight={activeImage.height}
                      center={center} onChange={setCenter} rotationDeg={rotationDeg} displayWidth={460}
                    />
                  ) : (
                    <ThicknessBandCanvas roiId={measure.selected}
                      imageUrl={confirmResp.overlay_url} imageWidth={activeImage.width} imageHeight={activeImage.height}
                      start={tramoStart} end={tramoEnd}
                      onChange={(s, e) => { setTramoStart(s); setTramoEnd(e); }}
                      rotationDeg={rotationDeg}
                      spacing={
                        isDicom && dicomSrc?.pixel_spacing_mm?.length === 2
                          ? { sy: dicomSrc.pixel_spacing_mm[0], sx: dicomSrc.pixel_spacing_mm[1] }
                          : pixelSpacing
                            ? { sy: pixelSpacing, sx: pixelSpacing }   // FOV/Nx: isotrópico
                            : null
                      }
                      displayWidth={460}
                    />
                  )}
                  <div className="rounded-md border border-gray-200 p-3 dark:border-navy-600">
                    <Slider
                      label={medMode === 'punto' ? uiText("Rotación de la cruz (°)") : uiText("Rotación de las líneas (°, compartida)")}
                      value={rotationDeg} set={setRotationDeg} min={-90} max={90} step={1}
                    />
                    <div className="mt-1 flex items-center gap-2">
                      <Btn kind="ghost" onClick={() => setRotationDeg(0)}>{tr('Restablecer a 0°')}</Btn>
                      {medMode === 'tramo' && tramoStart && (
                        <Btn kind="ghost" onClick={() => { setTramoStart(null); setTramoEnd(null); setTramo(null); }}>
                          {uiText("Reiniciar tramo")}
                        </Btn>
                      )}
                      <span className="text-xs text-gray-500">
                        {medMode === 'punto'
                          ? uiText("Gira la cruz para alinear los brazos con la dirección del hueso a medir.")
                          : uiText("Gira AMBAS líneas a la vez para alinearlas con el hueso; el tramo se muestrea entre ellas.")}
                      </span>
                    </div>
                  </div>
                </div>

                {/* Columna derecha: mediciones + acción + resultados */}
                <div className="space-y-3">
                  {panelArea}
                  {medMode === 'punto' ? (
                    <Btn onClick={doMeasure} disabled={!center || (!isDicom && !pixelSpacing)}>{uiText("Medir grosor")}</Btn>
                  ) : (
                    <Btn onClick={doMeasureTramo} disabled={!tramoStart || !tramoEnd || (!isDicom && !pixelSpacing)}>
                      {uiText("Medir tramo")}
                    </Btn>
                  )}

                  {medMode === 'tramo' && tramo && (
                    <div className="space-y-3 rounded-md border border-gray-200 p-3 dark:border-navy-600">
                      {/*
                        Promedio por PARED: la del lado 'up' rotado (roja en la leyenda
                        de la cruz) y la del lado 'down' (azul). Muestras descartadas
                        contadas a la vista — nunca en silencio (runbook §1).
                      */}
                      <div className="grid grid-cols-2 gap-3">
                        {(['up', 'down'] as const).map((lado) => {
                          const s = tramo.sides[lado];
                          return (
                            <div key={lado} className="rounded-lg border border-gray-100 dark:border-navy-700 p-2">
                              <div className="flex items-baseline gap-1.5">
                                <span className={`h-2.5 w-2.5 rounded-full ${lado === 'up' ? 'bg-red-500' : 'bg-blue-500'}`} />
                                <span className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                                  {uiText("Pared")} {lado === 'up' ? uiText("superior") : uiText("inferior")}
                                </span>
                              </div>
                              <div className="mt-1 flex items-baseline gap-1.5">
                                <span className="text-3xl font-bold leading-none text-brand-600 dark:text-brand-300">
                                  {s.mean_mm ?? s.mean_px ?? '—'}
                                </span>
                                <span className="text-xs text-gray-500">
                                  {s.mean_mm != null ? 'mm' : s.mean_px != null ? 'px' : ''}
                                </span>
                              </div>
                              <div className="mt-0.5 text-xs text-gray-500">
                                {s.mean_mm != null && uiText("± {{0}} (σ) · mín {{1}} · máx {{2}} · ", s.std_mm, s.min_mm, s.max_mm)}
                                {s.n_valid}/{s.n_total} {uiText("válidas")}
                                {s.n_discarded > 0 && (
                                  <span className="text-amber-600"> · {s.n_discarded} {uiText("descartadas")}</span>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                      <div className="flex items-center justify-between gap-2">
                        <div className="text-xs text-gray-500">
                          {uiText("Tramo:")} {tramo.n_samples} {uiText("muestras · rotación")} {tramo.rotation_deg}° ·
                          {' '}{uiText("promedio global")} {tramo.overall.mean_mm ?? tramo.overall.mean_px ?? '—'}
                          {tramo.overall.mean_mm != null ? ' mm' : tramo.overall.mean_px != null ? ' px' : ''}
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          <a href={SegmentacionService.exportExcelUrl(tramo.thk_id)}
                            className="inline-flex items-center gap-1 rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 dark:border-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300">
                            <MdDownload /> Excel
                          </a>
                          {tramo.overlay_url && (
                            <a href={`${tramo.overlay_url}?t=${tramo.thk_id}`} target="_blank" rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 text-xs text-gray-500 hover:text-brand-600 hover:underline">
                              <MdDownload className="h-3.5 w-3.5" /> Overlay (PNG)
                            </a>
                          )}
                        </div>
                      </div>
                      {tramo.warnings.length > 0 && (
                        <div className="text-xs text-amber-600">{tramo.warnings.join(' ')}</div>
                      )}
                      {/*
                        Muestras descartadas con su motivo: visible sin abrir nada.
                        Overlay PNG y Excel del tramo: Etapas 2b/3 del runbook.
                      */}
                      {tramo.samples.some((s) => s.note) && (
                        <details className="text-xs text-gray-500">
                          <summary className="cursor-pointer select-none text-amber-600">
                            {tramo.samples.filter((s) => s.note).length} {uiText("muestras descartadas (ver motivos)")}
                          </summary>
                          <ul className="mt-1 max-h-32 overflow-y-auto">
                            {tramo.samples.filter((s) => s.note).map((s) => (
                              <li key={s.index} className="font-mono">
                                #{s.index} ({s.center.x}, {s.center.y}) · {s.note}
                              </li>
                            ))}
                          </ul>
                        </details>
                      )}
                    </div>
                  )}

                  {thickness && medMode === 'punto' && (
                    <div className="space-y-3 rounded-md border border-gray-200 p-3 dark:border-navy-600">
                      {/* Grosor medio DESTACADO */}
                      <div className="flex items-end justify-between">
                        <div>
                          <div className="flex items-baseline gap-2">
                            <span className="text-4xl font-bold leading-none text-brand-600 dark:text-brand-300">
                              {thickness.summary.mean_mm ?? thickness.summary.mean_px ?? '—'}
                            </span>
                            <span className="text-sm text-gray-500">
                              {thickness.summary.mean_mm != null ? 'mm' : 'px'} {uiText("· grosor medio")}
                            </span>
                          </div>
                          <div className="mt-1 text-xs text-gray-500">
                            {thickness.summary.min_mm != null &&
                              uiText("mín {{0}} · máx {{1}} · σ {{2}} mm · ", thickness.summary.min_mm, thickness.summary.max_mm, thickness.summary.std_mm)}
                            {uiText("rotación")} {thickness.rotation_deg}°
                          </div>
                        </div>
                        <a href={SegmentacionService.exportExcelUrl(thickness.thk_id)}
                          className="inline-flex items-center gap-1 rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 dark:border-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300">
                          <MdDownload /> Excel
                        </a>
                      </div>

                      {thickness.warnings.length > 0 && <div className="text-xs text-amber-600">{thickness.warnings.join(' ')}</div>}
                      {/* Visualización limpia: segmentos por brazo + leyenda con valores en color */}
                      <ThicknessResultCanvas
                        imageUrl={confirmResp.overlay_url} imageWidth={activeImage.width} imageHeight={activeImage.height}
                        thickness={thickness} displayWidth={420}
                      />
                      <a href={`${thickness.overlay_url}?t=${thickness.thk_id}`} target="_blank" rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-xs text-gray-500 hover:text-brand-600 hover:underline">
                        <MdDownload className="h-3.5 w-3.5" /> Abrir imagen de overlay (PNG)
                      </a>
                    </div>
                  )}
                </div>
              </div>
            )}
            <div className="flex justify-start">
              <Btn kind="ghost" onClick={() => setStep(segMode === 'manual' ? 1 : 3)}>{uiText("← Atrás")}</Btn>
            </div>
          </div>
        )}
      </Card>

      {/* Historial persistente — estilo mapas-t2 (siempre visible) */}
      <div className="mt-4">
        <SegmentacionHistoryPanel sujetoId={sujetoId} reloadKey={`${sujetoId}-${historyTick}`} />
      </div>
    </div>
  );
}
