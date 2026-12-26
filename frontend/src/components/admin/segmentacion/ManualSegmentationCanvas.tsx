'use client';

import { useUiText } from 'components/Language';
/**
 * ManualSegmentationCanvas
 * ========================
 * Lienzo de segmentación MANUAL: dibuja el contorno EXTERNO del hueso cortical y
 * el INTERNO (frontera con la médula), reutilizando el visor `ImageCanvas` (zoom
 * nítido, estilo mapas-t2). Adaptado de
 * `components/admin/mapas-t2/CorticalSegmentationCanvas` pero sobre `ImageCanvas`
 * en lugar de su <canvas> propio — las coordenadas se mantienen 1:1 en píxel
 * original (sin CSS-scale que las falsee), por lo que `escala_canvas = 1.0`.
 *
 * Sub-pasos guiados:
 *   external → internal → ready
 * Click = añade vértice al polígono activo. Botones para cerrar cada contorno.
 */

import { GeometryContext, useGeometry, markRoi, vertices, pairs } from 'components/admin/segmentacion/useGeometry';
import { useCallback, useState } from 'react';
import { MdCheck, MdRefresh, MdUndo } from 'react-icons/md';

import ImageCanvas from 'components/admin/segmentacion/ImageCanvas';
import type { Vertex } from 'components/admin/segmentacion/RoiPolygonCanvas';

type SubStep = 'external' | 'internal' | 'ready';

interface Props {
  scope?: GeometryContext;
  imageUrl: string;
  imageWidth: number;
  imageHeight: number;
  /** Polígonos en píxel original [[x,y],...] + escala (1.0). */
  onSubmit: (payload: {
    polygon_external: number[][];
    polygon_internal: number[][];
    escala_canvas: number;
  }) => void;
  busy?: boolean;
}

const EXT_COLOR = 'rgb(239,68,68)';     // rojo — externo
const INT_COLOR = 'rgb(250,204,21)';    // amarillo — interno

