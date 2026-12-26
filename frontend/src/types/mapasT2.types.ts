// ── Tipos para la API Mapas T2 (Hueso Cortical + hmrGC) ──────────────────────
// Espejo de los schemas Pydantic en core/api_mapas_t2/app/schemas/.

export type JobStatus = 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED';

// ── Etapa 2 — Selección ───────────────────────────────────────────────────────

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

export interface ImageDimensions {
  width: number;
  height: number;
  count: number;
  algorithm: string;
  image_type: string;
}

export interface T2SeriesValidation {
  eligible: boolean;
  reasons: string[];
  bit_depth: number;
  te_count: number;
  min_te_count_required: number;
  min_bit_depth_required: number;
}

export interface T2SeriesInfo {
  date: string;
  folder: string;
  patient_id: string;
  algorithm: string;
  image_type: string;
  width: number;
  height: number;
  n_images: number;
  bit_depth: number;
  image_mode: string;
  te_us_list: number[];
  te_count: number;
  te_us_min: number | null;
  te_us_max: number | null;
  validation: T2SeriesValidation;
}

// ── Etapa 3 — Alineación ──────────────────────────────────────────────────────

export interface AlignRequest {
  date: string;
  folder: string;
  algorithm: string;
  image_type?: string;
  force?: boolean;
}

export interface AlignMetrics {
  desplazamiento_promedio: number;
  desplazamiento_max: number;
  n_imagenes: number;
}

export interface AlignLaunchResponse {
  job_id: string;
  poll_url: string;
  message: string;
}

export interface AlignJobResponse {
  job_id: string;
  status: JobStatus;
  poll_url: string;
  created_at: string;
  completed_at: string | null;
  aligned_folder: string | null;
  metrics: AlignMetrics | null;
  error: string | null;
  message: string;
}

// ── Etapa 4 — Segmentación ────────────────────────────────────────────────────

export type Vertex = [number, number];

export interface CorticalSegmentationRequest {
  date: string;
  folder: string;
  algorithm: string;
  image_type?: string;
  reference_te_us: number;
  polygon_external: Vertex[];
  polygon_internal: Vertex[];
  escala_canvas?: number;
}

export interface SegmentationValidationResult {
  valid: boolean;
  errores: string[];
  advertencias: string[];
}

export interface SegmentationResponse {
  segmentation_id: string;
  date: string;
  folder: string;
  algorithm: string;
  image_type: string;
  reference_te_us: number;
  mask_cortical_url: string;
  mask_marrow_url: string;
  preview_url: string;
  area_cortical_px: number;
  area_marrow_px: number;
  image_width: number;
  image_height: number;
  polygon_external: Vertex[];
  polygon_internal: Vertex[];
  created_at: string;
  parse_object_id: string | null;
}

// ── Etapa 5 / 7 — Mapa T2 ────────────────────────────────────────────────────

export type T2Modelo = 'mono' | 'mono-fat';

export interface T2MapNoSeparationRequest {
  repeats?: number; seed?: number;
  date: string;
  folder: string;
  algorithm: string;
  image_type?: string;
  segmentation_id: string;
  modelo?: T2Modelo;
  threshold_snr?: number;
  downsampling?: number;
}

export interface T2MapLaunchResponse {
  job_id: string;
  poll_url: string;
  message: string;
}

export interface T2MapJobResponse {
  job_id: string;
  status: JobStatus;
  poll_url: string;
  created_at: string;
  completed_at: string | null;
  motor_ajuste?: string | null;
  fiable_url?: string | null;
  fat_fraction_url?: string | null;
  t2_map_url: string | null;
  t2_std_url: string | null;
  r2_url: string | null;
  mask_url: string | null;
  preview_url: string | null;
  overlay_url: string | null;
  n_pixels_fit: number | null;
  n_pixels_failed: number | null;
  elapsed_s: number | null;
  modelo: string | null;
  parse_object_id: string | null;
  error: string | null;
  message: string;
}

// ── Etapa 6 — Separación A/G ──────────────────────────────────────────────────

export interface WFSeparationRequest {
  date: string;
  folder: string;
  algorithm: string;
  image_type?: string;
  segmentation_id: string;
  graph_engine?: 'hmrgc_python' | 'julia_cpu' | 'julia_cuda';
  field_strength_T?: number;
  center_freq_Hz?: number | null;
  r2s_correction?: boolean;
  include_marrow_in_mask?: boolean;
}

