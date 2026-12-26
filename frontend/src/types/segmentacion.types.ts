/**
 * Tipos de la API Segmentación Ósea (Metaheurística) — espejo de los schemas
 * Pydantic del backend `core/api_segmentacion`.
 */

// ── Reconstrucción / imágenes (Etapa 3) ──────────────────────────────────────

export interface AlgorithmInfo {
  name: string;
  image_types: string[];
  image_count: number;
}

export interface ReconstructionInfo {
  date: string;
  folder: string;
  patient_id: string;
  algorithms: AlgorithmInfo[];
  total_images: number;
  created_at: string;
}

export interface ReconstructionListResponse {
  total: number;
  reconstructions: ReconstructionInfo[];
}

export interface ImageInfo {
  filename: string;
  te_us: number | null;
  width: number;
  height: number;
  size_bytes: number;
  download_url: string;
  api_url: string;
  pixel_spacing_mm: number[] | null;
}

export interface ImageListResponse {
  date: string;
  folder: string;
  patient_id: string;
  algorithm: string;
  image_type: string;
  images: ImageInfo[];
  total: number;
}

// ── Análisis (Etapa 12) ──────────────────────────────────────────────────────

export interface AnalysisStartResponse {
  analysis_id: string;
  sujeto_id: string;
  date: string;
  folder: string;
}

export interface AnalysisSummary {
  analysis_id: string;
  sujeto_id: string | null;
  date: string | null;
  folder: string | null;
  created_at: string | null;
  n_seg: number;
  n_mask: number;
  n_thk: number;
  preview_url: string | null;
  thickness_summary: ThicknessSummary | null;
  medicion?: string | null;             // "punto" (cruz) | "tramo" | "perpendicular" (último grosor)
  modo: string | null;                  // "metaheuristic" | "manual" (última máscara)
  area_cortical_mm2: number | null;
  area_marrow_mm2: number | null;
  last_thk_id: string | null;
  last_overlay_url: string | null;
  source_type?: string;                 // "reconstruction" | "dicom"
  dicom?: {                             // procedencia DICOM (si source_type='dicom')
    eje?: string; indice?: number; codigo_estudio?: string;
    file_id?: string; modality?: string; es_3d?: boolean;
  } | null;
}

export interface AnalysisListResponse {
  total: number;
  analyses: AnalysisSummary[];
}

// ── Segmentación metaheurística (Etapas 4-5) ─────────────────────────────────

export interface SegmentationDefaults {
  metaheuristic: string;
  objective: string;
  dimension: number;
  pop_size: number;
  epochs: number;
}

export interface SegmentationOptions {
  metaheuristics: string[];
  objectives: string[];
  dimensions: number[];
  defaults: SegmentationDefaults;
}

export interface ValidateResponse {
  valid: boolean;
  errores: string[];
  advertencias: string[];
}

export interface SegRunRequest {
  // Fuente de imagen (3ª actualización). Default 'reconstruction'.
  source_type?: SourceType;
  src_id?: string | null;              // job src_ (cuando source_type='dicom')
  // Direccionamiento de la reconstrucción UTE (cuando source_type='reconstruction')
  date?: string;
  folder?: string;
  algorithm?: string;
  image_type?: string;
  filename?: string;
  metaheuristic: string;
  objective: string;
  dimension: number;
  pop_size: number;
  epochs: number;
  mode: 'PROD' | 'TEST';
  analysis_id?: string | null;
  roi_polygon?: number[][] | null;     // [[x,y],...] región de interés
  seed?: number;
  robust_percentile?: number;          // recorte robusto de límites (excluye spikes)
}

export interface SegLaunchResponse {
  seg_id: string;
  poll_url: string;
  message: string;
}

