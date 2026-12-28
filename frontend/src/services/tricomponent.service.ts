/**
 * TricomponentService
 * ===================
 * Servicio cliente para la API Modelo Tricomponente T2*.
 *
 * Arquitectura de red:
 *   Browser → nginx:80 → /api/tricomponent/ → tricomponent-api:8002 (FastAPI)
 *   Browser → nginx:80 → /resultados/       → archivos en disco (sin FastAPI)
 */

import type {
  RecalcularBody,
  RecalcMasivoJob,
  RecalcMasivoLaunch,
  RecalcularResponse,
  AlignJobResponse,
  AlignLaunchResponse,
  AlignRequest,
  AnalysisBatchJobResponse,
  AnalysisBatchLaunchResponse,
  AnalysisBatchRequest,
  AnalysisFacetsResponse,
  AnalysisHistoryItem,
  AnalysisJobResponse,
  AnalysisLaunchResponse,
  AnalysisRequest,
  DatosROIItem,
  HistoryResponse,
  ImageDimensions,
  ImageListResponse,
  PatientsResponse,
  ROIDataResponse,
  ROIValidateRequest,
  ROIValidateResponse,
} from 'types/tricomponent.types';

// ── Configuración ─────────────────────────────────────────────────────────────

const BASE_API    = '/api/tricomponent/api/v1';
const BASE_STATIC = '/resultados';

