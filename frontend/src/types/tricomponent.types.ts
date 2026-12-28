// ── Tipos para la API Modelo Tricomponente T2* ────────────────────────────────

export type TipoTejido = 'cortical' | 'medula' | 'tejido' | 'grasa';
export type ROINombre  = 'TEJIDO' | 'MEDULA' | 'RUIDO';
export type DrawMode   = 'circulo' | 'poligono' | 'pan';

/**
 * Modo de definición del TEJIDO en el análisis:
 *  - 'roi'     → dibujo clásico (círculo/polígono) sobre la imagen.
 *  - 'mapa_t2' → selección del P% de píxeles que decaen más rápido (feature
 *                "decaimiento rápido"). MEDULA y RUIDO siguen siendo ROI manual.
 */
export type TejidoMode = 'roi' | 'mapa_t2' | 'sectores' | 'capas';

/**
 * Origen del T2* de médula en el modelo tricomponente. Decide cuántas ROIs
 * pide el flujo: `fijo` → 2 (TEJIDO + RUIDO), `roi_medula` → 3.
 *
 * El defecto es `fijo` porque la vía medida ya fallaba en el 61 % de los
 * análisis guardados: el prior se salía del rango fisiológico y lo aplastaba un
 * recorte silencioso, así que el comportamiento habitual ya era un valor fijo,
 * sólo que arbitrario y sin declarar.
 */
export type OrigenT2BM = 'fijo' | 'roi_medula';

/** Ancla por defecto del T2* de médula (µs) — centro del rango [30, 120] ms. */
export const T2_BM_FIJO_US_DEFECTO = 50_000;

// ── ROI definitions ───────────────────────────────────────────────────────────

export interface ROICircle {
  tipo: 'circulo';
  nombre: ROINombre;
  /** Coordenada x del centro en píxeles de la imagen original */
  cx: number;
  /** Coordenada y del centro en píxeles de la imagen original */
  cy: number;
  /** Radio en píxeles de la imagen original */
  r: number;
}

export interface ROIPolygon {
  tipo: 'libre';
  nombre: ROINombre;
  /** Puntos [[x1,y1],[x2,y2],...] en píxeles de la imagen original */
  points: [number, number][];
}

/**
 * TEJIDO definido como conjunto de píxeles dispersos (selección por decaimiento
 * rápido). Las coords vienen de mapas-t2 /pixel-analysis/select y están en
 * espacio de imagen ALINEADA; el backend fuerza `usar_alineadas=true`.
 * Sólo aplica a TEJIDO.
 */
export interface ROIPixelSet {
  tipo: 'pixeles';
  nombre: 'TEJIDO';
  /** [[x,y],...] en píxeles de la imagen alineada */
  pixels: [number, number][];
  /** Trazabilidad (opcional; se persiste en metadata / Excel) */
  source_pixel_analysis_id?: string;
  origen?: string;
  mask_ref?: string;
  tramo_ref?: string;
  percentile?: number;
  threshold_t2_us?: number;
}

export type ROIDefinition = ROICircle | ROIPolygon | ROIPixelSet;

// ── Payload enviado al submit del canvas ──────────────────────────────────────

export interface ROISubmitPayload {
  tipo_tejido: TipoTejido;
  rois: ROIDefinition[];
  /**
   * Secciones corticales del lote multi-ROI (canvas por secciones): viajan
   * APARTE y `rois` queda sólo con las compartidas (RUIDO[, MEDULA]).
   * Sin esto (flujo clásico), el TEJIDO va dentro de `rois`.
   */
  rois_tejido?: ROIDefinition[];
  /** Etiqueta por sección — lo que distingue los N×M items del historial. */
  etiquetas_tejido?: string[];
  /** Sitio anatómico POR SECCIÓN (M7-A): tibia/peroné/…; '' = sin declarar. */
  sitios_tejido?: string[];
  /**
   * Mapa T2 multi-recon (M7-B): píxeles PROPIOS por recon (selección del
   * percentil sobre el mapa de cada una). Claves = recons marcadas.
   */
  pixeles_por_recon?: Record<string, ROIPixelSet>;
  /** Nombre del archivo PNG usado como referencia */
  imagen_referencia: string;
  /** Factor de escala aplicado en el canvas (1.0 si se envían coords originales) */
  escala_canvas: number;
}

