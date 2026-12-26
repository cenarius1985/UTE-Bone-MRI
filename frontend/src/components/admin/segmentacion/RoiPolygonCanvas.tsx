'use client';

import { useUiText } from 'components/Language';
/**
 * RoiPolygonCanvas
 * ================
 * Dibuja un POLÍGONO de región de interés sobre la primera imagen, usando el
 * visor `ImageCanvas` (canvas con zoom, estilo mapas-t2). Click = añade vértice.
 * Devuelve los vértices en coordenadas de píxel ORIGINAL (1:1).
 */

import { markRoi } from 'components/admin/segmentacion/useGeometry';
import { useCallback } from 'react';
import ImageCanvas from 'components/admin/segmentacion/ImageCanvas';

export interface Vertex {
  x: number;
  y: number;
}

interface Props {
  roiId?: number;
  imageUrl: string;
  imageWidth: number;
  imageHeight: number;
  polygon: Vertex[];
  onChange: (polygon: Vertex[]) => void;
  displayWidth?: number;
}

export default function RoiPolygonCanvas({
  roiId,
  imageUrl, imageWidth, imageHeight, polygon, onChange, displayWidth = 460,
}: Props) {
  const uiText = useUiText();
  const draw = useCallback((ctx: CanvasRenderingContext2D, scale: number) => {
    if (polygon.length === 0) return;
    ctx.lineWidth = Math.max(1, scale * 0.5);
    ctx.strokeStyle = 'rgb(0,180,255)';
    ctx.fillStyle = 'rgba(0,180,255,0.18)';
    ctx.beginPath();
    polygon.forEach((v, i) => {
      const x = v.x * scale, y = v.y * scale;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    if (polygon.length >= 3) { ctx.closePath(); ctx.fill(); }
    ctx.stroke();
    ctx.fillStyle = 'rgb(255,220,0)';
    polygon.forEach((v) => {
      ctx.beginPath();
      ctx.arc(v.x * scale, v.y * scale, Math.max(2.5, scale * 0.7), 0, 2 * Math.PI);
      ctx.fill();
    });
    markRoi(ctx, scale, roiId, polygon[0] && [polygon[0].x,polygon[0].y]);
  }, [roiId, polygon]);

  const onPixel = useCallback((x: number, y: number, kind: 'down' | 'move' | 'up') => {
    if (kind === 'down') onChange([...polygon, { x, y }]);
  }, [polygon, onChange]);

  return (
    <div>
      <ImageCanvas
        imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight}
        fitWidth={displayWidth} draw={draw} onPixel={onPixel} redrawKey={polygon}
        cursor="crosshair"
      />
      <div className="mt-1 flex items-center gap-2 text-xs text-gray-500">
        <span>{polygon.length} {uiText("vértices")}</span>
        <button type="button" onClick={() => onChange(polygon.slice(0, -1))}
          disabled={polygon.length === 0} className="rounded border px-2 py-0.5 disabled:opacity-40">{uiText("Deshacer")}</button>
        <button type="button" onClick={() => onChange([])}
          disabled={polygon.length === 0} className="rounded border px-2 py-0.5 disabled:opacity-40">{uiText("Limpiar")}</button>
        <span className="text-gray-400">{uiText("Click para añadir vértices (≥3). Vacío = imagen completa.")}</span>
      </div>
    </div>
  );
}
