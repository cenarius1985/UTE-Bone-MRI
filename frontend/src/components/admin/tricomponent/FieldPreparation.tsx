import { useUiText } from 'components/Language';
import {useEffect,useState} from 'react';
import {TricomponentService as api,type FieldJob} from 'services/tricomponent.service';

type Series={date:string;folder:string;algorithms:string[]};
const message=(j:FieldJob)=>{
  switch(j.status){
    case 'QUEUED':return 'Comprobación en cola…';
    case 'ALIGNING':return 'Verificando la alineación y recuperando los ecos que falten…';
    case 'CHECKING':return 'Verificando el mapa de la serie…';
    case 'COMPUTING':return 'Falta un mapa válido. Calculando B₀ con hmrGC…';
    case 'READY':return (j.reused?'Mapa verificado':'Mapa generado')+' · '+j.echoes+' ecos · '+j.pixels+' píxeles';
    case 'FAILED':return j.error||'No se pudo preparar el campo.';
  }
};

export function FieldPreparation({series,tesla}:{series:Series;tesla:number}){
  const uiText = useUiText();
  const {date,folder}=series;
  const algorithms=series.algorithms.join(',');
  const [retry,setRetry]=useState(0);
  const [states,setStates]=useState<Record<string,FieldJob>>({});
  useEffect(()=>{
    let cancelled=false;
    const timers=new Set<number>();
    setStates({});
    async function update(algorithm:string,id?:string){
      try {
        const job=id?await api.fieldStatus(id):await api.prepareField(date,folder,algorithm,tesla);
        if(cancelled)return;
        setStates(prev=>({...prev,[algorithm]:job}));
        if(job.status!=='READY'&&job.status!=='FAILED'){
          const timer=window.setTimeout(()=>{timers.delete(timer);void update(algorithm,job.job_id);},1200);
          timers.add(timer);
        }
      } catch(err){
        if(!cancelled)setStates(prev=>({...prev,[algorithm]:{status:'FAILED',algorithm,job_id:'',error:String(err)}}));
      }
    }
    if(tesla>=.1&&tesla<=7)algorithms.split(',').filter(Boolean).forEach(a=>void update(a));
    return ()=>{cancelled=true;timers.forEach(t=>window.clearTimeout(t));};
  },[algorithms,date,folder,tesla,retry]);
  const failed=Object.values(states).some(j=>j.status==='FAILED');
  return <div role="status" className="my-2 rounded-xl border p-3 text-sm">
    <strong>{uiText("B₀ de hmrGC ·")} {tesla} T</strong>
    {series.algorithms.map(a=><p key={a} className={states[a]?.status==='FAILED'?'text-red-600':''}>
      {a.toUpperCase()} · {states[a]?message(states[a]):uiText("Verificando insumos…")}
    </p>)}
    <button type="button" className="mt-1 underline" onClick={()=>setRetry(n=>n+1)}>{failed?uiText("Reintentar"):uiText("Volver a verificar")}</button>
  </div>;
}