export interface SegJobResponse {
  seg_id: string;
  status: 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED';
  poll_url: string;
  created_at: string;
  completed_at: string | null;
  thresholds: number[] | null;
  thresholds_16bit: number[] | null;
  bounds: Record<string, number> | null;
  roi_area_px: number | null;
  n_levels: number | null;
  levels_preview_url: string | null;
  level_urls: string[] | null;
  level_preview_urls: string[] | null;
  labels_url: string | null;
  convergence_url: string | null;
  metrics: Record<string, number> | null;
  elapsed_s: number | null;
  parse_id: string | null;
  error: string | null;
  message: string;
}

// ── Máscara (Etapas 6-10) ────────────────────────────────────────────────────

export interface MaskCoordsResponse {
  mask_id: string;
  stage: string;
  file: string;
  shape: [number, number];       // [H, W]
  n_pixels: number;
  coords: [number, number][];    // [[x,y],...] en píxeles de la imagen segmentada
}

export interface MaskSelectRequest {
  seg_id: string;
  level_index: number;
  combine_levels?: number[] | null;
}

export interface MaskResponse {
  mask_id: string;
  seg_ref: string;
  level_index: number;
  combine_levels: number[] | null;
  mask_raw_url: string;
  overlay_url: string;
  area_px: number;
  parse_id: string | null;
}

export interface FillResponse {
  mask_id: string;
  mask_filled_url: string;
  overlay_url: string;
  holes_filled: number;
  area_px_after: number;
  kept_marrow: boolean;
  marrow_area_px: number | null;
}

export interface SmoothResponse {
  mask_id: string;
  mask_final_url: string;
  overlay_url: string;
  contour_external_url: string;
  contour_internal_url: string | null;
  is_ring: boolean;
  area_px_final: number;
}

export interface ConfirmResponse {
  mask_id: string;
  estado: string;
  source_stage: string;
  modo: string;                         // "metaheuristic" | "manual"
  mask_final_url: string;
  overlay_url: string;
  contour_external_url: string;
  contour_internal_url: string | null;
  area_px: number;                      // cortical (= la máscara)
  area_mm2: number | null;
  mask_marrow_url: string | null;       // médula ósea (cavidad interior)
  area_marrow_px: number | null;
  area_marrow_mm2: number | null;
  pixel_spacing_mm: number[] | null;
  is_ring: boolean;
  warning: string | null;
}

// ── Área cortical + médula (Etapa 3 / 9) ─────────────────────────────────────

export interface AreaRequest {
  fov_mm: number;
  nx: number;
}

export interface AreaResponse {
  mask_id: string;
  area_cortical_px: number;
  area_cortical_mm2: number | null;
  area_marrow_px: number;
  area_marrow_mm2: number | null;
  pixel_spacing_mm: number | null;   // FOV/Nx (mm/px)
  fov_mm: number;
  nx: number;
}

// ── Segmentación manual (Etapas 4-5 / 8) ─────────────────────────────────────

export interface ManualSegRequest {
  source_type?: SourceType;
  src_id?: string | null;
  date?: string;
  folder?: string;
  algorithm?: string;
  image_type?: string;
  filename?: string;
  polygon_external: number[][];         // [[x,y],...] contorno externo del hueso
  polygon_internal: number[][];         // [[x,y],...] contorno interno (médula)
  escala_canvas: number;                // canvas→original; 1.0 si es 1:1
  analysis_id?: string | null;
  sujeto_id?: string | null;
}

// ── Fuente DICOM (T1 3D multiframe + localizer 2D) — 3ª actualización ─────────

export type SourceType = 'reconstruction' | 'dicom';
export type SliceAxis = 'axial' | 'coronal' | 'sagital';

export interface DicomSubject {
  codigo_estudio: string;
  paciente_id: string | null;
  sitio_anatomico: string | null;
  n_dicom: number;
}

export interface DicomSubjectsResponse {
  total: number;
  subjects: DicomSubject[];
}

export interface DicomFile {
  file_id: string;
  paciente_id: string | null;
  codigo_estudio: string | null;
  grupo: string | null;
  categoria: string | null;
  nombre_original: string | null;
  size_bytes: number | null;
  created_at: string | null;
}

