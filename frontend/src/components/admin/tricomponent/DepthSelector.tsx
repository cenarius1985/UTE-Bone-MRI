import {useEffect,useState} from 'react';
import {TricomponentService} from 'services/tricomponent.service';
import type {ReconstructionConfig} from './ReconstructionSelector';
import {useUiText} from 'components/Language';

export type DepthView=Awaited<ReturnType<typeof TricomponentService.previewDepth>>;

export default function DepthSelector({config,id,image,view,update,selected,select}:{
  config:ReconstructionConfig;id:string;image:string;view?:DepthView;
  update:(data?:DepthView)=>void;selected:number[];select:(ids:number[])=>void;
}){
  const uiText=useUiText();
  const [count,setCount]=useState('3');
  const [failed,fail]=useState(false);
  const {date,folder,algorithm,dimensions:{width,height}}=config;
  const n=Number(count);
  const valid=Number.isInteger(n)&&n>=1&&n<=20;
  useEffect(()=>{
    let live=true;
    fail(false);
    if(valid) TricomponentService.previewDepth({date,folder,algorithm,id,width,height,count:n})
      .then(data=>{
        if(!live)return;
        update(data);
        select(data.sectors.flatMap((g,i)=>g.length?[i]:[]));
      }).catch(()=>{if(live)fail(true);});
    return ()=>{live=false;};
  },[id,date,folder,algorithm,width,height,n,valid,update,select]);
  const points=view?.sectors.flat()??[];
  const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
  const box=(a:number[])=>a.reduce(([lo,hi],x)=>[Math.min(lo,x),Math.max(hi,x)],[Infinity,-Infinity]);
  const [x,X]=box(xs),[y,Y]=box(ys);
  const color=(i:number)=>'hsl('+(190+160*i/Math.max(1,n-1))+' 88% 60%)';
  return <section className="space-y-3">
    <label>{uiText('Número de capas (1–20)')} <input className="w-20 rounded border bg-transparent p-2" type="number" min={1} max={20} value={count}
      aria-invalid={!valid} onChange={e=>{if(e.target.value!==count){if(Number(e.target.value)!==n){update();select([]);}setCount(e.target.value);}}}/></label>
    <p>{uiText('C1 junto al periostio. La última capa está junto al endostio.')}</p>
    {failed&&<p role="alert">{uiText('Revisa que la cortical sea un anillo cerrado alrededor de la médula y que coincida con la reconstrucción.')}</p>}
    {valid&&!failed&&!view&&<progress/>}
    {view&&<div className="flex flex-wrap gap-4">
      <svg className="w-full max-w-sm bg-black" viewBox={[x-4,y-4,X-x+9,Y-y+9].join(' ')} aria-label={uiText('Capas corticales')}>
        <image href={image} width={width} height={height} style={{imageRendering:'pixelated'}}/>
        {view.sectors.map((g,i)=>selected.includes(i)&&<path key={i} fill={color(i)} fillOpacity=".67"
          d={g.map(([a,b])=>'M'+a+' '+b+'h1v1h-1z').join('')}/>)}
      </svg>
      <div className="flex flex-col gap-1">
        {view.sectors.map((g,i)=><label key={i}>
          <input type="checkbox" checked={selected.includes(i)} disabled={!g.length}
            onChange={()=>select(selected.includes(i)?selected.filter(j=>j!==i):[...selected,i].sort((a,b)=>a-b))}/>
          <span style={{color:color(i)}}> ● </span>C{i+1} · {+(100*i/n).toFixed(1)}–{+(100*(i+1)/n).toFixed(1)} % · {g.length} px
        </label>)}
      </div>
    </div>}
    {view?.sectors.some(g=>!g.length)&&<p role="alert">{uiText('Hay capas vacías. Reduce el número de capas para mejorar el muestreo.')}</p>}
  </section>;
}
