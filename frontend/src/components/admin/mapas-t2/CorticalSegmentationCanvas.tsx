'use client';

import { useUiText } from 'components/Language';
/**
 * CorticalSegmentationCanvas
 * ==========================
 * Canvas HTML5 para dibujar los DOS polígonos cortical (externo + interno).
 *
 * Reglas críticas (doc Etapa 4):
 * - Coordenadas SIEMPRE en píxeles enteros del espacio de imagen original.
 * - El canvas se renderiza a tamaño real (1 px imagen = 1 px canvas), salvo
 *   que el usuario active zoom — en ese caso `escala_canvas` se envía al
 *   backend para que rescale las coords antes de rasterizar.
 * - Sub-pasos guiados: primero EXTERNO (rojo), luego INTERNO (amarillo).
 * - Doble-click cierra el polígono activo y pasa al siguiente.
 */

import { GeometryContext, useGeometry, markRoi } from 'components/admin/segmentacion/useGeometry';
import { useEffect, useRef, useState } from 'react';
import { MdCheck, MdRefresh, MdUndo } from 'react-icons/md';

import type { Vertex } from 'types/mapasT2.types';

interface Props {
  scope?: GeometryContext;
  imageUrl: string;             // URL nginx al PNG de referencia (alineado)
  imageWidth: number;
  imageHeight: number;
  onSubmit: (payload: {
    polygon_external: Vertex[];
    polygon_internal: Vertex[];
    escala_canvas: number;
  }) => void;
  /** Zoom inicial (default 1×). El modo "Mapa T2" arranca en 3× para ver mejor. */
  initialZoom?: number;
}

type Step = 'external' | 'internal' | 'ready';

const ZOOM_LEVELS = [1, 2, 3, 4, 6, 8];

