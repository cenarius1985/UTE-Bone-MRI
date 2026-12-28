/**
 * KomaService
 * ===========
 * Cliente REST de la API KomaMRI (simulación de Bloch + reconstrucción).
 *
 * Arquitectura de red (transparente para el cliente Next.js):
 *   Browser → nginx:80 → /api/koma/      → koma-api:8007 (Julia + Genie)
 *   Browser → nginx:80 → /resultados/koma/ → ./resultados/koma/ (archivos en disco)
 *
 * No requiere variables de entorno: todas las rutas son relativas al origen.
 *
 * ⚠️ Contrato de errores de koma-api (Genie):
 *   - Errores de transporte/servidor → HTTP 4xx/5xx.
 *   - Algunos casos lógicos (job no encontrado, etc.) → HTTP 200 con { error: "..." }.
 *   apiFetch contempla AMBOS. Una simulación fallida llega como 200 con
 *   { status: "failed", error } y se devuelve como JobResult (no lanza).
 */

import type {
  JobLogResponse,
  EpiCheck,
  EpiParams,
  JobResult,
  JobsResponse,
  KomaHealth,
  PhantomsResponse,
  PhantomSpec,
  SequencesResponse,
  SequencePlotsResponse,
  SequenceSpec,
  SimulateRequest,
  SimulateStart,
} from 'types/koma.types';

const BASE_API = '/api/koma';

async function apiFetch<T>(path: string, options?: RequestInit, base = BASE_API): Promise<T> {
  const res = await fetch(`${base}${path}`, {
    headers: { 'Content-Type': 'application/json', ...options?.headers },
    ...options,
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body?.error ?? body?.detail ?? detail;
    } catch {
      // body no es JSON — dejar el código de estado
    }
    throw new Error(detail);
  }

  if (res.status === 204) return undefined as T;

  const data = await res.json();
  // koma puede devolver 200 con { error } en casos lógicos (p. ej. job no encontrado).
  // Excepción: una simulación fallida trae { status:"failed", job_id, error } → es un JobResult válido.
  if (
    data &&
    typeof data === 'object' &&
    'error' in data &&
    !('job_id' in data)
  ) {
    throw new Error((data as { error: string }).error);
  }
  return data as T;
}

export const KomaService = {
  checkEpi: (params: EpiParams) => apiFetch<EpiCheck>('/seq/epi-blipped/check', {
    method: 'POST', body: JSON.stringify(params),
  }),
  exportEpi: (params: EpiParams) =>
    apiFetch<{ job_id: string; seq_url: string; trajectory_url: string; metadata_url: string }>(
      '/generate/epi-blipped', { method: 'POST', body: JSON.stringify(params) }, '/api/sequences/api/v1',
    ),

  /** Estado del servicio + disponibilidad de GPU + versión de KomaMRI. */
  health: () => apiFetch<KomaHealth>('/health'),

  /** Fantomas predefinidos disponibles (brain2D, brain3D). */
  listPhantoms: () => apiFetch<PhantomsResponse>('/phantoms'),

  /** Secuencias .seq disponibles en el volumen ./resultados/secuencias. */
  listSequences: () => apiFetch<SequencesResponse>('/sequences'),

  /**
   * Lanza una simulación de forma ASÍNCRONA (Fase D).
   * Devuelve { job_id, status:"running" } al instante; seguir con jobLog()/getJob().
   */
  simulate: (payload: SimulateRequest) =>
    apiFetch<SimulateStart>('/simulate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  /** Log incremental de un job: devuelve el trozo desde `offset` + estado. */
  jobLog: (job_id: string, offset: number) =>
    apiFetch<JobLogResponse>('/jobs/log', {
      method: 'POST',
      body: JSON.stringify({ job_id, offset }),
    }),

  /** Figuras Plotly (diagrama de secuencia + k-space) de una secuencia. */
  sequencePlots: (spec: SequenceSpec) =>
    apiFetch<SequencePlotsResponse>('/sequences/plots', {
      method: 'POST',
      body: JSON.stringify(spec),
    }),

  /** (Fase E) Parámetros por defecto del Scanner() de KomaMRI. */
  scannerDefault: () => apiFetch<Record<string, number>>('/scanner/default'),

  /** (Fase E) Figura Plotly del mapa de un fantoma (T1/T2/ρ). Acepta spec predefinido o subido. */
  phantomPreview: (spec: PhantomSpec, map = 'T1') =>
    apiFetch<{ type?: string; map?: string; figure?: { data: any[]; layout: any }; error?: string }>(
      '/phantoms/preview',
      { method: 'POST', body: JSON.stringify({ ...spec, map }) },
    ),

  /** (Fase E) Sube un fantoma JEMRIS .h5 (multipart). Devuelve { type:'upload', id, name }. */
  uploadPhantom: async (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    const res = await fetch('/api/koma/phantoms/upload', { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok || (data && data.error)) {
      throw new Error(data?.error ?? `HTTP ${res.status}`);
    }
    return data as { type: 'upload'; id: string; name: string };
  },

  /** (Fase E) Sube un archivo .seq (multipart). Devuelve { source:'upload', path, name }. */
  uploadSequence: async (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    const res = await fetch('/api/koma/sequences/upload', { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok || (data && data.error)) {
      throw new Error(data?.error ?? `HTTP ${res.status}`);
    }
    return data as { source: 'upload'; path: string; name: string };
  },

  /** Reconstruye la señal cruda (en memoria) de un job ya simulado. */
  reconstruct: (job_id: string, reconSize?: [number, number]) =>
    apiFetch<{ job_id: string; recon: JobResult['recon'] }>('/reconstruct', {
      method: 'POST',
      body: JSON.stringify({ job_id, recon: reconSize ? { reconSize } : undefined }),
    }),

  /** Lista los jobs (escaneo de resultados/koma, orden por fecha desc). */
  listJobs: () => apiFetch<JobsResponse>('/jobs'),

  /** Detalle de un job por id. */
  getJob: (id: string) => apiFetch<JobResult>(`/jobs/${id}`),

  /**
   * URL pública (servida por nginx) de un archivo de salida del job.
   * `output_dir` ya viene como "/resultados/koma/<date>/<folder>".
   */
  fileUrl: (outputDir: string, filename: string) => `${outputDir}/${filename}`,
};

export default KomaService;
