'use client';

/**
 * ImageCanvas
 * ===========
 * Visor de imágenes basado en <canvas> con zoom, al estilo del visor de
 * /admin/mapas-t2 (CorticalSegmentationCanvas): render nítido
 * (`imageSmoothingEnabled = false`), niveles de zoom y paneo por scroll.
 *
 * Reutilizable para:
 *  - sólo ver una imagen (paso 1, overlays de resultado)
 *  - dibujar encima (ROI polígono, cruz de grosor) vía `draw` + `onPixel`
 *
 * Las coordenadas de `onPixel` siempre van en PÍXEL ORIGINAL (1:1), revirtiendo
 * la escala — nunca falsea las coordenadas.
 */

import { useCallback, useEffect, useRef, useState } from 'react';

const ZOOMS = [1, 1.5, 2, 3, 4] as const;

export interface ImageCanvasProps {
  imageUrl: string;
  imageWidth: number;
  imageHeight: number;
  /** Ancho objetivo del lienzo a zoom 1 (se ajusta la escala base). */
  fitWidth?: number;
  /** Dibuja overlays. Recibe el contexto y la escala (px original → px canvas). */
  draw?: (ctx: CanvasRenderingContext2D, scale: number) => void;
  /** Interacción en coords de píxel original. */
  onPixel?: (x: number, y: number, kind: 'down' | 'move' | 'up') => void;
  /** Doble-click sobre el lienzo (coords de píxel original). */
  onDoubleClick?: (x: number, y: number) => void;
  /** Cambiar este valor fuerza un redraw (p.ej. estado del polígono/cruz). */
  redrawKey?: unknown;
  /** Punto (px original) que se centra al cambiar de valor o de zoom: con la
   *  imagen ampliada, lleva la vista a la zona de trabajo sin scrollear. */
  centerOn?: { x: number; y: number } | null;
  cursor?: string;
}

export default function ImageCanvas({
  imageUrl, imageWidth, imageHeight, fitWidth = 460,
  draw, onPixel, onDoubleClick, redrawKey, centerOn = null, cursor = 'default',
}: ImageCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);
  const [zoom, setZoom] = useState<number>(1);
  const [dragging, setDragging] = useState(false);
  const [loaded, setLoaded] = useState(false);

  const baseFit = imageWidth > 0 ? fitWidth / imageWidth : 1;
  const scale = baseFit * zoom;

  const redraw = useCallback(() => {
    const canvas = canvasRef.current;
    const img = imgRef.current;
    if (!canvas || !img) return;
    canvas.width = Math.round(imageWidth * scale);
    canvas.height = Math.round(imageHeight * scale);
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    draw?.(ctx, scale);
  }, [imageWidth, imageHeight, scale, draw]);

  useEffect(() => {
    const img = new Image();
    imgRef.current = null;
    setLoaded(false);
    img.onload = () => { imgRef.current = img; setLoaded(true); };
    img.src = imageUrl;
    return () => { img.onload = null; };
  }, [imageUrl]);

  // A saved ROI may arrive before the image. Draw with the latest callback.
  useEffect(() => { if (loaded) redraw(); }, [loaded, redraw, redrawKey, zoom]);

  const cx = centerOn?.x;
  const cy = centerOn?.y;
  useEffect(() => {
    const box = boxRef.current;
    if (!box || !loaded || cx == null || cy == null) return;
    box.scrollTo({
      left: cx * scale - box.clientWidth / 2,
      top: cy * scale - box.clientHeight / 2,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cx, cy, scale, loaded]);

  const toPixel = (e: React.PointerEvent | React.MouseEvent): [number, number] => {
    const canvas = canvasRef.current!;
    const rect = canvas.getBoundingClientRect();
    const cx = ((e.clientX - rect.left) / rect.width) * canvas.width;
    const cy = ((e.clientY - rect.top) / rect.height) * canvas.height;
    return [
      Math.max(0, Math.min(imageWidth - 1, Math.round(cx / scale))),
      Math.max(0, Math.min(imageHeight - 1, Math.round(cy / scale))),
    ];
  };

  return (
    <div>
      <div className="mb-1 flex items-center gap-1">
        <span className="mr-1 text-xs text-gray-500">Zoom</span>
        {ZOOMS.map((z) => (
          <button key={z} onClick={() => setZoom(z)}
            className={`rounded border px-2 py-0.5 text-xs ${z === zoom ? 'border-brand-500 bg-brand-50 text-brand-600' : 'border-gray-300 dark:border-navy-600'}`}>
            {z}×
          </button>
        ))}
        <span className="ml-2 text-xs text-gray-400">{imageWidth}×{imageHeight}</span>
      </div>
      <div ref={boxRef} className="max-h-[62vh] overflow-auto rounded-md border border-gray-300 bg-black dark:border-navy-600"
        style={{ maxWidth: '100%' }}>
        <canvas
          ref={canvasRef}
          style={{ cursor, display: 'block', touchAction: 'none' }}
          onPointerDown={onPixel ? (e) => {
            (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
            setDragging(true);
            const [x, y] = toPixel(e); onPixel(x, y, 'down');
          } : undefined}
          onPointerMove={onPixel ? (e) => {
            if (!dragging) return;
            const [x, y] = toPixel(e); onPixel(x, y, 'move');
          } : undefined}
          onPointerUp={onPixel ? (e) => {
            setDragging(false);
            const [x, y] = toPixel(e); onPixel(x, y, 'up');
          } : undefined}
          onDoubleClick={onDoubleClick ? (e) => {
            const [x, y] = toPixel(e); onDoubleClick(x, y);
          } : undefined}
        />
      </div>
    </div>
  );
}
