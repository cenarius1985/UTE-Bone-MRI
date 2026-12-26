/**
 * Servicio cliente para la API de Reconstrucción Radial.
 *
 * Todas las llamadas pasan por nginx → /api/reconstruct/ → reconstruction-api:8000
 * No requiere NEXT_PUBLIC_* adicionales: usa la misma URL base relativa del frontend.
 */

import type {
  ConvertRequest,
  ConvertResponse,
  JobDetail,
  JobSummary,
  ReconstructionDetail,
  ReconstructionSummary,
  ReconstructRequest,
  ReconstructResponse,
} from 'types/reconstruction.types';

// Base URL de la API (FastAPI) — proxiada por nginx
const BASE = '/api/reconstruct/api/v1';

// Base URL para archivos estáticos — servidos DIRECTAMENTE por nginx desde /results
// Mucho más eficiente que pasar por FastAPI para imágenes y archivos grandes
const STATIC = '/resultados';

// ── Helper de fetch ───────────────────────────────────────────────────────────

async function apiFetch<T>(
  path: string,
  options?: RequestInit,
): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...options?.headers },
    ...options,
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body?.detail ?? detail;
    } catch {
      // si el body no es JSON, dejar el status
    }
    throw new Error(detail);
  }

  // 204 No Content no tiene body
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// ── Reconstrucción ────────────────────────────────────────────────────────────

export const ReconstructionService = {
  /**
   * Lanza una reconstrucción en background.
   * Retorna inmediatamente con el job_id para hacer polling.
   */
  async launch(request: ReconstructRequest): Promise<ReconstructResponse> {
    return apiFetch<ReconstructResponse>('/reconstruct', {
      method: 'POST',
      body: JSON.stringify(request),
    });
  },

  /**
   * Convierte un archivo .mat a .npz (llamada síncrona).
   * Útil para mostrar un spinner mientras se convierte.
   */
  async convertMat(request: ConvertRequest): Promise<ConvertResponse> {
    return apiFetch<ConvertResponse>('/convert', {
      method: 'POST',
      body: JSON.stringify(request),
    });
  },

  // ── Jobs ───────────────────────────────────────────────────────────────────

  /**
   * Obtiene el estado detallado de un job específico.
   * Llama a este endpoint cada 5-10 s mientras status === 'running' | 'queued'.
   */
  async getJob(jobId: string): Promise<JobDetail> {
    return apiFetch<JobDetail>(`/jobs/${jobId}`);
  },

  /**
   * Lista todos los jobs. Filtra por fecha Chile (YYYY-MM-DD) si se proporciona.
   */
  async listJobs(date?: string): Promise<JobSummary[]> {
    const query = date ? `?date=${encodeURIComponent(date)}` : '';
    return apiFetch<JobSummary[]>(`/jobs${query}`);
  },

  // ── Resultados ─────────────────────────────────────────────────────────────

  /** Lista las fechas que tienen resultados (formato YYYY-MM-DD). */
  async listDates(): Promise<string[]> {
    return apiFetch<string[]>('/results');
  },

  /** Lista las reconstrucciones completadas de un día. */
  async listByDate(date: string): Promise<ReconstructionSummary[]> {
    return apiFetch<ReconstructionSummary[]>(`/results/${encodeURIComponent(date)}`);
  },

  /** Detalle completo de una reconstrucción (árbol de archivos). */
  async getDetail(date: string, reconstructionId: string): Promise<ReconstructionDetail> {
    return apiFetch<ReconstructionDetail>(
      `/results/${encodeURIComponent(date)}/${encodeURIComponent(reconstructionId)}`,
    );
  },

  // ── URLs de archivos — servidas DIRECTAMENTE por nginx desde /resultados/ ──
  //
  // nginx mapea: /resultados/ → volumen ./resultados del host
  // Esto evita pasar por FastAPI para imágenes y archivos grandes.
  // Estructura en disco: resultados/{date}/{id}/{algo}/{fmt}/{tipo}/{file}

  /**
   * URL pública de un PNG — servida por nginx directamente.
   *
   * Uso en Next.js:
   *   <Image src={ReconstructionService.getImageUrl(...)} width={256} height={256} />
   *
   * Ejemplo:
   *   getImageUrl('2026-03-22', '143025_paciente_01', 'cs', 'magnitude', 'slice_001.png')
   *   → '/resultados/2026-03-22/143025_paciente_01/cs/png/magnitude/slice_001.png'
   */
  getImageUrl(
    date: string,
    reconstructionId: string,
    algorithm: string,
    dataType: 'magnitude' | 'phase' | 'real',
    filename: string,
  ): string {
    return `${STATIC}/${date}/${reconstructionId}/${algorithm}/png/${dataType}/${filename}`;
  },

  /**
   * URL de descarga de un array NumPy (.npy) — servida por nginx.
   */
  getNumpyUrl(
    date: string,
    reconstructionId: string,
    algorithm: string,
    dataType: 'magnitude' | 'phase' | 'real' | 'imaginary' | 'complex',
    filename: string,
  ): string {
    return `${STATIC}/${date}/${reconstructionId}/${algorithm}/numpy/${dataType}/${filename}`;
  },

  /**
   * URL de descarga del DICOM (.dcm) — servida por nginx.
   */
  getDicomUrl(
    date: string,
    reconstructionId: string,
    algorithm: string,
    dataType: 'magnitude' | 'phase' | 'real',
    filename: string,
  ): string {
    return `${STATIC}/${date}/${reconstructionId}/${algorithm}/dcm/${dataType}/${filename}`;
  },

  /**
   * URL del archivo metrics_summary.xlsx — servida por nginx.
   */
  getMetricsUrl(date: string, reconstructionId: string): string {
    return `${STATIC}/${date}/${reconstructionId}/metrics_summary.xlsx`;
  },

  /**
   * URL del metadata.json — servida por nginx.
   */
  getMetadataUrl(date: string, reconstructionId: string): string {
    return `${STATIC}/${date}/${reconstructionId}/metadata.json`;
  },

  /**
   * Health check de la API de reconstrucción.
   */
  async healthCheck(): Promise<{ status: string }> {
    return apiFetch<{ status: string }>('/health');
  },
};
