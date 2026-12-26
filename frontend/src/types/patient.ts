// Types for patient registration and bulk upload module
// TE values are always in MICROSECONDS (Siemens convention)

export type SitioAnatomico = 'Tibia' | 'Radio' | 'Tibia+Radio';
export type Sexo = 'M' | 'F';
export type NivelDeporte = 'Sedentario' | 'Leve' | 'Moderado' | 'Intenso';
export type CondicionRiesgo = 'Diabetes' | 'Hipertension' | 'Osteoporosis' | 'Osteopenia' | 'Alergia' | 'Ninguna';

export interface PacienteCreate {
  codigo_estudio?: string; // normalmente autogenerado; se pasa al migrar remoto→local
  sitio_anatomico: SitioAnatomico;
  sexo: Sexo;
  edad: number;
  peso_kg: number;
  talla_cm: number;
  nivel_deporte: NivelDeporte;
  dias_ejercicio_semana: number;
  horas_ejercicio_dia: number;
  condicion_riesgo: CondicionRiesgo[];
  toma_farmaco: boolean;
  fecha_adquisicion: string; // ISO date
  frax_score?: number;
  notas?: string;
  enlace?: string; // Enlace/código de referencia externo (ej. 3456-234)
  // Parametros de analisis (opcionales, se incorporan en distintas etapas)
  pi_us?: number;
  pi_mri?: number;
  ct_th_us?: number;
  ct_th_mri?: number;
  t2_corto?: number;
  pct_senal_corto?: number;
  pct_senal_largo?: number;
  t2_largo?: number;
  /** Valores de campos dinámicos: {field_key: valor} (defs en CampoPaciente). */
  campos_extra?: Record<string, any>;
}

export interface PacienteResponse extends PacienteCreate {
  object_id: string;
  codigo_estudio: string;
  imc: number;
  created_at?: string;
}

export type PacienteUpdate = Partial<PacienteCreate>;

// ── Filtros de búsqueda del listado de pacientes ────────────────────────────

/** Estado de los filtros de la tabla. String vacío / null = filtro inactivo. */
export interface PacientesFiltros {
  /** Búsqueda textual: código de estudio, sitio o notas (case-insensitive). */
  q: string;
  sexo: '' | Sexo;
  sitio: '' | SitioAnatomico;
  edadMin: number | null;
  edadMax: number | null;
}

export const PACIENTES_FILTROS_VACIOS: PacientesFiltros = {
  q: '', sexo: '', sitio: '', edadMin: null, edadMax: null,
};

// ── Campos dinámicos del estudio (definiciones — clase CampoPaciente) ───────

export type TipoCampoPaciente =
  | 'texto' | 'numero' | 'select' | 'multiselect' | 'booleano' | 'fecha';

export interface CampoPaciente {
  object_id: string;
  /** Slug único e inmutable — clave del valor en campos_extra y de la sync. */
  field_key: string;
  label: string;
  tipo_campo: TipoCampoPaciente;
  opciones?: string[] | null;
  unidad?: string | null;
  min?: number | null;
  max?: number | null;
  requerido: boolean;
  orden: number;
  seccion: string;
  descripcion?: string | null;
  activo: boolean;
  /** true = campo del formulario original (valor en columna propia de Paciente). */
  es_nucleo: boolean;
  storage: 'columna' | 'campos_extra';
  depende_de?: string[] | null;
  origen: string;
  updated_at?: string | null;
  created_at?: string | null;
}

export interface CampoPacienteCreate {
  field_key: string;
  label: string;
  tipo_campo: TipoCampoPaciente;
  opciones?: string[];
  unidad?: string;
  min?: number;
  max?: number;
  requerido?: boolean;
  orden?: number;
  seccion?: string;
  descripcion?: string;
}

export type CampoPacienteUpdate = Partial<Omit<CampoPacienteCreate, 'field_key'>>;

// Scan types
export interface ArchivoMeta { nombre: string; tamano_bytes: number; }
export interface DatInfo {
  nombre: string; tamano_mb: number;
  te_us: number | null; te_faltante: boolean;
  nombre_destino: string | null;
}
export interface NpzInfo   { nombre: string; tamano_mb: number; }
export interface OtroArchivo { nombre: string; tamano_mb: number; extension: string; }

export type EstadoEscaneo = 'listo' | 'requiere_intervencion' | 'error';

export interface ScanResult {
  estado: EstadoEscaneo;
  archivos_dat: DatInfo[];
  archivo_npz: NpzInfo | null;
  archivos_dcm: OtroArchivo[];
  archivos_otros: OtroArchivo[];
  tamano_total_mb: number;
  errores: string[];
  advertencias: string[];
}

export interface TeAsignacion { nombre_original: string; te_us: number; }

// Upload types
export type EstadoSesion = 'activa' | 'completada' | 'error' | 'cancelada';

export interface UploadSessionCreate {
  paciente_id: string;
  codigo_estudio: string;
  scan_result: ScanResult;
}

export interface UploadSessionResponse {
  session_id: string;
  estado: EstadoSesion;
  paciente_id: string;
  codigo_estudio: string;
  progreso_pct: number;
  mensaje: string;
}

export interface OrganizerResult {
  ok: boolean;
  codigo_estudio: string;
  ruta_relativa: string;
  ruta_absoluta: string;
  archivos_dat_copiados: string[];
  archivo_npz_ktraj: string;
  archivos_otros: string[];
  errores: string[];
}

export interface FinalizeResult {
  session_id: string;
  codigo_estudio: string;
  organizer_result: OrganizerResult;
}

// ── Archivos adjuntos (MRI / US × 5 categorías) ────────────────────────────

export type GrupoArchivo = 'mri' | 'us';
export type CategoriaArchivo =
  | 'resultados'
  | 'imagenes'
  | 'datos_crudos'
  | 'analisis'
  | 'otros';

export const EXTENSIONES_PERMITIDAS_ARCHIVO = [
  'dcm', 'jpg', 'jpeg', 'pdf', 'docx', 'xlsx', 'xls', 'png', 'dat',
] as const;

export type TipoArchivo = 'upload' | 'url';

/** Origen de un adjunto en la vista combinada (local FS/Parse o remoto Neon). */
export type OrigenArchivo = 'local' | 'remoto';

export interface PacienteArchivo {
  object_id: string;
  paciente_id: string;
  codigo_estudio: string;
  grupo: GrupoArchivo;
  categoria: CategoriaArchivo;
  tipo: TipoArchivo;
  nombre_original: string;
  // Nullable cuando tipo='url' (no hay binario en disco).
  storage_path?: string | null;
  external_url?: string | null;
  extension?: string | null;
  mime_type?: string | null;
  size_bytes?: number | null;
  download_url: string;
  created_at?: string | null;
  /** Sólo en la vista combinada del frontend; no viene del backend local. */
  origen?: OrigenArchivo;
}

export interface PacienteArchivoListResponse {
  total: number;
  archivos: PacienteArchivo[];
}

// Study types
export type EstadoEstudio = 'pendiente' | 'reconstruyendo' | 'completado' | 'error';

export interface EstudioResponse {
  object_id: string;
  codigo_estudio: string;
  paciente_id: string;
  fecha_carga: string;
  archivos_dat: string[];
  archivo_npz: string;
  estado: EstadoEstudio;
  job_id_reconstruccion?: string;
  ruta_relativa: string;
  error_msg?: string;
}
