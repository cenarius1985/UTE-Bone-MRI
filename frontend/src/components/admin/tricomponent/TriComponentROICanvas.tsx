'use client';

import { useUiText } from 'components/Language';
import { useDrawings, type Study, type Entry } from './useDrawings';
import { useCallback, useEffect, useRef, useState } from 'react';

import type {
  DrawMode,
  ROICircle,
  ROIDefinition,
  ROINombre,
  ROISubmitPayload,
  ROIValidateResponse,
  TipoTejido,
} from 'types/tricomponent.types';

// ── Constantes ────────────────────────────────────────────────────────────────

const ROI_ORDER: Record<TipoTejido, ROINombre[]> = {
  cortical: ['TEJIDO', 'MEDULA', 'RUIDO'],
  medula:   ['TEJIDO', 'RUIDO'],
  tejido:   ['TEJIDO', 'RUIDO'],
  grasa:    ['TEJIDO', 'RUIDO'],
};

const ROI_COLOR: Record<ROINombre, string> = {
  TEJIDO: '#ef4444',
  MEDULA: '#eab308',
  RUIDO:  '#3b82f6',
};

/** Paleta por sección cortical (índice → color): varias ROIs en pantalla. */
const SECCION_COLORS = ['#ef4444', '#f97316', '#ec4899', '#8b5cf6', '#14b8a6', '#84cc16'];

const colorSeccion = (i: number) => SECCION_COLORS[i % SECCION_COLORS.length];

const MAX_CANVAS_WIDTH  = 700;
const MAX_CANVAS_HEIGHT = 700;
const MAX_UPSCALE = 4.0;
const MIN_ZOOM    = 0.2;
const MAX_ZOOM    = 12.0;
const ZOOM_STEP   = 1.2;

// ── Tipos internos ────────────────────────────────────────────────────────────

/** Coordenadas en espacio de imagen original */
interface DrawingCircle {
  startX: number; startY: number;
  currentX: number; currentY: number;
}

interface DrawingPolygon {
  points: [number, number][];
  previewX: number; previewY: number;
}

interface PanStart { mouseX: number; mouseY: number; panX: number; panY: number; }

// ── Props ─────────────────────────────────────────────────────────────────────

interface TriComponentROICanvasProps {
  imageUrl: string;
  imageWidth: number;
  imageHeight: number;
  imageFilename: string;
  tipoTejido: TipoTejido;
  onSubmit: (payload: ROISubmitPayload) => void;
  onValidate?: (rois: ROICircle[]) => Promise<ROIValidateResponse>;
  disabled?: boolean;
  /**
   * Sobreescribe el orden/conjunto de ROIs a dibujar (default: derivado de
   * tipoTejido). Lo usa el modo "Mapa T2" para pedir sólo ['MEDULA','RUIDO']
   * cuando el TEJIDO ya viene por selección de píxeles.
   */
  roiOrderOverride?: ROINombre[];
  /**
   * Multi-sección cortical: el TEJIDO pasa a ser una LISTA de secciones
   * (círculo/polígono cada una, con etiqueta editable) y `rois` queda sólo
   * con las compartidas (MÉDULA/RUIDO). Al submit viajan `rois_tejido` +
   * `etiquetas_tejido` para el lote multi-recon. False = flujo clásico.
   */
  study?: Study;
  runsControl?: (count:number)=>React.ReactNode;
  permitirSecciones?: boolean;
}

/** Una sección cortical del set (multi-ROI). roi null = pendiente de dibujar. */
interface Seccion {
  etiqueta: string;
  roi: ROIDefinition | null;
  /** Sitio anatómico de la sección (M7-A): '' = hereda el del análisis/registro. */
  sitio: string;
}

// ── Helpers de dibujo ─────────────────────────────────────────────────────────

function drawCircle(
  ctx: CanvasRenderingContext2D,
  cx: number, cy: number, r: number,
  color: string, label: string, dashed = false,
) {
  ctx.save();
  ctx.beginPath();
  if (dashed) ctx.setLineDash([6, 3]);
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.strokeStyle = color;
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.setLineDash([]);
  const labelY = cy - r - 6;
  ctx.font = 'bold 12px sans-serif';
  const textW = ctx.measureText(label).width + 8;
  ctx.fillStyle = 'rgba(0,0,0,0.65)';
  ctx.fillRect(cx - textW / 2, labelY - 14, textW, 16);
  ctx.fillStyle = color;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'bottom';
  ctx.fillText(label, cx, labelY);
  ctx.restore();
}

