'use client';

import { useUiText } from 'components/Language';
/**
 * ThicknessBandCanvas
 * ===================
 * Modo TRAMO del grosor cortical (runbook grosor-cortical-tramo.md): DOS
 * líneas de medición (inicio y término) arrastrables sobre la máscara final,
 * con rotación COMPARTIDA controlada aparte (la misma perilla que la cruz).
 * Cada línea atraviesa las dos paredes del hueso, igual que los brazos
 * verticales de la cruz; el sistema muestrea el tramo entre ambas.
 *
 * Interacción (misma mecánica que ThicknessCrossCanvas):
 *   - click 1 → coloca la línea de INICIO; click 2 → la de TÉRMINO;
 *   - arrastre posterior → mueve la línea MÁS CERCANA al puntero.
 * Devuelve centros en coordenadas de píxel ORIGINAL (1:1).
 */

import { markRoi } from 'components/admin/segmentacion/useGeometry';
import { useCallback } from 'react';
import ImageCanvas from 'components/admin/segmentacion/ImageCanvas';
import type { Center } from 'types/segmentacion.types';

interface Props {
  roiId?: number;
  imageUrl: string;
  imageWidth: number;
  imageHeight: number;
  start: Center | null;
  end: Center | null;
  onChange: (start: Center | null, end: Center | null) => void;
  bands?: number;
  rotationDeg?: number;        // rotación COMPARTIDA de ambas líneas (°, horario)
  /** Spacing para la vista previa en mm. ANISÓTROPO soportado: la longitud
   *  del tramo se convierte según la dirección de su eje — igual que hace el
   *  backend con cada rayo (√((dx·sx)² + (dy·sy)²)). */
  spacing?: { sy: number; sx: number } | null;
  displayWidth?: number;
}

// Muestras que hará el backend (misma fórmula: 1 cada ~3 px, 2–200)
const nMuestras = (distPx: number) => Math.min(200, Math.max(2, Math.floor(distPx / 3) + 1));

export default function ThicknessBandCanvas({
  roiId,
  imageUrl, imageWidth, imageHeight, start, end, onChange,
  bands, rotationDeg = 0, spacing = null, displayWidth = 460,
}: Props) {
  const uiText = useUiText();
  const distPx = start && end ? Math.hypot(end.x - start.x, end.y - start.y) : 0;
  // mm del tramo según la dirección del EJE (anisotropía del DICOM: sy≠sx)
  const distMm = start && end && spacing && distPx > 0
    ? distPx * Math.hypot(
        ((end.x - start.x) / distPx) * spacing.sx,
        ((end.y - start.y) / distPx) * spacing.sy,
      )
    : null;

  const draw = useCallback((ctx: CanvasRenderingContext2D, scale: number) => {
    if (!start && !end) return;
    const theta = (rotationDeg * Math.PI) / 180;
    const cos = Math.cos(theta), sin = Math.sin(theta);
    // Dirección de las LÍNEAS de medición = brazo 'up' rotado (0,-1) → (rx, ry)
    const ux = 0 * cos - (-1) * sin;   // = sin
    const uy = 0 * sin + (-1) * cos;   // = -cos
    const len = Math.hypot(ctx.canvas.width, ctx.canvas.height);

    // ── Banda semitransparente entre las dos líneas (paralelogramo) ──
    if (start && end) {
      const sx = start.x * scale, sy = start.y * scale;
      const ex = end.x * scale, ey = end.y * scale;
      const half = len / 2;
      ctx.fillStyle = 'rgba(255,220,0,0.13)';
      ctx.beginPath();
      ctx.moveTo(sx + ux * half, sy + uy * half);
      ctx.lineTo(ex + ux * half, ey + uy * half);
      ctx.lineTo(ex - ux * half, ey - uy * half);
      ctx.lineTo(sx - ux * half, sy - uy * half);
      ctx.closePath();
      ctx.fill();

      // Eje del tramo (inicio → término), punteado magenta
      ctx.strokeStyle = 'rgba(255,0,255,0.85)';
      ctx.lineWidth = Math.max(1, scale * 0.3);
      ctx.setLineDash([6, 5]);
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.lineTo(ex, ey);
      ctx.stroke();
      ctx.setLineDash([]);

      // Marcas de las N muestras interpoladas (mismos centros que medirá el
      // backend: extremos incluidos) — así se VE la densidad del muestreo.
      const n = bands ? bands+1 : nMuestras(distPx);
      ctx.fillStyle = 'rgba(255,0,255,0.55)';
      for (let i = 0; i < n; i++) {
        const t = n === 1 ? 0 : i / (n - 1);
        const mx = sx + (ex - sx) * t, my = sy + (ey - sy) * t;
        ctx.beginPath();
        ctx.arc(mx, my, Math.max(1.5, scale * 0.55), 0, 2 * Math.PI);
        ctx.fill();
      }
    }

    // ── Las dos líneas de medición (amarillo, como la cruz) ──
    ctx.strokeStyle = 'rgba(255,220,0,0.9)';
    ctx.lineWidth = Math.max(1, scale * 0.35);
    for (const c of [start, end]) {
      if (!c) continue;
      const cx = c.x * scale, cy = c.y * scale;
      ctx.beginPath();
      ctx.moveTo(cx - ux * len, cy - uy * len);
      ctx.lineTo(cx + ux * len, cy + uy * len);
      ctx.stroke();
    }

    // Extremos: inicio magenta, término naranja
    if (start) {
      ctx.fillStyle = 'rgb(255,0,255)';
      ctx.beginPath();
      ctx.arc(start.x * scale, start.y * scale, Math.max(3, scale), 0, 2 * Math.PI);
      ctx.fill();
    }
    if (end) {
      ctx.fillStyle = 'rgb(245,158,11)';
      ctx.beginPath();
      ctx.arc(end.x * scale, end.y * scale, Math.max(3, scale), 0, 2 * Math.PI);
      ctx.fill();
    }
    markRoi(ctx, scale, roiId, start ? [start.x,start.y] : undefined);
  }, [roiId, start, end, rotationDeg, distPx, bands]);

  const onPixel = useCallback((x: number, y: number) => {
    if (!start) { onChange({ x, y }, end); return; }         // 1er click: inicio
    if (!end)   { onChange(start, { x, y }); return; }       // 2º click: término
    // Ambas colocadas → arrastra la MÁS CERCANA
    const dStart = Math.hypot(x - start.x, y - start.y);
    const dEnd = Math.hypot(x - end.x, y - end.y);
    if (dStart <= dEnd) onChange({ x, y }, end);
    else onChange(start, { x, y });
  }, [start, end, onChange]);

  const caption = !start
    ? 'Click para colocar la línea de INICIO del tramo.'
    : !end
      ? 'Click para colocar la línea de TÉRMINO.'
      : `Tramo: ${Math.round(distPx)} px${distMm != null ? ` (${distMm.toFixed(1)} mm)` : ''} `
        + `· ${bands ? bands+' franjas' : nMuestras(distPx)+' muestras'} · rotación ${rotationDeg}° · arrastrá la línea más cercana para ajustar`;

  return (
    <div>
      <ImageCanvas
        imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight}
        fitWidth={displayWidth} draw={draw} onPixel={onPixel}
        redrawKey={`${start?.x}-${start?.y}-${end?.x}-${end?.y}-${rotationDeg}-${bands}`}
        cursor="crosshair"
      />
      <p className="mt-1 text-xs text-gray-500">{uiText(caption)}</p>
    </div>
  );
}
