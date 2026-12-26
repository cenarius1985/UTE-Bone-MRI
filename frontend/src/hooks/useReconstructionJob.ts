/**
 * Hook para hacer polling del estado de un job de reconstrucción.
 *
 * Uso:
 *   const { job, isLoading, error } = useReconstructionJob(jobId);
 *
 * - Hace polling cada POLL_INTERVAL_MS mientras status === 'queued' | 'running'.
 * - Se detiene automáticamente cuando status === 'done' | 'error'.
 * - Limpia el intervalo al desmontar el componente.
 */

'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { ReconstructionService } from 'services/reconstruction.service';
import type { JobDetail } from 'types/reconstruction.types';

const POLL_INTERVAL_MS = 5_000;   // 5 segundos entre consultas

interface UseReconstructionJobResult {
  job: JobDetail | null;
  isLoading: boolean;
  error: string | null;
  /** Fuerza una consulta inmediata sin esperar el siguiente tick */
  refresh: () => void;
}

export function useReconstructionJob(
  jobId: string | null,
): UseReconstructionJobResult {
  const [job, setJob] = useState<JobDetail | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const fetchJob = useCallback(async () => {
    if (!jobId) return;
    setIsLoading(true);
    try {
      const data = await ReconstructionService.getJob(jobId);
      setJob(data);
      setError(null);

      // Detener polling si el job terminó
      if (data.status === 'done' || data.status === 'error') {
        if (intervalRef.current) {
          clearInterval(intervalRef.current);
          intervalRef.current = null;
        }
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Error consultando el job';
      setError(msg);
    } finally {
      setIsLoading(false);
    }
  }, [jobId]);

  useEffect(() => {
    if (!jobId) return;

    // Consulta inmediata al montar o cuando cambia jobId
    fetchJob();

    // Iniciar polling
    intervalRef.current = setInterval(fetchJob, POLL_INTERVAL_MS);

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current);
        intervalRef.current = null;
      }
    };
  }, [jobId, fetchJob]);

  return { job, isLoading, error, refresh: fetchJob };
}
