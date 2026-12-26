/**
 * Tipos TypeScript que reflejan los schemas Pydantic de la API de Generación UTE.
 * Endpoint base (via nginx): /api/sequences/api/v1
 */

// ── Request de generación ─────────────────────────────────────────────────────

export interface SequenceRequest {
  /** Motor de compilación (PRD 16): pypulseq clásico | komamri ramp sampling real */
  motor?: 'pypulseq' | 'komamri';
  fov: number;                      // Field of View en metros (0.140–0.200)
  Nx0: number;                      // Resolución base, múltiplo de 100 (100–600)
  oversamplingRadial: number;       // Factor de sobremuestreo radial (default 1.0)
  cs_undersampling_factor: number;  // Factor CS: 1.0=sin aceleración, 0.5=2x, 0.2=5x
  alpha: number;                    // Flip angle en grados (1–90)
  sliceThickness: number;           // Grosor de corte en metros
  TR: number;                       // Tiempo de repetición en segundos
  minRF_to_ADC_time_us: number;     // TE en microsegundos (>0 y ≤ 25 000 µs)
  sequence_name?: string;           // Nombre descriptivo opcional
  /** Overrides avanzados (S2): rf/ro duration, Ndummy, spoiling, escáner… */
  params?: Record<string, number>;
}

export interface BatchSequenceRequest {
  /** Motor de compilación (PRD 16): se aplica a todo el lote */
  motor?: 'pypulseq' | 'komamri';
  fov: number;
  Nx0: number;
  oversamplingRadial: number;
  cs_undersampling_factor: number;
  alpha: number;
  sliceThickness: number;
  TR: number;
  te_start_us: number;              // TE inicial del barrido (µs)
  te_end_us: number;                // TE final del barrido (µs)
  te_step_us: number;               // Paso del barrido (µs)
  batch_name?: string;
  /** Overrides avanzados (S2), aplicados idénticos a todo el lote. */
  params?: Record<string, number>;
}

// ── Respuesta inmediata al POST /generate ─────────────────────────────────────

export interface GenerateResponse {
  job_id: string;
  status: SequenceJobStatus;
  message: string;
  poll_url: string;
}

// ── Jobs ──────────────────────────────────────────────────────────────────────

export type SequenceJobStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'COMPLETED'
  | 'COMPLETED_WITH_WARNINGS'
  | 'COMPLETED_WITH_ERRORS'
  | 'FAILED';

export interface ValidationResult {
  timing_ok: boolean;
  errors: string[];
  warnings: string[];
  hardware_limits: {
    max_grad_mT_m: number;
    max_slew_T_m_s: number;
  };
  sequence_report: string | null;
  console_log: string | null;
}

export interface SequenceFileInfo {
  filename: string;
  file_type: 'seq' | 'npz' | 'metadata';
  size_bytes: number;
  download_url: string;   // URL nginx directa (recomendada para archivos grandes)
  api_url: string;        // URL FastAPI
}

export interface BatchSequenceResult {
  te_us: number;
  validation: ValidationResult | null;
  files: SequenceFileInfo[];
}

export interface SequenceJobResponse {
  job_id: string;
  status: SequenceJobStatus;
  created_at: string;             // ISO 8601 con timezone Chile
  completed_at: string | null;
  params: Record<string, unknown>;
  files: SequenceFileInfo[];
  error: string | null;
  message: string | null;
  poll_url: string | null;
  validation: ValidationResult | null;
  batch_results: BatchSequenceResult[] | null;
}

export interface SequenceJobListResponse {
  total: number;
  jobs: SequenceJobResponse[];
}

// ── Parámetros avanzados (Etapas S2–S4) ───────────────────────────────────────

/** Un parámetro del catálogo GET /sequence/defaults (unidades de display). */
export interface SeqParamCampo {
  clave: string;
  etiqueta: string;
  unidad: string;
  /** A = diseño físico (visible); B/C/D = escáner/RF/spoiling (colapsados). */
  grupo: 'A' | 'B' | 'C' | 'D';
  defecto: number;
  min: number;
  max: number;
  paso: number;
  opciones: number[] | null;
  nota: string;
}

export interface SeqParametrosDefaultsResponse {
  defectos: Record<string, number>;
  campos: SeqParamCampo[];
}

export interface SeqParametrosProfileResponse {
  origen: 'guardado' | 'defectos';
  valores: Record<string, number>;
  updated_at: string | null;
}

// ── Metadatos del job (metadata.json) ─────────────────────────────────────────

export interface SequenceMetadataParams {
  fov_m: number;
  fov_mm: number;
  Nx0_user: number;
  Nx0_internal: number;
  Nx_final: number;
  Nr_spokes: number;
  oversamplingRadial: number;
  cs_undersampling_factor: number;
  cs_acceleration: number;
  cs_percent: number;
  alpha_deg: number;
  sliceThickness_mm: number;
  TR_ms: number;
  minRF_to_ADC_time_us: number;
  TE_us: number;
  TE_efectivo_us: number;
  delta_theta_rad: number;
  // ── S1: los ex-hardcodeados, efectivos y validados ──
  rf_duration?: number;
  ro_duration?: number;
  Ndummy?: number;
  rfSpoilingInc?: number;
  ro_discard?: number;
  ro_spoil?: number;
  random_seed?: number;
  max_grad?: number;
  max_slew?: number;
  rf_ringdown_time?: number;
  rf_dead_time?: number;
  adc_dead_time?: number;
  apodization?: number;
  time_bw_product?: number;
  spoil_amplitude_fraction?: number;
  spoil_duration_cap?: number;
  spoil_time_fraction?: number;
}

export interface SequenceMetadata {
  generated_at: string;
  sequence_type: string;
  params: SequenceMetadataParams;
  adc: { T_adc_ms: number; dwell_us: number };
  files: { seq: string; npz: string };
}
