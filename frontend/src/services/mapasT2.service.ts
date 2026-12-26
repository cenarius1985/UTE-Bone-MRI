/**
 * MapasT2Service
 * ==============
 * Cliente HTTP para la API Mapas T2 (Etapas 1-8 ya activas).
 *
 * Red:
 *   Browser → nginx:80 → /api/mapas-t2/        → mapas-t2-api:8003 (FastAPI)
 *   Browser → nginx:80 → /mapas-t2-files/      → archivos servidos directos
 *   Browser → nginx:80 → /resultados/          → series alineadas (read-only)
 */

import type {
  AlignJobResponse,
  AlignLaunchResponse,
  AlignRequest,
  CollageRegenerateResponse,
  ComparisonResponse,
  CorticalSegmentationRequest,
  DistribucionResponse,
  Encuadre,
  ImageDimensions,
  ImageListResponse,
  OverlayRequest,
  OverlayResponse,
  PiInfoResponse,
  PiOverlayRequest,
  PiOverlayResponse,
  PixelAnalysisJobResponse,
  PixelAnalysisLaunchResponse,
  PixelAnalysisRequest,
  PixelSelectionResponse,
  ReconstructionListResponse,
  SegmentationPreviewResponse,
  SegmentationResponse,
  SegmentationValidationResult,
  T2MapJobResponse,
  T2MapLaunchResponse,
  T2MapNoSeparationRequest,
  T2SeriesInfo,
  T2StatsResponse,
  T2WithSeparationLaunchResponse,
  T2WithSeparationRequest,
  T2WithSeparationStatus,
  Vertex,
  WFJobResponse,
  WFLaunchResponse,
  WFSeparationRequest,
} from 'types/mapasT2.types';

// ── Configuración ─────────────────────────────────────────────────────────────

const BASE_API = '/api/mapas-t2/api/v1';