export default function CorticalSegmentationCanvas({
  scope,
  imageUrl,
  imageWidth,
  imageHeight,
  onSubmit,
  initialZoom = ZOOM_LEVELS[0],
}: Props) {
  const uiText = useUiText();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);

  const [step, setStep] = useState<Step>('external');
  const [zoom, setZoom] = useState(
    ZOOM_LEVELS.includes(initialZoom) ? initialZoom : ZOOM_LEVELS[0],
  );

  const [external, setExternal] = useState<Vertex[]>([]);
  const [internal, setInternal] = useState<Vertex[]>([]);
  const [loaded, setLoaded] = useState(0);
  const library = useGeometry(scope, 'ANILLO', {points: dedup(external), inner: dedup(internal)}, v => {
    setExternal(v.points as Vertex[]);
    setInternal((v.inner || []) as Vertex[]);
    setStep(v.points.length ? 'ready' : 'external');
  });

  // ── Cargar imagen una vez ──────────────────────────────────────────────────

  useEffect(() => {
    const img = new Image();
    img.src = imageUrl;
    img.onload = () => {
      imgRef.current = img;
      setLoaded(n => n+1);
    };
    return () => { img.onload = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [imageUrl]);

  // ── Redraw on state change ─────────────────────────────────────────────────

  useEffect(() => {
    redraw();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [external, internal, step, zoom, library.selected, loaded]);

  function redraw() {
    const canvas = canvasRef.current;
    const img = imgRef.current;
    if (!canvas || !img) return;

    canvas.width = imageWidth * zoom;
    canvas.height = imageHeight * zoom;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);

    drawPolygon(ctx, external, '#ef4444', true /*closedIfStepDone*/, step !== 'external');
    markRoi(ctx, zoom, library.selected, external[0]);
    drawPolygon(ctx, internal, '#facc15', true, step === 'ready');

    // Sombreado azul translúcido en la región anular cuando ambos están cerrados
    if (step === 'ready' && external.length >= 3 && internal.length >= 3) {
      ctx.save();
      ctx.fillStyle = 'rgba(56, 189, 248, 0.25)';
      // Path externo
      ctx.beginPath();
      external.forEach((p, i) => {
        const x = p[0] * zoom; const y = p[1] * zoom;
        i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
      });
      ctx.closePath();
      // Path interno como agujero (regla evenodd)
      internal.forEach((p, i) => {
        const x = p[0] * zoom; const y = p[1] * zoom;
        i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
      });
      ctx.closePath();
      ctx.fill('evenodd');
      ctx.restore();
    }
  }

  function drawPolygon(
    ctx: CanvasRenderingContext2D,
    pts: Vertex[],
    color: string,
    closeable: boolean,
    closed: boolean,
  ) {
    if (pts.length === 0) return;
    ctx.lineWidth = Math.max(1, zoom);
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.beginPath();
    pts.forEach((p, i) => {
      const x = p[0] * zoom; const y = p[1] * zoom;
      i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    if (closeable && closed) ctx.closePath();
    ctx.stroke();
    // Vértices
    pts.forEach((p) => {
      ctx.beginPath();
      ctx.arc(p[0] * zoom, p[1] * zoom, Math.max(2, zoom), 0, 2 * Math.PI);
      ctx.fill();
    });
  }

  // ── Event handlers ─────────────────────────────────────────────────────────

  function handleClick(e: React.MouseEvent<HTMLCanvasElement>) {
    if (step === 'ready') return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    // Coords del DOM → canvas (que ya tiene zoom integrado) → píxel original
    const cx = ((e.clientX - rect.left) / rect.width) * canvas.width;
    const cy = ((e.clientY - rect.top) / rect.height) * canvas.height;
    const px = Math.round(cx / zoom);
    const py = Math.round(cy / zoom);
    if (px < 0 || py < 0 || px >= imageWidth || py >= imageHeight) return;

    // Dedup consecutivo: el navegador dispara 2 `click` antes de `dblclick` —
    // ignorar si el nuevo vértice coincide con el último ya agregado.
    const addIfNotDup = (arr: Vertex[]): Vertex[] => {
      const last = arr[arr.length - 1];
      if (last && last[0] === px && last[1] === py) return arr;
      return [...arr, [px, py]];
    };

    if (step === 'external') setExternal(addIfNotDup);
    else setInternal(addIfNotDup);
  }

  // Sanity dedup: remueve cualquier par de vértices consecutivos idénticos
  // (defensa en profundidad contra clicks duplicados).
  function dedup(arr: Vertex[]): Vertex[] {
    return arr.filter((v, i) => i === 0 || !(arr[i - 1][0] === v[0] && arr[i - 1][1] === v[1]));
  }

  function handleDoubleClick() {
    if (step === 'external' && external.length >= 3) {
      setExternal((a) => dedup(a));
      setStep('internal');
    } else if (step === 'internal' && internal.length >= 3) {
      setInternal((a) => dedup(a));
      setStep('ready');
    }
  }

  function undoLast() {
    if (step === 'external' && external.length) setExternal((a) => a.slice(0, -1));
    else if (step === 'internal' && internal.length) setInternal((a) => a.slice(0, -1));
  }

  function reset() {
    setExternal([]);
    setInternal([]);
    setStep('external');
  }

  async function confirm() {
    // Dedup final antes de enviar — el backend rechaza vértices consecutivos
    // duplicados con error 400.
    if (!(await library.save())) return;
    onSubmit({
      polygon_external: dedup(external),
      polygon_internal: dedup(internal),
      escala_canvas: 1.0,   // siempre enviamos coords ya en espacio original
    });
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  const subStep =
    step === 'external'
      ? `Paso 3.1 — Dibuja el contorno EXTERNO del hueso cortical (click = vértice, doble-click = cerrar)`
      : step === 'internal'
        ? `Paso 3.2 — Dibuja el contorno INTERNO (frontera con la médula)`
        : `Polígonos listos. Verifica el preview y confirma.`;

  return (
    <div className="space-y-3">
      {library.controls}
      <div className="rounded-md border border-brand-100 bg-brand-50 px-3 py-2 text-sm text-brand-700 dark:bg-brand-900/30 dark:text-brand-300 dark:border-brand-700">
        {subStep}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <label className="text-xs text-gray-600 dark:text-gray-300">Zoom:</label>
        {ZOOM_LEVELS.map((z) => (
          <button
            key={z}
            onClick={() => setZoom(z)}
            className={`px-2 py-1 text-xs rounded border ${
              z === zoom
                ? 'bg-brand-500 text-white border-brand-500'
                : 'bg-white text-gray-700 border-gray-200 dark:bg-navy-800 dark:text-gray-300 dark:border-navy-600'
            }`}
          >
            {z}×
          </button>
        ))}
        <span className="mx-2 h-5 w-px bg-gray-200 dark:bg-navy-600" />
        <button
          onClick={undoLast}
          className="inline-flex items-center gap-1 rounded border border-gray-200 bg-white px-2 py-1 text-xs text-gray-700 hover:bg-gray-50 dark:bg-navy-800 dark:text-gray-300 dark:border-navy-600"
        >
          <MdUndo /> {uiText("Deshacer")}
        </button>
        <button
          onClick={reset}
          className="inline-flex items-center gap-1 rounded border border-gray-200 bg-white px-2 py-1 text-xs text-gray-700 hover:bg-gray-50 dark:bg-navy-800 dark:text-gray-300 dark:border-navy-600"
        >
          <MdRefresh /> {uiText("Reiniciar")}
        </button>
        {step === 'ready' && (
          <button
            onClick={confirm}
            className="ml-auto inline-flex items-center gap-1 rounded bg-brand-500 px-3 py-1.5 text-xs font-semibold text-white hover:bg-brand-600"
          >
            <MdCheck /> {uiText("Confirmar polígonos")}
          </button>
        )}
      </div>

      <div className="overflow-auto rounded border border-gray-200 dark:border-navy-600 max-h-[70vh]">
        <canvas
          ref={canvasRef}
          onClick={handleClick}
          onDoubleClick={handleDoubleClick}
          style={{ cursor: step === 'ready' ? 'default' : 'crosshair' }}
        />
      </div>

      <p className="text-xs text-gray-500 dark:text-gray-400">
        {uiText("Polígono externo:")} {external.length} {uiText("vértices · Polígono interno:")} {internal.length} {uiText("vértices")}
      </p>
    </div>
  );
}
