/**
 * Tipos TypeScript que reflejan los schemas Pydantic de la API de reconstrucción.
 * Endpoint base (via nginx): /api/reconstruct/api/v1
 */

// ── Carpeta de datos ──────────────────────────────────────────────────────────

export interface InputFolder {
  name: string;        // nombre de la carpeta (relativo a /data)
  dat_files: number;   // cantidad de archivos .dat
  has_npz: boolean;    // ktraj_data.npz presente
  has_mat: boolean;    // ktraj_data.mat presente
  ready: boolean;      // tiene .dat + trayectorias → lista para reconstruir
}

export interface DataFoldersResponse {
  data_dir: string;           // ruta dentro del contenedor (/data)
  host_data_dir: string;      // ruta en el host (para mostrar al usuario)
  host_results_dir: string;   // ruta de resultados en el host
  folders: InputFolder[];
}

// ── Archivos .dat de una carpeta (tipo cartesiana) ───────────────────────────

export interface DataFile {
  name: string;      // nombre del archivo .dat
  size_mb: number;   // tamaño en MB
}

export interface DataFilesResponse {
  folder: string;    // carpeta consultada (relativa a /data)
  files: DataFile[];
}

// ── Jobs ─────────────────────────────────────────────────────────────────────

export type JobStatus = 'queued' | 'running' | 'done' | 'error';

export interface JobSummary {
  job_id: string;
  job_name: string;
  status: JobStatus;
  input_path: string;
  output_path: string;
  created_at: string;     // ISO 8601 con timezone Chile
  algorithms: string[];
}

export interface JobDetail extends JobSummary {
  progress: number;       // 0 - 100
  started_at: string | null;
  finished_at: string | null;
  error_msg: string | null;
  algorithms_completed: string[];
}

// ── Parámetros editables del pipeline (Etapas R2-R4) ─────────────────────────

/** Un parámetro del catálogo GET /params/defaults — el panel se renderiza de aquí. */
export interface ParamCampo {
  clave: string;
  etiqueta: string;
  unidad: string;
  /** A = básico (afecta el resultado), B = avanzado, C = metadata DICOM. */
  grupo: 'A' | 'B' | 'C';
  defecto: number | string;
  min: number | null;
  max: number | null;
  paso: number | null;
  log_scale: boolean;
  opciones: number[] | string[] | null;
  nota: string;
}

export interface ParametrosDefaultsResponse {
  defectos: Record<string, number | string>;
  campos: ParamCampo[];
}

export interface ParametrosProfileResponse {
  origen: 'guardado' | 'defectos';
  valores: Record<string, number | string>;
  updated_at: string | null;
}

/** metadata.json de una reconstrucción (la parte que muestra el explorador). */
export interface ReconstructionMetadata {
  job_name?: string;
  parametros_usados?: Record<string, number | string>;
  algorithms_completed?: string[];
  created_at?: string;
  finished_at?: string | null;
  [k: string]: unknown;
}

// ── Reconstrucción ────────────────────────────────────────────────────────────

export type TipoReconstruccion = 'radial' | 'cartesiana';

export interface ReconstructRequest {
  input_path: string;           // relativa a /data o absoluta
  job_name: string;             // identificador legible
  algorithms?: string[];        // defecto: ['cs', 'sense', 'rss'] (sólo radial)
  /** Overrides de parámetros (R2). Undefined = todos los defectos. */
  params?: Record<string, number | string>;
  /** 'radial' (UTE multi-eco, CUDA.jl) o 'cartesiana' (2D/3D Julia). */
  reconstruction_type?: TipoReconstruccion;
  /** En cartesiana: nombre del .dat dentro de input_path. */
  dat_file?: string;
}

export interface ReconstructResponse {
  job_id: string;
  status: string;
  output_path: string;
  message: string;
}

// ── Conversión ────────────────────────────────────────────────────────────────

export interface ConvertRequest {
  mat_path: string;
}

export interface ConvertResponse {
  npz_path: string;
  success: boolean;
  keys_found: string[];
  message: string;
}

// ── Resultados ────────────────────────────────────────────────────────────────

export interface ReconstructionSummary {
  reconstruction_id: string;    // ej: '143025_paciente_01'
  job_name: string;
  date: string;                 // YYYY-MM-DD
  created_at: string;
  algorithms_completed: string[];
  output_path: string;
}

export interface FileTree {
  magnitude: string[];
  phase: string[];
  real: string[];
  imaginary?: string[];
  complex?: string[];
}

export interface AlgorithmFiles {
  png: FileTree;
  numpy: FileTree;
  dcm: FileTree;
}

export interface ReconstructionDetail extends ReconstructionSummary {
  parametros_usados?: Record<string, string | number>;
  reconstruction?: {
    engine: string;
    magnitude_gain: Record<string, number>;
    echoes?: Array<{
      filename: string;
      device: string;
      te_ms: number | null;
      png_gain: Record<string, number>;
      info: Record<string, { iterations: number; seconds: number;
        rank?: number; reduced_rank?: boolean; projection_error?: number; solve_seconds?: number }>;
    }>;
  };
  files: Record<string, AlgorithmFiles>;  // key = 'cs' | 'sense' | 'rss'
}
