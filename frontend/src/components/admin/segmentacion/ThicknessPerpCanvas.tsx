'use client';

import { useUiText } from 'components/Language';
/**
 * ThicknessPerpCanvas
 * ====================
 * Lienzo del método PERPENDICULAR de grosor cortical (perfiles perpendiculares
 * al borde; test.m). Trabaja sobre la IMAGEN ORIGINAL, no sobre la máscara: el
 * método mide la intensidad.
 *
 * Tres herramientas explícitas (nada de comportamientos escondidos):
 *   rect    → arrastrar dibuja el rectángulo de trabajo;
 *   seed    → click o arrastre coloca el punto de partida, junto al borde;
 *   limits  → click o arrastre sobre las líneas amarillas recorta el tramo.
 * Devuelve coordenadas de píxel ORIGINAL (1:1).
 *
 * Dibuja: píxeles bajo el umbral (rojo), rectángulo, borde rastreado, recta
 * ajustada, perfiles coloreados por estado, límites del tramo y punto de
 * partida. Sin texto encima de la imagen (los valores van fuera del lienzo).
 */

import { markRoi } from 'components/admin/segmentacion/useGeometry';
import { useCallback, useEffect, useRef, useState } from 'react';
import ImageCanvas from 'components/admin/segmentacion/ImageCanvas';
import { colorEstado, normalizarRoi } from 'components/admin/segmentacion/perpendicularData';
import type {
  Center,
  PerpendicularResult,
  PerpendicularThresholdPreview,
  Roi,
} from 'types/segmentacion.types';

export type HerramientaPerp = 'line' | 'rect' | 'seed' | 'limits';

/** [valor, etiqueta del botón, texto emergente] */
const HERRAMIENTAS: [HerramientaPerp, string, string][] = [
  ['rect', 'Rectángulo', 'Arrastra para dibujar el rectángulo de trabajo'],
  ['seed', 'Punto de partida', 'Haz click en un punto claro pegado al borde cortical'],
  ['limits', 'Límites del tramo', 'Arrastra las líneas amarillas para recortar el tramo medido'],
];

interface Props {
  lineLabel: string;
  lineHelp: string;
  onLine: (start: Center,end: Center) => void;
  selectedIndex: number | null;
  roiId?: number;
  imageUrl: string;
  imageWidth: number;
  imageHeight: number;
  herramienta: HerramientaPerp;
  onHerramienta: (h: HerramientaPerp) => void;
  roi: Roi | null;
  seed: Center | null;
  /** Resultado del cálculo (vista previa o medición): borde, recta y perfiles. */
  resultado: PerpendicularResult | null;
  /** Límites del tramo; null = todo lo rastreado. */
  limitA: number | null;
  limitB: number | null;
  thrMask: PerpendicularThresholdPreview | null;
  verMascara: boolean;
  onRoi: (roi: Roi | null) => void;
  onSeed: (seed: Center) => void;
  /** Al soltar el puntero con la herramienta del punto de partida. */
  onSemillaSuelta?: () => void;
  onLimits: (a: number | null, b: number | null) => void;
  displayWidth?: number;
}

