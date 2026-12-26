'use client';
import { useUiText } from 'components/Language';
import {confirmRoiDelete} from '../confirmRoiDelete';

import { useEffect, useRef, useState } from 'react';

export type GeometryContext = {
  date: string; folder: string; algorithm: string; aligned: boolean; width: number; height: number;
};
type Purpose = 'ANILLO' | 'BUSQUEDA' | 'RECTANGULO' | 'CRUZ' | 'TRAMO';
type Shape = { points: number[][]; inner?: number[][]; angle?: number };
type Drawing = { id: number; revision: number; label: string; algorithm: string; roi: Shape };
const names = { ANILLO: 'Anillo cortical', BUSQUEDA: 'Búsqueda', RECTANGULO: 'Rectángulo', CRUZ: 'Cruz', TRAMO: 'Tramo' };
export const vertices = (points: number[][] = []) => points.map(([x,y]) => ({x,y}));
export const pairs = (points: {x:number;y:number}[]) => points.map(({x,y}) => [x,y]);

async function post(path: string, body: unknown) {
  const response = await fetch('/api/tricomponent/api/v1/roi-library/' + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail;
    throw new Error(typeof detail === 'string' ? detail : 'No se pudo procesar la ROI. Comprueba los puntos y vuelve a intentarlo.');
  }
  return response.json();
}

export function useGeometry(context: GeometryContext | undefined, purpose: Purpose, shape: Shape,
                            apply: (value: Shape) => void, restore = true) {
  const uiText = useUiText();
  const { algorithm = '', ...coords } = context || {};
  const space = { ...coords, purpose };
  const key = context ? 'geometry:' + JSON.stringify([space, algorithm]) : '';
  const [rows, setRows] = useState<Drawing[]>([]);
  const [selected, setSelected] = useState<number>();
  const [shared, setShared] = useState(true);
  const [auto, setAuto] = useState(true);
  const [label, setLabel] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const epoch = useRef(0);
  const latest = useRef(shape);
  latest.current = shape;
  const current = rows.find(r => r.id === selected);
  const list = () => post('list?algorithm=' + encodeURIComponent(algorithm), space) as Promise<Drawing[]>;
  function choose(row?: Drawing, draw = true) {
    setSelected(row?.id);
    setLabel(row?.label || '');
    setShared(!row?.algorithm);
    if (draw) apply(row?.roi || { points: [] });
    try {
      if (row) localStorage.setItem(key, String(row.id));
      else localStorage.removeItem(key);
    } catch { /* Selection is optional, the drawing lives on the server. */ }
  }

  useEffect(() => {
    const token = ++epoch.current;
    setRows([]); setSelected(undefined); setShared(true); setLabel(''); setError('');
    if (restore) apply({points: []});
    if (!key) return;
    setBusy(true);
    list().then(items => {
      if (epoch.current !== token) return;
      setRows(items);
      let previous: string | null = null;
      try { previous = localStorage.getItem(key); } catch { /* Private mode */ }
      const row = items.find(r => String(r.id) === previous);
      if (restore && row && !latest.current.points.length) choose(row);
    }).catch(e => { if (epoch.current === token) setError(e.message); })
      .finally(() => { if (epoch.current === token) setBusy(false); });
    return () => { ++epoch.current; };
    // The serialized key contains every field that defines the coordinate space.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  async function change(action: 'save' | 'update' | 'delete') {
    if (!key || busy) return false;
    if (action === 'save' && current && current.label === label.trim() && shared === !current.algorithm &&
        current.roi.angle === (shape.angle || 0) &&
        JSON.stringify(current.roi.points) === JSON.stringify(shape.points) &&
        JSON.stringify(current.roi.inner) === JSON.stringify(shape.inner || [])) return true;
    const token = epoch.current;
    setBusy(true); setError('');
    try {
      let id: number | undefined;
      if (action === 'delete' && current) {
        await post(current.id + '/delete?algorithm=' + encodeURIComponent(current.algorithm) + '&revision=' + current.revision, space);
      } else {
        const item = { space, label: label.trim() || names[purpose], algorithm: shared ? '' : algorithm,
          roi: { tipo: 'geometria', nombre: purpose, points: shape.points, inner: shape.inner || [], angle: shape.angle || 0 } };
        [id] = action === 'update' && current
          ? await post(current.id + '/update?revision=' + current.revision, item)
          : await post('save', [item]);
      }
      const items = await list();
      if (epoch.current !== token) return false;
      setRows(items);
      choose(items.find(r => r.id === id), !id);
      return true;
    } catch (e) {
      if (epoch.current === token) setError((e as Error).message);
      return false;
    } finally {
      if (epoch.current === token) setBusy(false);
    }
  }

  const controls = context && <fieldset disabled={busy} className="rounded border p-2 text-sm space-y-2">
    <legend className="px-1 font-semibold">{names[purpose]} {uiText("· ROI guardadas")}</legend>
    <div className="flex flex-wrap gap-3">
      {rows.map(r => <label key={r.id}><input type="radio" checked={r.id === selected}
        onChange={() => choose(r)} /> #{r.id} {r.label} ({r.algorithm || uiText('compartida')})</label>)}
      <button type="button" className="underline" onClick={() => choose()}>{uiText("Nueva")}</button>
    </div>
    <div className="flex flex-wrap items-center gap-3">
      <input className="border rounded p-1" placeholder={names[purpose]} aria-label={uiText("Etiqueta ROI")} maxLength={80}
        value={label} onChange={e => setLabel(e.target.value)} />
      {algorithm !== 'dicom' && <label><input type="checkbox" checked={shared}
        onChange={e => setShared(e.target.checked)} /> {uiText("Compartir entre reconstrucciones")}</label>}
      <label><input type="checkbox" checked={auto} onChange={e => setAuto(e.target.checked)} /> {uiText("Guardar al ejecutar")}</label>
      <button type="button" disabled={!shape.points.length} className="underline disabled:opacity-40"
        onClick={() => change('save')}>{current ? uiText("Guardar copia") : uiText("Guardar")}</button>
      {current && <>
        <button type="button" className="underline" onClick={() => choose(current)}>{uiText("Restaurar")}</button>
        <button type="button" className="underline disabled:opacity-40" disabled={shared !== !current.algorithm || !shape.points.length}
          onClick={() => change('update')}>{uiText("Actualizar #")}{current.id}</button>
        <button type="button" className="text-red-600" onClick={async () => {
          if (await confirmRoiDelete(current)) void change('delete');
        }}>{uiText("Eliminar")}</button>
      </>}
    </div>
    {busy && <p>{uiText("Sincronizando ROI…")}</p>}
    {error && <p role="alert" className="text-red-600">{uiText(error)}</p>}
  </fieldset>;
  return { controls, selected, save: async () => !key || !auto || change('save') };
}

export function markRoi(ctx: CanvasRenderingContext2D, scale: number, id?: number, point?: number[]) {
  if (!id || !point) return;
  ctx.save();
  ctx.font = 'bold 14px sans-serif';
  ctx.lineWidth = 3;
  ctx.strokeStyle = '#000';
  ctx.fillStyle = '#fff';
  const x = Math.max(0, Math.min(point[0]*scale, ctx.canvas.width-60));
  const y = Math.max(16, point[1]*scale-5);
  ctx.strokeText('#'+id, x,y);
  ctx.fillText('#'+id, x,y);
  ctx.restore();
}