// ── Helper interno ────────────────────────────────────────────────────────────

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_API}${path}`, {
    headers: { 'Content-Type': 'application/json', ...options?.headers },
    ...options,
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      const d = body?.detail;
      if (typeof d === 'string') {
        detail = d;
      } else if (Array.isArray(d)) {
        // FastAPI 422: detalle = lista de errores de validación. Sin esto, el
        // Error() serializa el array como "[object Object]" y el usuario no
        // ve QUÉ campo falló — que es justo lo que necesita corregir.
        detail = d.map((e: any) => {
          const campo = Array.isArray(e?.loc) ? e.loc.slice(1).join('.') : '';
          return campo ? `${campo}: ${e?.msg ?? ''}` : (e?.msg ?? JSON.stringify(e));
        }).join(' · ');
      } else if (d != null) {
        detail = JSON.stringify(d);
      }
    } catch {
      // body no es JSON
    }
    throw new Error(detail);
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// ── Servicio exportado ────────────────────────────────────────────────────────

export type FieldJob = {
  job_id:string;algorithm:string;status:'QUEUED'|'ALIGNING'|'CHECKING'|'COMPUTING'|'READY'|'FAILED';
  source?:string;echoes?:number;pixels?:number;reused?:boolean;error?:string;
};

export const TricomponentService = {
  prepareField:(date:string,folder:string,algorithm:string,tesla:number):Promise<FieldJob>=>
    apiFetch('/b0/prepare',{method:'POST',body:JSON.stringify({date,folder,algorithm,tesla})}),
  fieldStatus:(id:string):Promise<FieldJob>=>apiFetch('/b0/prepare/'+encodeURIComponent(id)) ,
  batchSelection: (id:string):Promise<{date:string;folder:string;algorithm:string;aligned:boolean;
    priors:Record<string,unknown>;payload:import('types/tricomponent.types').ROISubmitPayload}> =>
    apiFetch('/analysis/batch/'+encodeURIComponent(id)+'/selection'),

  /** Verifica que la API esté activa. */
  // ── Perfil de priors persistente (Etapa P2, runbook actualizacion-core-
  //    analisis-t2.md): el último guardado pasa a ser el default del panel
  //    del análisis siguiente. El análisis SIEMPRE manda valores explícitos.
  getPriorsProfile: (): Promise<{
    origen: 'guardado' | 'defectos';
    valores: Record<string, unknown>;
    updated_at?: string | null;
  }> => apiFetch('/priors/active'),

  putPriorsProfile: (valores: Record<string, unknown>): Promise<{
    origen: 'guardado' | 'defectos';
    valores: Record<string, unknown>;
  }> => apiFetch('/priors/active', { method: 'PUT', body: JSON.stringify(valores) }),

  healthCheck: (): Promise<{ status: string; service: string; version: string }> =>
    apiFetch('/health'),

  /** Lista todas las reconstrucciones disponibles en /results. */
  listPatients: (): Promise<PatientsResponse> =>
    apiFetch('/patients'),

  /**
   * Lista los PNGs disponibles para una combinación
   * reconstrucción / algoritmo / tipo de imagen.
   */
  listImages: (
    date: string,
    folder: string,
    algorithm: string,
    imageType: string,
  ): Promise<ImageListResponse> =>
    apiFetch(`/images/${encodeURIComponent(date)}/${encodeURIComponent(folder)}/${algorithm}/${imageType}`),

  /**
   * Retorna dimensiones (width, height, count) de la serie de imágenes.
   * Útil para configurar el canvas con las dimensiones reales.
   */
  getImageDimensions: (
    date: string,
    folder: string,
    algorithm: string,
    imageType: string,
  ): Promise<ImageDimensions> =>
    apiFetch(`/images/${encodeURIComponent(date)}/${encodeURIComponent(folder)}/${algorithm}/${imageType}/dimensions`),

  /**
   * Construye la URL para mostrar un PNG en un <img> o <canvas>.
   * El PNG es servido por la API sin modificación.
   */
  getImageUrl: (
    date: string,
    folder: string,
    algorithm: string,
    imageType: string,
    filename: string,
  ): string =>
    `${BASE_API}/images/${encodeURIComponent(date)}/${encodeURIComponent(folder)}/${algorithm}/${imageType}/${encodeURIComponent(filename)}`,

  /**
   * URL alternativa directa vía nginx (más eficiente para imágenes grandes).
   * Requiere que el árbol de /resultados esté montado en nginx.
   */
  getStaticImageUrl: (
    date: string,
    folder: string,
    algorithm: string,
    imageType: string,
    filename: string,
  ): string =>
    `${BASE_STATIC}/${date}/${folder}/${algorithm}/png/${imageType}/${filename}`,

  /**
   * Valida coordenadas de ROI contra las dimensiones reales de la imagen.
   * Retorna ROIs ajustadas si alguna está fuera de límites.
   * Las coordenadas del request deben ser en píxeles de la imagen original.
   */
  previewDepth: (request:object):Promise<{width:number;height:number;sectors:number[][][]}> =>
    apiFetch('/analysis/depth/preview',{method:'POST',body:JSON.stringify(request)}),
  previewBands: (request:object):Promise<{total:number;avisos:string[];grupos:Array<{
    roi:number;band:number;component:number;n_px:number;pixels:[number,number][];
  }>}> => apiFetch('/analysis/bands/preview',{method:'POST',body:JSON.stringify(request)}),

  validateROI: (request: ROIValidateRequest): Promise<ROIValidateResponse> =>
    apiFetch('/validate-roi', {
      method: 'POST',
      body: JSON.stringify(request),
    }),

  /**
   * Lanza la alineación ECC de una serie de imágenes en background.
   * Retorna 202 con job_id; hacer polling a poll_url cada ~3s.
   * Si la carpeta _alineadas ya existe, retorna sin recalcular.
   */
  launchAlignment: (request: AlignRequest): Promise<AlignLaunchResponse> =>
    apiFetch('/align', {
      method: 'POST',
      body: JSON.stringify(request),
    }),

  /**
   * Consulta el estado de un job de alineación.
   * Cuando status === 'COMPLETED', aligned_folder contiene la URL nginx
   * para las imágenes alineadas.
   */
  getAlignmentJob: (jobId: string): Promise<AlignJobResponse> =>
    apiFetch(`/align/${encodeURIComponent(jobId)}`),

  /**
   * Lanza el pipeline completo de extracción ROI + análisis T2* en background.
   * Retorna 202 con analysis_id; hacer polling a poll_url cada ~3s.
   */
  launchAnalysis: (request: AnalysisRequest): Promise<AnalysisLaunchResponse> =>
    apiFetch('/analysis', {
      method: 'POST',
      body: JSON.stringify(request),
    }),

  /**
   * Lanza el MISMO análisis sobre varias reconstrucciones (y varias secciones
   * corticales si viene rois_tejido): un hijo por (recon × sección), en
   * secuencia y en el orden pedido. 202 con batch_id + los analysis_id hijos.
   * Un hijo que falla no aborta a los demás (el lote queda PARTIAL).
   */
  launchAnalysisBatch: (request: AnalysisBatchRequest): Promise<AnalysisBatchLaunchResponse> =>
    apiFetch('/analysis/batch', {
      method: 'POST',
      body: JSON.stringify(request),
    }),

  /**
   * Consulta el estado AGREGADO del lote. Si el contenedor se reinició, se
   * reconstruye desde Parse: los hijos guardados aparecen COMPLETED y el
   * resto FAILED con motivo (relanzables con launchAnalysis single).
   */
  // M9: recálculo masivo de TODO el histórico (o rango por createdAt), en background
  recalcularMasivo: (body: RecalcularBody): Promise<RecalcMasivoLaunch> =>
    apiFetch('/analysis/recalcular-masivo', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getRecalcMasivo: (jobId: string): Promise<RecalcMasivoJob> =>
    apiFetch(`/analysis/recalcular-masivo/${encodeURIComponent(jobId)}`),

  // M9: recalcular un análisis con sus propias series (doc NUEVO con recalculo_de)
  recalcular: (objectId: string, body: RecalcularBody): Promise<RecalcularResponse> =>
    apiFetch(`/analysis/${encodeURIComponent(objectId)}/recalcular`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  getAnalysisBatch: (batchId: string): Promise<AnalysisBatchJobResponse> =>
    apiFetch(`/analysis/batch/${encodeURIComponent(batchId)}`),

  /**
   * Consulta el estado de un análisis T2*.
   * Cuando status === 'COMPLETED', `results` contiene T2StarResults y
   * `plot_data` contiene el JSON para renderizar el gráfico con Plotly.
   */
  getAnalysisJob: (analysisId: string): Promise<AnalysisJobResponse> =>
    apiFetch(`/analysis/${encodeURIComponent(analysisId)}`),

  /**
   * Elimina un análisis completo en cascada:
   *   - Documento AnalisisT2Star en Parse
   *   - Todas las filas DatosROI asociadas
   *   - Directorio físico /analysis/{id}/ (preview JPG, Excel, etc.)
   * No deja residuos. Retorna métricas del borrado.
   */
  deleteAnalysis: (analysisId: string): Promise<{
    analysis_id: string;
    parse: { analysis_deleted: boolean; roi_deleted: number; errors: string[] };
    disk_deleted: boolean;
    disk_error: string | null;
    job_removed: boolean;
    residual_previews_deleted: number;
    residual_preview_error: string | null;
  }> =>
    apiFetch(`/analysis/${encodeURIComponent(analysisId)}`, { method: 'DELETE' }),

  /**
   * URL directa del JPEG con preview de las ROIs superpuestas.
   * Puede usarse como src de <img>.
   */
  getPreviewRoiUrl: (analysisId: string): string =>
    `${BASE_API}/analysis/${encodeURIComponent(analysisId)}/preview-roi`,

  /**
   * URL del informe PDF (tamaño oficio) de un análisis T2*. Lo arma el servidor
   * con el mismo formato que el informe del módulo de mapas-t2: identificación
   * e imágenes, ajuste, señal por eco, comparación de modelos y notas. El nombre
   * del archivo lo pone el servidor: `<id_análisis>_<id_sujeto>.pdf`. `inline`
   * lo abre en el visor del navegador en vez de descargarlo.
   */
  reportPdfUrl: (analysisId: string, inline: boolean = false): string =>
    `${BASE_API}/analysis/${encodeURIComponent(analysisId)}/report-pdf?inline=${inline ? 1 : 0}`,

  /**
   * URL de descarga del Excel MASIVO de análisis: una fila por análisis con
   * marca temporal completa (fecha + HH:MM:SS), métricas T2* en formato ancho
   * (LSQ/MLE Short/Long/BM + fracciones + Porosidad % S/(S+L)), cruce con el
   * registro del paciente y links clicables al Preview ROIs / reporte / Excel
   * individual. Incluye hoja Diccionario. `base_url` se envía para que los
   * links salgan absolutos y clicables desde Excel.
   */
  getHistoryExportUrl: (params?: {
    fecha_desde?: string;
    fecha_hasta?: string;
    limit?: number;
    /** PI clásico dual-eco (M8): TEs objetivo en µs — cada análisis del rango
     *  usa su eco más cercano y reporta los efectivos en columnas. */
    pi_te_corto_us?: number;
    pi_te_largo_us?: number;
  }): string => {
    const qs = new URLSearchParams();
    if (params?.fecha_desde) qs.set('fecha_desde', params.fecha_desde);
    if (params?.fecha_hasta) qs.set('fecha_hasta', params.fecha_hasta);
    if (params?.limit != null) qs.set('limit', String(params.limit));
    if (params?.pi_te_corto_us != null && params?.pi_te_largo_us != null) {
      qs.set('pi_te_corto_us', String(params.pi_te_corto_us));
      qs.set('pi_te_largo_us', String(params.pi_te_largo_us));
    }
    qs.set('base_url', window.location.origin);
    return `${BASE_API}/history/export/excel?${qs.toString()}`;
  },

  /**
   * TEs disponibles en el historial (unión de los análisis recientes, con
   * cuántos usan cada uno) — alimenta los selects de TE del export masivo.
   */
  getTesDisponibles: (limit?: number): Promise<{
    tes: { te_us: number; n_analisis: number }[];
    n_analisis_considerados: number;
  }> => apiFetch(`/history/tes-disponibles${limit != null ? `?limit=${limit}` : ''}`),

  /**
   * Lista el historial de análisis T2* almacenados en Parse Server.
   * Si Parse no está configurado, retorna lista vacía sin error.
   */
  listHistory: (params?: {
    paciente_id?: string;
    limit?: number;
  }): Promise<HistoryResponse> => {
    const qs = new URLSearchParams();
    if (params?.paciente_id) qs.set('paciente_id', params.paciente_id);
    if (params?.limit != null) qs.set('limit', String(params.limit));
    const query = qs.toString() ? `?${qs}` : '';
    return apiFetch(`/history${query}`);
  },

  /**
   * Retorna el documento completo de un análisis por objectId de Parse.
   */
  getHistoryItem: (objectId: string): Promise<AnalysisHistoryItem> =>
    apiFetch(`/history/${encodeURIComponent(objectId)}`),

  /**
   * Lista compacta {fecha, paciente_id, analysis_id} para poblar selectores
   * anidados (fecha → paciente → análisis) en el frontend.
   */
  listHistoryFacets: (params?: {
    fecha_desde?: string;
    fecha_hasta?: string;
    limit?: number;
  }): Promise<AnalysisFacetsResponse> => {
    const qs = new URLSearchParams();
    if (params?.fecha_desde) qs.set('fecha_desde', params.fecha_desde);
    if (params?.fecha_hasta) qs.set('fecha_hasta', params.fecha_hasta);
    if (params?.limit != null) qs.set('limit', String(params.limit));
    const query = qs.toString() ? `?${qs}` : '';
    return apiFetch(`/history/facets${query}`);
  },

  /**
   * Lista datos ROI por TE, paginados y filtrables por analysis_id / paciente_id.
   */
  listROIData: (params?: {
    analysis_id?: string;
    paciente_id?: string;
    skip?: number;
    limit?: number;
  }): Promise<ROIDataResponse> => {
    const qs = new URLSearchParams();
    if (params?.analysis_id) qs.set('analysis_id', params.analysis_id);
    if (params?.paciente_id) qs.set('paciente_id', params.paciente_id);
    if (params?.skip  != null) qs.set('skip',  String(params.skip));
    if (params?.limit != null) qs.set('limit', String(params.limit));
    const query = qs.toString() ? `?${qs}` : '';
    return apiFetch(`/roi-data${query}`);
  },

  /**
   * URL para descargar el Excel de datos ROI desde Parse (generado en tiempo real).
   */
  getROIDataExportUrl: (analysisId: string): string =>
    `${BASE_API}/roi-data/export?analysis_id=${encodeURIComponent(analysisId)}`,

  /**
   * URL para descargar un Excel con TODOS los análisis de un sujeto (paciente_id).
   * Resuelve el bug de "sólo un análisis a la vez" al elegir "Todos los del paciente".
   */
  getROIDataExportByPacienteUrl: (pacienteId: string): string =>
    `${BASE_API}/roi-data/export?paciente_id=${encodeURIComponent(pacienteId)}`,

  /**
   * URL para descargar un Excel con TODA la base de datos ROI (análisis final).
   * Filtros opcionales por rango de fecha de reconstrucción (YYYY-MM-DD).
   */
  getROIDataExportAllUrl: (params?: { fechaDesde?: string; fechaHasta?: string }): string => {
    const qs = new URLSearchParams();
    if (params?.fechaDesde) qs.set('fecha_desde', params.fechaDesde);
    if (params?.fechaHasta) qs.set('fecha_hasta', params.fechaHasta);
    const query = qs.toString() ? `?${qs}` : '';
    return `${BASE_API}/roi-data/export-all${query}`;
  },

  /**
   * URL para descargar el Excel guardado en disco junto al análisis.
   */
  getROIDataFileUrl: (analysisId: string): string =>
    `${BASE_API}/roi-data/file/${encodeURIComponent(analysisId)}`,
};
