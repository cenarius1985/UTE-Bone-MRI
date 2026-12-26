import { useUiText } from 'components/Language';
import { engineDefaults, type Engine, type Unified } from 'types/t2Engine';

const fields = [
  ['echo_limit_pct','Cambio máximo de PW al retirar un eco (%)',.1,1000,.1],
  ['frequency_sd_hz','DE de frecuencia de grasa (Hz)',0,100,.1],
  ['frequency_step_hz','Prueba de frecuencia (±Hz)',.1,100,.1],
  ['frequency_limit_pct','Cambio máximo de T2* de poro (%)',.1,1000,.1],
  ['tesla','Campo (T)',.1,7,.01],['starts','Arranques',1,64,1],
  ['seed','Semilla',0,2147483647,1],['profile_steps','Pasos por lado del perfil',0,8,1],
  ['b0_span_hz','Rango B₀ (±Hz)',10,500,1],['b0_sd_hz','DE respecto a médula (Hz)',0,500,.1],
  ['spatial_tau','τ entre sectores',.01,3,.01],['draws','Perturbaciones (0 o ≥2)',0,128,1],
  ['map_anchor_sd_hz','DE del ancla B₀ de hmrGC (Hz, 0 desactiva)',0,100,.1],
  ['pixel_sd_hz','DE supuesta por píxel (Hz)',.01,100,.01],
] as const;

export function RoiRuns({value,change,count}:{value?:Engine;change:(v:Engine)=>void;count?:number}) {
  const uiText = useUiText();
  const runs=value?.repeats??1;
  const starts=value?.starts??engineDefaults.starts;
  const valid=Number.isInteger(runs)&&runs>=1&&runs<=50&&runs*starts<=256;
  return <div className="my-3 rounded-lg bg-brand-50 p-3 dark:bg-navy-800">
    <label className="flex flex-wrap items-center gap-3 font-semibold">{uiText("Ejecuciones por ROI")}
      <input aria-label={uiText("Ejecuciones por ROI")} type="number" min={1} max={50} step={1}
        className="w-24 rounded border p-2 dark:bg-navy-900" placeholder="1"
        value={runs||''} onFocus={e=>e.currentTarget.select()} onChange={e=>{
          const repeats=Number(e.target.value);
          change({...(value??engineDefaults),repeats});
        }}/>
      {count!=null&&valid&&<span className="text-sm">{count} {uiText("ROI corticales ×")} {runs} = {count*runs} {uiText("ejecuciones por reconstrucción")}</span>}
    </label>
    <p className="mt-1 text-xs">{value
      ? 'De 1 a 50 · '+starts+' arranques por ejecución · máximo 256 arranques por ROI. Se mantienen los píxeles y varía la inicialización del ajuste complejo.'
      : uiText("Una ejecución por defecto. Editar este número (1–50) activa Julia complejo y bandas libres. Necesitas señal compleja y una ROI de médula.")}</p>
    {!valid&&<p role="alert" className="text-red-600">{uiText("Elige de 1 a")} {Math.min(50,Math.floor(256/starts))} {uiText("ejecuciones con los arranques actuales.")}</p>}
  </div>;
}

