'use client';

import { useUiText } from 'components/Language';
/**
 * LiveLogTerminal — muestra el console.log del job (modo post-mortem en Fase B:
 * se lee el archivo una vez completada la simulación). En Fase D pasará a stream en vivo.
 */

import { useEffect, useRef, useState } from 'react';
import { MdTerminal, MdRefresh } from 'react-icons/md';

import { KomaService } from 'services/koma.service';
import type { JobResult } from 'types/koma.types';

interface Props {
  job: JobResult | null;
}

export default function LiveLogTerminal({ job }: Props) {
  const uiText = useUiText();
  const [log, setLog] = useState<string>('');
  const [loading, setLoading] = useState(false);
  const preRef = useRef<HTMLPreElement>(null);

  const load = async () => {
    if (!job?.output_dir) return;
    setLoading(true);
    try {
      const res = await fetch(KomaService.fileUrl(job.output_dir, 'console.log'));
      setLog(res.ok ? await res.text() : `No se pudo leer console.log (HTTP ${res.status})`);
    } catch (e: any) {
      setLog(`Error leyendo log: ${e.message}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setLog('');
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.job_id]);

  useEffect(() => {
    if (preRef.current) preRef.current.scrollTop = preRef.current.scrollHeight;
  }, [log]);

  if (!job) return null;

  return (
    <div className="mt-4">
      <div className="mb-2 flex items-center justify-between">
        <span className="flex items-center gap-1.5 text-sm font-semibold text-navy-700 dark:text-white">
          <MdTerminal /> {uiText("Salida de consola")}
        </span>
        <button onClick={load} className="flex items-center gap-1 text-xs text-brand-500 hover:underline">
          <MdRefresh /> {loading ? uiText("Cargando…") : uiText("Actualizar")}
        </button>
      </div>
      <pre
        ref={preRef}
        className="max-h-72 overflow-auto rounded-xl bg-navy-900 p-4 text-xs leading-relaxed text-green-300"
      >
        {log || uiText("(sin salida)")}
      </pre>
    </div>
  );
}