export default function ManualSegmentationCanvas({
  scope,
  imageUrl, imageWidth, imageHeight, onSubmit, busy = false,
}: Props) {
  const uiText = useUiText();
  const [substep, setSubstep] = useState<SubStep>('external');
  const [external, setExternal] = useState<Vertex[]>([]);
  const [internal, setInternal] = useState<Vertex[]>([]);
  const library = useGeometry(scope, 'ANILLO', {points: pairs(external), inner: pairs(internal)}, v => {
    setExternal(vertices(v.points));
    setInternal(vertices(v.inner));
    setSubstep(v.points.length ? 'ready' : 'external');
  });

  const drawPoly = (
    ctx: CanvasRenderingContext2D, pts: Vertex[], scale: number,
    color: string, closed: boolean,
  ) => {
    if (pts.length === 0) return;
    ctx.lineWidth = Math.max(1, scale * 0.5);
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.beginPath();
    pts.forEach((v, i) => {
      const x = v.x * scale, y = v.y * scale;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    if (closed) ctx.closePath();
    ctx.stroke();
    pts.forEach((v) => {
      ctx.beginPath();
      ctx.arc(v.x * scale, v.y * scale, Math.max(2.5, scale * 0.7), 0, 2 * Math.PI);
      ctx.fill();
    });
  };

  const draw = useCallback((ctx: CanvasRenderingContext2D, scale: number) => {
    drawPoly(ctx, external, scale, EXT_COLOR, substep !== 'external');
    drawPoly(ctx, internal, scale, INT_COLOR, substep === 'ready');
    // Sombreado del anillo cuando ambos están cerrados (regla evenodd)
    if (substep === 'ready' && external.length >= 3 && internal.length >= 3) {
      ctx.save();
      ctx.fillStyle = 'rgba(56,189,248,0.25)';
      ctx.beginPath();
      external.forEach((v, i) => { const x = v.x * scale, y = v.y * scale; i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y); });
      ctx.closePath();
      internal.forEach((v, i) => { const x = v.x * scale, y = v.y * scale; i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y); });
      ctx.closePath();
      ctx.fill('evenodd');
      ctx.restore();
    }
    markRoi(ctx, scale, library.selected, external[0] && [external[0].x,external[0].y]);
  }, [external, internal, substep, library.selected]);

  const onPixel = useCallback((x: number, y: number, kind: 'down' | 'move' | 'up') => {
    if (kind !== 'down' || substep === 'ready') return;
    const add = (arr: Vertex[]): Vertex[] => {
      const last = arr[arr.length - 1];
      if (last && last.x === x && last.y === y) return arr;   // dedup consecutivo
      return [...arr, { x, y }];
    };
    if (substep === 'external') setExternal(add);
    else setInternal(add);
  }, [substep]);

  const undo = () => {
    if (substep === 'external') setExternal((a) => a.slice(0, -1));
    else if (substep === 'internal') setInternal((a) => a.slice(0, -1));
  };
  const reset = () => { setExternal([]); setInternal([]); setSubstep('external'); };

  // Doble-click = cerrar el contorno activo y pasar al siguiente sub-paso. El
  // navegador dispara un 'pointerdown' justo antes; el dedup evita un vértice
  // espurio, y aquí avanzamos si ya hay ≥3 vértices.
  const closeActive = useCallback(() => {
    if (substep === 'external' && external.length >= 3) setSubstep('internal');
    else if (substep === 'internal' && internal.length >= 3) setSubstep('ready');
  }, [substep, external.length, internal.length]);

  const toPairs = (arr: Vertex[]): number[][] => arr.map((v) => [v.x, v.y]);

  const confirm = async () => {
    if (external.length < 3 || internal.length < 3) return;
    if (!(await library.save())) return;
    onSubmit({
      polygon_external: toPairs(external),
      polygon_internal: toPairs(internal),
      escala_canvas: 1.0,
    });
  };

  const hint =
    substep === 'external'
      ? 'Dibuja el contorno EXTERNO del hueso cortical (click = vértice · doble-click = cerrar).'
      : substep === 'internal'
        ? 'Dibuja el contorno INTERNO (frontera con la médula · doble-click = cerrar).'
        : 'Polígonos listos. Revisa el anillo sombreado y confirma.';

  return (
    <div className="space-y-3">
      {library.controls}
      <div className="rounded-md border border-brand-100 bg-brand-50 px-3 py-2 text-sm text-brand-700 dark:border-brand-700 dark:bg-brand-900/30 dark:text-brand-300">
        {uiText(hint)}
      </div>

      <ImageCanvas
        imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight}
        fitWidth={500} draw={draw} onPixel={onPixel} onDoubleClick={closeActive}
        redrawKey={`${external.length}-${internal.length}-${substep}`}
        cursor={substep === 'ready' ? 'default' : 'crosshair'}
      />

      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="text-gray-500">
          {uiText("Externo:")} <b style={{ color: EXT_COLOR }}>{external.length}</b> {uiText("· Interno:")}{' '}
          <b style={{ color: '#b59500' }}>{internal.length}</b> {uiText("vértices")}
        </span>
        <button type="button" onClick={undo} disabled={substep === 'ready'}
          className="inline-flex items-center gap-1 rounded border border-gray-300 px-2 py-1 hover:bg-gray-50 disabled:opacity-40 dark:border-navy-600">
          <MdUndo /> {uiText("Deshacer")}
        </button>
        <button type="button" onClick={reset}
          className="inline-flex items-center gap-1 rounded border border-gray-300 px-2 py-1 hover:bg-gray-50 dark:border-navy-600">
          <MdRefresh /> {uiText("Reiniciar")}
        </button>

        {substep === 'external' && (
          <button type="button" onClick={() => setSubstep('internal')} disabled={external.length < 3}
            className="ml-auto rounded bg-brand-500 px-3 py-1.5 font-semibold text-white hover:bg-brand-600 disabled:opacity-40">
            {uiText("Cerrar externo → interno")}
          </button>
        )}
        {substep === 'internal' && (
          <button type="button" onClick={() => setSubstep('ready')} disabled={internal.length < 3}
            className="ml-auto rounded bg-brand-500 px-3 py-1.5 font-semibold text-white hover:bg-brand-600 disabled:opacity-40">
            {uiText("Cerrar interno → revisar")}
          </button>
        )}
        {substep === 'ready' && (
          <button type="button" onClick={confirm} disabled={busy}
            className="ml-auto inline-flex items-center gap-1 rounded bg-green-600 px-3 py-1.5 font-semibold text-white hover:bg-green-700 disabled:opacity-40">
            <MdCheck /> {busy ? uiText("Creando máscara…") : uiText("Crear máscara")}
          </button>
        )}
      </div>
    </div>
  );
}
