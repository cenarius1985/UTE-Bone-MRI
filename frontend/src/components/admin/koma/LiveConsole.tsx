'use client';

import { useUiText } from 'components/Language';
/**
 * LiveConsole — terminal en vivo + barra de progreso para la simulación (Fase D).
 * Recibe el texto del log acumulado (por polling de /jobs/log) y un estado.
 * El % se extrae del propio log (ProgressMeter de Koma imprime "NN%").
 */

import { useEffect, useRef } from 'react';
import { MdTerminal } from 'react-icons/md';

interface Props {
  log: string;
  running: boolean;
}

function extractProgress(log: string): number | null {
  const matches = log.match(/(\d{1,3})\s*%/g);
  if (!matches || matches.length === 0) return null;
  const last = matches[matches.length - 1];
  const n = parseInt(last, 10);
  return Number.isFinite(n) ? Math.min(100, Math.max(0, n)) : null;
}

export default function LiveConsole({ log, running }: Props) {
  const uiText = useUiText();
  const preRef = useRef<HTMLPreElement>(null);
  const pct = extractProgress(log);

  useEffect(() => {
    if (preRef.current) preRef.current.scrollTop = preRef.current.scrollHeight;
  }, [log]);

  return (
    <div className="mt-4">
      {/* Barra de progreso */}
      <div className="mb-2 flex items-center gap-3">
        <div className="h-2 flex-1 overflow-hidden rounded-full bg-gray-200 dark:bg-navy-700">
          {pct !== null ? (
            <div
              className="h-full rounded-full bg-brand-500 transition-all duration-300"
              style={{ width: `${pct}%` }}
            />
          ) : (
            running && <div className="h-full w-1/3 animate-pulse rounded-full bg-brand-400" />
          )}
        </div>
        <span className="w-20 text-right text-xs font-medium text-gray-600 dark:text-gray-300">
          {pct !== null ? `${pct}%` : running ? uiText("en curso…") : ''}
        </span>
      </div>

      {/* Terminal */}
      <div className="mb-1 flex items-center gap-1.5 text-sm font-semibold text-navy-700 dark:text-white">
        <MdTerminal /> {uiText("Salida en vivo")}
      </div>
      <pre
        ref={preRef}
        className="max-h-72 overflow-auto rounded-xl bg-navy-900 p-4 text-xs leading-relaxed text-green-300"
      >
        {log || (running ? uiText("Iniciando…") : uiText("(sin salida)"))}
      </pre>
    </div>
  );
}
