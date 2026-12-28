/**
 * Tipos del Simulador KomaMRI (API koma-api, ruta /api/koma/).
 * Reflejan el contrato REAL del backend Julia + Genie.
 */

export interface KomaHealth {
  status: string;
  service: string;
  koma_version: string;
  gpu_available: boolean;
  time: string;
}

export interface PhantomsResponse {
  phantoms: string[];
}

export interface SequencesResponse {
  base: string;
  sequences: string[];
}

export interface ReconInfo {
  done: boolean;
  files?: string[];
  reconSize?: [number, number];
  error?: string;
}

export interface JobResult {
  job_id: string;
  status: 'completed' | 'failed';
  name: string;
  sequence?: string;
  phantom?: string;
  gpu_used: boolean;
  elapsed_s: number;
  koma_version: string;
  created_at: string;
  /** Ruta pública servida por nginx, p. ej. "/resultados/koma/2026-05-31/134202_demo". */
  output_dir: string;
  files: string[];
  recon?: ReconInfo;
  error?: string;
}

export interface JobsResponse {
  jobs: JobResult[];
}

export type PhantomType = 'brain2D' | 'brain3D' | 'pelvis2D' | 'brainUTE2D';

/** Fantoma: predefinido (type) o subido JEMRIS .h5 (type:'upload' + id). */
export interface PhantomSpec {
  type: PhantomType | 'upload';
  id?: string;
  name?: string;
}

export type SequenceSource = 'default' | 'epi_blipped' | 'secuencias' | 'path' | 'upload';

export interface SequenceSpec {
  source: SequenceSource;
  path?: string;
  params?: EpiParams;
}

export type EpiParams = Record<'Nx' | 'Ny' | 'nSlices' | 'nRepetitions' | 'fov' |
  'alpha' | 'sliceThickness' | 'sliceGap' | 'TI_ms' | 'TE_ms' | 'TR_ms' |
  'roDuration' | 'rfDuration' | 'oversampleFactor' | 'maxSlew' | 'pfEighths', number>;

export interface EpiCheck {
  TE_ms: number; TR_ms: number; minTE_ms: number; minTR_ms: number;
  spacing_ms: number; samples: number; lines: number; slew: number[]; limit: number; readout_slew: number;
}

export interface ScannerSpec {
  B0?: number;
  B1?: number;
  Gmax?: number;
  Smax?: number;
}

/** Respuesta inmediata de POST /simulate (Fase D: async). */
export interface SimulateStart {
  job_id: string;
  status: 'running';
  output_dir: string;
  name: string;
  error?: string;
}

/** Respuesta de POST /jobs/log (log incremental). */
export interface JobLogResponse {
  offset: number;
  chunk: string;
  status: string;
  done: boolean;
  error?: string;
}

/** Respuesta de POST /sequences/plots (figuras Plotly). */
export interface SequencePlotsResponse {
  sequence?: string;
  seq?: { data: any[]; layout: any } | null;
  kspace?: { data: any[]; layout: any } | null;
  seq_error?: string;
  kspace_error?: string;
  error?: string;
}

/** Payload de POST /api/koma/simulate */
export interface SimulateRequest {
  name: string;
  sequence: SequenceSpec;
  phantom: PhantomSpec;
  scanner?: ScannerSpec;
  sim_params?: { gpu?: boolean };
  auto_reconstruct?: boolean;
  recon?: { reconSize?: [number, number] };
}