// ── Validate-ROI endpoint ─────────────────────────────────────────────────────

export interface ROIValidateRequest {
  date: string;
  folder: string;
  algorithm: string;
  image_type: string;
  filename: string;
  tipo_tejido: TipoTejido;
  rois: ROICircle[];
  escala_canvas?: number;
}

export interface ROIAdjusted {
  nombre: ROINombre;
  tipo: 'circulo' | 'libre';
  cx: number;
  cy: number;
  r: number;
  fue_ajustada: boolean;
}

export interface ROIValidateResponse {
  valid: boolean;
  rois_ajustadas: ROIAdjusted[];
  errores: string[];
  advertencias: string[];
  image_width: number;
  image_height: number;
}

// ── Analysis endpoints ────────────────────────────────────────────────────────

export type AnalysisStatus = 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED';

export interface AnalysisRequest {
  date: string;
  folder: string;
  algorithm: string;
  image_type?: string;
  usar_alineadas?: boolean;
  tipo_tejido: TipoTejido;
  /** Círculos, polígonos libres y/o un ROIPixelSet para TEJIDO */
  rois: ROIDefinition[];
  usar_mle_rician?: boolean;
  /**
   * De dónde sale el T2* de médula del modelo tricomponente.
   *
   * `fijo` (defecto): se congela en `t2_bm_fijo_us` y el ajuste queda con 5
   * parámetros libres en vez de 6. Bastan 2 ROIs: TEJIDO + RUIDO.
   *
   * `roi_medula`: se mide de la ROI de médula del sujeto y acota T2_bm a ±50 %.
   * Exige las 3 ROIs — si falta la de médula, el backend devuelve 422 en vez de
   * caer al valor fijo por su cuenta.
   */
  origen_t2_bm?: OrigenT2BM;
  /** Ancla de T2* de médula en modo `fijo`, en µs. Defecto 50 000 (50 ms). */
  t2_bm_fijo_us?: number;
  /**
   * Frontera agua ligada / agua de poro, en µs. Defecto 1 500 (1,5 ms).
   *
   * Es **el prior más influyente del modelo**: es a la vez el techo de T2*
   * corto y el suelo del largo. En la verificación sobre 3 sujetos reales, 2
   * tenían `T2_bw` pegado exactamente a él.
   */
  t2_bw_pw_split_us?: number;
  /** Desplazamiento agua-grasa en Hz. Defecto 82 (0,55 T). */
  delta_f_hz?: number;

  // ── Priors extendidos (2026-08-15): los ex-bounds hardcodeados. Defaults
  //    = valores históricos → usar defectos no cambia ningún ajuste.
  /** Suelo de T2* del pool ultracorto, µs. Defecto 20 (antes hardcodeado). */
  t2_bw_suelo_us?: number;
  /** Techo del pool corto = max(suelo BM, split × este). Rango fijo 1–10×. Defecto 2. */
  t2_pw_techo_factor?: number;
  /** Ventana ± relativa del prior de médula medido (modo roi_medula). Defecto 0.5. */
  sigma_prior_bm_relativa?: number;
  ventana_prior_relativa?: number;
  /** Rango fisiológico de médula [lo, hi] µs. Defecto [30000, 120000]. */
  t2_bm_rango_fisiologico_us?: [number, number];
  /** Mono: techo de T2* = este × TE máximo. Defecto 8. */
  t2_mono_factor_techo?: number;
  /** Mono: suelo de T2* = este × TE mínimo. Defecto 0.5. */
  t2_mono_factor_suelo?: number;
  /** Mono: tope absoluto de cordura, µs. Defecto 300 000 (300 ms). */
  t2_mono_techo_absoluto_us?: number;

