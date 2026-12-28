import { useEffect, useState } from 'react';
import { KomaService } from 'services/koma.service';
import type { EpiParams, EpiCheck } from 'types/koma.types';
import { useUiText } from 'components/Language';

export const fullEpi: EpiParams = {
  Nx: 128, Ny: 392, nSlices: 10, nRepetitions: 4, fov: 0.256, alpha: 90,
  sliceThickness: 0.003, sliceGap: 0.0005, TI_ms: 0, TE_ms: 0, TR_ms: 0,
  roDuration: 0.00126, rfDuration: 0.003, oversampleFactor: 4, maxSlew: 30, pfEighths: 8,
};
export const smallEpi = { ...fullEpi, Nx: 32, Ny: 32, nSlices: 1, nRepetitions: 1 };

type Props = {
  value: EpiParams;
  disabled: boolean;
  onChange: (params: EpiParams) => void;
  onReady: (valid: boolean) => void;
};

export default function EpiControls({value, disabled, onChange, onReady}: Props) {
  const t = useUiText();
  const fields: [keyof EpiParams, string, number, number, number, number?][] = [
    ['Nx', 'Nx', 4, 512, 1], ['Ny', 'Ny', 2, 1024, 2],
    ['nSlices', t('Cortes'), 1, 64, 1],
    ['nRepetitions', t('Repeticiones'), 1, 64, 1],
    ['fov', 'FOV (mm)', 40, 1000, 1, 1000],
    ['sliceThickness', t('Grosor (mm)'), 1, 50, 0.1, 1000],
    ['sliceGap', t('Separación (mm)'), 0, 50, 0.1, 1000],
    ['alpha', 'α (°)', 1, 180, 1],
    ['rfDuration', 'RF (ms)', 1, 10, 0.01, 1000],
    ['roDuration', t('Meseta Gx (ms)'), 0.4, 10, 0.01, 1000],
    ['oversampleFactor', t('Sobremuestreo ADC'), 1, 10, 1],
    ['maxSlew', t('Límite de slew (T/m/s)'), 1, 30, 0.1],
    ['TI_ms', 'STIR · TI (ms)', 0, 1000, 0.01],
    ['TE_ms', 'TE (ms)', 0, 10000, 0.01],
    ['TR_ms', 'TR (ms)', 0, 600000, 0.01],
  ];
  const [check, setCheck] = useState<EpiCheck>();
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    onReady(false);
    setCheck(undefined);
    setError('');
    const timer = setTimeout(async () => {
      try {
        const result = await KomaService.checkEpi(value);
        if (!active) return;
        setCheck(result);
        onReady(!(value.TE_ms > 0 && value.TE_ms < result.minTE_ms - 1e-8) &&
          !(value.TR_ms > 0 && value.TR_ms < result.minTR_ms - 1e-8));
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : 'epi_limits');
      }
    }, 300);
    return () => { active = false; clearTimeout(timer); };
  }, [value, onReady]);
  const lowTE = check && value.TE_ms > 0 && value.TE_ms < check.minTE_ms - 1e-8;
  const lowTR = check && value.TR_ms > 0 && value.TR_ms < check.minTR_ms - 1e-8;
  const field = fields.find(([key]) => key === error);
  return (
    <fieldset disabled={disabled} className="w-full space-y-3 text-navy-700 dark:text-white">
      <div className="flex flex-wrap gap-4 text-brand-500">
        <button type="button" onClick={() => onChange({ ...smallEpi })}>{t('Simular 32 × 32, un corte')}</button>
        <button type="button" onClick={() => onChange({ ...fullEpi })}>{t('Protocolo de 10 cortes')}</button>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        <label className="flex flex-col gap-1 text-xs">
          Fourier · ky
          <select className="rounded border bg-white p-2 text-sm dark:bg-navy-700"
            value={value.pfEighths} onChange={e => onChange({...value, pfEighths: Number(e.target.value)})}>
            {[8, 7, 6, 5].map(n => <option key={n} value={n}>{n}/8 · {n === 8 ? 'FFT' : 'POCS'}</option>)}
          </select>
        </label>
        {fields.map(([key, label, min, max, step, factor = 1]) => (
          <label key={key} className="flex flex-col gap-1 text-xs">
            {label}
            <input className="w-full rounded border bg-white p-2 text-sm dark:bg-navy-700"
              type="number" min={min} max={max} step={step}
              value={Number.isFinite(value[key]) ? Number((value[key]*factor).toFixed(6)) : ''}
              onChange={e => onChange({...value, [key]: e.target.valueAsNumber / factor})} />
          </label>
        ))}
      </div>
      <p>{t('TI 0 desactiva STIR. TE y TR en 0 usan el mínimo. Sobremuestreo permitido 1, 2, 4, 5 o 10.')}</p>
      {value.TI_ms > 0 && <p>{t('TI experimental. STIR también atenúa tejidos con T1 similar al de la grasa.')}</p>}
      <div aria-live="polite" className="rounded-lg bg-gray-50 p-3 dark:bg-navy-800">
        {error ? <p role="alert" className="text-red-600">{t('Protocolo no válido o cálculo no disponible.')} {field?.[1]}</p>
          : !check ? t('Recalculando tiempos y slew…') : (
          <>
            <p>TE {check.TE_ms.toFixed(3)} ms · TR {check.TR_ms.toFixed(3)} ms · ESP {check.spacing_ms.toFixed(3)} ms · ADC {check.samples} · ky {check.lines}/{value.Ny}</p>
            <p>TE min {check.minTE_ms.toFixed(3)} ms · TR min {check.minTR_ms.toFixed(3)} ms</p>
            <p>Slew Gx / Gy / Gz · {check.slew.map(n => n.toFixed(2)).join(' / ')} T/m/s</p>
            <p>{t('Slew de lectura')} {check.readout_slew.toFixed(2)} T/m/s · {t('Límite')} {check.limit} T/m/s</p>
            {Math.max(...check.slew) >= 0.95*check.limit && <p className="font-semibold text-amber-700 dark:text-amber-300">
              {t('Atención. El pico alcanza al menos el 95 % del límite de slew.')}
            </p>}
            {(lowTE || lowTR) && <p role="alert" className="text-red-600">
              {lowTE && 'TE '} {lowTR && 'TR '} {t('Por debajo del mínimo. Aumenta el tiempo o usa 0.')}
            </p>}
          </>
        )}
      </div>
    </fieldset>
  );
}

