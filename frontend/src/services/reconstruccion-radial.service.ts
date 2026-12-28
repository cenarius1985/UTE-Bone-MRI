export type ReconstructionAlgorithm = 'cs' | 'sense' | 'rss' | 'fft' | 'mrireco' | 'epi_full' | 'epi_pocs'
  | 'control' | 'm1' | 'm2' | 'm3' | 'm4' | 'w4d' | 'uniform' | 'weighted' | 'fisher';

/**
 * ReconstruccionRadialService
 * ===========================
 * Servicio cliente completo para la API de Reconstrucción Radial MRI.
 *
 * Arquitectura de red (transparente para el cliente Next.js):
 *   Browser → nginx:80 → /api/reconstruct/ → reconstruction-api:8000 (FastAPI)
 *   Browser → nginx:80 → /resultados/      → ./resultados/ (archivos en disco, sin FastAPI)
 *
 * No se requieren variables de entorno adicionales: todas las rutas son relativas
 * al origen del frontend, lo que funciona tanto en desarrollo como en producción Docker.
 *
 * ── Uso rápido ────────────────────────────────────────────────────────────────
 *
 *   // 1. Verificar que la API está activa
 *   const health = await ReconstruccionRadialService.healthCheck();
 *
 *   // 2. Lanzar una reconstrucción
 *   const res = await ReconstruccionRadialService.launch({
 *     input_path: 'paciente_01',   // carpeta relativa a ./data/ en el host
 *     job_name: 'paciente_01',
 *   });
 *   const jobId = res.job_id;
 *
 *   // 3. Hacer polling cada 5 s (usar el hook useReconstructionJob en React)
 *   const { job } = useReconstructionJob(jobId);
 *   // job.status: 'queued' | 'running' | 'done' | 'error'
 *   // job.progress: 0–100
 *
 *   // 4. Obtener reconstrucciones de una fecha
 *   const lista = await ReconstruccionRadialService.listByDate('2026-03-22');
 *
 *   // 5. Obtener URL de imagen PNG para mostrar en <img>
 *   const url = ReconstruccionRadialService.getImageUrl(
 *     '2026-03-22', '143025_paciente_01', 'cs', 'magnitude', 'slice_001.png'
 *   );
 *   // → '/resultados/2026-03-22/143025_paciente_01/cs/png/magnitude/slice_001.png'
 *   // nginx sirve el PNG directamente desde ./resultados/ del host.
 */

import type {
  ConvertRequest,
  ConvertResponse,
  InputFolder,
  DataFoldersResponse,
  DataFilesResponse,
  JobDetail,
  JobSummary,
  ParametrosDefaultsResponse,
  ParametrosProfileResponse,
  ReconstructionDetail,
  ReconstructionMetadata,
  ReconstructionSummary,
  ReconstructRequest,
  ReconstructResponse,
} from 'types/reconstruction.types';

// ── Configuración de rutas ────────────────────────────────────────────────────

/** Base URL de los endpoints FastAPI (proxiada por nginx). */
const BASE_API = '/api/reconstruct/api/v1';

/**
 * Base URL para archivos estáticos (PNG, NPY, DICOM, XLSX).
 * nginx sirve estos archivos DIRECTAMENTE del volumen ./resultados/
 * sin pasar por FastAPI — mucho más eficiente para archivos grandes.
 */
const BASE_STATIC = '/resultados';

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
    // FastAPI 422 de schema devuelve un ARRAY [{loc, msg}]; los 422 nuestros
    // (params fuera de rango) llegan como string. Formatear ambos legible —
    // sin esto, el array imprime '[object Object]' (mismo bug del tricomponente).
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

