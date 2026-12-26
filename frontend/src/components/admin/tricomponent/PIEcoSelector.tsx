'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * PIEcoSelector
 * =============
 * Selector de los dos tiempos de eco del PI CLÁSICO dual-eco
 * (S(TE_largo)/S(TE_corto)·100 — Rajapakse 2015 / Jerban 2023, ver
 * docs/formulas_indice_porosidad.md).
 *
 * Los TEs se eligen POR ESTUDIO de la rejilla del propio análisis: si el
 * protocolo cambia, las opciones cambian solas. Defaults canónicos a 0,55 T:
 * corto = primer UTE (TE mínimo), largo = eco más cercano a 12.200 µs (el
 * primer en-fase agua-grasa a 82 Hz). La última elección queda sticky por
 * localStorage — es una preferencia de exportación, no un supuesto del ajuste,
 * así que NO toca el perfil de priors de Parse.
 */

import { tesDisponibles } from 'components/admin/tricomponent/metricasExport';

/** TE largo canónico a 0,55 T: primer en-fase agua-grasa (1/82 Hz ≈ 12,2 ms). */
export const TE_LARGO_CANONICO_US = 12_200;

const LS_CORTO = 'analisis-t2.pi.teCortoUs';
const LS_LARGO = 'analisis-t2.pi.teLargoUs';

export interface PIConfig {
  teCortoUs: number;
  teLargoUs: number;
}

function ecoMasCercano(tes: number[], objetivo: number): number {
  return tes.reduce((best, t) =>
    Math.abs(t - objetivo) < Math.abs(best - objetivo) ? t : best);
}

/** El valor guardado en el navegador; null si no hay nada guardado. */
function leerGuardado(clave: string): string | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage.getItem(clave);
  } catch {
    return null;   // sin localStorage (servidor, pruebas): quedan los canónicos
  }
}

/**
 * El TE guardado, o null si no hay ninguno.
 *
 * `Number(null)` es 0 —y 0 es un TE «finito»—: leído así, el navegador SIN
 * preferencia guardada daba «el eco más cercano a 0» para los dos TEs, y el
 * largo caía al ÚLTIMO eco de la rejilla (25 ms) en vez del canónico de 12,2 ms.
 */
function teGuardado(raw: string | null): number | null {
  if (raw == null || raw.trim() === '') return null;
  const v = Number(raw);
  return isFinite(v) ? v : null;
}

/** Defaults canónicos + sticky validado contra la rejilla disponible: si el
 *  TE guardado ya no existe (protocolo nuevo), se ajusta al eco más cercano.
 *
 *  `leer` es de dónde sale la preferencia guardada (el navegador); se recibe
 *  para poder probar los tres casos: sin preferencia, con una válida y con una
 *  que ya no está en la rejilla. */
export function cargarPIConfig(
  datosTeUs: number[],
  leer: (clave: string) => string | null = leerGuardado,
): PIConfig | null {
  const tes = tesDisponibles(datosTeUs);
  if (tes.length < 2) return null;   // sin rejilla no hay PI dual-eco
  let teCorto = tes[0];
  let teLargo = ecoMasCercano(tes, TE_LARGO_CANONICO_US);
  const corto = teGuardado(leer(LS_CORTO));
  const largo = teGuardado(leer(LS_LARGO));
  if (corto !== null) teCorto = ecoMasCercano(tes, corto);
  if (largo !== null) teLargo = ecoMasCercano(tes, largo);
  if (teCorto === teLargo) teLargo = tes[tes.length - 1];
  return { teCortoUs: teCorto, teLargoUs: teLargo };
}

function guardarPIConfig(cfg: PIConfig) {
  try {
    localStorage.setItem(LS_CORTO, String(cfg.teCortoUs));
    localStorage.setItem(LS_LARGO, String(cfg.teLargoUs));
  } catch { /* best-effort */ }
}

function fmtTe(us: number): string {
  return us >= 1000 ? `${(us / 1000).toLocaleString(currentRegion(), { minimumFractionDigits: 3 })} ms`
                   : `${us} µs`;
}

interface Props {
  tes: number[];
  config: PIConfig;
  onChange: (next: PIConfig) => void;
}

export default function PIEcoSelector({ tes, config, onChange }: Props) {
  const uiText = useUiText();
  if (tes.length < 2) return null;
  const invertido = config.teLargoUs <= config.teCortoUs;

  const select = (value: number, key: 'teCortoUs' | 'teLargoUs', label: string) => (
    <label className="flex items-center gap-1.5 text-xs">
      <span className="text-gray-500 dark:text-gray-400">{uiText(label)}</span>
      <select
        value={value}
        onChange={e => {
          const next = { ...config, [key]: Number(e.target.value) } as PIConfig;
          guardarPIConfig(next);
          onChange(next);
        }}
        className="rounded border border-gray-300 bg-white px-2 py-1 text-xs dark:border-navy-600 dark:bg-navy-800 dark:text-gray-200"
      >
        {tes.map(t => <option key={t} value={t}>{fmtTe(t)}</option>)}
      </select>
    </label>
  );

  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-3">
        {select(config.teCortoUs, 'teCortoUs', 'TE corto')}
        <span className="text-gray-300">→</span>
        {select(config.teLargoUs, 'teLargoUs', 'TE largo')}
      </div>
      {invertido && (
        <p className="text-[11px] text-red-500">
          {uiText("⚠ El TE largo debe ser mayor que el corto — así el PI sale > 100 %.")}
        </p>
      )}
      <p className="text-[11px] text-gray-400">
        {uiText("PI clásico dual-eco · magnitud cruda · biomarcador campo-específico (largo canónico: 12,2 ms, en-fase a 0,55 T)")}
      </p>
    </div>
  );
}
