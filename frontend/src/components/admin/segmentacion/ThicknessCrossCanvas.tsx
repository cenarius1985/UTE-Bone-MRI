'use client';

import { useUiText } from 'components/Language';
/**
 * ThicknessCrossCanvas
 * ====================
 * Cruz arrastrable y ROTABLE sobre la máscara final (visor `ImageCanvas` con
 * zoom). El usuario la centra en la cavidad medular y puede girarla para alinear
 * los brazos con la dirección en que quiere medir el hueso cortical. Devuelve el
 * centro en coordenadas de píxel ORIGINAL (1:1); la rotación se controla aparte.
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
  center: Center | null;
  onChange: (center: Center) => void;
  rotationDeg?: number;       // rotación de la cruz (°, horario)
  displayWidth?: number;
}

// Brazos base (vector unitario en coords de imagen, y hacia abajo)
const BASE_ARMS: [number, number][] = [[0, -1], [0, 1], [-1, 0], [1, 0]];

export default function ThicknessCrossCanvas({
  roiId,
  imageUrl, imageWidth, imageHeight, center, onChange, rotationDeg = 0, displayWidth = 460,
}: Props) {
  const uiText = useUiText();
  const draw = useCallback((ctx: CanvasRenderingContext2D, scale: number) => {
    if (!center) return;
    const cx = center.x * scale, cy = center.y * scale;
    const theta = (rotationDeg * Math.PI) / 180;
    const cos = Math.cos(theta), sin = Math.sin(theta);
    // Largo de cada brazo = hasta el borde del lienzo (diagonal segura)
    const len = Math.hypot(ctx.canvas.width, ctx.canvas.height);

    ctx.strokeStyle = 'rgba(255,220,0,0.9)';
    ctx.lineWidth = Math.max(1, scale * 0.35);
    ctx.beginPath();
    for (const [dx, dy] of BASE_ARMS) {
      const rx = dx * cos - dy * sin;
      const ry = dx * sin + dy * cos;
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + rx * len, cy + ry * len);
    }
    ctx.stroke();

    // Centro
    ctx.fillStyle = 'rgb(255,0,255)';
    ctx.beginPath();
    ctx.arc(cx, cy, Math.max(3, scale), 0, 2 * Math.PI);
    ctx.fill();
    markRoi(ctx, scale, roiId, [center.x,center.y]);
  }, [roiId, center, rotationDeg]);

  const onPixel = useCallback((x: number, y: number) => {
    onChange({ x, y });   // down + arrastre → mueve el centro
  }, [onChange]);

  return (
    <div>
      <ImageCanvas
        imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight}
        fitWidth={displayWidth} draw={draw} onPixel={onPixel}
        redrawKey={`${center?.x}-${center?.y}-${rotationDeg}`}
        cursor="crosshair"
      />
      <p className="mt-1 text-xs text-gray-500">
        {center
          ? uiText("Centro: ({{0}}, {{1}}) px · rotación {{2}}°", center.x, center.y, rotationDeg)
          : uiText("Click o arrastra para colocar el centro de la cruz.")}
      </p>
    </div>
  );
}