export interface WFLaunchResponse {
  job_id: string;
  poll_url: string;
  message: string;
}

export interface WFJobResponse {
  job_id: string;
  status: JobStatus;
  poll_url: string;
  created_at: string;
  completed_at: string | null;
  water_npy_url: string | null;
  fat_npy_url: string | null;
  df_hz_npy_url: string | null;
  r2s_npy_url: string | null;
  pdff_npy_url: string | null;
  pdff_png_url: string | null;
  water_series_urls: string[];
  fat_series_urls: string[];
  collage_url: string | null;
  collage_resumen_url: string | null;
  n_echoes: number | null;
  elapsed_s: number | null;
  parse_object_id: string | null;
  error: string | null;
  message: string;
}

// ── Etapa 7 — T2 con separación ───────────────────────────────────────────────

export interface T2WithSeparationRequest {
  repeats?: number; seed?: number;
  wf_id: string;
  segmentation_id: string;
  modelo?: T2Modelo;
  threshold_snr?: number;
}

export interface T2WithSeparationLaunchResponse {
  t2_water_id: string;
  t2_fat_id: string;
  poll_url_water: string;
  poll_url_fat: string;
  message: string;
}

export interface T2WithSeparationJobView {
  job_id: string;
  status: JobStatus;
  t2_map_url: string | null;
  t2_std_url: string | null;
  r2_url: string | null;
  mask_url: string | null;
  preview_url: string | null;
  overlay_url: string | null;
  n_pixels_fit: number | null;
  n_pixels_failed: number | null;
  elapsed_s: number | null;
  error: string | null;
}

export interface T2WithSeparationStatus {
  t2_water_id: string;
  t2_fat_id: string;
  water: T2WithSeparationJobView;
  fat: T2WithSeparationJobView;
  overall_status: 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED' | 'PARTIAL';
  message: string;
}

// ── Etapa 8 — Visualización ───────────────────────────────────────────────────

export type Colormap = 'viridis' | 'magma' | 'inferno' | 'turbo' | 'plasma' | 'cividis';

/**
 * Encuadre de las imágenes del módulo (mapas T2*, índice de porosidad, vista
 * previa de la segmentación y collage). `mascara` (por defecto): recortada a
 * la caja cuadrada de la segmentación con 30 % de margen a cada lado —el
 * zoom— y agrandada sin interpolar; todos los análisis de una sesión comparten
 * la misma caja, que se ajusta al tamaño de cada hueso. `completa`: la imagen
 * entera, como antes del encuadre.
 */
export type Encuadre = 'mascara' | 'completa';

/** Caja cuadrada (píxeles de la imagen original) en la que se encuadran las
 *  imágenes de un análisis: filas y0:y1, columnas x0:x1. */
export interface RecorteMascara {
  y0: number;
  y1: number;
  x0: number;
  x1: number;
}

export interface OverlayRequest {
  vmin_us?: number | null;
  vmax_us?: number | null;
  colormap?: Colormap;
  alpha?: number;
  base_te_us?: number | null;
  /** Por defecto `mascara`. */
  encuadre?: Encuadre;
}

/** Con qué está pintado un overlay T2* guardado (los parámetros del último
 *  repintado o, si nunca se repintó, los del cálculo). */
export interface OverlayParamsGuardados {
  vmin_us: number | null;
  vmax_us: number | null;
  colormap: Colormap;
  alpha: number;
  base_te_us: number | null;
  /** Falta o es null en los mapas anteriores al encuadre: su imagen está completa. */
  encuadre?: Encuadre | null;
}

export interface OverlayResponse {
  overlay_url: string;
  colorbar_url: string;
  params: OverlayParamsGuardados & { vmin_us: number; vmax_us: number };
}

export interface T2HistogramData {
  bins_us: number[];
  counts: number[];
}

export interface T2StatsResponse {
  t2_map_id: string;
  n_pixels_cortical: number;
  n_pixels_fitted: number;
  /** Píxeles con T2 > techo físico (ajuste divergido, p.ej. 1e18 µs):
   *  excluidos de mean/percentiles/histograma y reportados aparte. */
  n_pixels_diverged?: number;
  t2_mean_us: number | null;
  t2_median_us: number | null;
  t2_std_us: number | null;
  t2_p05_us: number | null;
  t2_p25_us: number | null;
  t2_p75_us: number | null;
  t2_p95_us: number | null;
  r2_mean: number | null;
  histogram: T2HistogramData;
  /** Caja cuadrada de la segmentación en la que se encuadran las imágenes de
   *  este mapa con `encuadre=mascara`. Ausente en servidores anteriores al
   *  encuadre; null si el mapa no tiene máscara con píxeles. */
  recorte_mascara?: RecorteMascara | null;
  /** Con qué está pintado el overlay T2* guardado. Ausente en servidores
   *  anteriores al encuadre. */
  overlay_params?: OverlayParamsGuardados | null;
}

