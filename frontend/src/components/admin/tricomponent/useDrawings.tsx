import { useUiText } from 'components/Language';
import {confirmRoiDelete} from '../confirmRoiDelete';
import { useEffect, useState } from 'react';
import type { ROIDefinition, ROINombre } from 'types/tricomponent.types';

export type Study={date:string;folder:string;algorithm:string;algorithms:string[];usarAlineadas:boolean};
export type Entry={id:number;revision:number;algorithm:string;label:string;roi:ROIDefinition;site:string};
type NewEntry=Pick<Entry,'roi'|'label'|'site'>;
import type { TipoTejido } from 'types/tricomponent.types';

export function useDrawings(study:Study|undefined,width:number,height:number,order:ROINombre[],tissue:TipoTejido='cortical'){
  const uiText = useUiText();
  const names={TEJIDO:({cortical:'Cortical',medula:'Médula',tejido:'Tejido',grasa:'Grasa'})[tissue],MEDULA:'Médula',RUIDO:'Ruido'};
  const [items,setItems]=useState<Entry[]>([]);
  const [ids,setIds]=useState<number[]>([]);
  const [shared,setShared]=useState(false);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [capture,setCapture]=useState<ROINombre|null>(null);
  const [editing,setEditing]=useState<Entry>();
  const [label,setLabel]=useState('');
  const [auto,setAuto]=useState(true);
  const [active,setActive]=useState(false);
  const space={date:study?.date,folder:study?.folder,aligned:study?.usarAlineadas,width,height,...(tissue==='cortical'?{}:{tissue})};
  const algorithm=study?.algorithm??'';
  const scope=JSON.stringify([space,algorithm,order.includes('TEJIDO')]);
  const subject=study?.folder.match(/^\d{6}_(Paciente-\w+|TIBIA-\d{14})$/)?.[1];
  const sharedScope=JSON.stringify([subject?[subject,space.aligned,width,height,...(tissue==='cortical'?[]:[tissue])]:space,'*',order.includes('TEJIDO')]);
  async function request<T>(action:string,body:unknown,algo=algorithm):Promise<T>{
    const r=await fetch('/api/tricomponent/api/v1/roi-library/'+action+(action.includes('?')?'&':'?')+'algorithm='+encodeURIComponent(algo),
      {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(r.status===409)throw Error('La ROI ya cambió o el dibujo está duplicado. Actualiza la página.');
    if(!r.ok) throw Error('No se pudo actualizar la biblioteca. Revisa la geometría y la conexión.');
    return r.json();
  }
  useEffect(()=>{
    let live=true;
    setIds([]);setItems([]);setActive(false);setCapture(null);setEditing(undefined);
    if(study) request<Entry[]>('list',space).then(data=>{if(live){
      setItems(data);
      try {
        const previous=JSON.parse(localStorage.getItem('roi-checks:'+scope)??localStorage.getItem('roi-checks:'+sharedScope)??'[]') as number[];
        const restored=data.filter(i=>previous.includes(i.id)).map(i=>i.id);
        if(restored.length){setIds(restored);setActive(true);}
      }catch { /* Local selection memory is optional. */ }
    }})
      .catch(()=>{if(live)setError('No se pudo leer la biblioteca de ROI.');});
    return ()=>{live=false;};
  },[scope]);
  useEffect(()=>{
    if(!active)return;
    try {localStorage.setItem('roi-checks:'+scope,JSON.stringify(ids));}catch { /* Private browser. */ }
  },[active,ids,scope]);
  const multi=(study?.algorithms.length??0)>1;
  const visible=items.filter(i=>order.includes(i.roi.nombre));
  const selected=active ? visible.filter(i=>ids.includes(i.id)&&(!multi||!i.algorithm)) : [];
  const valid=order.every(name=>selected.some(i=>i.roi.nombre===name)) &&
    selected.filter(i=>i.roi.nombre==='TEJIDO').length<=20;
  async function save(entries:NewEntry[],append=false){
    if(busy||!entries.length)return;
    setBusy(true);setError('');
    try{
      const numbers=editing&&append
        ?await request<number[]>(editing.id+'/update?revision='+editing.revision,
          {...entries[0],site:editing.site,space,algorithm:editing.algorithm})
        :await request<number[]>('save',entries.map(item=>({...item,space,algorithm:shared||multi?'':algorithm})));
      const data=await request<Entry[]>('list',space);
      setItems(data);
      setActive(true);setIds(old=>append?[...new Set([...old,...numbers])]:numbers);
      setEditing(undefined);setCapture(null);setLabel('');
      const saved=numbers.map(n=>data.find(i=>i.id===n)!);
      if(!append){
        try{
          localStorage.setItem('roi-checks:'+scope,JSON.stringify(numbers));
          if(saved.every(i=>!i.algorithm))localStorage.setItem('roi-checks:'+sharedScope,JSON.stringify(numbers));
        }catch { /* The drawings are already on the server. */ }
      }
      return saved;
    }catch(e){setError(String(e));}finally{setBusy(false);}
  }
  async function remove(i:Entry){
    if(!await confirmRoiDelete(i))return;
    setBusy(true);
    try{
      await request(i.id+'/delete?revision='+i.revision,space,i.algorithm);
      setItems(list=>list.filter(x=>x.id!==i.id));setIds(list=>list.filter(id=>id!==i.id));
    }catch(e){setError(String(e));}finally{setBusy(false);}
  }
  function controls(drafts:NewEntry[],submit:()=>void,runs?:(count:number)=>React.ReactNode){
    if(!study)return null;
    return <fieldset disabled={busy} className="space-y-3 rounded-xl border p-3 text-sm">
      <legend className="px-2 font-semibold">{uiText("Mis ROI ·")} {subject??study.folder} · {space.aligned?uiText("alineadas"):uiText("crudas")}</legend>
      {!active&&<label className="block"><input type="checkbox" checked={auto} onChange={e=>setAuto(e.target.checked)}/> {uiText("Guardar automáticamente al analizar")}</label>}
      <label><input type="checkbox" checked={multi||shared} disabled={multi} onChange={e=>setShared(e.target.checked)}/> {uiText("Guardar nuevas ROI para todas las reconstrucciones compatibles del")} {subject?uiText("sujeto"):uiText("estudio")}</label>
      {!multi&&!shared&&<p>{uiText("Las nuevas ROI se guardarán solo para")} {algorithm}.</p>}
      <div className="flex flex-wrap gap-3">
        {!active&&<button type="button" className="rounded border px-3 py-1" disabled={!drafts.length} onClick={()=>save(drafts)}>{uiText("Guardar dibujos actuales")}</button>}
        <button type="button" className="rounded border px-3 py-1" onClick={()=>{setActive(!active);setCapture(null);setEditing(undefined);}}>{active?uiText("Volver al dibujo clásico"):uiText("Elegir o crear ROI individuales")}</button>
      </div>
      {order.map(name=><div key={name} className="flex flex-wrap items-center gap-2">
        <strong>{names[name]}</strong>
        {visible.filter(i=>i.roi.nombre===name).map(i=><span key={i.id} className="flex items-center gap-2 rounded-full border px-3 py-1">
          <label><input type="checkbox" disabled={multi&&!!i.algorithm} checked={selected.includes(i)} onChange={()=>{
            setActive(true);setIds(list=>list.includes(i.id)?list.filter(n=>n!==i.id):[...list,i.id]);
          }}/> #{i.id} {i.label} · {i.algorithm||uiText('compartida')}</label>
          <button type="button" className="underline" disabled={!!capture||multi&&!!i.algorithm} onClick={()=>{
            setEditing(i);setActive(true);setCapture(name);setLabel(i.label);
          }}>{uiText("Editar")}</button>
          <button type="button" disabled={!!capture} aria-label={'Eliminar ROI '+i.id} onClick={()=>remove(i)}>×</button>
        </span>)}
        <button type="button" className="underline" onClick={()=>{setEditing(undefined);setActive(true);setCapture(name);setLabel('');}}>{uiText("+ Dibujar")} {names[name].toLowerCase()}</button>
      </div>)}
      {editing&&<div>{uiText("Editar #")}{editing.id} · {editing.algorithm||uiText("todas las reconstrucciones compartidas")}{uiText(". Dibuja para reemplazar el contorno o conserva sus coordenadas.")} <button type="button" className="underline" onClick={()=>save([{roi:editing.roi,label:label.trim()||editing.label,site:editing.site}],true)}>{uiText("Guardar solo etiqueta")}</button></div>}
      {capture&&<label>{uiText("Etiqueta")} <input className="rounded border p-2 dark:bg-navy-900" value={label} maxLength={80} placeholder={names[capture]} onChange={e=>setLabel(e.target.value)}/> {uiText("Dibuja en la imagen para guardar.")}</label>}
      {active&&<>
        {runs?.(selected.filter(i=>i.roi.nombre==='TEJIDO').length)}
        <p>{order.includes('TEJIDO')?uiText("Puedes marcar hasta 20 ROI de tejido distintas por lote. "):''}{uiText("Las ROI de médula y ruido se unen por separado, sin contar dos veces los píxeles. Comprueba la posición sobre la imagen de referencia.")}</p>
        <button type="button" className="rounded bg-brand-500 px-4 py-2 text-white disabled:opacity-40" disabled={!valid||!!capture} onClick={submit}>{uiText("Analizar selección (")}{selected.length})</button>
        {capture&&<button type="button" className="ml-3" onClick={()=>{setCapture(null);setEditing(undefined);}}>{uiText("Cancelar dibujo")}</button>}
      </>}
      {error&&<p role="alert">{uiText(error)}</p>}
    </fieldset>;
  }
  return {controls,active,capture,selected,save,auto,busy,record:(roi:ROIDefinition)=>save([{roi,label:label.trim()||names[roi.nombre],site:''}],true)};
}