  // ── P6 (2026-08-15): el techo del pool largo, visible y editable ──
  /**
   * Tope EXPLÍCITO del pool largo, µs. Defecto 0 = desactivado.
   * Entra al max(suelo BM, frontera × factor, este): sólo levanta el techo,
   * nunca abre huecos. Motivado por un T2_pw clavado en 15.000 ms que salía
   * del suelo de médula (roi_medula, ventana ±50 %) sin rastro en el panel.
   */
  t2_pw_techo_us?: number;
  /** Rango de edición de la frontera BW/PW [lo, hi] µs. Defecto [300, 5000]. */
  t2_bw_pw_split_rango_edicion_us?: [number, number];

  // ── P7 (2026-08-24): modo de bandas libres ──
  /**
   * `contiguas` (defecto): bandas T2_bw ≤ frontera ≤ T2_pw ≤ max(…) — histórico.
   * `libre`: los TRES T2* ajustan en [t2_libre_suelo_us, t2_libre_techo_us] y
   * quedan anulados frontera, suelo BW, factor, tope explícito y todo el prior
   * de médula. Referencia diagnóstica: los análisis de un modo y otro NO son
   * comparables entre sí.
   */
  modo_bandas_t2?: 'contiguas' | 'libre';
  /** Suelo del rango único de T2* en modo libre, µs. Defecto 0 (extremo abierto). */
  t2_libre_suelo_us?: number;
  /** Techo del rango único de T2* en modo libre, µs. Defecto 200 000 (200 ms). */
  t2_libre_techo_us?: number;

  // ── Congelar el ancla medido (sólo roi_medula + contiguas) ──
  /**
   * `true`: T2_bm se CONGELA en el valor medido por el bi-componente de la
   * ROI de médula — el ajuste queda en 5 libres con un ancla del propio
   * sujeto, sin ventana ±`ventana_prior_relativa`. Defendible desde que el
   * bi-comp curó el sesgo del mono. Si el bi-comp no califica, el análisis
   * falla ruidosamente (nunca se congela el ancla mono legado, sesgado).
   */
  congelar_ancla_medida?: boolean;
  /**
   * Sitio anatómico del análisis (M7-A): sobre qué hueso cayó (tibia/peroné/…).
   * Undefined = sin declarar → el doc Parse hereda el sitio del registro.
   */
  sitio_anatomico?: string;
}

export interface JointProfile {
  us: number[];
  delta: number[];
  cutoff: number;
  lower: number | null;
  upper: number | null;
  valid: boolean;
  closed: boolean;
}

export type JointFit = { error: string } | {
  bw_us: number;
  pw_us: number;
  bm_us: number;
  pw: JointProfile;
  bm: JointProfile;
  flags: string[];
  delta_aicc: number;
  comparison_ok: boolean;
  converged: boolean;
};

