'use client';

import { useUiText } from 'components/Language';
import {useEffect,useState} from 'react';
import {BancoService} from 'services/banco.service';
import {MapasT2Service} from 'services/mapasT2.service';
import CorticalSegmentationCanvas from './CorticalSegmentationCanvas';

type Props={
  date:string;folder:string;algorithm:string;width:number;height:number;
  imageUrl:string;te:number|null;id:string;select:(id:string)=>void;
  useMap?:(id:string)=>void;
};

export default function SharedSegmentation({date,folder,algorithm,width,height,imageUrl,te,id,select,useMap}:Props){
  const uiText = useUiText();
  const [ids,setIds]=useState<string[]>([]);
  const [editing,setEditing]=useState(false);
  const [busy,setBusy]=useState(true);
  const [error,setError]=useState('');
  const [saved,setSaved]=useState('');
  useEffect(()=>{
    let live=true;
    setBusy(true);
    setError('');
    BancoService.mapasRegionales(folder).then(rows=>{
      if(!live)return;
      const matches=rows.filter(r=>r.date===date&&r.algorithm===algorithm).map(r=>r.id);
      setIds(matches);
      setEditing(!matches.length);
      if(matches.length===1)select(matches[0]);
    }).catch(e=>{if(live){setError(String(e));setEditing(true);}})
      .finally(()=>{if(live)setBusy(false);});
    return ()=>{live=false;};
  },[date,folder,algorithm,select]);
  return <div className="space-y-3">
    <h3 className="font-semibold">{uiText("Segmentación compartida · Mapas T2 y Análisis T2 ·")} {algorithm.toUpperCase()}</h3>
    {ids.length>0&&<div className="flex flex-wrap items-center gap-3">
      <select aria-label={uiText("Segmentación cortical")} value={id} disabled={busy}
        className="rounded border p-2 dark:bg-navy-800" onChange={e=>{select(e.target.value);setEditing(false);setSaved('');}}>
        <option value="">{uiText("Elegir segmentación")}</option>
        {ids.map(s=><option key={s}>{s}</option>)}
      </select>
      {useMap&&id&&!editing&&<button type="button" className="rounded bg-brand-500 p-2 text-white" onClick={()=>useMap(id)}>{uiText("Usar segmentación")}</button>}
      <button type="button" className="underline" disabled={busy} onClick={()=>{setEditing(!editing);setSaved('');}}>{editing?uiText("Cancelar dibujo"):uiText("Nueva segmentación")}</button>
    </div>}
    {busy&&<p>{uiText("Consultando la segmentación…")}</p>}
    {editing&&<fieldset disabled={busy}>
      <p className="mb-2 text-sm">{uiText("Define los contornos externo e interno. Al confirmar se guardarán la cortical y la médula para ambos módulos.")}</p>
      <CorticalSegmentationCanvas scope={{date,folder,algorithm,aligned:true,width,height}}
        imageUrl={imageUrl} imageWidth={width} imageHeight={height}
        onSubmit={async payload=>{
          if(busy)return;
          if(!te){setError('No se pudo identificar el TE de referencia.');return;}
          setBusy(true);setError('');
          try{
            const r=await MapasT2Service.createCorticalSegmentation({date,folder,algorithm,image_type:'magnitude',
              reference_te_us:te,...payload});
            const next=r.segmentation_id;
            setIds(old=>[next,...old.filter(x=>x!==next)]);
            select(next);setEditing(false);setSaved(next);
            useMap?.(next);
          }catch(e){setError(String(e));}finally{setBusy(false);}
        }}/>
    </fieldset>}
    {error&&<p role="alert" className="text-red-600">{uiText(error)}</p>}
    {saved&&<p role="status" className="text-emerald-700">{uiText("Segmentación guardada en ambos módulos ·")} {saved}</p>}
  </div>;
}
