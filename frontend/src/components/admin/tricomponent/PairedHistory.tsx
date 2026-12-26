'use client';

import { useUiText } from 'components/Language';
import { useEffect, useState } from 'react';

type Fit = {
  mixed_trajectory:boolean; subject:string; acquisition:string; method:'CS'|'M2_ON'|'M2_OFF'; phase:string;
  roi:'clock'|'circle'|'full'; sector:string; date:string; folder:string; pixels:number; echoes:number;
  pw_ms:number; sd_log:number|null; lower_ms:number|null; upper_ms:number|null;
  complex_reliable?:boolean; complex_reasons?:string; echo_max_pct?:number|null; worst_te_us?:number|null;
  fiable?:boolean; reasons?:string; sensitivity:boolean; stable:boolean; closed:boolean; profiles:boolean; converged:boolean;
};
const url='/api/tricomponent/api/v1/history/paired-m2';
const methods={CS:'CS',M2_ON:'M2 con corrección',M2_OFF:'M2 sin corrección'};
const regions={circle:'ROI circular',full:'Máscara completa',clock:'Reloj'};
const fmt=(v:number|null)=>v==null?'—':v.toFixed(3);

export default function PairedHistory() {
  const uiText = useUiText();
  const [rows,setRows]=useState<Fit[]>([]);
  const [status,setStatus]=useState('Cargando…');
  const [refresh,setRefresh]=useState(0);
  const [filters,setFilters]=useState<Record<string,string>>({});
  useEffect(()=>{
    const controller=new AbortController();
    setStatus('Cargando…');
    fetch(url+'/fits',{signal:controller.signal,cache:'no-store'}).then(async r=>{
      if(!r.ok) throw Error();
      const data=await r.json();
      if(!controller.signal.aborted){setRows(data.items);setStatus('');}
    }).catch(()=>{if(!controller.signal.aborted)setStatus('No se pudo leer el historial M2.');});
    return ()=>controller.abort();
  },[refresh]);
  const shown=rows.filter(row=>Object.entries(filters).every(([key,val])=>String(row[key as keyof Fit])===val));
  function filter(key:string,label:string,options:Record<string,string>){
    return <label className="grid gap-1">{uiText(label)}
      <select className="rounded border p-2 dark:bg-navy-900" value={filters[key]||''} onChange={event=>{
        const next={...filters};
        if(event.target.value)next[key]=event.target.value;else delete next[key];
        if(key==='sector'&&next.sector)next.roi='clock';
        if(key==='roi'&&next.roi!=='clock')delete next.sector;
        setFilters(next);
      }}>
        <option value="">{uiText("Todos")}</option>
        {Object.entries(options).map(([value,name])=><option key={value} value={value}>{name}</option>)}
      </select></label>;
  }
  return <details className="mt-4 rounded-xl border p-3 text-sm">
    <summary className="cursor-pointer font-semibold">{uiText("Historial experimental · CS y M2 con y sin corrección de fase")}</summary>
    <p className="my-2">{uiText("El motor complejo usa seis picos. La estabilidad exige convergencia, perfiles cerrados, sensibilidad aceptable y controles de amplitud e incertidumbre. El criterio complejo exige además estabilidad al retirar cada eco y es independiente del ajuste de magnitud. El criterio combinado anterior se conserva para comparar. Ambos son experimentales. Los casos de trayectoria mixta tienen la escala entre protocolos sin validar.")}</p>
    <div className="flex flex-wrap items-end gap-3">
      {filter('subject','Sujeto',Object.fromEntries(rows.map(r=>[r.subject,r.subject+' · '+r.acquisition])))}
      {filter('method','Reconstrucción',methods)}
      {filter('phase','Corrección de fase',{ON:'Sí',OFF:'No',NA:'No aplica (CS)'})}
      {filter('mixed_trajectory','Trayectoria',{true:'Mixta · exploratoria',false:'Única'})}
      {filter('roi','Región',regions)}
      {filter('sector','Sector',Object.fromEntries(Array.from({length:8},(_,i)=>['S'+i,'S'+i])))}
      {filter('stable','Estabilidad',{true:'Estable',false:'Revisar'})}
      {filter('complex_reliable','Fiabilidad compleja',{true:'Fiable',false:'Revisar'})}
      {filter('fiable','Combinado anterior',{true:'Fiable',false:'Revisar'})}
      <button type="button" className="underline" onClick={()=>setFilters({})}>{uiText("Limpiar filtros")}</button>
      <button type="button" className="underline" onClick={()=>setRefresh(n=>n+1)}>{uiText("Actualizar")}</button>
    </div>
    <div className="my-3 flex gap-4">
      <span role="status">{uiText(status) || (shown.length+' ajustes · '+shown.filter(r=>r.stable).length+' estables · '+shown.filter(r=>r.complex_reliable).length+' fiables en complejo')}</span>
      {!!shown.length && <a className="font-semibold underline" href={url+'/fits?'+new URLSearchParams({...filters,format:'csv'})}>{uiText("Descargar selección CSV")}</a>}
    </div>
    <div className="max-h-96 overflow-auto">
      <table className="w-full whitespace-nowrap text-right text-xs">
        <thead className="sticky top-0 bg-gray-100 dark:bg-navy-800"><tr>
          {['Sujeto','Reconstrucción','ROI','Píxeles','Ecos','T2* poro (ms)','DE log','IC local 95 % (ms)','Perfiles','Sensibilidad','Estabilidad','Fiable en complejo','Cambio máximo (%)','TE omitido (µs)','Combinado anterior','Origen'].map(h=><th className="p-2" key={h}>{h}</th>)}
        </tr></thead>
        <tbody>{shown.map(r=><tr className="border-b" key={[r.subject,r.method,r.roi,r.sector].join('-')}>
          <td>{r.subject}{r.mixed_trajectory && <span title={uiText("Escala entre protocolos sin validar")}> {uiText("· mixta")}</span>}</td><td className="p-2">{methods[r.method]}</td><td>{r.sector||regions[r.roi]}</td>
          <td>{r.pixels}</td><td>{r.echoes}</td><td>{fmt(r.pw_ms)}</td><td>{fmt(r.sd_log)}</td>
          <td>{fmt(r.lower_ms)} – {fmt(r.upper_ms)}{!r.closed?uiText(" (abierto)"):''}</td>
          <td>{r.profiles?uiText("Cierran"):uiText("Revisar")}</td><td>{r.sensitivity?uiText("Aceptable"):uiText("Revisar")}</td>
          <td>{r.stable?uiText("Estable"):uiText("Revisar")}</td>
          <td>{r.complex_reliable==null?uiText("Sin evaluar"):r.complex_reliable?uiText("Sí"):<details>
            <summary className="cursor-pointer">{uiText("Revisar")}</summary>
            <span className="block max-w-xs whitespace-normal">{r.complex_reasons}</span></details>}</td>
          <td>{fmt(r.echo_max_pct??null)}</td><td>{r.worst_te_us??'—'}</td>
          <td title={r.reasons}>{r.fiable==null?uiText("Pendiente"):r.fiable?uiText("Sí"):'No'}</td>
          <td className="px-3">
            <a className="underline" title={r.date+'/'+r.folder} href={url+'/detail?'+new URLSearchParams({subject:r.subject,method:r.method})} target="_blank" rel="noreferrer">JSON</a>
          </td></tr>)}</tbody>
      </table>
    </div>
  </details>;
}