export interface T2StarResults {
  unified?: import('./t2Engine').Unified | null;
  conjunto?: JointFit | null;
  estimador_tricomp?: string | null;
  sigma_ancla_us?: number | null;
  // Tri-component (cortical)
  t2_bw_us: number | null;
  t2_pw_us: number | null;
  t2_bm_us: number | null;
  fraccion_bw: number | null;
  fraccion_pw: number | null;
  fraccion_bm: number | null;
  r2_tricomp: number | null;
  rmse_tricomp: number | null;
  // Mono-exponential
  t2_mono_us: number | null;
  r2_mono: number | null;
  rmse_mono: number | null;
  // Signal data
  datos_te_us: number[];
  datos_promedio_tejido: number[];
  datos_std_ruido: number[] | null;
  datos_promedio_medula: number[] | null;
  /** M9: media del fondo (para el aviso de ruido del recálculo en rss). */
  datos_promedio_ruido?: number[] | null;
  // 2-componentes (referencia para comparar contra el tricomponente)
  t2_w_us?: number | null;
  t2_bm_2comp_us?: number | null;
  r2_bicomp?: number | null;
  // Meta
  modelo_principal: string;
  converged: boolean;
  n_imagenes: number;
  /**
   * De dónde salió `t2_bm_us`.
   *
   * Sin esto, dos análisis con el mismo número son indistinguibles: uno puede
   * haberlo MEDIDO en la ROI del sujeto y el otro haberlo ASUMIDO. Es la
   * diferencia entre un dato y una decisión.
   *
   * Los análisis guardados antes del 2026-07-22 no lo llevan; en todos ellos el
   * origen fue `roi_medula`.
   *
   * P7: `libre` = bandas libres — T2_bm fue un parámetro libre más del ajuste,
   * sin ancla ni ventana.
   */
  origen_t2_bm?: OrigenT2BM | 'libre' | null;
  /** El ancla en µs, sólo en modo `fijo`. */
  t2_bm_ancla_us?: number | null;
  /**
   * Si el T2_bm quedó CONGELADO (no fue parámetro): ancla declarada (fijo) o
   * ancla bi-comp medida (roi+cong / híbrido). Distingue un pool congelado de
   * uno libre que salió vacío; congelado, el T2* no lleva ± 1σ del ajuste.
   */
  t2_bm_congelado?: boolean | null;
  /**
   * Ancla de médula MEDIDA en la ROI del sujeto (modo roi_medula).
   *
   * Desde 2026-08-29 el ancla la mide el bi-componente |agua +
   * grasa·e^(j2πΔfTE)| en bandas libres — el mono histórico absorbe la
   * oscilación de la grasa (12.2 ms a 82 Hz) como decaimiento aparente y
   * ancla sesgado. `modelo_prior_medula` dice CUÁL midió; las compuertas que
   * dispararon viajan en `aviso_prior_medula`. Análisis previos: null (su
   * ancla, si la hubo, salió del mono).
   */
  modelo_prior_medula?: 'bi-comp' | 'mono' | null;
  /** T2* de grasa medular medido, µs, antes del recorte fisiológico. */
  t2_medula_medido_us?: number | null;
  r2_prior_medula?: number | null;
  /** Bi-comp: T2* del pool de AGUA de la médula, µs. */
  t2_w_medula_us?: number | null;
  /** Bi-comp: S_bm/(S_w+S_bm)·100 de la ROI de médula. */
  fraccion_grasa_medula?: number | null;
  /** R² del bi-comp de médula aunque no haya calificado como ancla. */
  r2_bicomp_medula?: number | null;
  /** Compuertas del ancla: recorte fisiológico, bi-comp descartado, legado mono. */
  aviso_prior_medula?: string | null;
  /**
   * Los priors con los que se ajustó, tal cual se usaron.
   *
   * Es la contrapartida innegociable de que sean editables: un prior que se
   * puede cambiar y no se registra hace el análisis irreproducible — peor que
   * tenerlo escondido, porque escondido era al menos siempre el mismo.
   *
   * Lleva también booleanos (`congelar_ancla_medida`, `usar_mle_rician`).
   */
  priors_usados?: Record<string, number | string | number[] | boolean | null> | null;
  /**
   * Fiabilidad del ajuste.
   *
   * OJO: `converged` sólo dice que el optimizador terminó bien. Un ajuste puede
   * converger con parámetros pegados a los límites del espacio de búsqueda, y
   * en ese caso el valor devuelto NO es una medida — es el límite que se fijó
   * en el código. `fiable` es el campo que hay que mirar.
   */
  fiable?: boolean | null;
  params_en_tope?: string[];
  motivos_fiabilidad?: string[];
  /** Pools eliminados por parsimonia (modo libre, ΔAICc ≤ 2): 'BW' | 'PW' |
   *  'BM'. Decisión estadística ACTIVA — distinta de un pool que el ajuste
   *  dejó ~0 % por sí solo. Análisis previos al campo: undefined. */
  pool_podado?: string[];
  /**
   * ¿Los datos son un decaimiento?
   *
   * Pregunta distinta de los topes. Un tope dice que el ajuste chocó con un
   * límite; esto dice que la serie SUBE donde físicamente no puede, y entonces
   * ningún T2* ajustado significa nada por alto que salga el R².
   *
   * Sólo se juzga TE < 1.5 ms (a 82 Hz): por encima, la grasa volviendo a fase
   * puede subir la magnitud legítimamente.
   */
  serie_monotona?: boolean | null;
  aviso_decaimiento?: string | null;
  /**
   * Comparación 3-comp vs 2-comp por AICc.
   *
   * El R² del tricomponente siempre será ≥ al del bicomponente porque tiene dos
   * parámetros libres más; por eso la elección se hace por criterio de
   * información, que penaliza esa libertad.
   */
  modelo_recomendado?: string | null;
  delta_aicc?: number | null;
  veredicto_modelos?: string | null;
}