export default function ThicknessPerpCanvas({
  roiId, lineLabel, lineHelp, onLine, selectedIndex,
  imageUrl, imageWidth, imageHeight, herramienta, onHerramienta, roi, seed, resultado,
  limitA, limitB, thrMask, verMascara, onRoi, onSeed, onSemillaSuelta, onLimits, displayWidth = 460,
}: Props) {
  const uiText = useUiText();
  const [stroke,setStroke] = useState<Roi|null>(null);
  const [rectTemp, setRectTemp] = useState<Roi | null>(null);
  // Punto que se mantiene al centro de la vista al cambiar de herramienta o de zoom
  const [ancla, setAncla] = useState<{ x: number; y: number } | null>(null);
  const arrastre = useRef<{ x: number; y: number; limite: 'a' | 'b' } | null>(null);
  const ultimoSeed = useRef('');

  // Límites efectivos: los del usuario o el alcance completo del rastreo
  const limA = limitA ?? resultado?.traced_from ?? null;
  const limB = limitB ?? resultado?.traced_to ?? null;
  const filas = resultado?.frame === 'rows';

  // PNG de los píxeles bajo el umbral (tamaño del rectángulo) cargado como imagen
  const maskSrc = verMascara ? (thrMask?.thr_mask_png ?? null) : null;
  const [maskImg, setMaskImg] = useState<HTMLImageElement | null>(null);
  useEffect(() => {
    if (!maskSrc) { setMaskImg(null); return; }
    let vivo = true;
    const im = new Image();
    im.onload = () => { if (vivo) setMaskImg(im); };
    im.src = maskSrc;
    return () => { vivo = false; };
  }, [maskSrc]);

  const draw = useCallback((ctx: CanvasRenderingContext2D, scale: number) => {
    const linea = (ax: number, ay: number, bx: number, by: number) => {
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
    };
    const punto = (x: number, y: number, radio: number) => {
      ctx.beginPath(); ctx.arc(x, y, radio, 0, 2 * Math.PI); ctx.fill();
    };

    // ── píxeles bajo el umbral (lo que el método ve como «oscuro») ──
    if (maskImg && thrMask) {
      const r = thrMask.roi;
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(maskImg, r.x0 * scale, r.y0 * scale,
        (r.x1 - r.x0 + 1) * scale, (r.y1 - r.y0 + 1) * scale);
    }

    if (resultado) {
      const { x0, y0, x1, y1 } = resultado.roi;
      // ── tramo medido (entre los dos límites) sombreado ──
      if (limA !== null && limB !== null) {
        ctx.fillStyle = 'rgba(34,197,94,0.12)';
        if (filas) ctx.fillRect(x0 * scale, limA * scale, (x1 - x0 + 1) * scale, (limB - limA + 1) * scale);
        else ctx.fillRect(limA * scale, y0 * scale, (limB - limA + 1) * scale, (y1 - y0 + 1) * scale);
      }

      // ── borde rastreado completo (puntos tenues) ──
      ctx.fillStyle = 'rgba(255,255,255,0.45)';
      for (const [x, y] of resultado.edge_all) punto(x * scale, y * scale, Math.max(1, scale * 0.5));

      // ── recta ajustada al tramo ──
      const [f0, f1] = resultado.fit_line;
      ctx.strokeStyle = 'rgba(255,255,255,0.85)';
      ctx.lineWidth = Math.max(1, scale * 0.22);
      linea(f0[0] * scale, f0[1] * scale, f1[0] * scale, f1[1] * scale);

      // ── perfiles: guía hasta el cruce de entrada + tramo medido (entrada → salida) ──
      for (const p of resultado.profiles) {
        const color = colorEstado(p.status);
        const sx = p.start[0] * scale, sy = p.start[1] * scale;
        const ex = p.end[0] * scale, ey = p.end[1] * scale;
        if (p.entry && p.exit) {
          const nx = p.entry[0] * scale, ny = p.entry[1] * scale;
          const ox = p.exit[0] * scale, oy = p.exit[1] * scale;
          ctx.strokeStyle = color;
          ctx.globalAlpha = 0.4;
          ctx.lineWidth = Math.max(1, scale * 0.22);
          linea(sx, sy, nx, ny);
          ctx.globalAlpha = 1;
          ctx.lineWidth = Math.max(2, scale * (p.in_statistic ? 0.9 : 0.5));
          linea(nx, ny, ox, oy);
          const r = Math.max(1.5, scale * 0.6);
          ctx.fillStyle = '#ffffff'; punto(nx, ny, r);     // entrada: blanco
          ctx.fillStyle = color; punto(ox, oy, r);          // salida: color del estado
        } else {
          // sin medida: guía punteada en el color de su motivo
          ctx.setLineDash([4, 3]);
          ctx.strokeStyle = color;
          ctx.lineWidth = Math.max(1, scale * 0.3);
          linea(sx, sy, ex, ey);
          ctx.setLineDash([]);
        }
      }

      // ── borde dentro del tramo (círculos) ──
      for (const [x, y] of resultado.edge) {
        ctx.strokeStyle = '#ffffff';
        ctx.lineWidth = Math.max(1, scale * 0.22);
        ctx.beginPath(); ctx.arc(x * scale, y * scale, Math.max(2, scale * 0.8), 0, 2 * Math.PI); ctx.stroke();
      }

      // ── límites del tramo (asas amarillas) ──
      if (limA !== null && limB !== null) {
        ctx.strokeStyle = 'rgba(255,220,0,0.95)';
        ctx.lineWidth = Math.max(2, scale * 0.5);
        for (const lim of [limA, limB]) {
          if (filas) linea(Math.max(x0 - 8, 0) * scale, (lim + 0.5) * scale, Math.min(x1 + 8, imageWidth - 1) * scale, (lim + 0.5) * scale);
          else linea((lim + 0.5) * scale, Math.max(y0 - 8, 0) * scale, (lim + 0.5) * scale, Math.min(y1 + 8, imageHeight - 1) * scale);
        }
      }
    }

    // ── rectángulo de trabajo + el que se está dibujando ──
    for (const r of [roi, rectTemp]) {
      if (!r) continue;
      ctx.strokeStyle = r === rectTemp ? 'rgba(255,255,255,0.95)' : 'rgba(255,220,0,0.95)';
      ctx.lineWidth = Math.max(1, scale * 0.3);
      if (r === rectTemp) ctx.setLineDash([5, 4]);
      ctx.strokeRect(r.x0 * scale, r.y0 * scale, (r.x1 - r.x0 + 1) * scale, (r.y1 - r.y0 + 1) * scale);
      ctx.setLineDash([]);
    }

    // ── punto de partida ──
    if (seed) {
      const r = Math.max(3, scale);
      ctx.fillStyle = '#ffffff'; punto(seed.x * scale, seed.y * scale, r + Math.max(1, scale * 0.3));
      ctx.fillStyle = '#d946ef'; punto(seed.x * scale, seed.y * scale, r);
    }
    const selected = resultado?.profiles.find(p=>p.index===selectedIndex);
    if (stroke || (selected?.entry && selected.exit)) {
      const a = stroke ? [stroke.x0,stroke.y0] : selected!.entry!;
      const b = stroke ? [stroke.x1,stroke.y1] : selected!.exit!;
      ctx.strokeStyle = ctx.fillStyle = '#00e5ff';
      ctx.lineWidth = Math.max(2,scale);
      linea(a[0]*scale,a[1]*scale,b[0]*scale,b[1]*scale);
      for (const pt of [a,b]) punto(pt[0]*scale,pt[1]*scale,Math.max(3,scale));
    }
    markRoi(ctx, scale, roiId, roi && [roi.x0,roi.y0] || undefined);
  }, [stroke, selectedIndex, roiId, maskImg, thrMask, resultado, roi, rectTemp, seed, limA, limB, filas, imageWidth, imageHeight]);

  const onPixel = useCallback((x: number, y: number, kind: 'down' | 'move' | 'up') => {
    if (herramienta === 'line') {
      if (kind==='down') arrastre.current={x,y,limite:'a'};
      const start=arrastre.current;
      if (!start) return;
      if (kind==='up') {
        arrastre.current=null;
        setStroke(null);
        onLine({x:start.x,y:start.y},{x,y});
      } else setStroke({x0:start.x,y0:start.y,x1:x,y1:y});
      return;
    }
    if (herramienta === 'rect') {
      if (kind === 'down') {
        arrastre.current = { x, y, limite: 'a' };
        setRectTemp({ x0: x, y0: y, x1: x, y1: y });
      } else if (kind === 'move' && arrastre.current) {
        setRectTemp({ x0: arrastre.current.x, y0: arrastre.current.y, x1: x, y1: y });
      } else if (kind === 'up' && arrastre.current) {
        const r = normalizarRoi(arrastre.current.x, arrastre.current.y, x, y);
        arrastre.current = null;
        setRectTemp(null);
        onRoi(r);                        // null = demasiado pequeño: no cambia nada
      }
      return;
    }
    if (herramienta === 'seed') {
      if (kind === 'up') {
        ultimoSeed.current = '';            // un nuevo click en el mismo píxel vuelve a contar
        onSemillaSuelta?.();
        return;
      }
      if (!roi) return;
      const clave = `${x},${y}`;          // un pedido por píxel, no por evento del puntero
      if (clave === ultimoSeed.current) return;
      ultimoSeed.current = clave;
      onSeed({ x, y });
      return;
    }
    // limits: se arrastra (o se clicka) la línea amarilla más cercana
    if (!resultado || limA === null || limB === null) return;
    const eje = filas ? y : x;
    if (kind === 'up') { arrastre.current = null; return; }
    if (kind === 'down') {
      arrastre.current = { x, y, limite: Math.abs(eje - limA) <= Math.abs(eje - limB) ? 'a' : 'b' };
    } else if (!arrastre.current) return;
    const val = Math.min(Math.max(eje, resultado.traced_from), resultado.traced_to);
    const a = arrastre.current.limite === 'a' ? val : limA;
    const b = arrastre.current.limite === 'b' ? val : limB;
    if (a !== b) onLimits(a, b);          // un tramo de una sola línea no se mide
  }, [onLine, herramienta, roi, resultado, limA, limB, filas, onRoi, onSeed, onSemillaSuelta, onLimits]);

  // Al cambiar de herramienta la vista se centra en su zona de trabajo; con la
  // imagen ampliada, elegir un zoom vuelve a centrar ahí (sólo scrollea si hay
  // desplazamiento). Depende SÓLO de la herramienta: no se re-centra mientras
  // el resultado cambia bajo el puntero.
  useEffect(() => {
    if (herramienta === 'seed' && roi) setAncla({ x: (roi.x0 + roi.x1) / 2, y: (roi.y0 + roi.y1) / 2 });
    else if (herramienta === 'limits' && resultado && resultado.edge.length) {
      const m = resultado.edge[Math.floor(resultado.edge.length / 2)];
      setAncla({ x: m[0], y: m[1] });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [herramienta]);

  const eje = filas ? 'filas' : 'columnas';
  const caption = herramienta === 'rect'
    ? roi
      ? `Rectángulo: x ${roi.x0}–${roi.x1} · y ${roi.y0}–${roi.y1} px (${roi.x1 - roi.x0 + 1}×${roi.y1 - roi.y0 + 1}). Arrastra de nuevo para cambiarlo.`
      : 'Arrastra para dibujar el rectángulo de trabajo: debe abarcar el tramo de borde cortical a medir y parte del lado claro.'
    : herramienta === 'seed'
      ? !roi
        ? 'Dibuja primero el rectángulo.'
        : seed
          ? `Punto de partida: (${seed.x}, ${seed.y}) px. Haz click en otro punto para cambiarlo.`
          : 'Haz click en un punto CLARO pegado al borde cortical: desde ahí se rastrea el borde en ambos sentidos.'
      : !resultado
        ? 'Coloca el punto de partida para que se rastree el borde.'
        : `Tramo medido: ${eje} ${limA}–${limB} (${(limB ?? 0) - (limA ?? 0) + 1} líneas) de las ${resultado.traced_from}–${resultado.traced_to} rastreadas. Arrastra las líneas amarillas para recortar.`;

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <span className="mr-1 text-xs font-semibold uppercase tracking-wide text-gray-500">{uiText("Herramienta:")}</span>
        <button type="button" aria-pressed={herramienta==='line'} title={lineHelp}
          className={`rounded-lg border px-3 py-1.5 text-sm font-medium ${herramienta==='line'?'bg-blue-700 text-white':'text-gray-700 dark:text-white'}`}
          onClick={()=>onHerramienta('line')}>{lineLabel}</button>
        {HERRAMIENTAS.map(([h, label, hint]) => (
          <button
            key={h}
            type="button"
            title={uiText(hint)}
            onClick={() => onHerramienta(h)}
            className={[
              'rounded-lg px-3 py-1.5 text-sm font-medium transition-colors',
              herramienta === h
                ? 'bg-brand-500 text-white'
                : 'border border-gray-200 dark:border-navy-600 text-gray-600 dark:text-gray-300 hover:border-brand-400',
            ].join(' ')}
          >
            {uiText(label)}
          </button>
        ))}
      </div>
      <ImageCanvas
        imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight}
        fitWidth={displayWidth} draw={draw} onPixel={onPixel}
        centerOn={ancla} cursor="crosshair"
      />
      <p className="mt-1 text-xs text-gray-500">{herramienta==='line' ? lineHelp : uiText(caption)}</p>
    </div>
  );
}
