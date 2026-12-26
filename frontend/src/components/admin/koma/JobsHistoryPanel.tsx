'use client';

import { useUiText } from 'components/Language';
/**
 * JobsHistoryPanel — historial lateral de jobs (GET /jobs).
 * Clic en un job → lo carga en el visor de resultados.
 */

import { useEffect, useState } from 'react';
import { MdHistory, MdRefresh, MdCheckCircle, MdError, MdMemory } from 'react-icons/md';

import Card from 'components/card';
import { KomaService } from 'services/koma.service';
import type { JobResult } from 'types/koma.types';

interface Props {
  refreshKey: number;
  activeId?: string;
  onSelect: (job: JobResult) => void;
}

export default function JobsHistoryPanel({ refreshKey, activeId, onSelect }: Props) {
  const uiText = useUiText();
  const [jobs, setJobs] = useState<JobResult[]>([]);
  const [loading, setLoading] = useState(false);

  const load = () => {
    setLoading(true);
    KomaService.listJobs()
      .then((r) => setJobs(r.jobs ?? []))
      .catch(() => setJobs([]))
      .finally(() => setLoading(false));
  };

  useEffect(load, [refreshKey]);

  return (
    <Card extra="p-5">
      <div className="mb-3 flex items-center justify-between">
        <span className="flex items-center gap-2 text-base font-bold text-navy-700 dark:text-white">
          <MdHistory className="h-5 w-5" /> {uiText("Historial")}
        </span>
        <button onClick={load} className="flex items-center gap-1 text-xs text-brand-500 hover:underline">
          <MdRefresh /> {loading ? '…' : uiText("Actualizar")}
        </button>
      </div>

      {jobs.length === 0 ? (
        <p className="text-sm text-gray-500">{uiText("Sin jobs todavía.")}</p>
      ) : (
        <div className="flex max-h-[28rem] flex-col gap-2 overflow-auto">
          {jobs.map((j) => (
            <button
              key={j.job_id}
              onClick={() => onSelect(j)}
              className={`flex flex-col gap-1 rounded-xl border px-3 py-2 text-left transition-colors ${
                activeId === j.job_id
                  ? 'border-brand-500 bg-brand-50 dark:bg-navy-700'
                  : 'border-gray-200 hover:border-brand-300 dark:border-navy-600'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-sm font-semibold text-navy-700 dark:text-white">{j.name}</span>
                {j.status === 'failed' ? (
                  <MdError className="h-4 w-4 flex-shrink-0 text-red-500" />
                ) : (
                  <MdCheckCircle className="h-4 w-4 flex-shrink-0 text-green-500" />
                )}
              </div>
              <div className="flex items-center gap-2 text-xs text-gray-500">
                <span>{new Date(j.created_at).toLocaleString()}</span>
                {j.gpu_used && <MdMemory className="h-3.5 w-3.5 text-brand-500" title="GPU" />}
                <span>· {j.elapsed_s}s</span>
              </div>
            </button>
          ))}
        </div>
      )}
    </Card>
  );
}