// ── Plotly plot data (nueva representación del gráfico) ──────────────────────

export interface FitCurve {
  name: string;
  color: string;
  dash: 'solid' | 'dash' | 'dot' | 'dashdot';
  axis: 'main' | 'twin';
  y: number[];
}

export interface ModelMetric {
  name: string;
  t2_us: number | null;
  t2_std_us: number | null;
  fraccion_pct: number | null;
  /** Amplitud S_i del pool en TE=0 (unidades arbitrarias de señal). Análisis
   *  previos al campo no lo traen (undefined/null) y se cae a la razón de
   *  fracciones — numéricamente idéntica con las definiciones actuales. */
  amplitud?: number | null;
  r2: number | null;
  rmse: number | null;
  color: string | null;
  /** True solo en el slot BM congelado en el ancla (congelar_ancla_medida):
   *  su T2* sigue siendo la medida del bi-comp aunque la fracción sea 0, y la
   *  tarjeta lo muestra en vez del n/d de pool vacío. */
  t2_congelado?: boolean | null;
  extra: Record<string, number>;
}

export interface T2StarPlotData {
  te_us: number[];
  te_fit_us: number[];
  signal_tejido: number[];
  signal_std: number[];
  snr_db: number[];
  marrow_signal: number[] | null;
  sigma_ruido: number | null;
  noise_floor: number | null;
  /** N de coils efectivo que el fondo delata (<1.5 Rician, ≥1.5 chi/RSS).
   *  Análisis previos al campo no lo traen. */
  n_coils_efectivo?: number | null;
  fits: FitCurve[];
  metrics: ModelMetric[];
  tipo_tejido: string;
  /** Modelo que el AICc respalda ('3-Comp-CS' | '2-Comp-CS'): el gráfico
   *  marca su curva con ★. Análisis previos al campo: undefined → sin marca. */
  modelo_recomendado?: string | null;
  /** Pools podados por parsimonia ('BW' | 'PW' | 'BM') — para que las cards
   *  distingan la poda del pool vacío genérico. Análisis previos: sin nota. */
  pool_podado?: string[];
}

export interface AnalysisLaunchResponse {
  analysis_id: string;
  poll_url: string;
  message: string;
}

// ── Lote multi-recon × multi-sección (backend M1–M3) ──────────────────────────

export interface BatchChildLaunchInfo {
  algorithm: string;
  analysis_id: string;
  poll_url: string;
  roi_indice?: number;
  etiqueta?: string | null;
}

export interface AnalysisBatchLaunchResponse {
  batch_id: string;
  poll_url: string;
  jobs: BatchChildLaunchInfo[];
  message?: string;
}

/** Agregado del lote: PARTIAL = mezcla de éxitos y fallos, todos terminales. */
export type BatchStatus = 'PENDING' | 'RUNNING' | 'PARTIAL' | 'COMPLETED' | 'FAILED';

export interface BatchChildStatus {
  algorithm: string;
  analysis_id: string;
  status: AnalysisStatus;
  poll_url: string;
  error?: string | null;
  roi_indice?: number;
  etiqueta?: string | null;
}

export interface AnalysisBatchJobResponse {
  batch_id: string;
  status: BatchStatus;
  poll_url: string;
  created_at: string;
  completed_at?: string | null;
  jobs: BatchChildStatus[];
  message?: string;
}