export interface DicomFilesResponse {
  total: number;
  files: DicomFile[];
}

export interface AxisInfo {
  n_cortes: number;
  pixel_spacing: number[] | null;        // [row, col] mm/px del plano del eje
}

export interface DicomFileInfo {
  file_id: string;
  es_3d: boolean;
  modality: string | null;
  nombre_original: string | null;
  // 2D (localizer)
  image_shape: number[] | null;          // [H, W]
  pixel_spacing: number[] | null;        // [row, col]
  // 3D (volumen)
  volumen_shape: number[] | null;        // [Z, Y, X]
  spacing_between_slices: number | null;
  ejes: Record<string, AxisInfo> | null; // axial / coronal / sagital
}

export interface MaterializeRequest {
  eje?: SliceAxis;                        // ignorado para 2D
  indice?: number;                       // ignorado para 2D
}

export interface MaterializeResponse {
  src_id: string;
  image_url: string;
  preview_url: string;
  pixel_spacing_mm: number[] | null;
  pixel_spacing_source: string;
  es_3d: boolean;
  corte: Record<string, unknown> | null;
  image_shape: number[] | null;          // [H, W]
}

export interface ManualValidateRequest {
  polygon_external: number[][];
  polygon_internal: number[][];
  image_width: number;
  image_height: number;
  escala_canvas: number;
}

export interface ManualValidateResponse {
  valid: boolean;
  errores: string[];
  advertencias: string[];
}

// ── Grosor cortical (Etapas 11, 13) ──────────────────────────────────────────

export interface Center {
  x: number;
  y: number;
}

export interface ArmThickness {
  inner_px: number | null;
  outer_px: number | null;
  thickness_px: number | null;
  thickness_mm: number | null;
  note: string | null;
}

export interface ThicknessSummary {
  mean_mm: number | null;
  min_mm: number | null;
  max_mm: number | null;
  std_mm: number | null;
  mean_px: number | null;
}

export interface ThicknessMeasureRequest {
  mask_id: string;
  center: Center;
  fov_mm?: number | null;          // campo de visión (mm) — lo ingresa el usuario
  nx?: number | null;              // puntos por rayo = tamaño de matriz
  pixel_spacing_mm?: number[] | null;
  arm_length_px?: number | null;
  rotation_deg?: number;           // rotación de la cruz (°, horario)
  analysis_id?: string | null;
  sujeto_id?: string | null;
}

export interface ThicknessResponse {
  thk_id: string;
  mask_ref: string;
  center: Center;
  pixel_spacing_mm: number[] | null;
  rotation_deg: number;
  thicknesses: Record<string, ArmThickness>;
  summary: ThicknessSummary;
  overlay_url: string;
  excel_url: string;
  analysis_id: string | null;
  sujeto_id: string | null;
  warnings: string[];
  parse_id: string | null;
}

export interface ThicknessOverlayRequest {
  alpha: number;
  mask_color: string;
  cross_color: string;
  show_labels: boolean;
}

export interface ThicknessOverlayResponse {
  thk_id: string;
  overlay_url: string;
  alpha: number;
  mask_color: string;
  cross_color: string;
  show_labels: boolean;
}

// ── Modo TRAMO — promedio de grosor sobre un segmento ────────────────────────
// (runbook grosor-cortical-tramo.md; espejo de TramoMeasureRequest/Response
// del backend api_segmentacion)

export interface TramoMeasureRequest {
  mask_id: string;
  center_start: Center;             // línea de inicio (coords px original)
  center_end: Center;               // línea de término
  rotation_deg?: number;            // COMPARTIDA por ambas líneas (°, horario)
  n_samples?: number | null;        // null = auto (1 cada ~3 px), 2–200
  fov_mm?: number | null;
  nx?: number | null;
  pixel_spacing_mm?: number[] | null;
  arm_length_px?: number | null;
  analysis_id?: string | null;
  sujeto_id?: string | null;
}

