'use client';

import { useUiText, useLocale } from 'components/Language';
/**
 * PerpendicularMeasurePanel
 * =========================
 * Tercer modo del paso 5 — grosor cortical por perfiles PERPENDICULARES al
 * borde (test.m), medido sobre la imagen original. ADITIVO: no toca la cruz
 * (Punto) ni el Tramo.
 *
 * Flujo, todo a la vista:
 *   1. Rectángulo de trabajo → llega la ayuda del umbral: histograma del
 *      rectángulo y, en rojo sobre la imagen, los píxeles por debajo.
 *   2. Punto de partida junto al borde → la VISTA PREVIA se recalcula sola al
 *      cambiar cualquier entrada (poco después de la última) y jamás se guarda
 *      sola.
 *   3. Líneas amarillas (opcional) → recortan el tramo medido.
 *   4. «Guardar medición» → sólo se habilita cuando la vista previa que se ve
 *      corresponde EXACTAMENTE a lo que hay en pantalla.
 *
 * Al entrar se trae la última medición guardada de esta máscara, con sus
 * entradas, para seguir desde ahí. Los parámetros se recuerdan en el
 * navegador entre sesiones.
 */

import CorticalFigure from './CorticalFigure';
import { GeometryContext, useGeometry } from 'components/admin/segmentacion/useGeometry';
import { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { MdCheckCircle, MdDownload, MdError, MdOpenInNew, MdSave } from 'react-icons/md';
import PerpendicularParamsPanel, { type ModoSpacing } from 'components/admin/segmentacion/PerpendicularParamsPanel';
import { PerpendicularDetalle, PerpendicularTarjeta } from 'components/admin/segmentacion/PerpendicularResultado';
import ThicknessPerpCanvas, { type HerramientaPerp } from 'components/admin/segmentacion/ThicknessPerpCanvas';
import {
  PERP_PARAMS_DEFAULT, cargarParams, clavePedido, espaciadoInicial, espaciadoTexto, espaciadoValido,
  fmtMm, fovEntreMatriz, limitesRequest, paramsValidos, parseNumero, sanitizarParams,
} from 'components/admin/segmentacion/perpendicularData';
import { SegmentacionService } from 'services/segmentacion.service';
import type {
  Center, PerpendicularParams, PerpendicularRequest, PerpendicularResponse,
  PerpendicularThresholdPreview, Roi,
} from 'types/segmentacion.types';

/** Clave del navegador donde se recuerdan los parámetros entre sesiones. */
const CLAVE_PARAMS = 'segmentacion.perpendicular.params';
/** Pausa desde la última entrada hasta el cálculo: arrastrar un límite o un
 *  control deslizante no dispara un pedido por cada píxel. */
const RETARDO_MS = 250;
const RETARDO_UMBRAL_MS = 100;

/** Lo que define una medición (la máscara y los id van aparte). */
type Entradas = Omit<PerpendicularRequest, 'mask_id' | 'analysis_id' | 'sujeto_id' | 'detail_index'>;

const ENLACE = 'inline-flex items-center gap-1 rounded border border-gray-300 px-2 py-1 text-xs font-medium text-gray-700 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-300';
const ENLACE_EXCEL = 'inline-flex items-center gap-1 rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 dark:border-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300';

function EnlacesGuardada({ g }: { g: PerpendicularResponse }) {
  const uiText = useUiText();
  return (
    <div className="flex flex-wrap items-center gap-2">
      <a href={SegmentacionService.exportExcelUrl(g.thk_id)} target="_blank" rel="noopener noreferrer" className={ENLACE_EXCEL}>
        <MdDownload className="h-3.5 w-3.5" /> Excel
      </a>
      {g.figure_url && (
        <a href={`${g.figure_url}?t=${g.thk_id}`} target="_blank" rel="noopener noreferrer" className={ENLACE}>
          <MdDownload className="h-3.5 w-3.5" /> Figura (PNG)
        </a>
      )}
      {g.overlay_url && (
        <a href={`${g.overlay_url}?t=${g.thk_id}`} target="_blank" rel="noopener noreferrer" className={ENLACE}>
          <MdDownload className="h-3.5 w-3.5" /> Overlay (PNG)
        </a>
      )}
      <Link href={`/admin/segmentacion/grosor/${g.thk_id}`} className={ENLACE}>
        <MdOpenInNew className="h-3.5 w-3.5" /> {uiText("Ver detalle")}
      </Link>
    </div>
  );
}

interface Props {
  scope?: GeometryContext;
  imageUrl: string;
  imageWidth: number;
  imageHeight: number;
  /** Máscara confirmada: es la que lleva la imagen original y su tamaño de píxel. */
  maskId: string;
  /** [fila, columna] mm/px del .dcm guardado en la máscara; null si la imagen no lo trae (UTE). */
  headerSpacing: [number, number] | null;
  /** FOV y N actuales de la página: alimentan la ayuda FOV ÷ matriz. */
  fovMm: string;
  nx: string;
  onFovMm: (v: string) => void;
  onNx: (v: string) => void;
  analysisId: string | null;
  sujetoId: string | null;
  onMedidaGuardada: () => void;
  /** Panel de área (común a los tres modos): va arriba de los parámetros. */
  children?: React.ReactNode;
}

export default function PerpendicularMeasurePanel({
  scope,
  imageUrl, imageWidth, imageHeight, maskId, headerSpacing,
  fovMm, nx, onFovMm, onNx, analysisId, sujetoId, onMedidaGuardada, children,
}: Props) {
  const uiText = useUiText();
  const lang = useLocale();
  const t = (es:string,en:string) => lang==='es' ? es : en;
  const [herramienta, setHerramienta] = useState<HerramientaPerp>('line');
  const [roi, setRoi] = useState<Roi | null>(null);
  const [seed, setSeed] = useState<Center | null>(null);
  const [limitA, setLimitA] = useState<number | null>(null);
  const [limitB, setLimitB] = useState<number | null>(null);
  const [params, setParams] = useState<PerpendicularParams>({ ...PERP_PARAMS_DEFAULT });
  const [spacingModo, setSpacingModo] = useState<ModoSpacing>(headerSpacing ? 'header' : 'manual');
  const [spacingFila, setSpacingFila] = useState(() => espaciadoInicial(headerSpacing, fovMm, parseNumero(nx) ?? 0, 0));
  const [spacingColumna, setSpacingColumna] = useState(() => espaciadoInicial(headerSpacing, fovMm, parseNumero(nx) ?? 0, 1));
  const [verMascara, setVerMascara] = useState(true);
  const [thrAid, setThrAid] = useState<PerpendicularThresholdPreview | null>(null);
  const [preview, setPreview] = useState<PerpendicularResponse | null>(null);
  /** Clave de las entradas con que se calculó la vista previa que se ve. */
  const [clavePreview, setClavePreview] = useState<string | null>(null);
  const [guardada, setGuardada] = useState<PerpendicularResponse | null>(null);
  /** Algo cambió desde que se cargó o se guardó la última medición. */
  const [sucia, setSucia] = useState(false);
  const [calculando, setCalculando] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [perfilElegido, setPerfilElegido] = useState<number | null>(null);
  /** Número de serie del último pedido de vista previa: una respuesta que
   *  llega tarde (o de otra elección de perfil) se descarta. */
  const serieRef = useRef(0);
  const [paramsListos, setParamsListos] = useState(false);

  // Parámetros recordados en el navegador: se leen después de montar (no
  // pueden chocar con el HTML que viene del servidor) y se guardan al cambiar.
  useEffect(() => {
    let raw: string | null = null;
    try { raw = window.localStorage.getItem(CLAVE_PARAMS); } catch { /* sin almacenamiento: defaults */ }
    setParams(cargarParams(raw));
    setParamsListos(true);
  }, []);
  useEffect(() => {
    if (!paramsListos) return;
    try { window.localStorage.setItem(CLAVE_PARAMS, JSON.stringify(params)); } catch { /* best-effort */ }
  }, [params, paramsListos]);

  // Al entrar (o al cambiar la máscara) se trae la última medición guardada de
  // esta máscara, con sus entradas, para seguir desde ahí.
  useEffect(() => {
    setRoi(null); setSeed(null); setLimitA(null); setLimitB(null);
    setThrAid(null); setPreview(null); setClavePreview(null); setError(null);
    setGuardada(null); setSucia(false); setCalculando(false); setPerfilElegido(null);
    setHerramienta('line');
    let vivo = true;
    SegmentacionService.getLastPerpendicular(maskId)
      .then((g) => {
        if (!vivo || touched.current) return;
        setHerramienta('limits');
        setGuardada(g);
        setRoi(g.roi);
        setSeed(g.seed);
        // límites explícitos sólo si la medición recortó el tramo rastreado
        const recorta = g.limit_a > g.traced_from || g.limit_b < g.traced_to;
        setLimitA(recorta ? g.limit_a : null);
        setLimitB(recorta ? g.limit_b : null);
        setParams(sanitizarParams(g.params));
        if (g.pixel_spacing_source === 'manual') {
          setSpacingModo('manual');
          setSpacingFila(espaciadoTexto(g.pixel_spacing_mm[0]));
          setSpacingColumna(espaciadoTexto(g.pixel_spacing_mm[1]));
        }
      })
      .catch(() => { /* No prior measurement. */ })
      .finally(()=>{ if (vivo) setRestored(true); });
    return () => { vivo = false; ++guideEpoch.current; };
  }, [maskId]);

  // El tamaño de píxel se memoiza con primitivos: si no, «espaciado» sería un
  // arreglo nuevo en cada render y arrastraría a `entradas` con él.
  const headerEspaciado = useMemo<[number, number] | null>(
    () => (headerSpacing ? [headerSpacing[0], headerSpacing[1]] : null),
    [headerSpacing?.[0], headerSpacing?.[1]],
  );
  const espaciadoManual = useMemo<[number, number] | null>(
    () => espaciadoValido(spacingFila, spacingColumna), [spacingFila, spacingColumna],
  );
  const espaciado = spacingModo === 'manual' ? espaciadoManual : headerEspaciado;
  const paramsOk = paramsValidos(params);

  // Never replace a saved measurement or a user's in-flight edits with a late suggestion.
  const [restored,setRestored] = useState(false);
  const [guiding,setGuiding] = useState(false);
  const [guideMessage,setGuideMessage] = useState<'ready'|'error'|null>(null);
  const touched = useRef(false);
  const guideEpoch = useRef(0);
  const cancelGuide = () => {
    touched.current=true;
    ++guideEpoch.current;
    setGuiding(false);
    setGuideMessage(null);
  };
  const propose = async (paper: boolean,line?: [Center,Center]) => {
    if (!espaciado || !paramsOk || !restored) return;
    const token=++guideEpoch.current;
    const chosen: PerpendicularParams = paper ? {...params, statistic:'n_smallest', n_smallest:10,
      normals:'global', sampling:'subpixel', min_mm:1, max_mm:7, length_px:35} : params;
    // Applying the paper settings to a manually adjusted segment preserves its location.
    if (paper) {
      if (!seed) setHerramienta('line');
      setParams(chosen); setSucia(true); setGuideMessage(null);
      return;
    }
    setGuiding(true);
    setGuideMessage(null);
    try {
      const g=await SegmentacionService.guidePerpendicular({
        mask_id:maskId, line, params:chosen, pixel_spacing_mm: spacingModo==='manual' ? espaciado : null,
      },lang);
      if(token!==guideEpoch.current) return;
      setParams(chosen);
      setPreview(null); setClavePreview(null); setThrAid(null); setError(null);
      setRoi(g.roi); setSeed(g.seed); setLimitA(g.limit_a); setLimitB(g.limit_b);
      setPerfilElegido(g.detail_index); setHerramienta('limits'); setVerMascara(false);
      setSucia(true); setGuideMessage('ready');
    } catch {
      if (token===guideEpoch.current) setGuideMessage('error');
    } finally {
      if (token===guideEpoch.current) setGuiding(false);
    }
  };
  const lineHelp=t('Arrastra desde fuera de la cortical hacia la médula. La línea celeste muestra el perfil ajustado al borde.','Drag from outside the cortex towards the marrow. The cyan line shows the profile aligned to the edge.');

  const entradas = useMemo<Entradas | null>(() => {
    if (!roi || !seed || !espaciado) return null;
    return {
      roi,
      seed,
      ...limitesRequest(limitA, limitB),
      // en modo header no se manda nada: el backend usa el del .dcm
      pixel_spacing_mm: spacingModo === 'manual' ? espaciado : null,
      params,
    };
  }, [roi, seed, limitA, limitB, espaciado, spacingModo, params]);
  /** Identidad de lo que hay en pantalla; null si falta algo o hay un parámetro fuera de límites. */
  const claveActual = entradas && paramsOk ? clavePedido(entradas) : null;
  // Lo que se pide se lee por ref; lo que decide SI se pide es `claveActual` (un
  // texto), nunca la identidad de los objetos.
  const entradasRef = useRef<Entradas | null>(null);
  useEffect(() => { entradasRef.current = entradas; }, [entradas]);

  // Ayuda del umbral para el rectángulo dibujado (no mide nada).
  useEffect(() => {
    if (!roi) return;
    let vivo = true;
    const t = window.setTimeout(() => {
      SegmentacionService.perpendicularThresholdPreview({ mask_id: maskId, roi, thr: params.thr })
        .then((a) => { if (vivo) setThrAid(a); })
        .catch(() => { if (vivo) setThrAid(null); });
    }, RETARDO_UMBRAL_MS);
    return () => { vivo = false; window.clearTimeout(t); };
  }, [maskId, roi, params.thr]);

  // Vista previa: se recalcula al cambiar cualquier entrada. Con la última
  // medición recién cargada o guardada no se pide: se muestra esa, que ya
  // trae las intensidades de todos sus perfiles.
  useEffect(() => {
    if (claveActual === null) {
      setPreview(null); setClavePreview(null); setCalculando(false); setError(null);
      return;
    }
    if (!sucia && guardada) { setCalculando(false); return; }
    const t = window.setTimeout(() => {
      const e = entradasRef.current;
      if (!e) return;
      const mia = ++serieRef.current;
      setCalculando(true);
      SegmentacionService.previewPerpendicular({
        ...e, mask_id: maskId, analysis_id: analysisId, sujeto_id: sujetoId,
        detail_index: perfilElegido,
      })
        .then((r) => {
          if (mia !== serieRef.current) return;
          setPreview(r); setClavePreview(claveActual); setError(null); setCalculando(false);
        })
        .catch((e2) => {
          if (mia !== serieRef.current) return;
          setPreview(null); setClavePreview(null); setCalculando(false);
          setError(e2 instanceof Error ? e2.message : String(e2));
        });
    }, RETARDO_MS);
    return () => { window.clearTimeout(t); serieRef.current += 1; };
  }, [maskId, claveActual, perfilElegido, sucia, guardada, analysisId, sujetoId]);

  // ── Entradas del lienzo: cada cambio marca que lo guardado ya no corresponde ──
  const onRoi = (r: Roi | null) => { cancelGuide();
    if (!r) return;                       // demasiado pequeño: no cambia nada
    setSucia(true);
    setRoi(r); setSeed(null); setLimitA(null); setLimitB(null);
    setThrAid(null); setPerfilElegido(null);
    setHerramienta('seed');
  };
  const library = useGeometry(scope, 'RECTANGULO', {
    points: roi ? [[roi.x0,roi.y0],[roi.x1,roi.y1]] : [],
  }, v => {
    if (v.points.length) {
      const [[x0,y0],[x1,y1]] = v.points;
      onRoi({x0,y0,x1,y1});
    } else {
      cancelGuide(); setRoi(null); setSeed(null); setLimitA(null); setLimitB(null);
      setSucia(true); setHerramienta('rect');
    }
  }, false); // La medición anterior de esta máscara tiene prioridad sobre la biblioteca.
  const onSeed = (s: Center) => { cancelGuide();
    setSucia(true);
    setSeed(s); setLimitA(null); setLimitB(null); setPerfilElegido(null);
  };
  const onLimits = (a: number | null, b: number | null) => { cancelGuide();
    if (perfilElegido!==null && a!==null && b!==null) {
      const current=preview ?? guardada;
      if (current) {
        const index=current.limit_a+perfilElegido;
        setPerfilElegido(index>=Math.min(a,b) && index<=Math.max(a,b) ? index-Math.min(a,b) : null);
      }
    }
    setSucia(true); setLimitA(a); setLimitB(b);
  };
  const onSpacingModo = (m: ModoSpacing) => { cancelGuide(); setSucia(true); setSpacingModo(m); };
  const onSpacingFila = (v: string) => { cancelGuide(); setSucia(true); setSpacingFila(v); };
  const onSpacingColumna = (v: string) => { cancelGuide(); setSucia(true); setSpacingColumna(v); };
  const onParams = (p: PerpendicularParams) => { cancelGuide(); setSucia(true); setParams(p); };
  const aplicarFov = () => { cancelGuide();
    const e = fovEntreMatriz(fovMm, parseNumero(nx) ?? 0, parseNumero(nx) ?? 0);
    if (!e) return;
    setSucia(true);
    setSpacingFila(espaciadoTexto(e.fila));
    setSpacingColumna(espaciadoTexto(e.columna));
  };

  // ── Lo que se ve ──
  const esGuardada = !sucia && guardada !== null;
  const vista = claveActual ? (preview ?? (esGuardada ? guardada : null)) : null;
  const recalculando = !!preview && claveActual !== null && clavePreview !== claveActual;
  const puedeGuardar = guideMessage!=='error' && !guiding && !!preview?.headline.n && !!preview && !!claveActual && clavePreview === claveActual && !calculando && !guardando;

  const guardar = async () => {
    if (!entradas || !puedeGuardar) return;
    setGuardando(true); setError(null);
    try {
      if (!(await library.save())) return;
      const g = await SegmentacionService.measurePerpendicular({
        ...entradas, mask_id: maskId, analysis_id: analysisId, sujeto_id: sujetoId,
      });
      setGuardada(g); setGuideMessage(null); setPreview(null); setClavePreview(null); setSucia(false);
      onMedidaGuardada();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setGuardando(false);
    }
  };

  /** Qué falta para poder calcular, en orden de uso. */
  const falta = herramienta==='line' && !roi ? lineHelp : !roi
    ? '1. Dibuja el rectángulo de trabajo con la herramienta «Rectángulo»: debe abarcar el tramo de borde cortical a medir y parte del lado claro.'
    : !seed
      ? '2. Coloca el punto de partida: un punto claro pegado al borde cortical. El borde se rastrea en ambos sentidos y la vista previa se calcula sola.'
      : !espaciado
        ? (headerSpacing
          ? '3. Ingresa los dos valores del tamaño de píxel (mayores que cero), o vuelve al valor del header.'
          : '3. Ingresa el tamaño de píxel (mm/px): esta imagen no lo trae en el header (en las UTE, FOV ÷ matriz).')
        : !paramsOk
          ? 'Hay un parámetro fuera de sus límites o un rango de grosor inválido: corrígelo en los campos marcados.'
          : 'Calculando la vista previa…';

  return (
    <div className="space-y-4">
      <div className="space-y-2 rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-950 dark:border-navy-600 dark:bg-navy-800 dark:text-white">
        <div className="flex flex-wrap items-center gap-2">
          <strong>{t('Máscara confirmada','Confirmed mask')}</strong>
          <button type="button" className="rounded border border-blue-300 px-3 py-1 disabled:opacity-50"
            disabled={!restored || guiding || guardando || !espaciado || !paramsOk} onClick={()=>void propose(false)}>
            {t('Proponer tramo','Suggest segment')}
          </button>
          <button type="button" className="rounded bg-blue-700 px-3 py-1 text-white disabled:opacity-50"
            disabled={!restored || guiding || guardando || !espaciado || !paramsOk} onClick={()=>void propose(true)}>
            {t('Figura 2 · 10 menores','Figure 2 · 10 smallest')}
          </button>
        </div>
        <p className="text-xs">{t(
          'La máscara guía el inicio. El grosor se mide entre cruces del umbral en la imagen original. Figura 2 usa normal global, muestreo subpíxel y hasta diez distancias válidas de 1 a 7 mm.',
          'The mask guides placement. Thickness is measured between threshold crossings in the original image. Figure 2 uses a global normal, subpixel sampling and up to ten valid distances from 1 to 7 mm.')}</p>
        <p role="status" className="text-xs font-medium">
          {!restored || guiding ? t('Buscando el tramo…','Finding the segment…')
            : !espaciado ? t('Indica el tamaño de píxel para comenzar.','Enter pixel spacing to start.')
            : guideMessage==='error' ? t('No se obtuvo un perfil nuevo. Revisa el umbral y vuelve a cruzar el borde desde fuera.','No new profile. Check the threshold and cross the edge again from outside.')
            : guideMessage==='ready' ? t('Comprueba el sitio anatómico. Ajusta las líneas amarillas o cambia el punto de partida antes de guardar.','Check the anatomical site. Adjust the yellow lines or change the starting point before saving.') : null}
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {/* Izquierda: lienzo + resultado (se queda a la vista mientras se ajustan
            los parámetros). Tope en alto de la ventana: si no entran (pantalla
            baja o zoom alto), la columna corre por dentro y nada queda tapado.
            Top = debajo del encabezado fijo de admin (16 px + 90 px de alto). */}
        <div className="space-y-3 xl:sticky xl:top-28 xl:max-h-[calc(100vh-8rem)] xl:self-start xl:overflow-y-auto">
          <fieldset disabled={guardando || !restored} className="min-w-0">
          {library.controls}
          <ThicknessPerpCanvas roiId={library.selected}
            imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight}
            herramienta={herramienta} onHerramienta={h=>{cancelGuide(); setHerramienta(h);}}
            lineLabel={t('Marcar perpendicular','Draw perpendicular')} lineHelp={lineHelp}
            selectedIndex={perfilElegido} onLine={(a,b)=>{if (!guardando) void propose(false,[a,b]);}}
            roi={roi} seed={seed} resultado={vista}
            limitA={limitA} limitB={limitB} thrMask={thrAid} verMascara={verMascara}
            onRoi={onRoi} onSeed={onSeed} onSemillaSuelta={() => setHerramienta('limits')} onLimits={onLimits}
          />
          </fieldset>
          <label className="flex items-center gap-2 text-xs text-gray-600 dark:text-gray-300">
            <input type="checkbox" checked={verMascara} onChange={(e) => setVerMascara(e.target.checked)} />
            {uiText("Ver en rojo los píxeles bajo el umbral")}
          </label>

          <div className="rounded-md border border-gray-200 p-3 dark:border-navy-600">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm font-semibold text-navy-700 dark:text-white">{uiText("Resultado")}</span>
              {vista === preview && preview && (
                <span className="text-[11px] font-semibold uppercase tracking-wide text-amber-700 dark:text-amber-400">
                  {uiText("Vista previa · no guardada")}{recalculando || calculando ? uiText(" · recalculando…") : ''}
                </span>
              )}
              {esGuardada && guardada && (
                <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-green-700 dark:text-green-400">
                  <MdCheckCircle className="h-3.5 w-3.5" /> {uiText("Guardada")}
                </span>
              )}
            </div>

            {vista ? (
              <>
                <PerpendicularTarjeta resultado={vista} />

                {vista === preview && preview && (
                  <div className="mt-3">
                    {preview.headline.value_mm == null ? (
                      <p className="text-xs text-amber-700 dark:text-amber-400">
                        {uiText("Ningún perfil del tramo tiene un grosor válido: no hay nada que guardar. Revisa el umbral, el rango válido, el punto de partida o el rectángulo.")}
                      </p>
                    ) : (
                      <button
                        type="button"
                        onClick={guardar}
                        disabled={!puedeGuardar}
                        title={uiText("Guarda la medición con las entradas que hay en pantalla y genera overlay, figura y Excel")}
                        className="inline-flex items-center gap-1.5 rounded-md bg-brand-500 px-3 py-2 text-sm font-medium text-white hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-40"
                      >
                        <MdSave className="h-4 w-4" /> {guardando ? uiText("Guardando…") : uiText("Guardar medición")}
                      </button>
                    )}
                  </div>
                )}

                {esGuardada && guardada && (
                  <div className="mt-3 space-y-1.5">
                    <EnlacesGuardada g={guardada} />
                    <p className="font-mono text-[10px] text-gray-400">{guardada.thk_id}</p>
                  </div>
                )}

                {guardada && vista !== guardada && (
                  <div className="mt-3 border-t border-gray-100 pt-2 text-xs text-gray-500 dark:border-navy-700">
                    {uiText("Última guardada en esta máscara:")} <b>{fmtMm(guardada.headline.value_mm)} mm</b>{' '}
                    (<Link href={`/admin/segmentacion/grosor/${guardada.thk_id}`} className="hover:text-brand-600 hover:underline">{uiText("ver detalle")}</Link>)
                  </div>
                )}
              </>
            ) : guiding || !restored ? null : error ? (
              <div className="flex items-start gap-2 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
                <MdError className="mt-0.5" /> {uiText(error)}
              </div>
            ) : (
              <p className="text-xs leading-relaxed text-gray-500">{falta}</p>
            )}
          </div>
        </div>

        {/* Derecha: área (común a los tres modos) + parámetros */}
        <div className="space-y-3">
          {children}
          <div className="rounded-md border border-gray-200 p-3 dark:border-navy-600">
            <div className="mb-2 text-sm font-semibold text-navy-700 dark:text-white">{uiText("Parámetros del método")}</div>
            <fieldset disabled={guardando}>
            <PerpendicularParamsPanel
              params={params} onParams={onParams}
              headerSpacing={headerSpacing}
              spacingModo={spacingModo} onSpacingModo={onSpacingModo}
              spacingFila={spacingFila} spacingColumna={spacingColumna}
              onSpacingFila={onSpacingFila} onSpacingColumna={onSpacingColumna}
              fovMm={fovMm} nx={nx} onFovMm={onFovMm} onNx={onNx} onAplicarFov={aplicarFov}
              thrAid={thrAid}
            />
            </fieldset>
          </div>
        </div>
      </div>

      {/* Debajo, a todo el ancho: estadísticas, comparable con test.m y gráficos */}
      {vista && (
        <div className="space-y-3">
          {entradas && !recalculando && !calculando && !guiding && vista.headline.value_mm!=null && (
            <CorticalFigure lang={lang} req={{...entradas,mask_id:maskId,detail_index:perfilElegido}}
              result={vista} choose={setPerfilElegido} />
          )}
          <PerpendicularDetalle
            resultado={vista} perfilElegido={perfilElegido} onElegirPerfil={setPerfilElegido}
          />
        </div>
      )}
    </div>
  );
}