/**
 * Request del lote: la MISMA definición (ROI/priors/tejido) replicada a varias
 * recons (algorithms); con `rois_tejido`, además, una sección cortical por
 * entrada (un hijo por recon × sección). `rois` lleva las compartidas cuando
 * hay secciones. El orden de algorithms = orden de ejecución; el primero es la
 * recon de REFERENCIA sobre la que se definió la ROI.
 */
export interface AnalysisBatchRequest extends Omit<AnalysisRequest, 'algorithm'> {
  algorithms: string[];
  rois_tejido?: ROIDefinition[];
  etiquetas_tejido?: string[];
  /** Sitio anatómico por sección (M7-A), paralelo a rois_tejido. */
  sitios_tejido?: string[];
  /** Mapa T2 multi-recon (M7-B): píxeles PROPIOS por recon marcada. */
  pixeles_por_recon?: Record<string, ROIPixelSet>;
}

export interface AnalysisJobResponse {
  analysis_id: string;
  status: AnalysisStatus;
  poll_url: string;
  created_at: string;
  completed_at: string | null;
  results: T2StarResults | null;
  /** Datos listos para renderizar con Plotly en el frontend */
  plot_data: T2StarPlotData | null;
  /** URL del JPEG con las ROIs superpuestas sobre la imagen original */
  preview_roi_url: string | null;
  parse_object_id: string | null;
  error: string | null;
  message: string;
}

// ── Alignment endpoints ───────────────────────────────────────────────────────

export type AlignStatus = 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED';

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
  status: AlignStatus;
  poll_url: string;
  created_at: string;
  completed_at: string | null;
  aligned_folder: string | null;
  metrics: AlignMetrics | null;
  error: string | null;
  message: string;
}

// ── ROI Data endpoints (Etapa 7) ──────────────────────────────────────────────

export interface DatosROIItem {
  object_id?: string;
  analysis_id: string;
  paciente_id: string;
  timestamp: string;
  fecha: string;
  hora: string;
  carpeta_reconstruccion: string;
  algoritmo: string;
  tipo_tejido: string;
  usar_alineadas: boolean;
  archivo: string;
  te_us: number;
  promedio_tejido: number;
  std_tejido: number;
  mediana_tejido: number;
  min_tejido: number;
  max_tejido: number;
  num_pixeles_tejido: number;
  std_ruido: number;
  promedio_ruido: number;
  /** `null` cuando no se dibujó ROI de médula (prior fijo). Distinto de 0. */
  promedio_medula: number | null;
  std_medula: number | null;
  snr_db: number;
  snr_ratio: number;
  roi_tejido_cx: number;
  roi_tejido_cy: number;
  radio_tejido: number;
  roi_ruido_cx: number;
  roi_ruido_cy: number;
  radio_ruido: number;
  roi_medula_cx: number | null;
  roi_medula_cy: number | null;
  radio_medula: number | null;
}

export interface ROIDataResponse {
  total: number;
  skip: number;
  limit: number;
  items: DatosROIItem[];
}

// ── History endpoint ──────────────────────────────────────────────────────────

