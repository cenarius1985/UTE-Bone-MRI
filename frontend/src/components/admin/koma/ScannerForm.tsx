'use client';

import { useUiText } from 'components/Language';
/**
 * ScannerForm — Paso 1. Parámetros del escáner.
 * (Fase E) Precarga los valores reales de Scanner() desde GET /scanner/default;
 * editables. El backend (build_scanner) acepta overrides de B0 / Gmax / Smax.
 */

import { useEffect, useState } from 'react';

import { KomaService } from 'services/koma.service';
import type { ScannerSpec } from 'types/koma.types';

interface Props {
  value: ScannerSpec;
  onChange: (s: ScannerSpec) => void;
}

// Fallback si el endpoint no responde — Siemens MAGNETOM Free.Max (0.55 T):
// B0 = 0.55 T, Gmax = 0.018 T/m (18 mT/m), Smax = 30 T/m/s.
const FALLBACK = { B0: 0.55, Gmax: 0.018, Smax: 30 };

const FIELDS: { key: 'B0' | 'Gmax' | 'Smax'; label: string; unit: string; step: number }[] = [
  { key: 'B0', label: 'Campo principal B₀', unit: 'T', step: 0.1 },
  { key: 'Gmax', label: 'Gradiente máximo Gmax', unit: 'T/m', step: 0.01 },
  { key: 'Smax', label: 'Slew rate máximo Smax', unit: 'T/m/s', step: 5 },
];

export default function ScannerForm({ value, onChange }: Props) {
  const uiText = useUiText();
  const [defaults, setDefaults] = useState<Record<string, number>>(FALLBACK);

  useEffect(() => {
    KomaService.scannerDefault()
      .then((d) => setDefaults(d))
      .catch(() => setDefaults(FALLBACK));
  }, []);

  const set = (k: string, v: string) => {
    const num = v === '' ? undefined : Number(v);
    onChange({ ...value, [k]: num });
  };

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-gray-600 dark:text-gray-400">
        {uiText("Configura el escáner. Los valores se precargan con el equipo")} <strong>Siemens MAGNETOM Free.Max (0.55&nbsp;T)</strong>{uiText("; edítalos si lo necesitas.")}
      </p>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {FIELDS.map((f) => (
          <label key={f.key} className="flex flex-col gap-1">
            <span className="text-sm font-medium text-navy-700 dark:text-white">{uiText(f.label)}</span>
            <div className="flex items-center gap-2">
              <input
                type="number"
                step={f.step}
                value={value[f.key] ?? defaults[f.key] ?? FALLBACK[f.key]}
                onChange={(e) => set(f.key, e.target.value)}
                className="w-full rounded-xl border border-gray-200 bg-white/0 px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-navy-600 dark:text-white"
              />
              <span className="text-xs text-gray-500">{uiText(f.unit)}</span>
            </div>
          </label>
        ))}
      </div>
    </div>
  );
}
