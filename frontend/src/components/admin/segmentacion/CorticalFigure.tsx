'use client';

import { useEffect, useState } from 'react';
import { SegmentacionService } from 'services/segmentacion.service';
import type { PerpendicularRequest, PerpendicularResponse } from 'types/segmentacion.types';

interface Props {
  req: PerpendicularRequest;
  result: PerpendicularResponse;
  lang: 'es'|'en';
  choose: (i: number|null) => void;
}

export default function CorticalFigure({req,result,lang,choose}: Props) {
  const t = (es: string,en: string) => lang === 'es' ? es : en;
  const [image,setImage] = useState<{key:string; url:string}>();
  const [failed,setFailed] = useState(false);
  const [downloading,setDownloading] = useState(false);
  const key = JSON.stringify(req);
  const saved = result.thk_id || '';
  const idx = req.detail_index ?? result.representative_index;
  const valid = result.profiles.filter(p=>p.status==='valid');
  const ok = valid.some(p=>p.index===idx);
  useEffect(()=>{
    setFailed(false);
    if (!ok) return;
    const control = new AbortController();
    let url = '';
    const timer = window.setTimeout(()=>{
      SegmentacionService.figurePerpendicular(JSON.parse(key),lang,'preview',saved,control.signal)
        .then(blob=>{
          if (control.signal.aborted) return;
          url=URL.createObjectURL(blob);
          setImage({key:lang+saved+key,url});
        }).catch(()=>{ if (!control.signal.aborted) setFailed(true); });
    },300);
    return ()=>{ window.clearTimeout(timer); control.abort(); if(url) URL.revokeObjectURL(url); };
  },[key,lang,ok,saved]);
  async function download(fmt:'pdf'|'png') {
    setDownloading(true);
    try {
      const blob = await SegmentacionService.figurePerpendicular(req,lang,fmt,saved);
      const a = document.createElement('a');
      a.href=URL.createObjectURL(blob);
      a.download='CtTh-'+(idx+1)+'.'+fmt;
      a.click();
      window.setTimeout(()=>URL.revokeObjectURL(a.href),30000);
    } catch { setFailed(true); }
    finally { setDownloading(false); }
  }
  return (
    <section className="space-y-3 rounded-lg border border-gray-200 bg-white p-4 text-sm text-gray-800">
      <div className="flex flex-wrap items-center gap-3">
        <strong>{t('Figura 2 · Grosor cortical','Figure 2 · Cortical thickness')}</strong>
        <label>{t('Perfil','Profile')}{' '}
          <select className="rounded border bg-white p-1" value={ok ? idx : ''} onChange={e=>choose(Number(e.target.value))}>
            {!ok && <option value="" disabled>{t('Elige un perfil válido','Choose a valid profile')}</option>}
            {valid.map(p=><option key={p.index} value={p.index}>{p.index+1} · {p.thickness_mm?.toFixed(2)} mm</option>)}
          </select>
        </label>
        <button type="button" className="text-blue-700 underline" onClick={()=>choose(null)}>
          {t('Representativo','Representative')}
        </button>
        <div className="ml-auto flex gap-2">
          {(['png','pdf'] as const).map(fmt=><button key={fmt} type="button"
            className="rounded border border-gray-300 px-3 py-1 font-semibold disabled:opacity-40"
            onClick={()=>download(fmt)} disabled={!ok||downloading||image?.key!==lang+saved+key}>
            {fmt.toUpperCase()}
          </button>)}
        </div>
      </div>
      {failed && <p role="alert">{t('No se pudo generar la figura. Revisa el perfil.','Could not render the figure. Check the profile.')}</p>}
      {ok && (image?.key===lang+saved+key ?
        // eslint-disable-next-line @next/next/no-img-element
        <img className="w-full" src={image.url} alt={t('Imagen, señal y grosor del tramo','Image, signal and thickness along the segment')} /> :
        !failed && <p role="status">{t('Preparando la figura…','Rendering figure…')}</p>)}
      <p className="text-xs text-gray-600">{t(
        'El naranja enlaza el perfil con su grosor. Los puntos llenos entran en el cálculo. La línea morada indica el resultado y las discontinuas, ±1 DE cuando corresponde.',
        'Orange links the profile to its thickness. Filled points enter the calculation. Purple shows the estimate and dashed lines show ±1 SD when applicable.')}</p>
    </section>
  );
}
