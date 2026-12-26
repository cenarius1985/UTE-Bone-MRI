/**
 * SecuenciasUTEService
 * ====================
 * Servicio cliente completo para la API de Generación de Secuencias UTE-2D.
 *
 * Arquitectura de red (transparente para el cliente Next.js):
 *   Browser → nginx:80 → /api/sequences/ → sequence-api:8001 (FastAPI)
 *   Browser → nginx:80 → /secuencias/    → ./secuencias/ (archivos en disco, sin FastAPI)
 *
 * No se requieren variables de entorno adicionales: todas las rutas son relativas
 * al origen del frontend, lo que funciona tanto en desarrollo como en producción Docker.
 *
 * ── Uso rápido ────────────────────────────────────────────────────────────────
 *
 *   // 1. Verificar que la API está activa
 *   const health = await SecuenciasUTEService.healthCheck();
 *
 *   // 2. Generar una secuencia única
 *   const res = await SecuenciasUTEService.generate({
 *     fov: 0.18, Nx0: 500, alpha: 20, sliceThickness: 0.01,
 *     TR: 0.06, minRF_to_ADC_time_us: 12200,
 *     cs_undersampling_factor: 1.0, oversamplingRadial: 1.0,
 *   });
 *   const jobId = res.job_id;
 *
 *   // 3. Hacer polling cada 5 s hasta COMPLETED
 *   const job = await SecuenciasUTEService.getJob(jobId);
 *   // job.status: 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED'
 *
 *   // 4. Obtener URL de descarga directa del .seq (servida por nginx)
 *   const url = SecuenciasUTEService.getSeqUrl('2026-03-23', jobId, 'UTE2DCS_....seq');
 *   // → '/secuencias/2026-03-23/<jobId>/UTE2DCS_....seq'
 */

import type {
  BatchSequenceRequest,
  GenerateResponse,
  SeqParametrosDefaultsResponse,
  SeqParametrosProfileResponse,
  SequenceJobListResponse,
  SequenceJobResponse,
  SequenceRequest,
} from 'types/sequence.types';

// ── Configuración de rutas ────────────────────────────────────────────────────

/** Base URL de los endpoints FastAPI (proxiada por nginx). */
const BASE_API = '/api/sequences/api/v1';

/**
 * Base URL para archivos estáticos (.seq, .npz).
 * nginx sirve estos archivos DIRECTAMENTE del volumen ./secuencias/
 * sin pasar por FastAPI — más eficiente para archivos grandes.
 */
const BASE_STATIC = '/secuencias';

