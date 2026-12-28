'use client';

import { useUiText } from 'components/Language';
import { useBandRegions } from './useBandRegions';
import { useRef, useState } from 'react';
import { TricomponentService } from 'services/tricomponent.service';

import ThicknessBandCanvas from 'components/admin/segmentacion/ThicknessBandCanvas';
import type { Center } from 'types/segmentacion.types';
import type { ROICircle, ROIPolygon, ROISubmitPayload } from 'types/tricomponent.types';

/** Aviso (no bloqueo) para grupos con muy pocos píxeles. */
const MIN_PX_GRUPO = 10;
/** El lote admite 20 secciones — mismo tope del multi-ROI clásico. */
const MAX_SECCIONES = 20;

interface GrupoLinea {
  etiqueta: string;
  n_px: number;
  position_px?: number;
  roi?: number;
  pixels: [number, number][];
}

interface Props {
  imageUrl: string;
  imageWidth: number;
  imageHeight: number;
  labels?: string[];
  sites?: string[];
  roisTejido: Array<ROICircle | ROIPolygon>;
  /** Tipo de tejido del análisis (viaja intacto al payload). */
  tipoTejido: ROISubmitPayload['tipo_tejido'];
  refFilename: string;
  onConfirm: (payload: ROISubmitPayload) => void;
  onCancelar: () => void;
}

/** Point-in-polygon por ray casting (par-impar). */
function pointInPoligono(x: number, y: number, pts: number[][]): boolean {
  let inside = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const xi = pts[i][0], yi = pts[i][1];
    const xj = pts[j][0], yj = pts[j][1];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) {
      inside = !inside;
    }
  }
  return inside;
}

/**
 * Extrae los píxeles de las líneas interpoladas entre los extremos, tomando
 * sólo los que caen dentro de la ROI del TEJIDO. Cada tramo CONTIGUO dentro
 * de la ROI es un segmento propio (una línea puede cruzar dos corticales).
 */
function extraerLineas(
  rois: Array<ROICircle | ROIPolygon>,
  w: number, h: number,
  start: Center, end: Center,
  rotationDeg: number,
  nLineas: number,
  k: number,
): { grupos: GrupoLinea[]; validas: number; descartadas: number; avisos: string[] } {
  // Máscara = UNIÓN de las ROIs del TEJIDO dibujadas (círculo o polígono).
  const dentro = (x: number, y: number) => rois.some(roi =>
    roi.tipo === 'circulo'
      ? (x - roi.cx) ** 2 + (y - roi.cy) ** 2 <= roi.r * roi.r
      : pointInPoligono(x, y, roi.points),
  );

  const axisLen = Math.hypot(end.x - start.x, end.y - start.y);
  const theta = (rotationDeg * Math.PI) / 180;
  // Dirección de las líneas = brazo 'up' rotado (mismo criterio del tramo).
  const dx = Math.sin(theta), dy = -Math.cos(theta);
  const L = Math.ceil(Math.hypot(w, h));

  // segmentos[puesto de línea][índice de tramo] = píxeles del tramo
  const segmentos: Array<Array<[number, number][]>> = [];
  let validas = 0, descartadas = 0;

  for (let i = 0; i < nLineas; i++) {
    const t = nLineas === 1 ? 0 : i / (nLineas - 1);
    const cx = Math.round(start.x + (end.x - start.x) * t);
    const cy = Math.round(start.y + (end.y - start.y) * t);

    const tramos: Array<[number, number][]> = [];
    let actual: [number, number][] = [];
    let ultimo: [number, number] | null = null;
    for (let s = -L; s <= L; s++) {
      const px = Math.round(cx + dx * s);
      const py = Math.round(cy + dy * s);
      if (px < 0 || py < 0 || px >= w || py >= h) continue;
      if (ultimo && ultimo[0] === px && ultimo[1] === py) continue; // dedup redondeo
      ultimo = [px, py];
      if (dentro(px, py)) {
        actual.push([px, py]);
      } else if (actual.length > 0) {
        tramos.push(actual); actual = [];
      }
    }
    if (actual.length > 0) tramos.push(actual);

    if (tramos.length === 0) {
      descartadas++;
      segmentos.push([]);
    } else {
      validas++;
      segmentos.push(tramos);
    }
  }

  // Grupos: k LÍNEAS contiguas × índice de tramo — nunca se mezclan tramos
  // de zonas distintas de la ROI en una misma sección.
  const grupos: GrupoLinea[] = [];
  const avisos: string[] = [];
  const letras = ['A', 'B', 'C', 'D'];
  for (let i = 0; i < nLineas; i += k) {
    const bloque: number[] = [];
    for (let j = i; j < Math.min(i + k, nLineas); j++) {
      if (segmentos[j].length > 0) bloque.push(j);
    }
    if (bloque.length === 0) continue;
    const maxTramos = Math.max(...bloque.map(j => segmentos[j].length));
    for (let s = 0; s < maxTramos; s++) {
      const pixels: [number, number][] = [];
      for (const j of bloque) {
        const tramo = segmentos[j][s];
        if (tramo) pixels.push(...tramo);
      }
      if (pixels.length === 0) continue;
      const first = bloque[0], last = bloque[bloque.length - 1];
      const etiqueta = bloque.length === 1
        ? `L${first + 1}·${letras[s] ?? s}`
        : `L${first + 1}–L${last + 1}·${letras[s] ?? s}`;
      const position_px = nLineas === 1 ? 0 : axisLen * (first / (nLineas - 1));
      grupos.push({ etiqueta, n_px: pixels.length, position_px, pixels });
      if (pixels.length < MIN_PX_GRUPO) {
        avisos.push(`${etiqueta}: ${pixels.length} px (< ${MIN_PX_GRUPO}) — agrupe más líneas`);
      }
    }
  }
  if (grupos.length > MAX_SECCIONES) {
    avisos.push(`${grupos.length} secciones: el lote admite máx ${MAX_SECCIONES} — suba k o baje N.`);
  }
  if (validas === 0) {
    avisos.push('Ninguna línea cayó dentro de la ROI del TEJIDO: revise los extremos y la rotación.');
  }
  return { grupos, validas, descartadas, avisos };
}