export interface TramoSample {
  index: number;
  center: Center;
  position_px: number;
  position_mm: number | null;
  thickness_px_up: number | null;   // pared del lado 'up' rotado
  thickness_mm_up: number | null;
  thickness_px_down: number | null; // pared del lado 'down' rotado
  thickness_mm_down: number | null;
  note: string | null;              // motivo si alguna pared no cruzó
}

export interface TramoSideStats {
  n_total: number;
  n_valid: number;
  n_discarded: number;
  mean_mm: number | null;
  std_mm: number | null;
  min_mm: number | null;
  max_mm: number | null;
  mean_px: number | null;
}

export interface TramoResponse {
  thk_id: string;
  mask_ref: string;
  center_start: Center;
  center_end: Center;
  rotation_deg: number;
  n_samples: number;
  pixel_spacing_mm: number[] | null;
  pixel_spacing_source: string | null;
  sides: Record<string, TramoSideStats>;   // 'up' / 'down' (rotados)
  overall: ThicknessSummary;               // ambas paredes combinadas
  samples: TramoSample[];
  overlay_url: string;                     // Etapa 2 backend: aún vacío
  excel_url: string;                       // Etapa 3: aún vacío
  analysis_id: string | null;
  sujeto_id: string | null;
  warnings: string[];
  parse_id: string | null;
}

// ── Método PERPENDICULAR — perfiles perpendiculares al borde (test.m) ────────
// Tercera opción del paso 5, ADITIVA a Punto (cruz) y Tramo: no usa la máscara,
// mide sobre la intensidad original. Espejo de los schemas Roi /
// PerpendicularParams / Perpendicular* del backend api_segmentacion.

export interface Roi {
  x0: number;                    // esquinas inclusivas, en píxeles originales
  y0: number;
  x1: number;
  y1: number;
}

export type PerpendicularStatistic = 'mean_all' | 'n_smallest' | 'median';
export type PerpendicularSampling = 'subpixel' | 'replica';
export type PerpendicularNormals = 'local' | 'global';
export type PerpendicularStatus = 'valid' | 'out_of_range' | 'outlier' | 'invalid';

export interface PerpendicularParams {
  thr: number;                   // umbral: píxel oscuro si intensidad < thr (unidades crudas)
  length_px: number;             // largo del perfil (px) desde el borde hacia la banda oscura (≤ 500)
  start_offset_px: number;       // px que arranca el perfil ANTES del borde, lado claro (0–50)
  step_px: number;               // paso de muestreo del perfil (px, ≤ 1; sólo sub-píxel)
  min_mm: number;                // grosor mínimo válido (mm)
  max_mm: number;                // grosor máximo válido (mm, > min_mm)
  statistic: PerpendicularStatistic;
  n_smallest: number;            // N de la estadística «N menores» (1–500)
  sampling: PerpendicularSampling;
  normals: PerpendicularNormals;
  window: number;                // puntos del borde a cada lado de la normal local (1–50)
  resid_max_px: number;          // residuo máximo del borde respecto de la recta (px, ≤ 50)
  salto_max: number;             // salto máximo del borde entre líneas (px, 1–200)
}

export interface PerpendicularRequest {
  mask_id: string;               // máscara confirmada del paso 4 (da la imagen)
  roi: Roi;
  seed: Center;                  // punto junto al borde cortical (lado claro)
  limit_a?: number | null;       // límites del tramo sobre el eje de rastreo (ambos o ninguno)
  limit_b?: number | null;
  pixel_spacing_mm?: [number, number] | null;   // [fila, columna] mm/px; null/omitido → el del header
  params: PerpendicularParams;
  analysis_id?: string | null;
  sujeto_id?: string | null;
  detail_index?: number | null;  // sólo preview: perfil del que se piden las intensidades
}

export interface PerpendicularThresholdRequest {
  mask_id: string;
  roi: Roi;
  thr: number;
}

export interface RoiHistogram {
  counts: number[];              // 64 cubas
  edges: number[];               // counts.length + 1 bordes de cuba
  dark_fraction: number;         // fracción de píxeles del rectángulo con intensidad < umbral
}