// ── Helper ────────────────────────────────────────────────────────────────────

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_API}${path}`, {
    headers: { 'Content-Type': 'application/json', ...options?.headers },
    ...options,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body?.detail ?? detail;
    } catch {
      /* body no es JSON */
    }
    throw new Error(detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// ── Servicio ──────────────────────────────────────────────────────────────────

export const MapasT2Service = {
  // ── Etapa 1 — health ────────────────────────────────────────────────────────
  healthCheck: (): Promise<{ status: string; service: string; version: string }> =>
    apiFetch('/health'),

  // ── Etapa 2 — selección ─────────────────────────────────────────────────────
  listReconstructions: (): Promise<ReconstructionListResponse> =>
    apiFetch('/reconstructions'),

  listImages: (
    date: string, folder: string, algorithm: string, imageType: string,
  ): Promise<ImageListResponse> =>
    apiFetch(
      `/images/${encodeURIComponent(date)}/${encodeURIComponent(folder)}` +
      `/${algorithm}/${imageType}`,
    ),

  getImageDimensions: (
    date: string, folder: string, algorithm: string, imageType: string,
  ): Promise<ImageDimensions> =>
    apiFetch(
      `/images/${encodeURIComponent(date)}/${encodeURIComponent(folder)}` +
      `/${algorithm}/${imageType}/dimensions`,
    ),

  getSeriesInfo: (
    date: string, folder: string, algorithm: string, imageType: string,
  ): Promise<T2SeriesInfo> =>
    apiFetch(
      `/series-info/${encodeURIComponent(date)}/${encodeURIComponent(folder)}` +
      `/${algorithm}/${imageType}`,
    ),

  /** URL nginx directa para un PNG alineado (sin pasar por la API). */
  alignedImageUrl: (
    date: string, folder: string, algorithm: string, imageType: string, filename: string,
  ): string =>
    `/resultados/${encodeURIComponent(date)}/${encodeURIComponent(folder)}` +
    `/${algorithm}/png/${imageType}_alineadas/${encodeURIComponent(filename)}`,

  // ── Etapa 3 — alineación ────────────────────────────────────────────────────
  launchAlignment: (req: AlignRequest): Promise<AlignLaunchResponse> =>
    apiFetch('/align', { method: 'POST', body: JSON.stringify(req) }),

  getAlignmentJob: (jobId: string): Promise<AlignJobResponse> =>
    apiFetch(`/align/${jobId}`),

  // ── Etapa 4 — segmentación ──────────────────────────────────────────────────
  validatePolygons: (body: {
    polygon_external: Vertex[];
    polygon_internal: Vertex[];
    image_width: number;
    image_height: number;
    escala_canvas?: number;
  }): Promise<SegmentationValidationResult> =>
    apiFetch('/segmentation/validate', { method: 'POST', body: JSON.stringify(body) }),

  createCorticalSegmentation: (req: CorticalSegmentationRequest): Promise<SegmentationResponse> =>
    apiFetch('/segmentation/cortical', { method: 'POST', body: JSON.stringify(req) }),

  getSegmentation: (segId: string): Promise<Record<string, unknown>> =>
    apiFetch(`/segmentation/${segId}`),

  /** Vuelve a pintar `preview.png` de una segmentación con el encuadre pedido
   *  (zoom en la máscara por defecto). No cambia las máscaras ni las áreas. */
  regenerateSegmentationPreview: (
    segId: string, encuadre: Encuadre = 'mascara',
  ): Promise<SegmentationPreviewResponse> =>
    apiFetch(`/segmentation/${segId}/preview`, {
      method: 'POST', body: JSON.stringify({ encuadre }),
    }),

  deleteSegmentation: (segId: string): Promise<{ segmentation_id: string; deleted: boolean }> =>
    apiFetch(`/segmentation/${segId}`, { method: 'DELETE' }),

  // ── Etapa 5 — T2 sin separación ─────────────────────────────────────────────
  launchT2NoSeparation: (req: T2MapNoSeparationRequest): Promise<T2MapLaunchResponse> =>
    apiFetch('/t2-map/no-separation', { method: 'POST', body: JSON.stringify(req) }),

  getT2Job: (jobId: string): Promise<T2MapJobResponse> =>
    apiFetch(`/t2-map/${jobId}`),

  // ── Etapa 6 — WF separación ─────────────────────────────────────────────────
  compareDixon: (id: string, engine: 'julia_cpu' | 'julia_cuda', regularization: number) =>
    apiFetch<{ seconds: number; te_us: number[]; regions: Record<string, {
      pixels: number; t2_mae_ms: number | null; water_pi_mae_pp: number;
    }> }>(`/wf-separation/${id}/compare`, {
      method: 'POST', body: JSON.stringify({ engine, regularization }),
    }),

  launchWfSeparation: (req: WFSeparationRequest): Promise<WFLaunchResponse> =>
    apiFetch('/wf-separation', { method: 'POST', body: JSON.stringify(req) }),

  getWfJob: (wfId: string): Promise<WFJobResponse> =>
    apiFetch(`/wf-separation/${wfId}`),

  /** Rehace el collage con el encuadre pedido (zoom en la máscara por defecto).
   *  La URL que devuelve es la ruta real del job en disco. */
  regenerateCollage: (
    wfId: string, encuadre: Encuadre = 'mascara',
  ): Promise<CollageRegenerateResponse> =>
    apiFetch(`/wf-separation/${wfId}/collage`, {
      method: 'POST', body: JSON.stringify({ encuadre }),
    }),

  // ── Etapa 7 — T2 con separación ─────────────────────────────────────────────
  launchT2WithSeparation: (req: T2WithSeparationRequest): Promise<T2WithSeparationLaunchResponse> =>
    apiFetch('/t2-map/with-separation', { method: 'POST', body: JSON.stringify(req) }),

  getT2WithSeparationStatus: (
    t2WaterId: string, t2FatId: string,
  ): Promise<T2WithSeparationStatus> =>
    apiFetch(`/t2-map/with-separation/${t2WaterId}/${t2FatId}`),

  // ── Etapa 8 — visualización + stats + comparison + export ───────────────────
  getStats: (t2MapId: string, histBins: number = 50): Promise<T2StatsResponse> =>
    apiFetch(`/t2-map/${t2MapId}/stats?hist_bins=${histBins}`),

  /** Datos de las gráficas de distribución de la sesión del mapa (histograma,
   *  escala logarítmica, acumulada y señal media por eco de Total / Water /
   *  Fat): los mismos con los que se dibuja el informe PDF. */
  getDistribucion: (t2MapId: string): Promise<DistribucionResponse> =>
    apiFetch(`/t2-map/${t2MapId}/distribucion`),

  regenerateOverlay: (t2MapId: string, req: OverlayRequest): Promise<OverlayResponse> =>
    apiFetch(`/t2-map/${t2MapId}/overlay`, { method: 'POST', body: JSON.stringify(req) }),

  // ── PRD 12 — Índice de porosidad dual-eco por píxel ─────────────────────────
  /** PI = 100·S(TE_largo)/S(TE_corto) crudo por píxel sobre la máscara del mapa.
   *  Recalcula mapas ya existentes sin re-ajustar (lee 2 ecos + valid_mask). */
  generatePiOverlay: (t2MapId: string, req: PiOverlayRequest): Promise<PiOverlayResponse> =>
    apiFetch(`/t2-map/${t2MapId}/pi-overlay`, { method: 'POST', body: JSON.stringify(req) }),
  /** Rejilla de TEs de la serie del mapa (alimenta los selects) + PI previo. */
  getPiInfo: (t2MapId: string): Promise<PiInfoResponse> =>
    apiFetch(`/t2-map/${t2MapId}/pi-info`),

  getComparison: (
    ids: { t2_id?: string; t2w_id?: string; t2f_id?: string },
  ): Promise<ComparisonResponse> => {
    const qs = new URLSearchParams();
    if (ids.t2_id)  qs.set('t2_id',  ids.t2_id);
    if (ids.t2w_id) qs.set('t2w_id', ids.t2w_id);
    if (ids.t2f_id) qs.set('t2f_id', ids.t2f_id);
    return apiFetch(`/t2-map/comparison?${qs.toString()}`);
  },

  /** URL para descargar el Excel multi-hoja del mapa T2. */
  exportExcelUrl: (t2MapId: string): string =>
    `${BASE_API}/t2-map/${t2MapId}/export-excel`,

  /**
   * URL del Excel GENERAL: todos los análisis de todos los sujetos, cada fila
   * con su `id_sujeto`. `fecha_desde`/`fecha_hasta` (YYYY-MM-DD) acotan por el
   * día en que se CREÓ el análisis; `id_sujeto` es la clave EXACTA del sujeto
   * de prueba (`Paciente.codigo_estudio`), no un texto parcial.
   */
  exportExcelGeneralUrl: (
    params?: { fecha_desde?: string; fecha_hasta?: string; id_sujeto?: string },
  ): string => {
    const qs = new URLSearchParams();
    if (params?.fecha_desde) qs.set('fecha_desde', params.fecha_desde);
    if (params?.fecha_hasta) qs.set('fecha_hasta', params.fecha_hasta);
    if (params?.id_sujeto)   qs.set('id_sujeto', params.id_sujeto);
    const s = qs.toString();
    return `${BASE_API}/t2-map/export-excel-general${s ? `?${s}` : ''}`;
  },

  /**
   * URL del informe PDF (tamaño oficio) de un mapa T2. El nombre del archivo
   * lo pone el servidor: `<id_análisis>_<id_sujeto>.pdf` (sólo el del análisis
   * si ya contiene el del sujeto). `inline` lo abre en el visor del navegador
   * en vez de descargarlo.
   */
  reportPdfUrl: (t2MapId: string, inline: boolean = false): string =>
    `${BASE_API}/t2-map/${t2MapId}/report-pdf?inline=${inline ? 1 : 0}`,

  // ── Feature "selección por decaimiento rápido" ──────────────────────────────
  // Ajuste T2 pixel-wise sobre una máscara arbitraria (del módulo de
  // segmentación) + selección del P% de píxeles que decaen más rápido.

  launchPixelAnalysis: (req: PixelAnalysisRequest): Promise<PixelAnalysisLaunchResponse> =>
    apiFetch('/pixel-analysis', { method: 'POST', body: JSON.stringify(req) }),

  getPixelAnalysisJob: (pixelAnalysisId: string): Promise<PixelAnalysisJobResponse> =>
    apiFetch(`/pixel-analysis/${pixelAnalysisId}`),

  /**
   * Selecciona el `percentile`% de píxeles con T2 más corto (los que decaen más
   * rápido). Barato: no re-ajusta. Devuelve las posiciones + un overlay de dónde
   * caen. `percentile=100` → todos (baseline). `order='desc'` → los más lentos.
   */
  selectPixels: (
    pixelAnalysisId: string,
    percentile: number = 20,
    order: 'asc' | 'desc' = 'asc',
  ): Promise<PixelSelectionResponse> =>
    apiFetch(
      `/pixel-analysis/${pixelAnalysisId}/select` +
      `?percentile=${encodeURIComponent(percentile)}&order=${order}`,
    ),
};
