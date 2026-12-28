/**
 * SegmentacionService
 * ====================
 * Cliente HTTP para la API Segmentación Ósea (Metaheurística).
 *
 * Red:
 *   Browser → nginx:80 → /api/segmentacion/        → segmentacion-api:8008 (FastAPI)
 *   Browser → nginx:80 → /segmentacion-files/       → artefactos servidos directos
 */

import type {
  AnalysisListResponse,
  AnalysisStartResponse,
  AreaResponse,
  ConfirmResponse,
  MaskCoordsResponse,
  DicomFileInfo,
  DicomFilesResponse,
  DicomSubjectsResponse,
  FillResponse,
  ImageListResponse,
  ManualSegRequest,
  ManualValidateRequest,
  ManualValidateResponse,
  MaskResponse,
  MaskSelectRequest,
  MaterializeRequest,
  MaterializeResponse,
  PerpendicularRequest,
  PerpendicularResponse,
  PerpendicularThresholdPreview,
  PerpendicularThresholdRequest,
  ReconstructionListResponse,
  SegJobResponse,
  SegLaunchResponse,
  SegRunRequest,
  SegmentationOptions,
  SmoothResponse,
  ThicknessMeasureRequest,
  ThicknessOverlayRequest,
  ThicknessOverlayResponse,
  ThicknessResponse,
  TramoMeasureRequest,
  TramoResponse,
  ValidateResponse,
} from 'types/segmentacion.types';