export function EngineControls({value, change}:{value?:Engine;change:(v?:Engine)=>void}) {
  const uiText = useUiText();
  return <div className="my-3 rounded-xl border p-3 text-sm">
    <label><input type="checkbox" checked={!!value} onChange={e=>change(e.target.checked ? {...engineDefaults} : undefined)} /> {uiText("Comparar motor complejo de Julia · cortical y médula")}</label>
    <RoiRuns value={value} change={change}/>
    {value && <>
      <label className="my-3 block">
        <input type="checkbox" checked={!!value.compare_spectra} onChange={e=>change({...value,compare_spectra:e.target.checked})}/>
        {' '}{value.spectrum==='marrow'?uiText("Comparar espectro medular y seis picos fijos"):uiText("Comparar uno y seis picos con los mismos ecos")}
      </label>
      {value.compare_spectra&&<p className="text-xs">{uiText("Se ajustan los dos espectros y se predice cada eco retirado. La comparación usa la primera ejecución. El espectro seleccionado sigue siendo el principal.")} {value.use_fieldmap&&uiText("La predicción está condicionada al mapa B₀ suministrado, que puede incluir el eco retirado.")}</p>}
      <p className="my-2 text-xs">{uiText("Requiere banda libre, fase y ROI medular. Se aplica al análisis nuevo y al reloj de ocho sectores. El historial de magnitudes por sí solo no permite repetirlo.")}</p>
      <p className="mb-2 text-xs">{uiText("La DE modela un desplazamiento común de la grasa junto con B₀. Cero mantiene la frecuencia fija en el intervalo. La prueba vuelve a ajustar en ambos sentidos, también con seis picos. Una variación excesiva o un ajuste en el límite obliga a revisar el resultado.")}</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <label>{uiText("Espectro de grasa")}<select className="block w-full rounded border p-2 dark:bg-navy-900" value={value.spectrum} onChange={e=>change({...value,spectrum:e.target.value as Engine['spectrum']})}>
          <option value="marrow">{uiText("Seis picos · pesos individuales desde médula")}</option><option value="six">{uiText("Seis picos de Mapas T2 · recomendado para comparar")}</option><option value="single">{uiText("Un pico · Δf del perfil")}</option>
        </select></label>
        {value.spectrum==='marrow'&&<label>{uiText("DE previa de logaritmos de razones respecto al pico dominante")}
          <input className="block w-full rounded border p-2 dark:bg-navy-900" type="number" min=".01" max="2" step=".01" value={value.weight_log_sd} onChange={e=>change({...value,weight_log_sd:+e.target.value})}/>
          <span className="text-xs">{uiText("Un valor menor mantiene los pesos más cerca del espectro fijo. Se usa una calibración por ROI medular y reconstrucción.")}</span>
        </label>}
        {value.spectrum==='marrow'&&<label><input type="checkbox" checked={value.refit_weights??true}
          onChange={e=>change({...value,refit_weights:e.target.checked})}/> {uiText("Reajustar los seis pesos en cada punto del perfil de verosimilitud")}</label>}
        <label>{uiText("Signo")}<select className="block w-full rounded border p-2 dark:bg-navy-900" value={value.phase_sign} onChange={e=>change({...value,phase_sign:+e.target.value})}>
          <option value={-1}>−Δf</option><option value={1}>+Δf</option>
        </select></label>
        <label><input type="checkbox" checked={value.use_fieldmap} onChange={e=>change({...value,use_fieldmap:e.target.checked})}/> {uiText("Corregir B₀ por píxel con hmrGC en series alineadas")}</label>
        {fields.map(([k,label,min,max,step])=><label key={k}>{uiText(label)}
          <input type="number" className="block w-full rounded border p-2 dark:bg-navy-900" min={min} max={max} step={step}
            disabled={(!value.use_fieldmap && (k==='map_anchor_sd_hz'||k==='draws'||k==='pixel_sd_hz'))}
            value={value[k] ?? engineDefaults[k]} onChange={e=>change({...value,[k]:Number(e.target.value)})}/>
        </label>)}
      </div>
    </>}
  </div>;
}

const ms=(v?:number|null)=>v==null?'abierto':(v/1000).toFixed(3);
function PredictionTable({fit}:{fit:Unified}){
  const uiText = useUiText();
  if(!fit.contrast||!fit.validation)return null;
  const comparison=fit.contrast;
  const models=[{model:fit.engine.spectrum,validation:fit.validation,sectors:fit.sectors,converged:fit.converged},comparison]
    .sort((a,b)=>Number(a.model==='six')-Number(b.model==='six'));
  const fmt=(n?:number|null)=>n==null?'—':n.toFixed(4);
  const name=(key:string)=>key==='marrow'?'Individual':key==='six'?'Seis picos':'Un pico';
  return <section className="my-4 rounded-xl border p-3">
    <h4 className="font-semibold">{uiText("Predicción de ecos retirados ·")} {fit.engine.tesla} T</h4>
    <p className="mb-2 text-xs">{uiText("Raíz del error cuadrático medio de la señal compleja normalizada. Menor es mejor. El promedio equilibrado da el mismo peso a cortical y médula.")}</p>
    <table className="w-full text-left text-xs"><thead><tr>{['Espectro','Ecos válidos','Cortical','Médula','Equilibrado'].map(x=><th key={x}>{x}</th>)}</tr></thead>
      <tbody>{models.map(({model,validation:v,converged})=><tr key={model}><td>{name(model)}{!converged?uiText(" · sin convergencia"):''}</td>
        <td>{v.valid}/{v.total}</td><td>{fmt(v.cortical)}</td><td>{fmt(v.marrow)}</td><td>{fmt(v.balanced)}</td></tr>)}</tbody></table>
    <table className="mt-3 w-full text-left text-xs"><thead><tr>{['ROI','Agua','Espectro','T2* (ms)','IC local 95 % (ms)','DE log local','Perfil','Criterio'].map(x=><th key={x}>{x}</th>)}</tr></thead>
      <tbody>{fit.sectors.flatMap((s,i)=>(['bw','pw'] as const).flatMap(k=>models.map(({model,sectors})=>{
        const t=sectors[i][k],v=sectors[i].components?.[k];
        return <tr key={s.name+k+model} className="border-t"><td>{s.name}</td><td>{k==='pw'?uiText("Poro"):uiText("Ligada")}</td><td>{name(model)}</td>
          <td>{ms(t.us)}</td><td>{ms(t.interval.lower)} – {ms(t.interval.upper)}</td><td>{fmt(t.local_sd)}</td>
          <td>{v?.profile_ok?uiText("Cerrado"):uiText("Revisar")}</td><td title={v?.reasons.join(' · ')}>{v?.reliable?uiText("Fiable"):uiText("Revisar")}</td></tr>;
      })))}</tbody></table>
    <p className="mt-2 text-xs">{uiText("Una pequeña diferencia de predicción o un intervalo abierto deja incertidumbre sobre el espectro y los tiempos de agua. La comparación no cambia el ajuste principal.")}</p>
  </section>;
}