export interface AnalysisHistoryItem {
  fiable_complejo?: boolean | null;
  fiable_bw?: boolean | null;
  fiable_pw?: boolean | null;
  fiable_fat?: boolean | null;
  fase_m2?: boolean | null;
  object_id: string;
  analysis_id: string;
  paciente_id: string;
  fecha_reconstruccion: string;
  carpeta_reconstruccion: string;
  algoritmo: string;
  tipo_tejido: TipoTejido;
  usar_alineadas: boolean;
  usar_mle_rician: boolean;
  t2_bw_us: number | null;
  t2_pw_us: number | null;
  t2_bm_us: number | null;
  t2_mono_us: number | null;
  r2_ajuste: number | null;
  rmse: number | null;
  converged: boolean;
  /**
   * Fiabilidad: false si algún parámetro quedó pegado a un límite del rango de
   * búsqueda. Opcional porque los análisis guardados antes de esta versión no
   * lo tienen — en esos casos queda `undefined` y no se muestra nada, que es
   * preferible a mostrar "fiable" sin haberlo comprobado.
   */
  fiable?: boolean | null;
  params_en_tope?: string[];
  motivos_fiabilidad?: string[];
  modelo_recomendado?: string | null;
  modelo_principal: string;
  plot_url: string | null;
  created_at: string | null;
  // Feature "selección por decaimiento rápido" (modo Mapa T2)
  modo_tejido?: string | null;                 // 'circulo' | 'libre' | 'pixeles'
  seleccion_percentil?: number | null;         // P% de píxeles más rápidos
  seleccion_umbral_t2_us?: number | null;      // T2 del último píxel incluido
  seleccion_n_pixeles?: number | null;         // píxeles del TEJIDO seleccionados
  seleccion_origen?: string | null;            // 'lineas_segmentacion' (PRD 11) | null = Mapa T2
  fraccion_agua?: number | null;               // bw + pw
  fraccion_grasa?: number | null;              // bm
  // Trazabilidad del lote multi-recon × multi-sección. Undefined/None =
  // análisis single o anterior a la feature — el lote no aplica.
  batch_id?: string | null;
  batch_total?: number | null;
  roi_indice?: number | null;
  etiqueta_roi?: string | null;
  // M7-A: sitio anatómico EFECTIVO (análisis > registro) y su origen.
  sitio_anatomico?: string | null;
  sitio_anatomico_origen?: string | null;
  /** M9: analysis_id del original si esto es un recálculo (nunca sobrescribe). */
  recalculo_de?: string | null;
}

export interface HistoryResponse {
  total: number;
  items: AnalysisHistoryItem[];
}

/** Fila compacta para poblar selectores en cascada (fecha → paciente → análisis). */
export interface AnalysisFacet {
  analysis_id: string;
  paciente_id: string;
  fecha_reconstruccion: string;  // YYYY-MM-DD
  tipo_tejido: string;
  algoritmo: string;
  modelo_principal: string;
  created_at: string | null;
}

export interface AnalysisFacetsResponse {
  total: number;
  items: AnalysisFacet[];
}

// ── Patients / Images endpoints ───────────────────────────────────────────────

export interface AlgorithmInfo {
  name: string;          // "cs" | "rss" | "sense"
  image_types: string[]; // ["magnitude", "phase", ...]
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

export interface PatientsResponse {
  reconstructions: ReconstructionInfo[];
  total: number;
}

export interface ImageInfo {
  filename: string;
  te_us: number | null;
  download_url: string;
  width: number;
  height: number;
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
}

// ── M9: recálculo desde series extraídas ────────────────────────────────────
export interface RecalcularBody {
  /** Sin priors: el perfil activo; sin perfil, los del análisis original. */
  priors?: Record<string, unknown>;
  /** Agrupación del recálculo de lote: uno por grupo, viaja a cada doc hijo. */
  batch_id?: string;
  batch_total?: number;
  /** Masivo: rango por fecha de CREACIÓN del análisis (createdAt, inclusivo). */
  fecha_desde?: string;
  fecha_hasta?: string;
  /** Masivo (pruebas): recalcular sólo los primeros N. */
  max_docs?: number;
}

export interface RecalcMasivoLaunch {
  job_id: string;
  total: number;
  batch_id: string;
}

export interface RecalcMasivoJob {
  job_id: string;
  status: 'RUNNING' | 'COMPLETED';
  total: number;
  done: number;
  ok: number;
  fallidos: { analysis_id: string; error: string }[];
  avisos: string[];
  batch_id: string;
  priors_modo?: string | null;
}

export interface RecalcularResponse {
  analysis_id: string;
  recalculo_de?: string | null;
  object_id?: string | null;
  /** Sólo rss sin media del fondo persistida (chi-N → Rician N=1). */
  aviso_ruido?: string | null;
  t2_bw_us?: number | null;
  t2_pw_us?: number | null;
  t2_bm_us?: number | null;
  fraccion_bw?: number | null;
  fraccion_pw?: number | null;
  fraccion_bm?: number | null;
  fiable?: boolean | null;
  params_en_tope?: string[];
  motivos_fiabilidad?: string[];
  r2_ajuste?: number | null;
}