export const ReconstruccionRadialService = {

  // ── Carpeta de datos ────────────────────────────────────────────────────────

  /**
   * Lista las subcarpetas disponibles en DATA_DIR (/data del contenedor).
   * Cada carpeta incluye: cantidad de .dat, si tiene ktraj_data.npz/.mat, y
   * si está lista para reconstruir (ready: true).
   *
   * Usar para mostrar un selector de carpetas en la UI en lugar de pedir
   * al usuario que escriba el nombre manualmente.
   *
   * Ejemplo:
   *   const { data_dir, folders } = await ReconstruccionRadialService.listInputFolders();
   *   // data_dir: '/data'  (ruta dentro del contenedor)
   *   // folders: [{ name: 'paciente_01', dat_files: 2, has_npz: true, ready: true }, ...]
   */
  async listInputFolders(): Promise<DataFoldersResponse> {
    return apiFetch<DataFoldersResponse>('/data/folders');
  },

  /**
   * Genera el collage UTE (skill collage-ute) de una reconstrucción:
   * collage canónico 3×4 + primer corte grande, EN HOJAS SEPARADAS.
   * Los PNG viven en <algo>/png/collage/ (carpeta propia: no contaminan
   * la lista de imágenes del análisis T2*).
   */
  async generarCollageUte(
    carpeta: string, algoritmo: string = 'cs', fecha?: string,
  ): Promise<{ ok: boolean; urls: { collage: string; primer_corte: string }; ventana: number }> {
    return apiFetch('/collage/generate', {
      method: 'POST',
      body: JSON.stringify({ carpeta, algoritmo, fecha: fecha ?? null }),
    });
  },

  /**
   * URL (nginx) de un archivo collage UTE ('collage' | 'primer_corte').
   */
  urlCollageUte(
    fecha: string, carpeta: string, algoritmo: string,
    tipo: 'collage' | 'primer_corte',
  ): string {
    const archivo = tipo === 'collage' ? 'collage_ute.png' : 'primer_corte.png';
    return `/resultados/${fecha}/${carpeta}/${algoritmo}/png/collage/${archivo}`;
  },

  /**
   * Lista los archivos .dat de UNA carpeta de /data (nombre + tamaño MB).
   * Es el selector de archivo del tipo CARTESIANA, que reconstruye un solo
   * .dat (localizer, MPRAGE…) a diferencia del radial (toda la carpeta).
   *
   * Ejemplo:
   *   const { files } = await ReconstruccionRadialService.listDataFiles('TIBIA-..._cartesiana');
   *   // files: [{ name: 'meas_MID00062_...localizer.dat', size_mb: 271.9 }, ...]
   */
  async listDataFiles(folder: string): Promise<DataFilesResponse> {
    return apiFetch<DataFilesResponse>(
      `/data/files?folder=${encodeURIComponent(folder)}`,
    );
  },

  // ── Diagnóstico ─────────────────────────────────────────────────────────────

  /**
   * Verifica que la API de reconstrucción esté activa y respondiendo.
   * Útil para mostrar un badge de estado en la UI antes de lanzar un job.
   *
   * @returns { status: 'ok' } si la API está disponible.
   * @throws Error si la API no responde.
   *
   * Ejemplo:
   *   const { status } = await ReconstruccionRadialService.healthCheck();
   *   // status === 'ok'
   */
  async healthCheck(): Promise<{ status: string; service: string; version: string }> {
    return apiFetch('/health');
  },

  // ── Reconstrucción ──────────────────────────────────────────────────────────

  /**
   * Paso 2 — Lanza una reconstrucción radial en background.
   *
   * Retorna inmediatamente con un job_id (202 Accepted).
   * El procesamiento ocurre en un thread separado en el contenedor
   * reconstruction-api. Usa polling con getJob() o el hook useReconstructionJob
   * para seguir el progreso.
   *
   * @param request.input_path  Nombre de la carpeta relativa a ./data/ en el host
   *                            (ej: 'paciente_01') o ruta absoluta dentro del contenedor.
   * @param request.job_name    Nombre descriptivo del job (aparece en la carpeta de salida).
   * @param request.algorithms  Opcional. Por defecto ejecuta ['cs', 'sense', 'rss'].
   *
   * Ejemplo:
   *   const res = await ReconstruccionRadialService.launch({
   *     input_path: 'paciente_01',
   *     job_name:   'Estudio_20260322',
   *   });
   *   console.log(res.job_id);    // UUID del job para hacer polling
   *   console.log(res.status);    // 'queued'
   *   console.log(res.output_path); // carpeta de resultados que se creará
   */
  async launch(request: ReconstructRequest): Promise<ReconstructResponse> {
    return apiFetch<ReconstructResponse>('/reconstruct', {
      method: 'POST',
      body: JSON.stringify(request),
    });
  },

  // ── Parámetros editables (Etapas R2-R4) ────────────────────────────────────

  /**
   * Catálogo completo: defectos + rangos + notas por campo. El panel se
   * renderiza de aquí — un solo origen de verdad (backend).
   *
   * @param tipo 'radial' (defecto) o 'cartesiana' — cada tipo tiene su
   *        catálogo propio en el backend.
   */
  async getParametrosDefaults(tipo?: 'radial' | 'cartesiana'): Promise<ParametrosDefaultsResponse> {
    const qs = tipo && tipo !== 'radial' ? `?tipo=${tipo}` : '';
    return apiFetch(`/params/defaults${qs}`);
  },

  /**
   * Perfil persistente: el último guardado o los defectos. El panel abre
   * con estos valores ("hasta que lo vuelva a cambiar").
   */
  async getParametrosProfile(): Promise<ParametrosProfileResponse> {
    return apiFetch('/params/profile');
  },

  /**
   * Guarda el perfil (valida en el backend: 422 con campo y motivo).
   * Persiste en /results → sobrevive rebuilds y restarts.
   */
  async putParametrosProfile(valores: Record<string, number | string>): Promise<ParametrosProfileResponse> {
    return apiFetch('/params/profile', {
      method: 'PUT',
      body: JSON.stringify(valores),
    });
  },

  /**
   * metadata.json de una reconstrucción — servido por nginx (no por la API).
   * Contiene `parametros_usados`: qué parámetros produjeron ESA salida.
   */
  async getMetadata(date: string, reconstructionId: string): Promise<ReconstructionMetadata> {
    const res = await fetch(this.getMetadataUrl(date, reconstructionId));
    if (!res.ok) throw new Error(`metadata.json HTTP ${res.status}`);
    return res.json() as Promise<ReconstructionMetadata>;
  },

  /**
   * Convierte un archivo de trayectorias .mat a formato .npz (llamada síncrona).
   *
   * Necesario si los datos de trayectorias del k-space vienen en formato MATLAB.
   * La API /reconstruct llama a esto automáticamente si no encuentra ktraj_data.npz,
   * pero este endpoint permite convertir de forma explícita y verificar las claves.
   *
   * @param request.mat_path  Ruta al archivo .mat relativa a ./data/ o absoluta.
   *
   * Ejemplo:
   *   const res = await ReconstruccionRadialService.convertMat({
   *     mat_path: 'paciente_01/ktraj_data.mat',
   *   });
   *   console.log(res.success);    // true
   *   console.log(res.keys_found); // ['kx', 'ky', 'kz', ...]
   */
  async convertMat(request: ConvertRequest): Promise<ConvertResponse> {
    return apiFetch<ConvertResponse>('/convert', {
      method: 'POST',
      body: JSON.stringify(request),
    });
  },

  // ── Polling de jobs ─────────────────────────────────────────────────────────

  /**
   * Paso 3 — Consulta el estado y progreso de un job específico.
   *
   * Llamar cada 5–10 s mientras job.status === 'queued' | 'running'.
   * En React, usa el hook useReconstructionJob(jobId) que maneja el intervalo.
   *
   * @param jobId UUID retornado por launch().
   *
   * @returns JobDetail con:
   *   - status:   'queued' | 'running' | 'done' | 'error'
   *   - progress: 0–100 (porcentaje de avance)
   *   - algorithms_completed: ['cs', 'sense', 'rss'] al terminar
   *   - error_msg: mensaje de error si status === 'error'
   *
   * Ejemplo:
   *   const job = await ReconstruccionRadialService.getJob(jobId);
   *   if (job.status === 'done') {
   *     console.log('Completado en:', job.finished_at);
   *   }
   */
  async getJob(jobId: string): Promise<JobDetail> {
    return apiFetch<JobDetail>(`/jobs/${jobId}`);
  },

  /**
   * Lista todos los jobs registrados.
   * Se puede filtrar por fecha Chile (YYYY-MM-DD).
   *
   * Ejemplo:
   *   const hoy = await ReconstruccionRadialService.listJobs('2026-03-22');
   */
  async listJobs(date?: string): Promise<JobSummary[]> {
    const query = date ? `?date=${encodeURIComponent(date)}` : '';
    return apiFetch<JobSummary[]>(`/jobs${query}`);
  },

  // ── Resultados ──────────────────────────────────────────────────────────────

  /**
   * Paso 4 — Lista las fechas (YYYY-MM-DD) que tienen resultados generados.
   *
   * Ejemplo:
   *   const fechas = await ReconstruccionRadialService.listDates();
   *   // ['2026-03-20', '2026-03-22']
   */
  async listDates(): Promise<string[]> {
    return apiFetch<string[]>('/results');
  },

  /**
   * Lista las reconstrucciones completadas de un día específico.
   *
   * @param date Fecha en formato YYYY-MM-DD.
   *
   * Ejemplo:
   *   const lista = await ReconstruccionRadialService.listByDate('2026-03-22');
   *   lista.forEach(r => console.log(r.reconstruction_id, r.algorithms_completed));
   */
  async listByDate(date: string): Promise<ReconstructionSummary[]> {
    return apiFetch<ReconstructionSummary[]>(`/results/${encodeURIComponent(date)}`);
  },

  /**
   * Paso 5 — Detalle completo de una reconstrucción (árbol de archivos).
   *
   * @param date             Fecha en formato YYYY-MM-DD.
   * @param reconstructionId Identificador de la reconstrucción (ej: '143025_paciente_01').
   *
   * @returns ReconstructionDetail con el árbol de archivos:
   *   detail.files.cs.png.magnitude   → ['slice_001.png', 'slice_002.png', ...]
   *   detail.files.cs.numpy.magnitude → ['slice_001.npy', ...]
   *   detail.files.cs.dcm.magnitude   → ['slice_001.dcm', ...]
   *   (igual para 'sense' y 'rss')
   *
   * Ejemplo:
   *   const detail = await ReconstruccionRadialService.getDetail('2026-03-22', '143025_pac01');
   *   const pngs = detail.files.cs?.png?.magnitude ?? [];
   */
  async getDetail(date: string, reconstructionId: string): Promise<ReconstructionDetail> {
    return apiFetch<ReconstructionDetail>(
      `/results/${encodeURIComponent(date)}/${encodeURIComponent(reconstructionId)}`,
    );
  },

  // ── URLs de archivos estáticos (servidas por nginx directamente) ─────────────
  //
  // nginx mapea /resultados/ → volumen ./resultados del host.
  // Usar estas URLs en <img src={...}> o <a href={...} download> es más eficiente
  // que pasar por FastAPI (/api/reconstruct/api/v1/files/...).

  /**
   * URL de un PNG de magnitud/fase/real — servida por nginx.
   *
   * Uso en JSX:
   *   <img src={ReconstruccionRadialService.getImageUrl(date, id, 'cs', 'magnitude', 'slice_001.png')} />
   *
   * @param algorithm  'cs' | 'sense' | 'rss'
   * @param dataType   'magnitude' | 'phase' | 'real'
   */
  getImageUrl(
    date: string,
    reconstructionId: string,
    algorithm: ReconstructionAlgorithm,
    dataType: 'magnitude' | 'phase' | 'real',
    filename: string,
  ): string {
    return `${BASE_STATIC}/${date}/${reconstructionId}/${algorithm}/png/${dataType}/${filename}`;
  },

  /**
   * URL de un archivo NumPy (.npy) — servida por nginx.
   * Usar en <a href={...} download> para descarga directa.
   *
   * @param dataType  'magnitude' | 'phase' | 'real' | 'imaginary' | 'complex'
   */
  getNumpyUrl(
    date: string,
    reconstructionId: string,
    algorithm: ReconstructionAlgorithm,
    dataType: 'magnitude' | 'phase' | 'real' | 'imaginary' | 'complex',
    filename: string,
  ): string {
    return `${BASE_STATIC}/${date}/${reconstructionId}/${algorithm}/numpy/${dataType}/${filename}`;
  },

  /**
   * URL de un DICOM (.dcm) — servida por nginx.
   * Usar en <a href={...} download> para descarga directa.
   *
   * @param dataType  'magnitude' | 'phase' | 'real'
   */
  getDicomUrl(
    date: string,
    reconstructionId: string,
    algorithm: ReconstructionAlgorithm,
    dataType: 'magnitude' | 'phase' | 'real',
    filename: string,
  ): string {
    return `${BASE_STATIC}/${date}/${reconstructionId}/${algorithm}/dcm/${dataType}/${filename}`;
  },

  /**
   * URL del archivo metrics_summary.xlsx — servida por nginx.
   * Contiene métricas TV/SNR/Entropy/Score de los 3 algoritmos.
   *
   * Uso: <a href={ReconstruccionRadialService.getMetricsUrl(date, id)} download>Descargar métricas</a>
   */
  getMetricsUrl(date: string, reconstructionId: string): string {
    return `${BASE_STATIC}/${date}/${reconstructionId}/metrics_summary.xlsx`;
  },

  /**
   * URL del metadata.json — servida por nginx.
   * Contiene estado del job, timestamps, parámetros y algoritmos completados.
   */
  getMetadataUrl(date: string, reconstructionId: string): string {
    return `${BASE_STATIC}/${date}/${reconstructionId}/metadata.json`;
  },
};