function estimate(t:Unified['fat']) {
  return <td className="p-2">{ms(t.us)} <span className="block text-xs">{ms(t.interval.lower)} – {ms(t.interval.upper)}</span></td>;
}
export function UnifiedPanel({fit}:{fit:Unified}) {
  const uiText = useUiText();
  return <section className="my-4 overflow-x-auto rounded-xl border p-3 text-sm">
    <h3 className="font-semibold">{uiText("Motor complejo ·")} {fit.engine.spectrum==='marrow'?uiText("pesos medulares"):fit.engine.spectrum==='six'?uiText("seis picos"):uiText("un pico")} {uiText("· T2* en ms")}</h3>
    <p>{fit.converged?uiText("Convergió"):uiText("Sin convergencia")} · {fit.near}/{fit.starts.length} {uiText("arranques próximos · grasa")} {ms(fit.fat.us)} ({ms(fit.fat.interval.lower)} – {ms(fit.fat.interval.upper)})</p>
    {fit.marrow_water_us!=null&&<p>{uiText("Agua medular")} {ms(fit.marrow_water_us)} {uiText("ms · grasa compartida")} {ms(fit.fat.us)} {uiText("ms. La fase identifica la grasa aunque su T2* sea menor.")}</p>}
    {fit.calibration&&<section className="my-3 rounded border p-3">
      <h4 className="font-semibold">{uiText("Calibración solo con médula ·")} {fit.calibration.ok?uiText("convergente"):uiText("revisar antes de interpretar")}</h4>
      {fit.calibration.warnings?.map(w=><p className="text-amber-700" key={w}>{w}</p>)}
      {fit.engine.use_fieldmap&&fit.calibration.reference_hz!=null&&<p>{uiText("Referencia medular del mapa")} {fit.calibration.reference_hz.toFixed(2)} {uiText("Hz · DE del ancla")} {fit.calibration.anchor_sd} Hz</p>}
      {fit.profile_reference&&<details><summary>{uiText("Óptimo conjunto de los perfiles ·")} {fit.profile_reference.converged?uiText("convergente"):uiText("revisar")}</summary>
        <p>{uiText("Pesos (%) ·")} {fit.profile_reference.weights.map(w=>(100*w).toFixed(2)).join(' / ')}</p>
        {fit.profile_reference.waters.map((v,i)=><p key={i}>{fit.sectors[i].name} {uiText("· ligada")} {ms(v.bw_us)} {uiText("ms · poro")} {ms(v.pw_us)} ms</p>)}
        <p>{uiText("El ajuste principal conserva la calibración medular. Los perfiles parten del óptimo conjunto.")}</p>
      </details>}
      <p>{uiText("Agua")} {ms(fit.calibration.water_us)} {uiText("ms · grasa")} {ms(fit.calibration.fat_us)} ms · B₀ {fit.calibration.hz.toFixed(2)} Hz</p>
      <div className="my-2 grid grid-cols-2 gap-2 md:grid-cols-3">{fit.calibration.weights.map((w,i)=><div key={i}>{fit.calibration!.ppm[i]} ppm · {(100*w).toFixed(2)} ± {(100*fit.calibration!.sd[i]).toFixed(2)} %</div>)}</div>
      <p className="text-xs">{uiText("Pesos ± DE local conjunta. Los intervalos de ambas aguas incluyen la incertidumbre espectral. Los perfiles")} {fit.profile_reference?uiText("reajustan los pesos con regularización."):fit.engine.profile_steps?uiText("mantienen los pesos calibrados."):uiText("están desactivados.")}</p>
    </section>}
    {fit.engine.use_fieldmap && <p>B₀ · {fit.source} · {fit.draws}/{fit.engine.draws} {uiText("perturbaciones convergentes con DE supuesta de")} {fit.engine.pixel_sd_hz} Hz</p>}
    <table className="w-full text-right"><thead><tr>{['ROI','Píxeles','Corta · IC 95 %','Larga · IC 95 %','B₀ (Hz)','Perfiles','Sensibilidad PW','Estabilidad','Complejo conjunto'].map(h=><th key={h}>{h}</th>)}</tr></thead>
      <tbody>{fit.sectors.map(s=><tr key={s.name} className="border-t"><td>{s.name}</td><td>{s.count}</td>{estimate(s.bw)}{estimate(s.pw)}
        <td>{s.hz.toFixed(2)}</td><td>{!fit.engine.profile_steps?uiText("Desactivados"):s.closed?uiText("Cierran"):uiText("Revisar")}</td>
        <td>{s.sensitivity ? <>
          <strong className={s.frequency_ok?'':'text-amber-700'}>{s.frequency_ok?uiText("Dentro del umbral"):uiText("Revisar")}</strong>
          {s.sensitivity.map(p=><p key={p.shift} className="whitespace-nowrap text-xs">
            {p.shift>0?'+':''}{p.shift} Hz · {p.ok?ms(p.pw_us)+' ms ('+p.change_pct.toFixed(1)+' %)':uiText("sin convergencia")}{p.ok&&!p.interior?uiText(" · límite"):''}
          </p>)}</>:uiText("Sin prueba")}</td><td>{s.stable?uiText("Estable numéricamente"):uiText("Revisar")}</td>
        <td className="p-2">{s.reliability ? <details>
          <summary className="cursor-pointer font-semibold">{s.reliability.reliable?uiText("Fiable"):uiText("Revisar")}</summary>
          <p>{s.reliability.reasons.join(' · ')}</p>
          <p>{s.reliability.successful}/{s.reliability.omitted_te_us.length} {uiText("reajustes · máximo")} {s.reliability.maximum_pct?.toFixed(1) ?? '—'} {uiText("% al omitir")} {s.reliability.worst_te_us ?? '—'} µs</p>
          {s.reliability.omitted_te_us.map((te,i)=><p key={te}>{te} µs · {s.reliability?.changes_pct[i]?.toFixed(1) ?? uiText("fallo")} %</p>)}
        </details>:uiText("Sin evaluar")}</td>
      </tr>)}</tbody></table>
    <PredictionTable fit={fit}/>
    {fit.sectors[0]?.reliability && <p className="my-2 text-xs">
      {uiText("Fiabilidad experimental independiente de magnitud ·")} {fit.sectors.filter(s=>s.reliability?.reliable).length}/{fit.sectors.length} {uiText("regiones. Se exige estabilidad y un cambio máximo de")} {fit.sectors[0].reliability.limit_pct} {uiText("% al retirar cada eco. Abre el resultado para revisar las causas.")}
    </p>}
    {fit.sectors[0]?.components && <section className="my-4">
      <h4 className="font-semibold">{uiText("Fiabilidad por componente")}</h4>
      <p className="mb-2 text-xs">{uiText("Cada T2* se evalúa con sus propios controles. Abre una celda para revisar los motivos.")}
        {fit.sectors.length>1?uiText(" La grasa comparte un T2* entre sectores. La amplitud cortical se comprueba por sector."):''}</p>
      <table className="w-full text-left text-xs"><thead><tr><th>{uiText("Región")}</th>
        {(['bw','pw','fat'] as const).map(k=><th key={k}>{uiText(({bw:'Ligada',pw:'Poro',fat:'Grasa'})[k])} · {fit.sectors.filter(s=>s.components?.[k].reliable).length}/{fit.sectors.length}</th>)}
      </tr></thead><tbody>{fit.sectors.map(s=><tr key={s.name} className="border-t align-top"><td>{s.name}</td>
        {(['bw','pw','fat'] as const).map(k=>{
          const v=s.components?.[k];
          return <td key={k} className="p-2">{v?<details>
            <summary className={v.reliable?'cursor-pointer font-semibold text-emerald-700 dark:text-emerald-300':'cursor-pointer font-semibold text-amber-800 dark:text-amber-300'}>
              {v.reliable?uiText("Fiable"):uiText("Revisar")} · {ms(k==='fat'?fit.fat.us:s[k].us)} ms</summary>
            {v.reasons.map(msg=><p key={msg}>{uiText(msg)}</p>)}
            <p>{uiText("DE log ·")} {(k==='fat'?fit.fat:s[k]).local_sd?.toFixed(3)??'—'}</p>
            <p>{uiText("Frecuencia · cambio máximo")} {v.max_frequency_pct?.toFixed(1)??'—'} %</p>
            <p>{uiText("Omisión de eco ·")} {v.maximum_pct?.toFixed(1)??'—'} % a {v.worst_te_us??'—'} µs</p>
          </details>:uiText("Sin evaluar")}</td>;
        })}</tr>)}</tbody></table>
    </section>}
    {fit.sectors[0]?.sensitivity && <details className="my-2">
      <summary>{uiText("Incertidumbre de la frecuencia y B₀ · umbral")} {fit.engine.frequency_limit_pct} %</summary>
      <p>{uiText("DE supuesta de grasa")} {fit.engine.frequency_sd_hz} {uiText("Hz · DE local conjunta")} {fit.frequency_sd_fitted_hz?.toFixed(2) ?? '—'} Hz</p>
      {fit.sectors.map(s=><p key={s.name}>{s.name} {uiText("· DE log de poro con frecuencia fija")} {s.pw.conditional_sd?.toFixed(3) ?? '—'} {uiText("· conjunta")} {s.pw.local_sd?.toFixed(3) ?? '—'}</p>)}
    </details>}
    <p className="text-xs">{uiText("IC locales aproximados. La estabilidad numérica no acredita la fiabilidad de una componente. Una ROI heterogénea puede dar intervalos estrechos y estimaciones sesgadas.")}</p>
    {fit.engine.repeats>1&&<div className="my-3">
      <strong>{uiText("Repeticiones · mismos ecos y diferentes inicializaciones")}</strong>
      <p>{uiText("Mediana [Q1, Q3] en ms de las ejecuciones convergentes. La dispersión mide estabilidad del optimizador.")}</p>
      {fit.sectors.map(s=><details key={s.name}><summary>{s.name} · {(['bw','pw'] as const).map(k=>{
        const run=s.runs?.[k], q=run?.quartiles;
        return (k==='bw'?'Corta ':'Larga ')+(q?ms(q[1])+' ['+ms(q[0])+', '+ms(q[2])+']':'sin convergencia');
      }).join(' · ')} · {s.runs?.pw.converged}/{fit.engine.repeats}</summary>
      {s.samples?<><p>{s.samples.filter(r=>r.reliable).length} {uiText("de")} {s.samples.length} {uiText("ejecuciones fiables · La primera es la referencia.")}</p>
        <table className="w-full text-right"><thead><tr>{['#','Semilla','Ligada (ms)','Poro (ms)','DE log','Grasa (ms)','B₀ (Hz)','Conjunta','Ligada','Poro','Grasa'].map(v=><th key={v}>{uiText(v)}</th>)}</tr></thead>
        <tbody>{s.samples.map(r=><tr key={r.index}><td>{r.index}</td><td>{r.seed}</td><td>{ms(r.bw_us)}</td>
          <td>{ms(r.pw_us)}</td><td>{r.sd?.toFixed(3)??'—'}</td><td>{ms(r.fat_us)}</td><td>{r.hz.toFixed(2)}</td>
          <td title={r.reasons.join(' · ')}>{!r.converged?uiText("Sin convergencia"):r.reliable?uiText("Fiable"):uiText("Revisar")}</td>
          {[r.reliable_bw,r.reliable_pw,r.reliable_fat].map((v,j)=><td key={j}>{v==null?'—':v?uiText("Fiable"):uiText("Revisar")}</td>)}</tr>)}</tbody></table></>
        :s.runs?.pw.values.map((v,i)=><p key={i}>#{i+1} {uiText("· corta")} {ms(s.runs?.bw.values[i])} {uiText("· larga")} {ms(v)}</p>)}
      </details>)}
    </div>}
    <details><summary>{uiText("Perfiles de ambas aguas y dispersión entre arranques")}</summary>
      {fit.sectors.map(s=><div key={s.name}>{(['bw','pw'] as const).map(k=><p key={k}>{s.name} · {k==='bw'?uiText("corta"):uiText("larga")} {uiText("· desviación máxima log")} {s[k].spread?.toFixed(4) ?? '—'} {uiText("· DE por mapa")} {s[k].map_sd?.toFixed(4) ?? '—'} {uiText("· puntos en ms (Δ penalizado)")} {s.profiles[k].flat().map(p=>ms(p.us)+' ('+(p.ok?p.delta.toFixed(2):'fallo')+')').join(', ')}</p>)}</div>)}
    </details>
  </section>;
}
