'use client';

import { useUiText } from 'components/Language';
/**
 * MapasT2HistoryPanel
 * ===================
 * Panel de historial de jobs T2 (Etapa 10 lo completa con Parse Server).
 * Versión Etapa 9: placeholder informativo — recibe los ids creados en
 * la sesión actual para que el usuario pueda reabrirlos.
 */

import { MdFolder, MdOpenInNew } from 'react-icons/md';

interface HistoryItem {
  id: string;
  label: string;
  kind: 't2' | 'wf' | 'seg' | 't2w' | 't2f';
  created_at: string;
}

interface Props {
  items: HistoryItem[];
  onOpen?: (item: HistoryItem) => void;
}

const KIND_META: Record<string, { label: string; cls: string }> = {
  seg: { label: 'Segmentación', cls: 'bg-amber-100 text-amber-700' },
  t2:  { label: 'T2 (Total)',   cls: 'bg-sky-100 text-sky-700' },
  wf:  { label: 'Sep. A/G',     cls: 'bg-violet-100 text-violet-700' },
  t2w: { label: 'T2 Water',     cls: 'bg-emerald-100 text-emerald-700' },
  t2f: { label: 'T2 Fat',       cls: 'bg-orange-100 text-orange-700' },
};

export default function MapasT2HistoryPanel({ items, onOpen }: Props) {
  const uiText = useUiText();
  if (!items.length) {
    return (
      <div className="rounded-md border border-dashed border-gray-300 bg-gray-50 p-4 text-center text-xs text-gray-500 dark:bg-navy-800 dark:border-navy-600 dark:text-gray-400">
        {uiText("Sin artefactos generados en esta sesión.")}
        <br />
        <em>{uiText("(El historial persistido de todos los pacientes — Parse Server — se incorpora en Etapa 10.)")}</em>
      </div>
    );
  }
  return (
    <div className="space-y-2">
      {items.map((it) => {
        const meta = KIND_META[it.kind] ?? { label: it.kind, cls: 'bg-gray-100 text-gray-700' };
        return (
          <div
            key={it.id}
            className="flex items-center justify-between rounded border border-gray-200 bg-white px-3 py-2 dark:bg-navy-800 dark:border-navy-600"
          >
            <div className="flex items-center gap-2">
              <MdFolder className="text-gray-400" />
              <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${meta.cls}`}>
                {uiText(meta.label)}
              </span>
              <span className="font-mono text-xs text-gray-700 dark:text-gray-200">{it.id}</span>
            </div>
            <div className="flex items-center gap-3">
              <span className="text-xs text-gray-400">{it.created_at}</span>
              {onOpen && (
                <button
                  onClick={() => onOpen(it)}
                  className="inline-flex items-center gap-1 text-xs text-brand-600 hover:underline"
                >
                  {uiText("Reabrir")} <MdOpenInNew />
                </button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
