'use client';

import { useUiText } from 'components/Language';
/**
 * KomaImageViewer — visualizador de imagen con zoom + pan, reutilizando la lógica
 * del canvas de selección de ROI del tricomponente (zoom con rueda centrado en el
 * cursor, botones +/−, reset, pan arrastrando). Sin herramientas de ROI: solo
 * visualización de la imagen reconstruida.
 */

import { useLabels } from 'components/Language';
import { useCallback, useEffect, useRef, useState } from 'react';
import { MdRefresh } from 'react-icons/md';

const MAX_CANVAS_WIDTH = 640;
const MAX_CANVAS_HEIGHT = 640;
const MAX_UPSCALE = 8.0; // imágenes MRI pequeñas (p. ej. 102×102) → ampliar
const MIN_ZOOM = 0.2;
const MAX_ZOOM = 20.0;
const ZOOM_STEP = 1.2;

interface PanStart {
  mouseX: number;
  mouseY: number;
  panX: number;
  panY: number;
}

interface Props {
  imageUrl: string;
}

export default function KomaImageViewer({ imageUrl }: Props) {
  const uiText = useUiText();
  const tr = useLabels();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);

  const [dims, setDims] = useState<{ w: number; h: number } | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [zoom, setZoom] = useState(1.0);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isPanning, setIsPanning] = useState(false);
  const panStart = useRef<PanStart | null>(null);

  // Carga de imagen → dimensiones naturales
  useEffect(() => {
    setLoaded(false);
    setZoom(1.0);
    setPan({ x: 0, y: 0 });
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      imgRef.current = img;
      setDims({ w: img.naturalWidth, h: img.naturalHeight });
      setLoaded(true);
    };
    img.src = imageUrl;
  }, [imageUrl]);

  const scale = dims
    ? Math.min(MAX_CANVAS_WIDTH / dims.w, MAX_CANVAS_HEIGHT / dims.h, MAX_UPSCALE)
    : 1;
  const canvasW = dims ? Math.round(dims.w * scale) : MAX_CANVAS_WIDTH;
  const canvasH = dims ? Math.round(dims.h * scale) : MAX_CANVAS_HEIGHT;

  const redraw = useCallback(() => {
    const canvas = canvasRef.current;
    const img = imgRef.current;
    if (!canvas || !img || !loaded) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.save();
    ctx.setTransform(zoom, 0, 0, zoom, pan.x, pan.y);
    ctx.imageSmoothingEnabled = false; // píxeles nítidos (MRI)
    ctx.drawImage(img, 0, 0, canvasW, canvasH);
    ctx.restore();
  }, [zoom, pan, loaded, canvasW, canvasH]);

  useEffect(() => {
    redraw();
  }, [redraw]);

  // Zoom con rueda (centrado en cursor), listener no-pasivo
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = canvas.getBoundingClientRect();
      const cx = e.clientX - rect.left;
      const cy = e.clientY - rect.top;
      const factor = e.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP;
      setZoom((prev) => {
        const nz = Math.min(Math.max(prev * factor, MIN_ZOOM), MAX_ZOOM);
        const ratio = nz / prev;
        setPan((p) => ({ x: cx - ratio * (cx - p.x), y: cy - ratio * (cy - p.y) }));
        return nz;
      });
    };
    canvas.addEventListener('wheel', onWheel, { passive: false });
    return () => canvas.removeEventListener('wheel', onWheel);
  }, []);

  const zoomBy = (factor: number) => {
    const cx = canvasW / 2;
    const cy = canvasH / 2;
    setZoom((prev) => {
      const nz = Math.min(Math.max(prev * factor, MIN_ZOOM), MAX_ZOOM);
      const ratio = nz / prev;
      setPan((p) => ({ x: cx - ratio * (cx - p.x), y: cy - ratio * (cy - p.y) }));
      return nz;
    });
  };
  const resetView = () => {
    setZoom(1.0);
    setPan({ x: 0, y: 0 });
  };

  const onMouseDown = (e: React.MouseEvent) => {
    setIsPanning(true);
    panStart.current = { mouseX: e.clientX, mouseY: e.clientY, panX: pan.x, panY: pan.y };
  };
  const onMouseMove = (e: React.MouseEvent) => {
    if (!isPanning || !panStart.current) return;
    setPan({
      x: panStart.current.panX + (e.clientX - panStart.current.mouseX),
      y: panStart.current.panY + (e.clientY - panStart.current.mouseY),
    });
  };
  const endPan = () => {
    setIsPanning(false);
    panStart.current = null;
  };

  return (
    <div className="flex flex-col gap-2">
      {/* Controles */}
      <div className="flex items-center gap-1 text-sm">
        <button onClick={() => zoomBy(1 / ZOOM_STEP)} className="rounded border border-gray-300 px-2 py-1 text-gray-600 hover:border-gray-400 dark:text-gray-300" title={tr('Alejar')}>−</button>
        <span className="min-w-[52px] text-center text-xs tabular-nums text-gray-500 dark:text-gray-400">
          {Math.round(scale * zoom * 100)}%
        </span>
        <button onClick={() => zoomBy(ZOOM_STEP)} className="rounded border border-gray-300 px-2 py-1 text-gray-600 hover:border-gray-400 dark:text-gray-300" title={tr('Acercar')}>+</button>
        {zoom !== 1.0 && (
          <button onClick={resetView} className="ml-1 inline-flex items-center gap-1 rounded border border-gray-200 px-2 py-1 text-xs text-gray-500 hover:border-gray-400 dark:text-gray-400" title={tr('Restablecer vista')}>
            <MdRefresh /> {tr('Restablecer')}
          </button>
        )}
        <span className="ml-2 text-xs text-gray-400 dark:text-gray-500">
          {uiText("Rueda = zoom · Arrastrar = mover")}{dims ? ` · ${dims.w}×${dims.h}px` : ''}
        </span>
      </div>

      {/* Canvas */}
      <div
        className="relative overflow-hidden rounded-lg border border-gray-200 bg-black dark:border-navy-600"
        style={{ width: canvasW, height: canvasH }}
      >
        {!loaded && (
          <div className="flex h-full w-full items-center justify-center text-gray-400">{uiText("Cargando imagen…")}</div>
        )}
        <canvas
          ref={canvasRef}
          width={canvasW}
          height={canvasH}
          className={['block', isPanning ? 'cursor-grabbing' : 'cursor-grab', loaded ? '' : 'hidden'].join(' ')}
          onMouseDown={onMouseDown}
          onMouseMove={onMouseMove}
          onMouseUp={endPan}
          onMouseLeave={endPan}
        />
      </div>
    </div>
  );
}