/** Ayuda para elegir el umbral: qué queda «oscuro» dentro del rectángulo. */
export interface PerpendicularThresholdPreview {
  roi: Roi;
  thr: number;
  thr_mask_png: string;          // data URL PNG del tamaño del rectángulo (rojo = oscuro)
  roi_hist: RoiHistogram;
}

export interface PerpendicularProfile {
  index: number;
  edge_x: number;                // píxel del borde (último claro), px originales
  edge_y: number;
  dist_mm: number;               // distancia a lo largo del borde hasta el primer perfil
  status: PerpendicularStatus;
  reason: string | null;         // motivo cuando no es valid
  thickness_px: number | null;
  thickness_mm: number | null;
  start: [number, number];       // inicio del perfil: arranca `start_offset_px` antes del borde, del lado claro
  end: [number, number];         // fin del perfil
  entry: [number, number] | null;   // cruce de entrada (borde → banda)
  exit: [number, number] | null;    // cruce de salida (banda → claro)
  in_statistic: boolean;         // entra en la estadística principal
  intensity: (number | null)[] | null;   // null = no se pidieron; null por muestra fuera de la imagen
}

export interface PerpendicularStats {
  value_mm: number | null;
  std_mm: number | null;
  min_mm: number | null;
  max_mm: number | null;
  mean_px: number | null;
  n: number;
  members: number[];             // índices de perfil que entran
}

export interface PerpendicularHeadline {
  statistic: PerpendicularStatistic;
  value_mm: number | null;
  std_mm: number | null;
  n: number;
}

/** Valor comparable con test.m: «N menores» con el muestreo literal del script. */
export interface PerpendicularReplica {
  available: boolean;
  reason: string | null;
  n_total: number;
  n_valid: number;
  stats: PerpendicularStats | null;
  /** Distancia (mm) entre dos muestras del muestreo del script en este tramo: una
   *  línea entera del eje de rastreo por paso. Crece cuando el borde es casi
   *  paralelo a ese eje; null si la réplica no está disponible. */
  step_mm: number | null;
}

export interface PerpendicularResult {
  roi: Roi;
  seed: Center;
  frame: 'rows' | 'cols';        // eje de rastreo: fila a fila | columna a columna
  limit_a: number;               // límites del tramo aplicados (px, eje de rastreo)
  limit_b: number;
  traced_from: number;           // alcance del rastreo (px, eje de rastreo)
  traced_to: number;
  stop_before: string | null;    // motivo del corte del rastreo hacia atrás (null = llegó al rectángulo)
  stop_after: string | null;     // idem hacia adelante
  edge: [number, number][];      // puntos del borde dentro del tramo
  edge_all: [number, number][];  // puntos del borde rastreado completo
  fit_line: [number, number][];  // recta ajustada
  angle_deg: number;             // inclinación del borde (°, 0 = horizontal)
  profile_x_mm: number[];        // eje común de los perfiles (mm): origen en el borde, negativo en el margen de arranque
  profiles: PerpendicularProfile[];
  stats: Partial<Record<PerpendicularStatistic, PerpendicularStats>>;
  headline: PerpendicularHeadline;
  replica: PerpendicularReplica;
  representative_index: number;  // perfil mostrado como ejemplo
  warnings: string[];
}

export interface PerpendicularResponse extends PerpendicularResult {
  thk_id: string;                // '' en preview
  mask_ref: string;
  image_width: number;
  image_height: number;
  pixel_spacing_mm: [number, number];      // [fila, columna] mm/px
  pixel_spacing_source: string;            // dicom_header | manual | <otro heredado>
  params: PerpendicularParams;
  overlay_url: string;
  excel_url: string;
  figure_url: string;                      // figura Ct.Th 1×3 (sólo medición guardada)
  analysis_id: string | null;
  sujeto_id: string | null;
  parse_id: string | null;
  created_at?: string | null;                // fecha de guardado (ISO); null en la vista previa
}
