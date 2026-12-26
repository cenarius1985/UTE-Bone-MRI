'use client';

import { useUiText } from 'components/Language';
/**
 * SimPanel — Paso 4. Parámetros de simulación y botón de ejecución.
 * gpu (si hay GPU disponible), auto_reconstruct y reconSize opcional.
 */

import { MdMemory, MdPlayArrow } from 'react-icons/md';

export interface SimParams {
  gpu: boolean;
  auto_reconstruct: boolean;
  reconSize?: [number, number];
}

interface Props {
  value: SimParams;
  onChange: (p: SimParams) => void;
  onRun: () => void;
  running: boolean;
  gpuAvailable: boolean;
}

function Toggle({
  checked,
  onChange,
  label,
  hint,
  disabled,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  hint?: string;
  disabled?: boolean;
}) {
  const uiText = useUiText();
  return (
    <label className={`flex items-start gap-3 ${disabled ? 'opacity-50' : 'cursor-pointer'}`}>
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-1 accent-brand-500"
      />
      <div>
        <p className="text-sm font-medium text-navy-700 dark:text-white">{uiText(label)}</p>
        {hint && <p className="text-xs text-gray-500">{uiText(hint)}</p>}
      </div>
    </label>
  );
}

export default function SimPanel({ value, onChange, onRun, running, gpuAvailable }: Props) {
  const uiText = useUiText();
  const recon = value.reconSize ?? [102, 102];

  return (
    <div className="flex flex-col gap-5">
      <p className="text-sm text-gray-600 dark:text-gray-400">
        {uiText("Configura y lanza la simulación de Bloch.")}
      </p>

      <Toggle
        checked={value.gpu && gpuAvailable}
        disabled={!gpuAvailable}
        onChange={(v) => onChange({ ...value, gpu: v })}
        label={
          gpuAvailable ? uiText("Usar GPU (CUDA)") : uiText("Usar GPU (no disponible en este host)")
        }
        hint={
          gpuAvailable
            ? uiText("Mucho más rápida una vez compilados los kernels (la 1ª vez tarda por el JIT).")
            : uiText("El servicio no detecta GPU; se usará CPU.")
        }
      />

      <Toggle
        checked={value.auto_reconstruct}
        onChange={(v) => onChange({ ...value, auto_reconstruct: v })}
        label={uiText("Reconstruir automáticamente")}
        hint={uiText("Genera la imagen (NUFFT) al terminar la simulación.")}
      />

      {value.auto_reconstruct && (
        <div className="flex items-center gap-3">
          <span className="text-sm font-medium text-navy-700 dark:text-white">{uiText("Tamaño de reconstrucción")}</span>
          <input
            type="number"
            value={recon[0]}
            onChange={(e) => onChange({ ...value, reconSize: [Number(e.target.value), recon[1]] })}
            className="w-20 rounded-xl border border-gray-200 px-3 py-2 text-sm dark:border-navy-600 dark:bg-navy-800 dark:text-white"
          />
          <span className="text-gray-500">×</span>
          <input
            type="number"
            value={recon[1]}
            onChange={(e) => onChange({ ...value, reconSize: [recon[0], Number(e.target.value)] })}
            className="w-20 rounded-xl border border-gray-200 px-3 py-2 text-sm dark:border-navy-600 dark:bg-navy-800 dark:text-white"
          />
          <span className="text-xs text-gray-500">{uiText("px (opcional; por defecto lo decide la secuencia)")}</span>
        </div>
      )}

      <button
        onClick={onRun}
        disabled={running}
        className={`mt-2 inline-flex items-center justify-center gap-2 rounded-xl px-5 py-3 text-sm font-semibold text-white transition-colors ${
          running ? 'bg-gray-400' : 'bg-brand-500 hover:bg-brand-600'
        }`}
      >
        {running ? (
          <>
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-white border-t-transparent" />
            {uiText("Simulando…")}
          </>
        ) : (
          <>
            {value.gpu && gpuAvailable ? <MdMemory className="h-5 w-5" /> : <MdPlayArrow className="h-5 w-5" />}
            {uiText("Simular")}
          </>
        )}
      </button>
    </div>
  );
}
