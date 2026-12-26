import { useUiText } from 'components/Language';
import { useEffect, useState } from 'react';
import {FieldPreparation} from '../tricomponent/FieldPreparation';
import { SectorSelector } from './SectorSelector';
import { engineDefaults } from 'types/t2Engine';
import { BancoService } from 'services/banco.service';
import type { RegionalResult } from 'types/banco.types';
import JointPanel from './JointPanel';

import { UnifiedPanel } from '../tricomponent/UnifiedPanel';
export default function RegionalPanel({ floor, ceiling, hz, engine }: {
  engine?: import('types/t2Engine').Engine;
  floor: number; ceiling: number; hz: number;
}) {
  const uiText = useUiText();
  useEffect(() => { setResult(null); }, [engine, floor, ceiling, hz]);
  const [selected,setSelected]=useState([0,1,2,3,4,5,6,7]);
  const [runs,setRuns]=useState(engine?.repeats??1);
  useEffect(()=>{setRuns(engine?.repeats??1);},[engine?.repeats]);
  const [hierarchical, setHierarchical] = useState(false);
  const [fieldmap, setFieldmap] = useState(false);
  const [simShape, setSimShape] = useState('six');
  const [gradient, setGradient] = useState(18);
  const [phase, setPhase] = useState(false);
  const [sign, setSign] = useState(-1);
  const [spread, setSpread] = useState(15);
  const [span, setSpan] = useState(120);
  const [simField, setSimField] = useState(8);
  const [tau, setTau] = useState(.25);
  const [pw, setPw] = useState<number[]>(Array(8).fill(6000));
  const [clock, setClock] = useState(true);
  const [maps, setMaps] = useState<Awaited<ReturnType<typeof BancoService.mapasRegionales>>>([]);
  const [map, setMap] = useState('');
  useEffect(() => {
    BancoService.mapasRegionales().then(setMaps).catch(() => setError('No se pudieron consultar las segmentaciones.'));
  }, []);
  const currentMap=maps.find(entry=>entry.id===map);
  const [angle, setAngle] = useState(180);
  const [clockwise, setClockwise] = useState(true);
  const [bw, setBw] = useState([280, 1200, 2200, 800, 400, 1600, 1000, 600]);
  const [seed, setSeed] = useState(0);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<RegionalResult | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const names = clock ? Array.from({length: 8}, (_,i) => `S${i} · ${i*45}–${i*45+45}°`) : ['Anterior', 'Posterior', 'Medial', 'Lateral'];
  const field = 'block w-full rounded border p-2 dark:bg-navy-900';
  async function run() {
    setBusy(true); setError(''); setResult(null);
    try {
      const enabled = clock && (engine || runs>1 || selected.length<8) ? {...(engine??engineDefaults),repeats:runs} : undefined;
      const usePhase = clock && (!!enabled || (hierarchical && phase));
      const spatial = { selected: enabled?selected:undefined, engine: enabled, use_phase: usePhase, use_fieldmap: usePhase && fieldmap, ...(usePhase ? {
        phase_sign: sign, b0_sd_hz: spread, b0_span_hz: span,
      } : {}), hierarchical: clock && hierarchical, spatial_tau: clock && hierarchical ? tau : .25 };
      if (map) {
        setResult(await BancoService.desdeMapa({...spatial, id: map, hz, free:[floor, ceiling]}));
        return;
      }
      const source = file ? { ...JSON.parse(await file.text()), synthetic: false }
        : { synthetic: true, seed, sim_b0_hz: simField, sim_six: !!enabled && simShape!=='single', sim_weights: enabled && simShape==='variable'?[.13,.60,.16,.01,.04,.06]:undefined, sim_gradient_hz: usePhase && (enabled?.use_fieldmap ?? fieldmap) ? gradient : 0, sigma: 2, pw_by_sector: pw.slice(0,names.length), bw: bw.slice(0,names.length) };
      setResult(await BancoService.regional({ ...source, ...spatial, mode: clock ? "clock8" : "anatomical4", hz, anterior_deg: angle,
        lateral_clockwise: clockwise, free: [floor, ceiling] }));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo ajustar');
    } finally { setBusy(false); }
  }
  return (
    <details className="my-4 rounded-xl bg-white p-5 text-sm dark:bg-navy-800">
      <summary className="cursor-pointer font-semibold">{uiText("Cortical regional · reloj de Mapas T2")}</summary>
      <p className="my-3">{uiText("Banda común")} {floor / 1000}–{ceiling / 1000} {uiText("ms, editable en los priors. El reloj alinea la punta del hueso con 0° y numera ocho sectores de 45° en sentido horario.")}</p>
      <fieldset disabled={busy} className="space-y-3">
        <label className="block">{uiText("Fuente de la máscara")}
          <select className={field} value={map} onChange={e => {setMap(e.target.value); setClock(true); setResult(null);}}>
            <option value="">{uiText("Simulador o archivo JSON")}</option>
            {maps.map(m => <option key={m.id} value={m.id}>{m.date} · {m.study} · {m.algorithm} · {m.id}</option>)}
          </select>
        </label>
        {currentMap?.folder&&clock&&(engine?.use_fieldmap??(hierarchical&&phase&&fieldmap))&&
          <FieldPreparation series={{date:currentMap.date,folder:currentMap.folder,algorithms:[currentMap.algorithm]}} tesla={engine?.tesla??.55}/>}
        {!map && <>
        <label className="block">{uiText("Distribución")}
          <select className={field} value={String(clock)} onChange={e => {setClock(e.target.value === 'true');setResult(null);}}>
            <option value="true">{uiText("Reloj de Mapas T2 · 8 sectores")}</option>
            <option value="false">{uiText("Anatómica manual · 4 sectores")}</option>
          </select>
        </label>
        {!clock && <div className="grid grid-cols-2 gap-3">
          <label>{uiText("Dirección anterior (°)")}<input className={field} type="number" min="-360" max="360"
            value={angle} onChange={e => setAngle(+e.target.value)} /></label>
          <label>{uiText("Lateral desde anterior")}<select className={field} value={String(clockwise)}
            onChange={e => setClockwise(e.target.value === 'true')}>
            <option value="true">{uiText("90° horario")}</option><option value="false">{uiText("90° antihorario")}</option>
          </select></label>
        </div>}
        <label className="block">{uiText("Datos espaciales JSON opcionales · sin archivo se simula un corte")}
          <input className={field} type="file" accept=".json" onChange={e => setFile(e.target.files?.[0] ?? null)} />
        </label>
        <p>{uiText("Para datos propios incluye te (µs), sigma, marrow y pixels con filas [x,y,señal por eco…].")} {clock ? uiText("Incluye marrow_xy con las coordenadas [x,y] de la máscara medular.") : uiText("Incluye center [x,y] y spacing [dx,dy].")}</p>
        {!file && <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {names.map((name, i) => <label key={name}>{name} BW (µs)
            <input className={field} type="number" min="1" value={bw[i]}
              onChange={e => setBw(bw.map((v,j) => j === i ? +e.target.value : v))} /></label>)}
          {names.map((name, i) => <label key={'pw'+name}>{name} PW (µs)
            <input className={field} type="number" min="1" value={pw[i]}
              onChange={e => setPw(pw.map((v,j) => j === i ? +e.target.value : v))} /></label>)}
          <label>{uiText("Semilla")}<input className={field} type="number" min="0" value={seed}
            onChange={e => setSeed(+e.target.value)} /></label>
        </div>}
        </>}
        {clock&&<>
          <SectorSelector id={map} selected={selected} change={v=>{setSelected(v);setResult(null);}}/>
          <label>{uiText("Ejecuciones por ROI (1–50)")}<input className={field} type="number" min={1} max={50} value={runs} onChange={e=>{setRuns(+e.target.value);setResult(null);}}/></label>
          {!engine&&(runs>1||selected.length<8)&&<p>{uiText("La selección parcial y las repeticiones activan el motor complejo con los valores por defecto. Para personalizarlo abre Priors del modelo. El JSON debe contener fase.")}</p>}
        </>}
        {clock && engine && <div className="space-y-2">
          <p>{uiText("Motor complejo activo. Los parámetros se editan en los priors del modelo.")}</p>
          {!map && !file && <>
            <label className="block">{uiText("Espectro generado por el simulador")}
              <select className={field} value={simShape} onChange={e=>{setSimShape(e.target.value);setResult(null);}}>
                <option value="single">{uiText("Un pico (")}{hz} Hz)</option>
                <option value="variable">{uiText("Seis picos alternativos · 13 / 60 / 16 / 1 / 4 / 6 %")}</option>
                <option value="six">{uiText("Seis picos (")}{engine.tesla} T)</option>
              </select>
            </label>
            <label>{uiText("B₀ central del fantoma (Hz)")}<input className={field} type="number" value={simField} onChange={e=>setSimField(+e.target.value)} /></label>
            {engine.use_fieldmap && <label>{uiText("Gradiente del fantoma a 22 px (Hz) · corrección con campo conocido")}<input className={field} type="number" value={gradient} onChange={e=>setGradient(+e.target.value)} /></label>}
          </>}
        </div>}
        {clock && !engine && <div className="space-y-2">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={hierarchical} onChange={e => { setHierarchical(e.target.checked); setResult(null); }} />
            {uiText("Comparar ajuste independiente y jerárquico de los ocho sectores")}
          </label>
          {hierarchical && <label className="block">{uiText("Escala entre vecinos τ (log T2* PW, 0,01–3)")}
            <input className={field} type="number" value={tau} min=".01" max="3" step=".01"
              onChange={e => setTau(+e.target.value)} />
            {uiText("Cuanto menor sea τ, mayor será el suavizado entre vecinos. S7 y S0 son vecinos. BW sigue libre.")}
          </label>}
          {hierarchical && <label className="flex items-center gap-2">
            <input type="checkbox" checked={phase} onChange={e => { setPhase(e.target.checked); setResult(null); }} />
            {uiText("Comparar magnitud con señal compleja y fase original")}
          </label>}
          {hierarchical && phase && <>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={fieldmap} onChange={e => {setFieldmap(e.target.checked); setResult(null);}} />
              {uiText("Comparar corrección por píxel ·")} {map ? uiText("B₀ hmrGC de la misma serie") : file ? uiText("pixel_b0_hz y marrow_b0_hz del JSON") : uiText("B₀ conocido del fantoma")}
            </label>
            {fieldmap && !map && !file && <label>{uiText("Variación lineal de B₀ a 22 píxeles (Hz)")}
              <input className={field} type="number" min="-100" max="100" value={gradient}
                onChange={e => {setGradient(+e.target.value); setResult(null);}} /></label>}
            <div className="grid grid-cols-2 gap-3">
              <label>{uiText("Signo de la grasa")}<select className={field} value={sign} onChange={e => setSign(+e.target.value)}>
                <option value="-1">−Δf</option><option value="1">+Δf</option>
              </select></label>
              <label>{uiText("Rango de B₀ (±Hz)")}<input className={field} type="number" min="10" max="500"
                value={span} onChange={e => setSpan(+e.target.value)} /></label>
              <label>{uiText("DE de B₀ respecto a médula (Hz, 0 desactiva)")}<input className={field} type="number" min="0" max="500"
                value={spread} onChange={e => setSpread(+e.target.value)} /></label>
              {!map && !file && <label>{uiText("B₀ simulado central (Hz)")}<input className={field} type="number" min="-500" max="500"
                value={simField} onChange={e => setSimField(+e.target.value)} /></label>}
            </div>
            <p>{uiText("Se comparan los mismos ecos complejos alineados. Para JSON incluye pixel_complex y marrow_complex en el mismo orden que las coordenadas, con las partes reales de todos los ecos seguidas de las imaginarias.")}</p>
          </>}
        </div>}
        <button type="button" className="rounded bg-brand-500 px-4 py-2 text-white" disabled={clock && (!selected.length||runs<1||runs>50||!Number.isInteger(runs))} onClick={run}>
          {busy ? uiText("Ajustando…") : uiText("Ejecutar análisis regional")}
        </button>
      </fieldset>
      {error && <p role="alert">{uiText(error)}</p>}
      {result && <div className="mt-4 space-y-3">
        <p>{uiText("Última ejecución ·")} {result.truth ? uiText("Simulación") : uiText("Datos cargados")} · {result.geometry ? uiText("Punta a {{0}}° · {{1}}", result.geometry.offset, result.geometry.warning) : uiText("Anterior {{0}}° · lateral {{1}}", result.anterior_deg, result.lateral_clockwise ? 'horario' : 'antihorario')} {uiText("· banda")} {result.free.join('–')} µs</p>
        {result.geometry && result.sectors.length===8 && <svg viewBox="-115 -115 230 230" className="mx-auto w-64" aria-label={uiText("Reloj de sectores alineado por la punta")}>
          {result.sectors.map((s, i) => {
            const a = i * Math.PI / 4, b = a + Math.PI / 4, mid = (a + b) / 2;
            return <g key={s.name}>
              <path d={`M ${95*Math.cos(a)} ${95*Math.sin(a)} A95 95 0 0 1 ${95*Math.cos(b)} ${95*Math.sin(b)} L ${42*Math.cos(b)} ${42*Math.sin(b)} A42 42 0 0 0 ${42*Math.cos(a)} ${42*Math.sin(a)}Z`} fill={i%2 ? '#175879' : '#10706b'} stroke="white" />
              <text x={68*Math.cos(mid)} y={68*Math.sin(mid)+4} textAnchor="middle" fontSize="12" fill="white">{s.name}</text>
            </g>;
          })}
          <text fill="currentColor" textAnchor="middle" fontSize="10" y="3">{uiText("Punta →")}</text>
        </svg>}
        {result.unified && <UnifiedPanel fit={result.unified} />}
        {result.hierarchical && <div className="overflow-x-auto">
          <h3 className="font-semibold">{uiText("T2* del agua de poro · ajuste jerárquico · τ")} {result.hierarchical.tau}</h3>
          <p>{uiText("Grasa compartida")} {(result.hierarchical.bm_us/1000).toFixed(2)} ms · {result.hierarchical.converged ? uiText("Convergió") : uiText("Sin convergencia")}</p>
          <table className="w-full text-right text-xs">
            <thead><tr>{['Sector','PW independiente','IC local 95 %','PW jerárquico','IC local 95 %','BW jerárquico','Controles'].map(h => <th className="p-2" key={h}>{h}</th>)}</tr></thead>
            <tbody>{result.hierarchical.sectors.map((s,i) => {
              const original = result.sectors[i].fit;
              const ms = (x: number | null) => x == null ? 'abierto' : (x/1000).toFixed(2);
              const limits = (v: typeof s.interval) => v.sd == null ? 'sin estimar' : ms(v.lower)+' – '+ms(v.upper);
              return <tr key={s.name} className="border-t">
                <td className="p-2">{s.name}</td><td>{'pw_us' in original ? ms(original.pw_us) : '—'}</td>
                <td>{limits(s.independent)}</td><td>{ms(s.pw_us)}</td><td>{limits(s.interval)}</td>
                <td>{ms(s.bw_us)}</td><td>{s.usable ? uiText("Pasa") : s.supported ? uiText("Revisar") : uiText("Sin respaldo independiente")}</td>
              </tr>;
            })}</tbody>
          </table>
          <p className="text-xs">{uiText("Tiempos en ms. Intervalos locales aproximados, condicionados a τ. Un intervalo estrecho puede deberse al suavizado. Los perfiles independientes están debajo.")}</p>
        </div>}
        {[result.phase_result, result.field_result].map((fit,index) => fit && <div key={index} className="overflow-x-auto">
          <h3 className="font-semibold">{index ? uiText("Señal compleja corregida por B₀") : uiText("Señal compleja original")}</h3>
          {!!index && result.field_result && <p>{uiText("Fuente")} {result.field_result.source} {uiText("· IC condicionado al campo estimado. Coherencia en los tres últimos ecos.")}</p>}
          <p>{fit.converged ? uiText("Convergió") : uiText("Sin convergencia")} {uiText("· T2* grasa")} {(fit.bm_us/1000).toFixed(2)} {uiText("ms · B₀ medular")} {fit.marrow_b0_hz.toFixed(1)} {uiText("Hz · DE de B₀")} {fit.b0_sd_hz || 'desactivada'} {uiText("· signo")} {fit.phase_sign}</p>
          <table className="w-full text-right text-xs">
            <thead><tr>{['Sector','PW magnitud','PW complejo','IC complejo 95 %','BW complejo','B₀ (Hz)','Fase inicial (rad)',...(index ? ['Referencia (Hz)','Coherencia antes → después'] : []),'Controles'].map(h => <th key={h} className="p-2">{h}</th>)}</tr></thead>
            <tbody>{fit.sectors.map((s,i) => {
              const ms = (v?: number | null) => v == null ? 'abierto' : (v/1000).toFixed(2);
              return <tr className="border-t" key={s.name}><td className="p-2">{s.name}</td>
                <td>{ms(result.hierarchical?.sectors[i].pw_us)}</td><td>{ms(s.pw_us)}</td>
                <td>{s.interval.sd == null ? uiText("sin estimar") : ms(s.interval.lower)+' – '+ms(s.interval.upper)}</td>
                <td>{ms(s.bw_us)}</td><td>{s.b0_hz.toFixed(1)}</td><td>{s.phase_rad.toFixed(2)}</td>
                {!!index && result.field_result && <>
                  <td>{result.field_result.reference_hz[i].toFixed(1)}</td>
                  <td>{result.field_result.coherence_before[i].toFixed(3)} → {result.field_result.coherence_after[i].toFixed(3)}</td>
                </>}
                <td>{s.field_jump ? uiText("Salto B₀") : s.usable ? uiText("Pasa") : s.interior ? uiText("Revisar") : uiText("Límite")}</td>
              </tr>;
            })}</tbody>
          </table>
          <p className="text-xs">{uiText("Tiempos en ms. La fase inicial es relativa al primer eco. Intervalos locales condicionados al suavizado. Los controles exigen respaldo independiente de magnitud.")}</p>
        </div>)}
        {result.whole&&<details><summary>{uiText("Cortical completa")}</summary><JointPanel fit={result.whole} /></details>}
        {result.sectors.map((s,i) => <details key={s.name}>
          <summary className="cursor-pointer">{names[i]} · {s.count} {uiText("píxeles")}
            {result.truth && uiText(" · BW real {{0}} µs · PW real {{1}} µs", result.truth.bw[i], result.truth.pw_by_sector[i])}
          </summary>
          <JointPanel fit={s.fit} />
        </details>)}
      </div>}
    </details>
  );
}