const BASE_API = '/api/segmentacion/api/v1';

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
        // FastAPI 422: detalle = lista de errores de validación. Sin esto el
        // Error() serializa el array como "[object Object]" y no se ve QUÉ
        // campo falló (p. ej. max_mm ≤ min_mm en los parámetros perpendiculares).
        detail = d.map((e: { loc?: unknown; msg?: string }) => {
          const campo = Array.isArray(e?.loc) ? e.loc.slice(1).join('.') : '';
          return campo ? `${campo}: ${e?.msg ?? ''}` : (e?.msg ?? JSON.stringify(e));
        }).join(' · ');
      } else {
        detail = d?.message ?? detail;
      }
    } catch {
      /* body no es JSON */
    }
    throw new Error(detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const SegmentacionService = {
  // ── Etapa 3 — selección ──────────────────────────────────────────────────
  listReconstructions: (): Promise<ReconstructionListResponse> =>
    apiFetch('/reconstructions'),

  listSubjectReconstructions: (sujetoId: string): Promise<ReconstructionListResponse> =>
    apiFetch(`/patients/${encodeURIComponent(sujetoId)}/reconstructions`),

  listImages: (
    date: string, folder: string, algorithm: string, imageType: string,
  ): Promise<ImageListResponse> =>
    apiFetch(
      `/images/${encodeURIComponent(date)}/${encodeURIComponent(folder)}/${algorithm}/${imageType}`,
    ),

  imageUrl: (
    date: string, folder: string, algorithm: string, imageType: string, filename: string,
  ): string =>
    `/resultados/${encodeURIComponent(date)}/${encodeURIComponent(folder)}` +
    `/${algorithm}/png/${imageType}/${encodeURIComponent(filename)}`,

  // ── Fuente DICOM (T1 3D + localizer 2D) — 3ª actualización ────────────────
  listDicomSubjects: (): Promise<DicomSubjectsResponse> => apiFetch('/dicom/subjects'),

  listDicomFiles: (codigoEstudio: string): Promise<DicomFilesResponse> =>
    apiFetch(`/dicom/subjects/${encodeURIComponent(codigoEstudio)}/files`),

  getDicomFileInfo: (fileId: string): Promise<DicomFileInfo> =>
    apiFetch(`/dicom/files/${encodeURIComponent(fileId)}/info`),

  // Preview 8-bit de un corte (servido por la API; el .dcm vive en el volumen)
  dicomPreviewUrl: (fileId: string, eje: string, indice: number): string =>
    `${BASE_API}/dicom/files/${encodeURIComponent(fileId)}/preview?eje=${eje}&indice=${indice}`,

  materializeDicom: (fileId: string, body: MaterializeRequest): Promise<MaterializeResponse> =>
    apiFetch(`/dicom/files/${encodeURIComponent(fileId)}/materialize`, {
      method: 'POST', body: JSON.stringify(body),
    }),

  // Imagen 16-bit materializada (servida por nginx desde /segmentacion-files/)
  dicomImageUrl: (srcId: string): string =>
    `/segmentacion-files/dicom/${encodeURIComponent(srcId)}/image.png`,

  // ── Etapa 12 — análisis ──────────────────────────────────────────────────
  startAnalysis: (date: string, folder: string): Promise<AnalysisStartResponse> =>
    apiFetch('/analysis/start', { method: 'POST', body: JSON.stringify({ date, folder }) }),

  listAnalyses: (sujetoId?: string): Promise<AnalysisListResponse> =>
    apiFetch(`/analysis${sujetoId ? `?sujeto_id=${encodeURIComponent(sujetoId)}` : ''}`),

  // ── Etapas 4-5 — segmentación metaheurística ─────────────────────────────
  getOptions: (): Promise<SegmentationOptions> => apiFetch('/segmentation/options'),

  validate: (body: {
    metaheuristic: string; objective: string; dimension: number;
    pop_size: number; epochs: number;
  }): Promise<ValidateResponse> =>
    apiFetch('/segmentation/validate', { method: 'POST', body: JSON.stringify(body) }),

  runSegmentation: (req: SegRunRequest): Promise<SegLaunchResponse> =>
    apiFetch('/segmentation/run', { method: 'POST', body: JSON.stringify(req) }),

  getSegmentationJob: (segId: string): Promise<SegJobResponse> =>
    apiFetch(`/segmentation/${segId}`),

  // ── Etapas 4-5 / 8 — segmentación manual (2 polígonos) ───────────────────
  segmentManual: (req: ManualSegRequest): Promise<ConfirmResponse> =>
    apiFetch('/segmentation/manual', { method: 'POST', body: JSON.stringify(req) }),

  validateManual: (req: ManualValidateRequest): Promise<ManualValidateResponse> =>
    apiFetch('/segmentation/manual/validate', { method: 'POST', body: JSON.stringify(req) }),

  // ── Etapas 6-10 — máscara ────────────────────────────────────────────────
  selectMask: (req: MaskSelectRequest): Promise<MaskResponse> =>
    apiFetch('/mask/select', { method: 'POST', body: JSON.stringify(req) }),

  fillMask: (maskId: string, closeKernel = 3, keepMarrow = true): Promise<FillResponse> =>
    apiFetch(`/mask/${maskId}/fill`, {
      method: 'POST',
      body: JSON.stringify({ close_kernel: closeKernel, keep_marrow: keepMarrow }),
    }),

  smoothMask: (
    maskId: string, openKernel = 3, blurKsize = 5, approxEpsilon = 0,
  ): Promise<SmoothResponse> =>
    apiFetch(`/mask/${maskId}/smooth`, {
      method: 'POST',
      body: JSON.stringify({ open_kernel: openKernel, blur_ksize: blurKsize, approx_epsilon: approxEpsilon }),
    }),

  confirmMask: (maskId: string): Promise<ConfirmResponse> =>
    apiFetch(`/mask/${maskId}/confirm`, { method: 'POST' }),

  /** Coords de la máscara como [[x,y],...] (para alimentar análisis-t2 /pixel-analysis). */
  getMaskCoords: (
    maskId: string, stage: 'final' | 'filled' | 'raw' = 'final',
  ): Promise<MaskCoordsResponse> =>
    apiFetch(`/mask/${maskId}/coords?stage=${stage}`),

  // ── Etapa 3 / 9 — área cortical + médula ──────────────────────────────────
  // FOV/Nx opcionales: si se omiten (DICOM), el backend usa el PixelSpacing del header.
  computeArea: (maskId: string, fovMm?: number | null, nx?: number | null): Promise<AreaResponse> =>
    apiFetch(`/mask/${maskId}/area`, {
      method: 'POST',
      body: JSON.stringify(fovMm && nx ? { fov_mm: fovMm, nx } : {}),
    }),

  // ── Etapas 11, 13 — grosor ───────────────────────────────────────────────
  measureThickness: (req: ThicknessMeasureRequest): Promise<ThicknessResponse> =>
    apiFetch('/thickness/measure', { method: 'POST', body: JSON.stringify(req) }),

  // ── Modo tramo — promedio de grosor sobre un segmento (runbook
  //    grosor-cortical-tramo.md): dos líneas con rotación compartida, N
  //    muestras interpoladas, distribución por pared.
  measureTramo: (req: TramoMeasureRequest): Promise<TramoResponse> =>
    apiFetch('/thickness/measure-tramo', { method: 'POST', body: JSON.stringify(req) }),

  getThicknessView: (thkId: string): Promise<ThicknessResponse> =>
    apiFetch(`/thickness/${thkId}/view`),

  getTramoView: (thkId: string): Promise<TramoResponse> =>
    apiFetch(`/thickness/${thkId}/view-tramo`),

  regenerateThicknessOverlay: (
    thkId: string, req: ThicknessOverlayRequest,
  ): Promise<ThicknessOverlayResponse> =>
    apiFetch(`/thickness/${thkId}/overlay`, { method: 'POST', body: JSON.stringify(req) }),

  exportExcelUrl: (thkId: string): string => `${BASE_API}/thickness/${thkId}/export-excel`,

  // ── Método perpendicular — perfiles perpendiculares al borde sobre la
  //    intensidad original (tercera opción del paso 5). ADITIVO a la cruz y al
  //    tramo: no toca sus endpoints.
  /** Qué selecciona el umbral dentro del rectángulo (máscara de píxeles oscuros
   *  + histograma crudo). No mide nada. */
  confirmedForSlice: (src: string) => apiFetch<Array<{
    confirmation: ConfirmResponse; area: AreaResponse|null; analysis_id: string|null; created_at: string;
  }>>(`/thickness/perpendicular/confirmed?src_id=${encodeURIComponent(src)}`),

  guidePerpendicular: (req: Pick<PerpendicularRequest, 'mask_id' | 'pixel_spacing_mm' | 'params'> & {line?: [PerpendicularRequest['seed'],PerpendicularRequest['seed']]}, lang: string) =>
    apiFetch<Required<Pick<PerpendicularRequest, 'roi' | 'seed' | 'limit_a' | 'limit_b'>> & {detail_index:number|null}>(
      `/thickness/perpendicular/guide?lang=${lang}`, { method: 'POST', body: JSON.stringify(req) }),

  figurePerpendicular: async (req: PerpendicularRequest, lang: string, fmt: 'preview'|'pdf'|'png', saved: string, signal?: AbortSignal) => {
    const res = await fetch(`${BASE_API}/thickness/perpendicular/figure?lang=${lang}&fmt=${fmt}&saved=${encodeURIComponent(saved)}`, {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(req), signal,
    });
    if (!res.ok) throw new Error(String(res.status));
    return res.blob();
  },

  perpendicularThresholdPreview: (req: PerpendicularThresholdRequest): Promise<PerpendicularThresholdPreview> =>
    apiFetch('/thickness/perpendicular/threshold-preview', { method: 'POST', body: JSON.stringify(req) }),

  /** Calcula sin persistir (vuelve a correr al cambiar cualquier entrada). */
  previewPerpendicular: (req: PerpendicularRequest): Promise<PerpendicularResponse> =>
    apiFetch('/thickness/perpendicular/preview', { method: 'POST', body: JSON.stringify(req) }),

  /** Mide y guarda (overlay, figura, Excel y doc en el historial). */
  measurePerpendicular: (req: PerpendicularRequest): Promise<PerpendicularResponse> =>
    apiFetch('/thickness/perpendicular/measure', { method: 'POST', body: JSON.stringify(req) }),

  /** Vista de una medición perpendicular guardada, sin recalcular. 404 si el id
   *  no es de una medición perpendicular. */
  getPerpendicularView: (thkId: string): Promise<PerpendicularResponse> =>
    apiFetch(`/thickness/${thkId}/view-perpendicular`),

  /** Última medición perpendicular guardada de una máscara (404 si no hay ninguna). */
  getLastPerpendicular: (maskId: string): Promise<PerpendicularResponse> =>
    apiFetch(`/thickness/last-perpendicular?mask_id=${encodeURIComponent(maskId)}`),
};