// ── Helper interno de fetch ───────────────────────────────────────────────────

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_API}${path}`, {
    headers: { 'Content-Type': 'application/json', ...options?.headers },
    ...options,
  });

  if (!res.ok) {
    let detail: unknown = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body?.detail ?? detail;
    } catch {
      // body no es JSON — dejar el código de estado
    }
    // FastAPI 422 de schema devuelve un ARRAY [{loc, msg}]; nuestros 422 de
    // params llegan como string. Sin esto, el array imprime '[object Object]'
    // (mismo bug ya corregido en tricomponente y reconstrucción).
    if (Array.isArray(detail)) {
      detail = detail
        .map((d: { loc?: unknown[]; msg?: unknown }) =>
          `${(d.loc ?? []).filter(x => typeof x === 'string').join('.')}: ${d.msg ?? ''}`)
        .join(' · ');
    }
    throw new Error(String(detail));
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// ── Servicio exportado ────────────────────────────────────────────────────────

export const SecuenciasUTEService = {

  // ── Diagnóstico ─────────────────────────────────────────────────────────────

  /**
   * Verifica que la API de generación esté activa y respondiendo.
   * Útil para mostrar un badge de estado en la UI antes de lanzar un job.
   *
   * @returns { status: 'ok' } si la API está disponible.
   * @throws Error si la API no responde.
   *
   * Ejemplo:
   *   const { status } = await SecuenciasUTEService.healthCheck();
   *   // status === 'ok'
   */
  async healthCheck(): Promise<{ status: string; service: string; version: string }> {
    return apiFetch('/health');
  },

  // ── Generación ──────────────────────────────────────────────────────────────

  /**
   * Genera una secuencia UTE-2D única en background.
   *
   * Retorna inmediatamente con un job_id (202 Accepted).
   * El procesamiento ocurre en un thread separado con PyPulseq.
   * Usar polling con getJob() para seguir el estado.
   *
   * @param params Parámetros de la secuencia UTE (ver SequenceRequest).
   *               TE (minRF_to_ADC_time_us) debe ser > 0 y ≤ 25 000 µs.
   *               Nx0 debe ser múltiplo de 100 (100, 200, 300, 400, 500, 600).
   *
   * Ejemplo:
   *   const res = await SecuenciasUTEService.generate({
   *     fov: 0.18, Nx0: 500, alpha: 20, sliceThickness: 0.01,
   *     TR: 0.06, minRF_to_ADC_time_us: 12200,
   *     cs_undersampling_factor: 1.0, oversamplingRadial: 1.0,
   *   });
   *   console.log(res.job_id);    // ID del job para hacer polling
   *   console.log(res.status);    // 'PENDING'
   *   console.log(res.poll_url);  // URL para consultar estado
   */
  async generate(params: SequenceRequest): Promise<GenerateResponse> {
    return apiFetch<GenerateResponse>('/generate', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  },

  /**
   * Genera un lote de secuencias UTE-2D variando el TE (barrido lineal).
   *
   * El único parámetro que cambia entre secuencias es minRF_to_ADC_time (TE).
   * Todos los TEs deben ser ≤ 25 000 µs. Máximo 50 secuencias por lote.
   *
   * @param params.te_start_us TE inicial del barrido (µs).
   * @param params.te_end_us   TE final del barrido (µs).
   * @param params.te_step_us  Paso del barrido (µs).
   *
   * Ejemplo (10 secuencias con TE 1000–10000 µs, paso 1000 µs):
   *   const res = await SecuenciasUTEService.generateBatch({
   *     fov: 0.18, Nx0: 500, alpha: 20, sliceThickness: 0.01, TR: 0.06,
   *     cs_undersampling_factor: 1.0, oversamplingRadial: 1.0,
   *     te_start_us: 1000, te_end_us: 10000, te_step_us: 1000,
   *   });
   */
  async generateBatch(params: BatchSequenceRequest): Promise<GenerateResponse> {
    return apiFetch<GenerateResponse>('/generate/batch', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  },

  // ── Parámetros avanzados (Etapas S2–S4) ────────────────────────────────────

  /**
   * Catálogo completo: defectos + rangos + notas por campo, EN UNIDADES DE
   * DISPLAY (ms/µs/mT/m). El panel se renderiza de aquí — el backend es el
   * único origen de verdad.
   */
  async getParametrosDefaults(): Promise<SeqParametrosDefaultsResponse> {
    return apiFetch('/sequence/defaults');
  },

  /**
   * Perfil persistente: el último guardado o los defectos. El panel abre
   * con estos valores ("hasta que lo vuelva a cambiar").
   */
  async getParametrosProfile(): Promise<SeqParametrosProfileResponse> {
    return apiFetch('/sequence/profile');
  },

  /**
   * Guarda el perfil (valida en el backend: 422 con campo y motivo).
   * Persiste en /secuencias → sobrevive rebuilds y restarts.
   */
  async putParametrosProfile(valores: Record<string, number>): Promise<SeqParametrosProfileResponse> {
    return apiFetch('/sequence/profile', {
      method: 'PUT',
      body: JSON.stringify(valores),
    });
  },

  // ── Polling de jobs ─────────────────────────────────────────────────────────

  /**
   * Consulta el estado de un job específico.
   *
   * Llamar cada 5–10 s mientras job.status === 'PENDING' | 'RUNNING'.
   * Cuando status === 'COMPLETED', el campo files contiene las URLs de
   * descarga de los archivos .seq y .npz generados.
   *
   * @param jobId ID retornado por generate() o generateBatch().
   *
   * Ejemplo:
   *   const job = await SecuenciasUTEService.getJob(jobId);
   *   if (job.status === 'COMPLETED') {
   *     const seqFile = job.files.find(f => f.file_type === 'seq');
   *     window.open(seqFile.download_url);  // descarga directa vía nginx
   *   }
   */
  async getJob(jobId: string): Promise<SequenceJobResponse> {
    return apiFetch<SequenceJobResponse>(`/jobs/${jobId}`);
  },

  /**
   * Lista todos los jobs de generación registrados.
   * Ordenados por fecha de creación (más reciente primero).
   *
   * Ejemplo:
   *   const { total, jobs } = await SecuenciasUTEService.listJobs();
   */
  async listJobs(): Promise<SequenceJobListResponse> {
    return apiFetch<SequenceJobListResponse>('/jobs');
  },

  /**
   * Elimina un job del historial y sus archivos del disco.
   * @param jobId ID del job a eliminar.
   */
  async deleteJob(jobId: string): Promise<void> {
    await apiFetch<void>(`/jobs/${jobId}`, { method: 'DELETE' });
  },

  // ── URLs de archivos estáticos (servidas por nginx directamente) ─────────────
  //
  // nginx mapea /secuencias/ → volumen ./secuencias del host.
  // Usar estas URLs en <a href={...} download> es más eficiente
  // que pasar por FastAPI (/api/sequences/api/v1/files/...).

  /**
   * URL de descarga directa de un archivo .seq — servida por nginx.
   *
   * Uso en JSX:
   *   <a href={SecuenciasUTEService.getSeqUrl(date, jobId, filename)} download>
   *     Descargar .seq
   *   </a>
   *
   * Ejemplo:
   *   getSeqUrl('2026-03-23', '20260323_143025_a1b2c3', 'UTE2DCS_...TE12200us....seq')
   *   → '/secuencias/2026-03-23/20260323_143025_a1b2c3/UTE2DCS_...TE12200us....seq'
   */
  getSeqUrl(date: string, jobId: string, filename: string): string {
    return `${BASE_STATIC}/${date}/${jobId}/${filename}`;
  },

  /**
   * URL de descarga directa de un archivo .npz (trayectoria k-space) — servida por nginx.
   * El .npz contiene: ktraj_adc_x/y, ktraj_x/y, t_adc, t_excitation, etc.
   *
   * Uso en JSX:
   *   <a href={SecuenciasUTEService.getNpzUrl(date, jobId, filename)} download>
   *     Descargar ktraj.npz
   *   </a>
   */
  getNpzUrl(date: string, jobId: string, filename: string): string {
    return `${BASE_STATIC}/${date}/${jobId}/${filename}`;
  },

  /**
   * URL del metadata.json del job — servida por nginx.
   * Contiene parámetros efectivos (FOV, Nx, Nr, TE, TR) y timestamps.
   *
   * Se deriva del download_url de cualquier archivo del job: la carpeta en
   * disco es HHMMSS_<id> (hora local del servidor) y NO coincide con el
   * job_id YYYYMMDD_HHMMSS_<id> (UTC) — reconstruirla desde el job_id da 404.
   *   /secuencias/{date}/{folder}/[sub/]archivo.seq
   *   → /secuencias/{date}/{folder}/metadata.json
   */
  getMetadataUrl(fileDownloadUrl: string): string {
    const parts = fileDownloadUrl.split('/');
    return `${parts.slice(0, 4).join('/')}/metadata.json`;
  },
};