type Preview = {grupos:GrupoLinea[]; avisos:string[]; total?:number};

function overlay(groups:GrupoLinea[], image:string) {
  const xs=groups.flatMap(g=>g.pixels.map(p=>p[0]));
  const ys=groups.flatMap(g=>g.pixels.map(p=>p[1]));
  if (!xs.length) return null;
  const bounds=(values:number[])=>values.reduce(([lo,hi],v)=>[Math.min(lo,v),Math.max(hi,v)],[Infinity,-Infinity]);
  const [left,right]=bounds(xs),[top,bottom]=bounds(ys);
  return {box:[left-4,top-4,right-left+9,bottom-top+9].join(' '),image};
}

const color=(i:number)=>'hsl('+((i*137.5+164)%360)+' 85% 56%)';

export default function LineasRoiPanel({
  imageUrl,imageWidth,imageHeight,roisTejido,tipoTejido,refFilename,onConfirm,onCancelar,labels,sites,
}:Props) {
  const uiText = useUiText();
  const [start,setStart]=useState<Center|null>(null);
  const [end,setEnd]=useState<Center|null>(null);
  const [angle,setAngle]=useState(0);
  const [legacy,setLegacy]=useState(false);
  const [count,setCount]=useState('4');
  const [k,setK]=useState(1);
  const [preview,setPreview]=useState<Preview|null>(null);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const version=useRef(0);
  const reset=()=>{version.current++;setPreview(null);setBusy(false);setError('');};
  const regions=useBandRegions(roisTejido,labels,imageWidth,imageHeight,reset);
  const {selected}=regions;
  const drafts=useRef<Record<number,{start:Center|null;end:Center|null;angle:number;count:string;k:number;legacy:boolean}>>({});
  function switchROI(index:number){
    if(selected.length) drafts.current[selected[0].index]={start,end,angle,count,k,legacy};
    const d=drafts.current[index];
    regions.toggle(index);
    setStart(d?.start??null);
    setEnd(d?.end??null);
    setAngle(d?.angle??0);
    setCount(d?.count??'4');
    setK(d?.k??1);
    setLegacy(d?.legacy??false);
  }
  const n=Number(count);
  const valid=Number.isInteger(n)&&n>=1&&n<=200;
  const groups=preview?.grupos??[];
  const crop=overlay(groups,imageUrl);
  const geometry={start:[start?.x,start?.y],end:[end?.x,end?.y],angle,count:n};
  async function calculate(){
    if(!start||!end||selected.length!==1||regions.editing)return;
    const rois=selected.map(row=>row.shape);
    reset();
    const ticket=version.current;
    if(legacy){
      const auto=Math.min(200,Math.max(2,Math.floor(Math.hypot(start.x-end.x,start.y-end.y)/3)+1));
      setPreview(extraerLineas(rois,imageWidth,imageHeight,start,end,angle,n||auto,k));
      return;
    }
    setBusy(true);
    try{
      const result=await TricomponentService.previewBands({...geometry,width:imageWidth,height:imageHeight,rois});
      if(ticket!==version.current)return;
      const avisos=result.avisos.map(warning=>{
        const match=/^ROI (\d+) fuera del tramo\.$/.exec(warning);
        if(match) return selected[Number(match[1])-1].label+' '+uiText('fuera del tramo.');
        return warning;
      });
      setPreview({...result,avisos,grupos:result.grupos.map(g=>({
        ...g,roi:selected[g.roi].index,
        etiqueta:selected[g.roi].label+' · F'+g.band+' · '+g.component,
      }))});
    }catch(e){if(ticket===version.current)setError(e instanceof Error?e.message:'Error de selección');}
    finally{if(ticket===version.current)setBusy(false);}
  }
  function confirm(){
    if(selected.length!==1||regions.editing||!groups.length||busy)return;
    onConfirm({tipo_tejido:tipoTejido,rois:[],imagen_referencia:refFilename,escala_canvas:1,
      rois_tejido:groups.map(g=>({tipo:'pixeles',nombre:'TEJIDO',pixels:g.pixels,
        origen:legacy?'lineas_segmentacion':'franjas_t2',
        tramo_ref:legacy?undefined:JSON.stringify({...geometry,roi:g.roi,label:g.etiqueta,edited:regions.rows[g.roi!].modified})})),
      etiquetas_tejido:groups.map(g=>g.etiqueta),
      sitios_tejido:legacy?undefined:groups.map(g=>sites?.[g.roi!]??'')});
  }
  return <div className="space-y-4 text-sm">
    <p>{uiText("Marca los dos límites del tramo. Ajusta la rotación para orientar el barrido. Cada zona conectada de una franja se ajusta por separado dentro de su ROI.")}</p>
    <div className="flex flex-wrap gap-5">
      <ThicknessBandCanvas imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight}
        drawRegions={regions.draw} editRegion={regions.editing?regions.editPixel:undefined}
        start={start} end={end} rotationDeg={angle} displayWidth={440}
        bands={!legacy&&valid?n:undefined} onChange={(a,b)=>{reset();setStart(a);setEnd(b);}}/>
      <div className="flex w-full max-w-sm flex-col gap-3">
        <section className="space-y-2 rounded-xl border border-gray-200 p-3 dark:border-navy-600">
          <div className="flex items-center justify-between gap-3">
            <strong>{uiText('ROI del tramo')}</strong>
            <span className="tabular-nums">{selected.length} / {regions.rows.length}</span>
          </div>
          {regions.editing ? <>
            <strong className="block break-words">{regions.rows[regions.editing.index].label}</strong>
            <p>{uiText('Editar solo para este barrido')}</p>
            <div className="flex gap-2">
              <button type="button" aria-pressed={!regions.reshape} onClick={()=>regions.setReshape(false)}
                className="rounded border px-2 py-1 aria-pressed:bg-brand-500 aria-pressed:text-white">{uiText('Mover')}</button>
              <button type="button" aria-pressed={regions.reshape} onClick={()=>regions.setReshape(true)}
                className="rounded border px-2 py-1 aria-pressed:bg-brand-500 aria-pressed:text-white">
                {regions.editing.shape.tipo==='circulo'?uiText('Ajustar radio'):uiText('Ajustar vértices')}
              </button>
            </div>
            <p className="text-xs">{!regions.reshape?uiText('Arrastra en la imagen para mover la ROI.'):
              regions.editing.shape.tipo==='circulo'?uiText('Arrastra el borde para cambiar el radio.'):uiText('Arrastra el vértice más cercano.')}</p>
            <div className="flex gap-3">
              <button type="button" className="rounded bg-brand-500 px-3 py-2 text-white" onClick={()=>regions.finish(true)}>{uiText('Aplicar al tramo')}</button>
              <button type="button" onClick={()=>regions.finish(false)}>{uiText('Cancelar')}</button>
            </div>
          </> : <>
            <div className="max-h-52 space-y-1 overflow-y-auto">
              {regions.rows.map(row=><div key={row.index} className={'flex items-center gap-2 rounded border px-2 py-1.5 '+(row.active?'border-brand-500':'border-transparent')}>
                <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                  <input type="radio" name="sweep-roi" checked={row.active} onChange={()=>switchROI(row.index)}/>
                  <span className="rounded bg-gray-900 px-1.5 font-semibold" style={{color:row.color}}>{row.index+1}</span>
                  <span className="break-words">{row.label}{row.modified&&<small className="block">{uiText('Editada')}</small>}</span>
                </label>
                {row.modified&&<button type="button" onClick={()=>regions.restore(row.index)} className="text-xs underline">{uiText('Restaurar')}</button>}
                <button type="button" disabled={!row.active||busy} onClick={()=>regions.begin(row.index)}
                  aria-label={uiText('Editar')+' '+row.label} className="rounded border px-2 py-1 text-xs disabled:opacity-40">{uiText('Editar')}</button>
              </div>)}
            </div>
            <p>{uiText('Una ROI por barrido. Cada ROI conserva sus límites y ángulo mientras este panel siga abierto.')}</p>
          </>}
          <p className="text-xs text-gray-500">{uiText('La biblioteca de ROI no cambia.')}</p>
        </section>
        {!regions.editing&&<>
        <select aria-label={uiText("Método del tramo")} className="rounded border p-2 dark:bg-navy-800" value={legacy?'lines':'bands'}
          onChange={e=>{reset();setLegacy(e.target.value==='lines');setCount(e.target.value==='lines'?'':'4');}}>
          <option value="bands">{uiText("Franjas continuas")}</option><option value="lines">{uiText("Líneas históricas")}</option>
        </select>
        {legacy&&<p className="text-amber-700">{uiText("Muestreo parcial para reproducir análisis anteriores. Une las ROI y puede omitir píxeles.")}</p>}
        <label>{uiText("Rotación ·")} {angle}°
          <input className="block w-full" type="range" min={-90} max={90} value={angle} onChange={e=>{reset();setAngle(+e.target.value);}}/>
        </label>
        <label>{legacy?uiText("Líneas (vacío para automático)"):uiText("Número de franjas (1–200)")}
          <input type="number" className="block w-full rounded border p-2 dark:bg-navy-800" value={count} min={legacy?2:1} max={200}
            onChange={e=>{reset();setCount(e.target.value);}}/>
        </label>
        {legacy&&<label>{uiText("Líneas por grupo")} <input type="number" min={1} max={50} value={k}
          onChange={e=>{reset();setK(Math.max(1,Math.min(50,Math.floor(+e.target.value))));}}/></label>}
        <button disabled={busy||selected.length!==1||!start||!end||(legacy?count!==''&&(!valid||n<2):!valid)}
          className="rounded bg-brand-500 p-2 text-white disabled:opacity-40" onClick={calculate}>
          {busy?uiText("Calculando…"):uiText("Ver píxeles del tramo")}</button>
        <button onClick={onCancelar}>{uiText("Volver a las ROI")}</button>
        {error&&<p role="alert" className="text-red-600">{uiText(error)}</p>}
        </>}
      </div>
    </div>
    {preview&&!regions.editing&&<div className="space-y-3 rounded-xl border p-4">
      <strong>{legacy?uiText("Líneas"):preview.total+' '+uiText('píxeles únicos · 100 % del tramo')} · {groups.length} {uiText("análisis")}</strong>
      {preview.avisos.map((msg,i)=><p key={i} className="text-amber-700">{/^\d+ grupos con menos de 10 píxeles\./.test(msg)
        ?msg.split(' ')[0]+' '+uiText('grupos con menos de 10 píxeles. Pueden producir ajustes inestables.'):uiText(msg)}</p>)}
      {crop&&<div className="flex flex-wrap gap-4">
        <svg viewBox={crop.box} aria-label={uiText("Píxeles por franja y ROI")} className="max-h-96 w-full max-w-md bg-black">
          <image href={crop.image} width={imageWidth} height={imageHeight} style={{imageRendering:'pixelated'}}/>
          {groups.map((g,i)=><path key={i} opacity=".67" fill={color(i)}
            d={g.pixels.map(([x,y])=>'M'+x+' '+y+'h1v1h-1z').join('')}><title>{g.etiqueta}</title></path>)}
        </svg>
        <ul className="max-h-96 overflow-auto">{groups.map((g,i)=><li key={i}>
          <span style={{color:color(i)}}>■</span> {g.etiqueta} · {g.n_px} px</li>)}</ul>
      </div>}
      {!legacy&&groups.length>20&&<p>{Math.ceil(groups.length/20)} {uiText("bloques consecutivos de hasta 20 análisis en un único historial.")}</p>}
      <button onClick={confirm} disabled={!groups.length||(legacy&&groups.length>MAX_SECCIONES)}
        className="rounded bg-brand-500 px-4 py-2 text-white disabled:opacity-40">{uiText("Lanzar")} {groups.length} {uiText("análisis →")}</button>
    </div>}
  </div>;
}