function drawPolygon(
  ctx: CanvasRenderingContext2D,
  points: [number, number][],
  color: string, label: string,
  closed = true,
  previewPoint?: [number, number],
) {
  if (points.length === 0) return;
  ctx.save();
  ctx.beginPath();
  ctx.moveTo(points[0][0], points[0][1]);
  for (let i = 1; i < points.length; i++) ctx.lineTo(points[i][0], points[i][1]);
  if (previewPoint) ctx.lineTo(previewPoint[0], previewPoint[1]);
  if (closed) ctx.closePath();
  ctx.strokeStyle = color;
  ctx.lineWidth = 1;
  ctx.stroke();
  for (const [px, py] of points) {
    ctx.beginPath();
    ctx.arc(px, py, 2, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
  }
  if (closed && label) {
    const cx = points.reduce((s, p) => s + p[0], 0) / points.length;
    const cy = points.reduce((s, p) => s + p[1], 0) / points.length;
    ctx.font = 'bold 12px sans-serif';
    const textW = ctx.measureText(label).width + 8;
    ctx.fillStyle = 'rgba(0,0,0,0.65)';
    ctx.fillRect(cx - textW / 2, cy - 8, textW, 16);
    ctx.fillStyle = color;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(label, cx, cy);
  }
  ctx.restore();
}

// ── Componente ────────────────────────────────────────────────────────────────

export default function TriComponentROICanvas({
  imageUrl, imageWidth, imageHeight, imageFilename,
  tipoTejido, onSubmit, onValidate, disabled = false,
  study, runsControl, roiOrderOverride, permitirSecciones = false,
}: TriComponentROICanvasProps) {
  const uiText = useUiText();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const imgRef    = useRef<HTMLImageElement | null>(null);

  const [zoomFactor, setZoomFactor]   = useState(1.0);
  const [panOffset,  setPanOffset]    = useState({ x: 0, y: 0 });
  const [isPanning,  setIsPanning]    = useState(false);
  const panStartRef    = useRef<PanStart | null>(null);
  const justPannedRef  = useRef(false);

  const roiOrder = roiOrderOverride ?? ROI_ORDER[tipoTejido];
  // Multi-sección: `rois` lleva SÓLO las compartidas (MÉDULA/RUIDO según orden);
  // las secciones corticales viven aparte con su etiqueta.
  const library=useDrawings(study,imageWidth,imageHeight,roiOrder,tipoTejido);
  const comunesOrder = roiOrder.filter(n => n !== 'TEJIDO');
  const [secciones,  setSecciones]    = useState<Seccion[]>([{ etiqueta: 'ROI 1', roi: null, sitio: '' }]);
  const [rois,         setRois]         = useState<ROIDefinition[]>([]);
  const [drawMode,     setDrawMode]     = useState<DrawMode>('circulo');
  const [drawingCircle, setDrawingCircle] = useState<DrawingCircle | null>(null);
  const [drawingPoly,   setDrawingPoly]   = useState<DrawingPolygon | null>(null);
  const [validation,   setValidation]   = useState<ROIValidateResponse | null>(null);
  const [validating,   setValidating]   = useState(false);
  const [imageLoaded,  setImageLoaded]  = useState(false);
  /** Saturación de pantalla: realza la señal baja (fondo/ruido) para ubicar
   *  la ROI de ruido. Sólo display — las ROIs viajan como coordenadas. */
  const [saturar,      setSaturar]      = useState(false);

  // ── Qué toca dibujar ahora ─────────────────────────────────────────────────
  // Secciones primero (la primera pendiente), luego las comunes en orden.
  // Flujo clásico (sin secciones): el orden histórico tal cual.
  useEffect(()=>{setDrawingCircle(null);setDrawingPoly(null);setValidation(null);},[library.active,library.capture]);
  const seccionActiva = permitirSecciones ? secciones.findIndex(s => s.roi === null) : -1;
  const nextROIName: ROINombre | null = library.active ? library.capture : permitirSecciones
    ? (seccionActiva >= 0
        ? 'TEJIDO'
        : (comunesOrder[rois.length] ?? null))
    : (roiOrder[rois.length] ?? null);
  const nextLabel = library.active ? library.capture : permitirSecciones && seccionActiva >= 0
    ? secciones[seccionActiva].etiqueta
    : nextROIName;
  const nextColor = library.capture ? ROI_COLOR[library.capture] : permitirSecciones && seccionActiva >= 0
    ? colorSeccion(seccionActiva)
    : (nextROIName ? ROI_COLOR[nextROIName] : '#888');
  const allROIsDone = library.active ? !library.capture : permitirSecciones
    ? (seccionActiva === -1 && rois.length >= comunesOrder.length)
    : (rois.length >= roiOrder.length);

  // Escala base para que la imagen llene el canvas
  const computedScale = Math.min(
    MAX_CANVAS_WIDTH  / imageWidth,
    MAX_CANVAS_HEIGHT / imageHeight,
    MAX_UPSCALE,
  );
  // Canvas HTML fijo — el zoom se aplica vía ctx.setTransform
  const canvasW = Math.round(imageWidth  * computedScale);
  const canvasH = Math.round(imageHeight * computedScale);

  // ── Conversión canvas pixel → imagen original ─────────────────────────────

  const canvasToImage = (cx: number, cy: number): [number, number] => [
    (cx - panOffset.x) / (zoomFactor * computedScale),
    (cy - panOffset.y) / (zoomFactor * computedScale),
  ];

  // ── Carga de imagen ───────────────────────────────────────────────────────

  useEffect(() => {
    setImageLoaded(false);
    setRois([]);
    setSecciones([{ etiqueta: 'ROI 1', roi: null, sitio: '' }]);
    setDrawingCircle(null);
    setDrawingPoly(null);
    setValidation(null);
    setZoomFactor(1.0);
    setPanOffset({ x: 0, y: 0 });

    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => { imgRef.current = img; setImageLoaded(true); };
    img.src = imageUrl;
  }, [imageUrl]);

  // ── Redibujado ────────────────────────────────────────────────────────────

  const redraw = useCallback(() => {
    const canvas = canvasRef.current;
    const img    = imgRef.current;
    if (!canvas || !img || !imageLoaded) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    // Aplicar transformación zoom+pan
    ctx.save();
    ctx.setTransform(zoomFactor, 0, 0, zoomFactor, panOffset.x, panOffset.y);

    // Imagen en espacio base (computedScale). Con saturación activa, el
    // filtro realza la señal baja del fondo; ctx.filter sólo afecta a este
    // drawImage — los overlays de ROI van después con el filtro en 'none'
    // para que sus colores no se quemen.
    if (saturar) ctx.filter = 'brightness(3) contrast(1.6)';
    ctx.drawImage(img, 0, 0, canvasW, canvasH);
    ctx.filter = 'none';

    const s = computedScale;

    for (const item of library.selected) {
      const r=item.roi;
      const color=r.nombre==='TEJIDO'?colorSeccion(item.id):ROI_COLOR[r.nombre];
      const tag='#'+item.id;
      if(r.tipo==='circulo') drawCircle(ctx,r.cx*s,r.cy*s,r.r*s,color,tag);
      if(r.tipo==='libre') drawPolygon(ctx,r.points.map(([x,y])=>[x*s,y*s]),color,tag);
    }
    if (!library.active) {
    // Secciones corticales (multi-sección): color y ETIQUETA propios por índice
    if (permitirSecciones) {
      secciones.forEach((sec, i) => {
        if (!sec.roi) return;
        const color = colorSeccion(i);
        if (sec.roi.tipo === 'circulo') {
          drawCircle(ctx, sec.roi.cx * s, sec.roi.cy * s, sec.roi.r * s, color, sec.etiqueta);
        } else if (sec.roi.tipo === 'libre') {
          drawPolygon(
            ctx,
            sec.roi.points.map(([x, y]) => [x * s, y * s] as [number, number]),
            color, sec.etiqueta,
          );
        }
      });
    }

    // ROIs completadas (coords en imagen → × computedScale → espacio base)
    for (const roi of rois) {
      const color = ROI_COLOR[roi.nombre];
      if (roi.tipo === 'circulo') {
        drawCircle(ctx, roi.cx * s, roi.cy * s, roi.r * s, color, roi.nombre);
      } else if (roi.tipo === 'libre') {
        drawPolygon(
          ctx,
          roi.points.map(([x, y]) => [x * s, y * s] as [number, number]),
          color, roi.nombre,
        );
      } else {
        // ROIPixelSet — píxeles dispersos (selección por decaimiento rápido)
        ctx.fillStyle = color;
        const px = Math.max(s, 1);
        for (const [x, y] of roi.pixels) {
          ctx.fillRect(x * s, y * s, px, px);
        }
      }
    }

    // ROIs ajustadas de validación
    if (validation && !allROIsDone) {
      for (const adj of validation.rois_ajustadas) {
        if (adj.fue_ajustada) {
          const color = ROI_COLOR[adj.nombre];
          drawCircle(ctx, adj.cx * s, adj.cy * s, adj.r * s, color, `${adj.nombre}*`, true);
        }
      }
    }

    // Círculo en proceso
    }
    if (drawingCircle && nextROIName) {
      const sx = drawingCircle.startX   * s;
      const sy = drawingCircle.startY   * s;
      const cx = drawingCircle.currentX * s;
      const cy = drawingCircle.currentY * s;
      const r  = Math.hypot(cx - sx, cy - sy);
      drawCircle(ctx, sx, sy, r, nextColor, nextLabel ?? nextROIName, true);
    }

    // Polígono en proceso
    if (drawingPoly && nextROIName && drawingPoly.points.length > 0) {
      drawPolygon(
        ctx,
        drawingPoly.points.map(([x, y]) => [x * s, y * s] as [number, number]),
        nextColor, '',
        false,
        [drawingPoly.previewX * s, drawingPoly.previewY * s],
      );
    }

    ctx.restore();
  }, [rois, secciones, drawingCircle, drawingPoly, zoomFactor, panOffset,
      imageLoaded, nextROIName, nextLabel, nextColor, allROIsDone, validation,
      canvasW, canvasH, computedScale, permitirSecciones, saturar, library.active, library.selected]);

  useEffect(() => { redraw(); }, [redraw]);

  // ── Obtener posición en el canvas ─────────────────────────────────────────

  const getCanvasPos = (e: React.MouseEvent<HTMLCanvasElement>): [number, number] => {
    const rect = canvasRef.current!.getBoundingClientRect();
    return [e.clientX - rect.left, e.clientY - rect.top];
  };

  // ── Zoom con rueda (centrado en el cursor) ────────────────────────────────
  // Nota: React registra onWheel como passive listener y no permite
  // preventDefault(). Para evitar el warning del navegador ("Unable to
  // preventDefault inside passive event listener") agregamos el listener
  // manualmente con {passive: false} vía useEffect.

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const onWheelNative = (e: WheelEvent) => {
      e.preventDefault();
      const rect = canvas.getBoundingClientRect();
      const cx = e.clientX - rect.left;
      const cy = e.clientY - rect.top;
      const factor = e.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP;
      setZoomFactor(prevZoom => {
        const newZoom = Math.min(Math.max(prevZoom * factor, MIN_ZOOM), MAX_ZOOM);
        const ratio = newZoom / prevZoom;
        setPanOffset(prev => ({
          x: cx - ratio * (cx - prev.x),
          y: cy - ratio * (cy - prev.y),
        }));
        return newZoom;
      });
    };

    canvas.addEventListener('wheel', onWheelNative, { passive: false });
    return () => canvas.removeEventListener('wheel', onWheelNative);
  }, []);

  // ── Zoom con botones ──────────────────────────────────────────────────────

  const zoomIn = () => {
    const newZoom = Math.min(zoomFactor * ZOOM_STEP, MAX_ZOOM);
    const cx = canvasW / 2; const cy = canvasH / 2;
    const ratio = newZoom / zoomFactor;
    setPanOffset(prev => ({ x: cx - ratio * (cx - prev.x), y: cy - ratio * (cy - prev.y) }));
    setZoomFactor(newZoom);
  };

  const zoomOut = () => {
    const newZoom = Math.max(zoomFactor / ZOOM_STEP, MIN_ZOOM);
    const cx = canvasW / 2; const cy = canvasH / 2;
    const ratio = newZoom / zoomFactor;
    setPanOffset(prev => ({ x: cx - ratio * (cx - prev.x), y: cy - ratio * (cy - prev.y) }));
    setZoomFactor(newZoom);
  };

  const resetView = () => { setZoomFactor(1.0); setPanOffset({ x: 0, y: 0 }); };

  // ── Pan ───────────────────────────────────────────────────────────────────

  const startPan = (e: React.MouseEvent) => {
    setIsPanning(true);
    panStartRef.current = { mouseX: e.clientX, mouseY: e.clientY, panX: panOffset.x, panY: panOffset.y };
  };

  // ── MouseDown ─────────────────────────────────────────────────────────────

  const handleMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const isPanIntent = drawMode === 'pan' || e.button === 1;
    if (isPanIntent) { e.preventDefault(); startPan(e); return; }
    if (disabled || allROIsDone || drawMode !== 'circulo' || e.button !== 0) return;
    const [imgX, imgY] = canvasToImage(...getCanvasPos(e));
    setDrawingCircle({ startX: imgX, startY: imgY, currentX: imgX, currentY: imgY });
  };

  // ── MouseMove ─────────────────────────────────────────────────────────────

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (isPanning && panStartRef.current) {
      const dx = e.clientX - panStartRef.current.mouseX;
      const dy = e.clientY - panStartRef.current.mouseY;
      setPanOffset({ x: panStartRef.current.panX + dx, y: panStartRef.current.panY + dy });
      return;
    }
    if (!drawingCircle && !drawingPoly) return;
    const [imgX, imgY] = canvasToImage(...getCanvasPos(e));
    if (drawingCircle) setDrawingCircle(prev => prev ? { ...prev, currentX: imgX, currentY: imgY } : null);
    if (drawingPoly)   setDrawingPoly(prev   => prev ? { ...prev, previewX: imgX, previewY: imgY } : null);
  };

  // ── MouseUp ───────────────────────────────────────────────────────────────

  const handleMouseUp = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (isPanning) {
      setIsPanning(false);
      panStartRef.current = null;
      justPannedRef.current = true;
      setTimeout(() => { justPannedRef.current = false; }, 100);
      return;
    }
    if (!drawingCircle || drawMode !== 'circulo' || !nextROIName) return;
    const [imgX, imgY] = canvasToImage(...getCanvasPos(e));
    const r = Math.round(Math.hypot(imgX - drawingCircle.startX, imgY - drawingCircle.startY));
    if (r < 2) { setDrawingCircle(null); return; }
    const roi: ROIDefinition = {
      tipo: 'circulo', nombre: nextROIName,
      cx: Math.round(drawingCircle.startX),
      cy: Math.round(drawingCircle.startY),
      r,
    };
    commitROI(roi);
    setDrawingCircle(null);
    setValidation(null);
  };

  // ── Click (polígono) ──────────────────────────────────────────────────────

  const handleClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (justPannedRef.current) return;
    if (disabled || allROIsDone || drawMode !== 'poligono' || e.button !== 0) return;
    const [imgX, imgY] = canvasToImage(...getCanvasPos(e));
    setDrawingPoly(prev => {
      if (!prev) return { points: [[imgX, imgY]], previewX: imgX, previewY: imgY };
      return { ...prev, points: [...prev.points, [imgX, imgY]] };
    });
  };

  /** Guarda una ROI terminada en su destino: sección activa o comunes. */
  const commitROI = (roi: ROIDefinition) => {
    if(library.capture){ void library.record(roi); return; }
    if (permitirSecciones && seccionActiva >= 0) {
      setSecciones(prev => prev.map((s, i) => i === seccionActiva ? { ...s, roi } : s));
    } else {
      setRois(prev => [...prev, roi]);
    }
  };

  // ── Doble-click: cerrar polígono ──────────────────────────────────────────

  const handleDoubleClick = () => {
    if (!drawingPoly || !nextROIName) return;
    // El dblclick dispara DESPUÉS de 2 click events → hay 1 punto extra.
    // Lo eliminamos si está muy cercano al anterior.
    let pts = drawingPoly.points;
    if (pts.length >= 2) {
      const [lx, ly] = pts[pts.length - 1];
      const [px, py] = pts[pts.length - 2];
      if (Math.hypot(lx - px, ly - py) < 8) pts = pts.slice(0, -1);
    }
    if (pts.length < 3) return;
    // El backend espera enteros (píxeles imagen original).
    const ptsInt: [number, number][] = pts.map(([x, y]) => [Math.round(x), Math.round(y)]);
    commitROI({ tipo: 'libre', nombre: nextROIName, points: ptsInt });
    setDrawingPoly(null);
    setValidation(null);
  };

  // ── Deshacer ──────────────────────────────────────────────────────────────

  const handleUndo = () => {
    if (drawingCircle) { setDrawingCircle(null); return; }
    if (drawingPoly)   { setDrawingPoly(null);   return; }
    // Comunes primero (se dibujaron después); si no, la última sección dibujada
    if (rois.length > 0) { setRois(prev => prev.slice(0, -1)); }
    else if (permitirSecciones) {
      setSecciones(prev => {
        const idx = [...prev].reverse().findIndex(s => s.roi !== null);
        return idx === -1 ? prev : prev.map((s, i) =>
          i === prev.length - 1 - idx ? { ...s, roi: null } : s);
      });
    }
    setValidation(null);
  };

  // ── Validar ───────────────────────────────────────────────────────────────

  const handleValidate = async () => {
    if (!onValidate) return;
    // Multi-sección: secciones (todas TEJIDO) + comunes. El validador del
    // backend resuelve por nombre, así que de N TEJIDO valida el último; el
    // chequeo autoritativo POR SECCIÓN lo hace el lote al lanzar (422 con
    // etiqueta). Aquí es una ayuda visual, no la frontera.
    const todas: ROIDefinition[] = permitirSecciones
      ? [...secciones.flatMap(s => s.roi ? [s.roi] : []), ...rois]
      : rois;
    const circleRois = todas.filter((r): r is ROICircle => r.tipo === 'circulo');
    if (circleRois.length === 0) return;
    setValidating(true);
    try {
      const result = await onValidate(circleRois);
      setValidation(result);
    } finally { setValidating(false); }
  };

  const handleApplyAdjusted = () => {
    if (!validation) return;
    // En multi-sección los ajustes no mapean 1:1 a las secciones: no se aplican
    // (se muestran los errores); la frontera real está en el POST del lote.
    if (permitirSecciones) { setValidation(null); return; }
    setRois(validation.rois_ajustadas.map<ROIDefinition>(adj => ({
      tipo: 'circulo', nombre: adj.nombre, cx: adj.cx, cy: adj.cy, r: adj.r,
    })));
    setValidation(null);
  };

  // ── Submit ────────────────────────────────────────────────────────────────

  const drafts=[
        ...secciones.flatMap((v,i)=>v.roi?[{roi:v.roi,label:v.etiqueta.trim()||'ROI '+(i+1),site:v.sitio}]:[]),
        ...rois.map(roi=>({roi,label:roi.nombre,site:''})),
      ];
  const sendSaved=(saved:Entry[])=>{
        const entries=saved.map(i=>({...i,roi:{...i.roi,library_id:i.id,library_revision:i.revision,library_label:i.label}}));
        const tissue=entries.filter(i=>i.roi.nombre==='TEJIDO');
        onSubmit({tipo_tejido:tipoTejido,imagen_referencia:imageFilename,escala_canvas:1,
          rois:entries.filter(i=>i.roi.nombre!=='TEJIDO').map(i=>i.roi),
          ...(tissue.length?{rois_tejido:tissue.map(i=>i.roi),etiquetas_tejido:tissue.map(i=>'#'+i.id+' '+i.label),sitios_tejido:tissue.map(i=>i.site)}:{})});
  };
  const handleSubmit = async () => {
    if (!allROIsDone || library.active || library.busy) return;
    if(study&&library.auto){
      const saved=await library.save(drafts);
      if(saved)sendSaved(saved);
      return;
    }
    if (permitirSecciones) {
      onSubmit({
        tipo_tejido: tipoTejido,
        rois,                              // sólo compartidas (RUIDO[, MEDULA])
        rois_tejido: secciones.map(s => s.roi!),
        etiquetas_tejido: secciones.map((s, i) => s.etiqueta.trim() || `ROI ${i + 1}`),
        sitios_tejido: secciones.map(s => s.sitio.trim()),
        imagen_referencia: imageFilename,
        escala_canvas: 1.0,
      });
    } else {
      onSubmit({ tipo_tejido: tipoTejido, rois, imagen_referencia: imageFilename, escala_canvas: 1.0 });
    }
  };

  // ── Cursor ────────────────────────────────────────────────────────────────

  const cursorClass = isPanning ? 'cursor-grabbing'
    : drawMode === 'pan'          ? 'cursor-grab'
    : disabled || allROIsDone     ? 'cursor-default'
    : 'cursor-crosshair';

  const totalScale = computedScale * zoomFactor;

  // ── Render ────────────────────────────────────────────────────────────────

  return (
    <div className="flex flex-col gap-4">

      {library.controls(drafts,()=>sendSaved(library.selected),runsControl)}
      {!library.active&&<>
      {/* ── Barra de progreso ── */}
      <div className="flex flex-wrap items-center gap-2">
        {permitirSecciones ? (
          <>
            {secciones.map((sec, i) => {
              const done    = sec.roi !== null;
              const current = i === seccionActiva;
              const color   = colorSeccion(i);
              return (
                <span
                  key={i}
                  className={[
                    'flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-medium border',
                    done    ? 'bg-green-100 text-green-700 border-green-300' : '',
                    current ? 'border-2 font-bold' : '',
                    !done && !current ? 'bg-gray-100 text-gray-400 border-gray-200' : '',
                  ].join(' ')}
                  style={current ? { borderColor: color, backgroundColor: color + '22', color } : {}}
                >
                  <span className="h-3 w-3 rounded-full"
                    style={{ backgroundColor: done ? '#16a34a' : current ? color : '#d1d5db' }} />
                  {sec.etiqueta}{done && ' ✓'}
                </span>
              );
            })}
            {comunesOrder.map((nombre, idx) => {
              const done    = idx < rois.length;
              const current = seccionActiva === -1 && idx === rois.length && !allROIsDone;
              return (
                <span
                  key={nombre}
                  className={[
                    'flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-medium border',
                    done    ? 'bg-green-100 text-green-700 border-green-300' : '',
                    current ? 'border-2 font-bold' : '',
                    !done && !current ? 'bg-gray-100 text-gray-400 border-gray-200' : '',
                  ].join(' ')}
                  style={current ? { borderColor: ROI_COLOR[nombre], backgroundColor: ROI_COLOR[nombre] + '22', color: ROI_COLOR[nombre] } : {}}
                >
                  <span className="h-3 w-3 rounded-full"
                    style={{ backgroundColor: done ? '#16a34a' : current ? ROI_COLOR[nombre] : '#d1d5db' }} />
                  {nombre}{done && ' ✓'}
                </span>
              );
            })}
          </>
        ) : (
          roiOrder.map((nombre, idx) => {
            const done    = idx < rois.length;
            const current = idx === rois.length && !allROIsDone;
            return (
              <span
                key={nombre}
                className={[
                  'flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-medium border',
                  done    ? 'bg-green-100 text-green-700 border-green-300' : '',
                  current ? 'border-2 font-bold' : '',
                  !done && !current ? 'bg-gray-100 text-gray-400 border-gray-200' : '',
                ].join(' ')}
                style={current ? { borderColor: ROI_COLOR[nombre], backgroundColor: ROI_COLOR[nombre] + '22', color: ROI_COLOR[nombre] } : {}}
              >
                <span className="h-3 w-3 rounded-full"
                  style={{ backgroundColor: done ? '#16a34a' : current ? ROI_COLOR[nombre] : '#d1d5db' }} />
                {nombre}{done && ' ✓'}
              </span>
            );
          })
        )}
        {!library.active && allROIsDone && (
          <span className="rounded-full bg-green-500 px-3 py-1 text-sm font-bold text-white">
            {uiText("Todas las ROIs completadas")}
          </span>
        )}
      </div>

      </>}
      {/* ── Secciones corticales: etiquetas editables + añadir/quitar ── */}
      {!library.active && permitirSecciones && (
        <div className="rounded-lg bg-gray-50 dark:bg-navy-800 p-3">
          <p className="text-xs font-semibold text-gray-500 dark:text-gray-400 mb-2">
            {uiText("Secciones de cortical — cada una se analiza en cada recon marcada (médula y ruido son compartidas)")}
          </p>
          <div className="flex flex-col gap-1.5">
            {secciones.map((sec, i) => (
              <div key={i} className="flex items-center gap-2 text-sm">
                <span className="h-3 w-3 shrink-0 rounded-full" style={{ backgroundColor: colorSeccion(i) }} />
                <input
                  type="text"
                  value={sec.etiqueta}
                  onChange={e => setSecciones(prev =>
                    prev.map((s, j) => j === i ? { ...s, etiqueta: e.target.value } : s))}
                  className="w-28 rounded border border-gray-300 bg-white px-2 py-0.5 text-xs dark:border-navy-600 dark:bg-navy-900 dark:text-gray-200"
                  aria-label={uiText("Etiqueta de la sección {{0}}", i + 1)}
                />
                {/* Sitio de la sección (M7-A): pisa el del análisis/registro */}
                <select
                  value={['', 'tibia', 'peroné'].includes(sec.sitio) ? sec.sitio : 'otro'}
                  onChange={e => setSecciones(prev =>
                    prev.map((s, j) => j === i ? { ...s, sitio: e.target.value === 'otro' ? ' ' : e.target.value } : s))}
                  className="rounded border border-gray-300 bg-white px-1.5 py-0.5 text-xs dark:border-navy-600 dark:bg-navy-900 dark:text-gray-200"
                  title={uiText("Sitio anatómico de esta sección")}
                >
                  <option value="">{uiText("— hueso —")}</option>
                  <option value="tibia">tibia</option>
                  <option value="peroné">{uiText("peroné")}</option>
                  <option value="otro">{uiText("otro…")}</option>
                </select>
                {!['', 'tibia', 'peroné'].includes(sec.sitio) && sec.sitio !== ' ' && (
                  <input
                    type="text"
                    value={sec.sitio.trim()}
                    onChange={e => setSecciones(prev =>
                      prev.map((s, j) => j === i ? { ...s, sitio: e.target.value } : s))}
                    className="w-20 rounded border border-gray-300 bg-white px-1.5 py-0.5 text-xs dark:border-navy-600 dark:bg-navy-900 dark:text-gray-200"
                  />
                )}
                <span className="text-xs font-mono text-gray-500 dark:text-gray-400">
                  {sec.roi
                    ? (sec.roi.tipo === 'circulo'
                        ? `(${sec.roi.cx},${sec.roi.cy}) r=${sec.roi.r}`
                        : sec.roi.tipo === 'libre'
                          ? `${sec.roi.points.length} pts`
                          : uiText("pixeles"))
                    : uiText("pendiente")}
                </span>
                {secciones.length > 1 && (
                  <button
                    onClick={() => setSecciones(prev => prev.filter((_, j) => j !== i))}
                    className="ml-auto rounded px-1.5 text-xs text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20"
                    title={uiText("Quitar sección")}
                  >✕</button>
                )}
              </div>
            ))}
          </div>
          <button
            onClick={() => setSecciones(prev => [...prev, { etiqueta: `ROI ${prev.length + 1}`, roi: null, sitio: '' }])}
            disabled={rois.length > 0 || !!drawingCircle || !!drawingPoly}
            title={rois.length > 0 ? uiText("Las secciones se definen antes de las ROIs compartidas") : undefined}
            className="mt-2 rounded border border-brand-400 px-3 py-1 text-xs font-medium text-brand-600 hover:bg-brand-50 disabled:opacity-40 dark:text-brand-300"
          >
            {uiText("+ Añadir sección")}
          </button>
        </div>
      )}

      {/* ── Controles de modo + zoom ── */}
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {!allROIsDone && (
          <>
            <span className="font-medium text-gray-600 dark:text-gray-300">{uiText("Modo:")}</span>
            {(['circulo', 'poligono', 'pan'] as DrawMode[]).map(mode => (
              <button
                key={mode}
                onClick={() => { setDrawMode(mode); setDrawingCircle(null); setDrawingPoly(null); }}
                className={`rounded px-3 py-1 border font-medium transition-colors ${
                  drawMode === mode
                    ? 'bg-brand-500 text-white border-brand-500'
                    : 'border-gray-300 text-gray-600 hover:border-brand-400 dark:text-gray-300'
                }`}
              >
                {mode === 'circulo' ? uiText("⊙ Círculo") : mode === 'poligono' ? uiText("⬡ Polígono") : '✋ Pan'}
              </button>
            ))}
            <span className="text-gray-400 dark:text-gray-500 text-xs">
              {drawMode === 'circulo'  && (nextLabel ? uiText("Arrastrar → {{0}}", nextLabel) : '')}
              {drawMode === 'poligono' && uiText("Click = punto · Doble-click = cerrar")}
              {drawMode === 'pan'      && uiText("Arrastrar para desplazar")}
            </span>
            <span className="text-gray-300 dark:text-gray-600">|</span>
          </>
        )}

        {/* Zoom controls */}
        <div className="flex items-center gap-1">
          <button onClick={zoomOut} className="rounded border border-gray-300 px-2 py-1 text-gray-600 hover:border-gray-400 dark:text-gray-300" title={uiText("Alejar")}>−</button>
          <span className="min-w-[52px] text-center text-xs text-gray-500 dark:text-gray-400 tabular-nums">
            {Math.round(totalScale * 100)}%
          </span>
          <button onClick={zoomIn}  className="rounded border border-gray-300 px-2 py-1 text-gray-600 hover:border-gray-400 dark:text-gray-300" title={uiText("Acercar")}>+</button>
          {zoomFactor !== 1.0 && (
            <button onClick={resetView} className="rounded border border-gray-200 px-2 py-1 text-xs text-gray-500 hover:border-gray-400 dark:text-gray-400" title={uiText("Restablecer vista")}>↺</button>
          )}
          <button
            onClick={() => setSaturar(v => !v)}
            className={`rounded px-2 py-1 text-xs font-medium border transition-colors ${
              saturar
                ? 'bg-amber-400 text-gray-900 border-amber-500'
                : 'border-gray-300 text-gray-600 hover:border-amber-400 dark:text-gray-300'
            }`}
            title={uiText("Saturar imagen: realza la señal baja del fondo para ubicar la ROI de ruido (sólo pantalla — no afecta el análisis)")}
          >
            {saturar ? uiText("☀ Saturado") : uiText("☀ Saturar")}
          </button>
        </div>
        <span className="text-xs text-gray-400 dark:text-gray-500">
          {uiText("Rueda = zoom · Clic medio = pan ·")} {imageWidth}×{imageHeight}px
        </span>
      </div>

      {/* ── Canvas ── */}
      <div
        className="relative rounded-lg border border-gray-200 dark:border-navy-600 bg-black overflow-hidden"
        style={{ width: canvasW, height: canvasH }}
      >
        {!imageLoaded && (
          <div className="flex items-center justify-center text-gray-400 w-full h-full">
            {uiText("Cargando imagen…")}
          </div>
        )}
        <canvas
          ref={canvasRef}
          width={canvasW}
          height={canvasH}
          className={['block', cursorClass, imageLoaded ? '' : 'hidden'].join(' ')}
          onMouseDown={handleMouseDown}
          onMouseMove={handleMouseMove}
          onMouseUp={handleMouseUp}
          onMouseLeave={() => { if (isPanning) { setIsPanning(false); panStartRef.current = null; } }}
          onClick={handleClick}
          onDoubleClick={handleDoubleClick}
          onContextMenu={e => e.preventDefault()}
        />
      </div>

      {/* ── Validación ── */}
      {validation && (
        <div className={`rounded-lg border p-3 text-sm ${
          validation.valid
            ? 'border-green-300 bg-green-50 text-green-800 dark:bg-green-900/20 dark:text-green-300'
            : 'border-yellow-300 bg-yellow-50 text-yellow-800 dark:bg-yellow-900/20 dark:text-yellow-300'
        }`}>
          <p className="font-semibold mb-1">
            {validation.valid ? uiText("✓ ROIs válidas") : uiText("⚠ ROIs ajustadas automáticamente")}
          </p>
          {validation.errores.map((e, i)     => <p key={i} className="text-xs">{e}</p>)}
          {validation.advertencias.map((a, i) => <p key={i} className="text-xs opacity-80">{a}</p>)}
          {!validation.valid && (
            <button onClick={handleApplyAdjusted}
              className="mt-2 rounded bg-yellow-500 px-3 py-1 text-xs font-medium text-white hover:bg-yellow-600">
              {uiText("Aplicar ROIs ajustadas")}
            </button>
          )}
        </div>
      )}

      {/* ── Botones de acción ── */}
      <div className="flex flex-wrap gap-2">
        <button
          onClick={handleUndo}
          disabled={(library.active&&!drawingCircle&&!drawingPoly)||rois.length === 0 && (!permitirSecciones || secciones.every(s => s.roi === null)) && !drawingCircle && !drawingPoly}
          className="rounded border border-gray-300 px-3 py-1.5 text-sm text-gray-600 hover:border-gray-400 disabled:opacity-40 dark:text-gray-300"
        >{uiText("↩ Deshacer")}</button>

        {!library.active && onValidate && (rois.length > 0 || (permitirSecciones && secciones.some(s => s.roi !== null))) && (
          <button onClick={handleValidate} disabled={validating}
            className="rounded border border-brand-400 px-3 py-1.5 text-sm text-brand-600 hover:bg-brand-50 disabled:opacity-40 dark:text-brand-300">
            {validating ? uiText("Validando…") : uiText("✓ Validar ROI")}
          </button>
        )}

        {!library.active && allROIsDone && (
          <button onClick={handleSubmit}
            className="rounded bg-brand-500 px-4 py-1.5 text-sm font-semibold text-white hover:bg-brand-600">
            {uiText("Confirmar ROIs →")}
          </button>
        )}
      </div>

      {/* ── Resumen de ROIs ── */}
      {!library.active && rois.length > 0 && (
        <div className="rounded-lg bg-gray-50 dark:bg-navy-800 p-3">
          <p className="text-xs font-semibold text-gray-500 dark:text-gray-400 mb-1">
            {uiText("ROIs definidas (coords. imagen original)")}
          </p>
          <div className="flex flex-wrap gap-2">
            {rois.map((roi, i) => (
              <span key={i} className="rounded px-2 py-0.5 text-xs font-mono"
                style={{ backgroundColor: ROI_COLOR[roi.nombre] + '22', color: ROI_COLOR[roi.nombre], border: `1px solid ${ROI_COLOR[roi.nombre]}55` }}>
                {roi.nombre}:{' '}
                {roi.tipo === 'circulo'
                  ? `(${roi.cx},${roi.cy}) r=${roi.r}`
                  : roi.tipo === 'libre'
                    ? `${roi.points.length} pts`
                    : `${roi.pixels.length} px`}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