/** Fracción de píxeles por bin del histograma logarítmico (bins comunes a
 *  todas las series de la sesión). */
export interface DatosLog {
  centros_us: number[];
  fraccion: number[];
}

/** Distribución acumulada: porcentaje de píxeles con T2* ≤ cada valor. */
export interface DatosAcumulada {
  t2_us: number[];
  porcentaje: number[];
}

/** Señal (cuentas) de los píxeles ajustados en cada eco: media ± 1 desviación
 *  estándar — la entrada real del ajuste. */
export interface SenalPorEco {
  te_us: number[];
  media: number[];
  std: number[];
}

/** Los datos de las gráficas de UNA serie de la sesión. Lo que no se pudo
 *  calcular viaja null (y `log_no_disponible` dice por qué, cuando es el
 *  histograma logarítmico). */
export interface SerieDistribucion {
  t2_map_id: string;
  serie: string;
  label: string;
  /** Píxeles con los que están hechas las curvas. */
  n_pixels: number;
  t2_median_us: number | null;
  histograma: T2HistogramData | null;
  log: DatosLog | null;
  acumulada: DatosAcumulada | null;
  /** null si la serie con la que se calculó el mapa ya no está en disco. */
  senal_por_eco: SenalPorEco | null;
}

/** GET /t2-map/{id}/distribucion — datos de las gráficas de distribución de la
 *  sesión del mapa (Total, Water, Fat): las mismas series que dibuja el
 *  informe PDF. Ausente en servidores anteriores a las gráficas en la web. */
export interface DistribucionResponse {
  t2_map_id: string;
  series: SerieDistribucion[];
  log_no_disponible: string | null;
  /** Qué corrección aplica el ajuste sobre la señal graficada. */
  nota_senal: string;
}

/** POST /segmentation/{seg_id}/preview — vista previa rehecha con un encuadre. */
export interface SegmentationPreviewResponse {
  segmentation_id: string;
  preview_url: string;
  encuadre: Encuadre;
  /** Caja que ocupa la vista previa en la imagen original; null si el encuadre es `completa`. */
  recorte: RecorteMascara | null;
}

/** POST /wf-separation/{wf_id}/collage — collage rehecho con un encuadre. */
export interface CollageRegenerateResponse {
  wf_id: string;
  collage_url: string;
  collage_resumen_url: string;
  encuadre: Encuadre;
  /** Caja que ocupa cada panel en la imagen original; null si el encuadre es `completa`. */
  recorte: RecorteMascara | null;
}

export interface ComparisonRow {
  metrica: string;
  total: unknown;
  water: unknown;
  fat: unknown;
}

export interface ComparisonResponse {
  t2_id: string | null;
  t2_water_id: string | null;
  t2_fat_id: string | null;
  rows: ComparisonRow[];
  overlays: { total: string | null; water: string | null; fat: string | null };
}

// ── Feature "selección por decaimiento rápido" — análisis pixel-wise ──────────
// Espejo de core/api_mapas_t2/app/schemas/pixel_analysis.py

/**
 * Máscara de píxeles enviada a /pixel-analysis. Tres formatos según la salida
 * del módulo de segmentación (coords/polígonos manuales o blob metaheurístico).
 */
export interface PixelMask {
  format: 'coords' | 'polygons' | 'rle';
  /** format='coords' → [[x,y],...] de los píxeles en primer plano */
  coords?: [number, number][];
  /** format='polygons' → contorno externo (obligatorio) */
  polygon_external?: [number, number][];
  /** format='polygons' → contorno interno (opcional; anillo = ext AND NOT int) */
  polygon_internal?: [number, number][];
  /** format='rle' → [H, W] */
  shape?: [number, number];
  /** format='rle' → run-length row-major (alterna background/foreground) */
  counts?: number[];
}

export interface PixelAnalysisRequest {
  date: string;
  folder: string;
  algorithm: string;
  image_type?: string;
  mask: PixelMask;
  modelo?: 'mono' | 'mono-fat';
  threshold_snr?: number;
  /**
   * Preferir la serie ALINEADA si existe. Si es false, o no existe la carpeta
   * alineada, se usan las CRUDAS (mismo criterio que la ROI clásica). La
   * alineación no es obligatoria.
   */
  usar_alineadas?: boolean;
}