export function EpiGenerator({onSaved}: {onSaved: (id: string) => void}) {
  const t = useUiText();
  const [value, setValue] = useState(fullEpi);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [files, setFiles] = useState<Awaited<ReturnType<typeof KomaService.exportEpi>>>();
  const generate = async () => {
    setBusy(true);
    setFailed(false);
    try {
      const saved = await KomaService.exportEpi(value);
      setFiles(saved);
      onSaved(saved.job_id);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mt-4 space-y-3 text-sm">
      <EpiControls value={value} onReady={setReady} disabled={busy} onChange={p => {
        setReady(false); setFailed(false); setFiles(undefined); setValue(p);
      }} />
      <div className="flex flex-wrap gap-4 text-brand-500">
        <button type="button" disabled={!ready || busy} onClick={generate}
          className="rounded bg-brand-500 px-4 py-2 text-white disabled:opacity-40">
          {busy ? t('Generando EPI…') : t('Exportar protocolo EPI')}
        </button>
        {files && <><a download href={files.seq_url}>.seq</a>
          <a download href={files.trajectory_url}>k-space (.npz)</a>
          <a download href={files.metadata_url}>metadata.json</a>
          <a href="#history">{t('Ver historial')}</a></>}
        {failed && <p role="alert" className="text-red-500">{t('No se pudo generar la secuencia EPI.')}</p>}
      </div>
    </div>
  );
}
