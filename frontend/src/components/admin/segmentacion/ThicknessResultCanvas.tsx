'use client';

import { useUiText } from 'components/Language';
/**
 * ThicknessResultCanvas
 * =====================
 * Visualización LIMPIA del resultado de grosor: sobre la imagen anatómica + máscara
 * (sin texto encimado) dibuja, por cada brazo de la cruz, el segmento cortical
 * medido (interno→externo) en un color propio. Los valores NO se rotulan sobre la
 * imagen — se muestran en una LEYENDA aparte (recuadro con el color de cada brazo),
 * evitando el solapamiento del overlay anterior.
 */

import { useCallback } from 'react';
import ImageCanvas from 'components/admin/segmentacion/ImageCanvas';
import type { ThicknessResponse } from 'types/segmentacion.types';

type Arm = 'up' | 'down' | 'left' | 'right';

const ARM_META: Record<Arm, { color: string; label: string }> = {
  up:    { color: '#ef4444', label: 'Arriba' },
  down:  { color: '#3b82f6', label: 'Abajo' },
  left:  { color: '#22c55e', label: 'Izquierda' },
  right: { color: '#f59e0b', label: 'Derecha' },
};
const BASE: Record<Arm, [number, number]> = {
  up: [0, -1], down: [0, 1], left: [-1, 0], right: [1, 0],
};
const ARMS: Arm[] = ['up', 'down', 'left', 'right'];

interface Props {
  imageUrl: string;          // anatomía + máscara (sin cruz) — confirmResp.overlay_url
  imageWidth: number;
  imageHeight: number;
  thickness: ThicknessResponse;
  displayWidth?: number;
}

export default function ThicknessResultCanvas({
  imageUrl, imageWidth, imageHeight, thickness, displayWidth = 460,
}: Props) {
  const uiText = useUiText();
  const { center, rotation_deg } = thickness;

  const draw = useCallback((ctx: CanvasRenderingContext2D, scale: number) => {
    const cx = center.x * scale, cy = center.y * scale;
    const theta = (rotation_deg * Math.PI) / 180;
    const cos = Math.cos(theta), sin = Math.sin(theta);

    for (const arm of ARMS) {
      const t = thickness.thicknesses[arm];
      if (!t || t.inner_px == null || t.outer_px == null) continue;
      const [bx, by] = BASE[arm];
      const rx = bx * cos - by * sin;
      const ry = bx * sin + by * cos;
      const ix = (center.x + rx * t.inner_px) * scale;
      const iy = (center.y + ry * t.inner_px) * scale;
      const ox = (center.x + rx * t.outer_px) * scale;
      const oy = (center.y + ry * t.outer_px) * scale;

      // Guía tenue centro → borde interno
      ctx.strokeStyle = 'rgba(190,190,190,0.65)';
      ctx.lineWidth = Math.max(1, scale * 0.3);
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(ix, iy); ctx.stroke();

      // Segmento MEDIDO (interno → externo) grueso, color del brazo
      ctx.strokeStyle = ARM_META[arm].color;
      ctx.lineWidth = Math.max(2, scale * 0.9);
      ctx.beginPath(); ctx.moveTo(ix, iy); ctx.lineTo(ox, oy); ctx.stroke();

      // Marcadores: interno blanco, externo color del brazo
      const r = Math.max(2.5, scale * 0.8);
      ctx.fillStyle = '#ffffff';
      ctx.beginPath(); ctx.arc(ix, iy, r, 0, 2 * Math.PI); ctx.fill();
      ctx.fillStyle = ARM_META[arm].color;
      ctx.beginPath(); ctx.arc(ox, oy, r, 0, 2 * Math.PI); ctx.fill();
    }

    // Centro
    ctx.fillStyle = '#d946ef';
    ctx.beginPath(); ctx.arc(cx, cy, Math.max(3, scale), 0, 2 * Math.PI); ctx.fill();
  }, [center, rotation_deg, thickness]);

  return (
    <div className="flex flex-col gap-3 lg:flex-row">
      <div className="flex-shrink-0">
        <ImageCanvas
          imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight}
          fitWidth={displayWidth} draw={draw}
          redrawKey={`${thickness.thk_id}-${rotation_deg}`}
        />
      </div>

      {/* Leyenda: valor por brazo con su color (recuadro, sin solapar la imagen) */}
      <div className="min-w-[180px] flex-1">
        <div className="rounded-md border border-gray-200 p-3 dark:border-navy-600">
          <div className="mb-2 text-xs font-semibold text-gray-600 dark:text-gray-300">
            {uiText("Grosor por brazo (cruz")} {rotation_deg}°)
          </div>
          <ul className="space-y-1.5">
            {ARMS.map((arm) => {
              const t = thickness.thicknesses[arm];
              const mm = t?.thickness_mm;
              const px = t?.thickness_px;
              return (
                <li key={arm} className="flex items-center gap-2 text-sm">
                  <span className="inline-block h-3 w-3 flex-shrink-0 rounded-sm"
                    style={{ backgroundColor: ARM_META[arm].color }} />
                  <span className="w-20 text-gray-600 dark:text-gray-300">{uiText(ARM_META[arm].label)}</span>
                  <span className="font-mono font-semibold text-navy-700 dark:text-white">
                    {mm != null ? `${mm} mm` : px != null ? `${px} px` : '—'}
                  </span>
                  {mm != null && px != null && (
                    <span className="text-[10px] text-gray-400">({px} px)</span>
                  )}
                </li>
              );
            })}
          </ul>
          <div className="mt-2 border-t border-gray-100 pt-2 text-sm dark:border-navy-700">
            <span className="text-gray-500">{uiText("Media:")} </span>
            <span className="font-bold text-brand-600 dark:text-brand-300">
              {thickness.summary.mean_mm ?? thickness.summary.mean_px ?? '—'}
              {thickness.summary.mean_mm != null ? ' mm' : ' px'}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