/** De qué espacio salió la serie del ajuste (para la advertencia de la UI). */
export interface AlignSpaceInfo {
  espacio: 'alineadas' | 'crudas';
  metodo?: string | null;                       // "ECC" cuando alineadas
  desplazamiento_promedio_px?: number | null;
  desplazamiento_max_px?: number | null;
  n_imagenes?: number | null;
  fecha?: string | null;                        // ISO 8601
}

export interface PixelAnalysisLaunchResponse {
  pixel_analysis_id: string;
  poll_url: string;
  message: string;
}

export interface PixelAnalysisJobResponse {
  pixel_analysis_id: string;
  status: JobStatus;
  poll_url: string;
  created_at: string;
  completed_at: string | null;
  n_pixels_mask: number | null;
  n_pixels_total: number | null;
  t2_min_us: number | null;
  t2_median_us: number | null;
  t2_max_us: number | null;
  pixel_table_url: string | null;
  modelo: string | null;
  elapsed_s: number | null;
  parse_object_id: string | null;
  error: string | null;
  message: string;
  /** Espacio efectivo usado por el ajuste (crudas vs alineadas) + detalle técnico. */
  usar_alineadas_efectivo?: boolean | null;
  align_info?: AlignSpaceInfo | null;
}

export interface SelectedPixel {
  x: number;
  y: number;
  t2_us: number;
  r2: number;
}

export interface PixelSelectionResponse {
  pixel_analysis_id: string;
  percentile: number;
  order: 'asc' | 'desc';
  /** T2 del último píxel incluido (µs) */
  threshold_t2_us: number | null;
  n_selected: number;
  n_total: number;
  pixels: SelectedPixel[];
  /** Overlay de los píxeles seleccionados sobre la anatomía */
  overlay_url: string | null;
}

// ── Índice de porosidad dual-eco por píxel ───────────────────────────────────

/**
 * Rango de color del mapa PI. `0-100`: la escala natural del índice, la misma
 * en todos los mapas — un color es el mismo PI en cualquier mapa o sujeto.
 * `auto`: p5–p95 de los píxeles del propio mapa.
 */
export type PiEscala = '0-100' | 'auto';

export interface PiOverlayRequest {
  te_corto_us: number;
  te_largo_us: number;
  /** Con los dos dados el rango es manual; si falta alguno, ese lado sale de `escala`. */
  vmin_pi?: number | null;
  vmax_pi?: number | null;
  /** Por defecto `0-100`. */
  escala?: PiEscala;
  colormap?: Colormap;
  alpha?: number;
  base_te_us?: number | null;
  /** Por defecto `mascara`. */
  encuadre?: Encuadre;
}

export interface PiStats {
  n_pixels: number;
  pi_mean: number | null;
  pi_median: number | null;
  pi_p05: number | null;
  pi_p95: number | null;
  /** Píxeles con PI > 100 %: en la escala 0–100 se pintan como 100. Ausente
   *  en los PI generados antes de contarlo. */
  n_sobre_100?: number;
}

export interface PiOverlayResponse {
  t2_map_id: string;
  overlay_url: string;
  colorbar_url: string;
  pi_map_url: string;
  /** Figura de publicación (mapa + colorbar derecha, 4×, inglés) — opcional. */
  figura_url?: string | null;
  te_corto_efectivo_us: number;
  te_largo_efectivo_us: number;
  /** De qué espacio de señal salió (formato npy/png + aviso echo_scale). */
  fuente: Record<string, unknown>;
  stats: PiStats;
  /** Con qué se pintó el PI guardado. `escala` falta en los anteriores al
   *  registro del dato. */
  params: {
    te_corto_us?: number;
    te_largo_us?: number;
    vmin_pi?: number;
    vmax_pi?: number;
    escala?: PiEscala | 'manual';
    /** Encuadre con el que está pintado el PI guardado; falta o es null en los
     *  anteriores al encuadre (imagen completa). */
    encuadre?: Encuadre | null;
    generated_at?: string;
    [clave: string]: unknown;
  };
}

/** GET /t2-map/{id}/pi-info — rejilla de TEs del mapa + último PI persistido. */
export interface PiInfoResponse {
  t2_map_id: string;
  tes_us: number[];
  pi_previo: PiOverlayResponse | null;
}
