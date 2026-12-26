import { useUiText } from 'components/Language';
import { useEffect, useState } from 'react';
import { BancoService } from 'services/banco.service';

export type SectorView = Awaited<ReturnType<typeof BancoService.sectorPreview>>;

export function SectorSelector({id,selected,change,onPreview}:{onPreview?:(view:SectorView)=>void;id:string;selected:number[];change:(s:number[])=>void}){
  const uiText = useUiText();
  const [view,setView]=useState<Awaited<ReturnType<typeof BancoService.sectorPreview>>>();
  const [error,setError]=useState('');
  const [showMarrow,setShowMarrow]=useState(true);
  useEffect(()=>{
    let live=true;
    setView(undefined); setError('');
    if(id) BancoService.sectorPreview(id).then(data=>{if(live){setView(data);onPreview?.(data);}})
      .catch(e=>{if(live)setError(e.message);});
    return ()=>{live=false;};
  },[id,onPreview]);
  const toggle=(i:number)=>change(selected.includes(i)?selected.filter(n=>n!==i):[...selected,i].sort());
  const all=[0,1,2,3,4,5,6,7];
  const path=(points:number[][])=>points.map(([x,y])=>'M'+x+' '+y+'h1v1h-1z').join('');
  const centroid=(points:number[][],axis:number)=>points.reduce((a,p)=>a+p[axis],0)/points.length;
  const xs=view?.sectors.flat().map(p=>p[0])??[], ys=view?.sectors.flat().map(p=>p[1])??[];
  const size=Math.max(Math.max(...xs)-Math.min(...xs),Math.max(...ys)-Math.min(...ys))+40;
  const box=[(Math.min(...xs)+Math.max(...xs)-size)/2,(Math.min(...ys)+Math.max(...ys)-size)/2,size,size].join(' ');
  return <div className="space-y-2">
    <div className="flex flex-wrap items-center gap-2">
      {all.map(i=><label key={i} className="rounded-full border px-3 py-1">
        <input type="checkbox" checked={selected.includes(i)} onChange={()=>toggle(i)}/> S{i}
      </label>)}
      <button type="button" className="underline" onClick={()=>change(selected.length===8?[]:all)}>{selected.length===8?uiText("Limpiar"):uiText("Marcar todas")}</button>
    </div>
    {id&&!view&&!error&&<p>{uiText("Comprobando ecos y máscaras…")}</p>}
    {error&&<p role="alert">{uiText(error)}</p>}
    {view&&<>
      <svg viewBox={box} className="mx-auto w-full max-w-md bg-black" aria-label={uiText("Primer eco con sectores corticales y médula")}>
        <image href={view.image} width={view.width} height={view.height}/>
        {showMarrow&&<path fill="#38bdf8" opacity=".26" d={path(view.marrow)}/>}
        {view.sectors.map((pts,i)=>pts.length>0&&<g key={i} onClick={()=>toggle(i)} className="cursor-pointer">
          <path d={path(pts)} fill={i%2?'#fbbf24':'#2dd4bf'} opacity={selected.includes(i)?.55:0}/>
          {selected.includes(i)&&<text x={centroid(pts,0)} y={centroid(pts,1)} fontSize={size/27} fill="white" stroke="black" strokeWidth={size/170} paintOrder="stroke" textAnchor="middle">S{i}</text>}
        </g>)}
      </svg>
      <label><input type="checkbox" checked={showMarrow} onChange={e=>setShowMarrow(e.target.checked)}/> {uiText("Mostrar médula · referencia común")}</label>
      {view.warning&&<p>{uiText(view.warning)}</p>}
    </>}
    <p>{uiText("Los sectores automáticos se pueden desmarcar y conservan su número.")} {onPreview?uiText("La médula superpuesta es una referencia visual."):uiText("El ajuste conjunto usa la médula de la segmentación.")}</p>
  </div>;
}
