// ── Tipos del banco de pruebas del modelo T2 ─────────────────────────────────
//
// Espejo de `app/schemas/test_modelo.py`. Los resultados NO se envuelven: se
// reutilizan `T2StarResults` y `T2StarPlotData` tal cual, para que el banco
// enseñe exactamente lo mismo que ve el clínico. Envolverlos en tipos propios
// sería el primer paso para que las dos vistas divergan.

import type { T2StarPlotData, T2StarResults } from 'types/tricomponent.types';

/** `sano` → el modelo debe acertar. `patologico` → el modelo debe MARCARLO. */
export type FamiliaEscenario = 'sano' | 'patologico';

export interface ParametroEscenario {
  nombre: string;
  valor_defecto: number;
  minimo: number | null;
  maximo: number | null;
  entero: boolean;
}

export interface EscenarioInfo {
  clave: string;
  titulo: string;
  familia: FamiliaEscenario;
  descripcion: string;
  /** Qué DEBE pasar. Es lo que convierte el escenario en prueba y no en demo. */
  espera: string;
  /**
   * Dónde se juzga cuando no es en el ajuste tricomponente:
   * `aicc` (mono puro) o `validacion` (TE corrupto). Ausente = en el ajuste.
   */
  se_juzga_en?: string | null;
  parametros: ParametroEscenario[];
}

/** El contrato: una tabla TE + señal. Lo mismo que escribe el extractor. */
export interface SerieT2 {
  te_us: number[];
  promedio: number[];
  /** STD del FONDO (Rayleigh, 0,655·σ). NO es σ ni la dispersión intra-ROI. */
  std_ruido?: number[] | null;
  promedio_ruido?: number[] | null;
  /** Dispersión INTRA-ROI del tejido. Distinta de `std_ruido`. */
  desviacion_estandar?: number[] | null;
  promedio_medula?: number[] | null;
  std_medula?: number[] | null;
}

export interface ValidacionSerie {
  valida: boolean;
  /** Impiden ajustar. */
  errores: string[];
  /** No impiden ajustar, pero no pueden pasar desapercibidos. */
  avisos: string[];
}

export interface SimularRequest {
  escenario?: string | null;
  params?: Record<string, number>;
  semilla?: number | null;
  familia?: FamiliaEscenario | null;
  con_medula?: boolean;
  delta_f_hz?: number;
}

export interface SimularResponse {
  escenario: string;
  titulo: string;
  familia: FamiliaEscenario;
  espera: string;
  /** Siempre presente: sin ella un caso interesante no se puede reproducir. */
  semilla: number;
  params: Record<string, number>;
  serie: SerieT2;
  verdad: Record<string, number | string | null>;
  validacion: ValidacionSerie;
}

type RegionFit = NonNullable<T2StarResults['conjunto']>;
export interface SpatialInterval {
  sd: number | null;
  lower: number | null;
  upper: number | null;
  closed: boolean;
}

export interface RegionalResult {
  unified?: import('./t2Engine').Unified | null;
  field_result?: (NonNullable<RegionalResult['phase_result']> & {
    source: string; reference_hz: number[]; coherence_before: number[]; coherence_after: number[];
  }) | null;
  phase_result?: {
    converged: boolean;
    bm_us: number;
    marrow_b0_hz: number;
    b0_sd_hz: number;
    phase_sign: number;
    sectors: {
      name: string; bw_us: number; pw_us: number;
      b0_hz: number; phase_rad: number; interval: SpatialInterval;
      interior: boolean; field_jump: boolean; usable: boolean;
    }[];
  } | null;
  hierarchical?: {
    tau: number;
    bm_us: number;
    converged: boolean;
    sectors: {
      name: string; bw_us: number; pw_us: number;
      independent: SpatialInterval; interval: SpatialInterval;
      supported: boolean; usable: boolean;
    }[];
  } | null;
  geometry?: { offset: number; warning: string } | null;
  whole: RegionFit;
  sectors: { name: string; count: number; fit: RegionFit }[];
  truth: { bw: number[]; pw: number | null; pw_by_sector: number[] } | null;
  anterior_deg: number;
  lateral_clockwise: boolean;
  free: number[];
}

export interface EjecutarRequest {
  ajuste_conjunto?: boolean;
  serie: SerieT2;
  tipo_tejido?: string;
  /** Sólo para comparar DESPUÉS. No entra en el ajuste. */
  verdad?: Record<string, number | string | null> | null;
  /**
   * De qué escenario salió. **No toca el ajuste**: sólo dice qué pregunta
   * hacerle al resultado. En un patológico acertar es marcar los datos, no
   * recuperar la verdad — y sin esto las dos cosas se leen igual.
   */
  escenario?: string | null;
  origen_t2_bm?: string;
  t2_bm_fijo_us?: number;
  t2_bw_pw_split_us?: number;
  delta_f_hz?: number;
  // ── Extendidos: el mismo juego que el análisis clínico (P2-P6) ──
  t2_bw_suelo_us?: number;
  t2_pw_techo_factor?: number;
  sigma_prior_bm_relativa?: number;
  ventana_prior_relativa?: number;
  t2_bm_rango_fisiologico_us?: [number, number];
  t2_mono_factor_techo?: number;
  t2_mono_factor_suelo?: number;
  t2_mono_techo_absoluto_us?: number;
  t2_pw_techo_us?: number;
  t2_bw_pw_split_rango_edicion_us?: [number, number];
  // ── P7: modo de bandas libres + rango único ──
  modo_bandas_t2?: 'contiguas' | 'libre';
  t2_libre_suelo_us?: number;
  t2_libre_techo_us?: number;
}

/** `ok` <10 % · `regular` 10-25 % · `malo` >25 % · `sin_verdad` */
export type VeredictoParametro = 'ok' | 'regular' | 'malo' | 'sin_verdad';

export interface ComparacionParametro {
  parametro: string;
  verdadero: number | null;
  ajustado: number | null;
  /** Fracción, no porcentaje. */
  error_relativo: number | null;
  veredicto: VeredictoParametro;
}

/**
 * Los indicadores del ajuste entero. Van juntos porque sueltos engañan: un R²
 * de 0,99 con parámetros en tope describe bien la curva con valores que no son
 * medidas, sino los límites del espacio de búsqueda.
 */
export interface IndicadoresGlobales {
  r2_tricomp: number | null;
  r2_mono: number | null;
  r2_bicomp: number | null;
  /** Qué prefiere el AICc. El R² del 3-comp siempre gana por tener más libertad. */
  modelo_recomendado: string | null;
  delta_aicc: number | null;
  n_topes: number;
  params_en_tope: string[];
  /** El campo que hay que mirar; `converged` sólo dice que el optimizador acabó. */
  fiable: boolean | null;
  serie_monotona: boolean | null;
  snr_medio_db: number | null;
  /**
   * QUÉ variante del modelo corrió de verdad ('fijo (5 par)', 'roi+cong+libre
   * (5 par)'…). Sin esto, un degrada_avisando se lee como «el modelo falla»
   * cuando corrió OTRO modo que el pedido (caso 26-09).
   */
  modo_ajuste: string | null;
  /** Ancla de T2_bm con la que corrió (µs); null si libre/ventana. */
  t2_bm_ancla_us: number | null;
}

/**
 * `pasa` — hizo lo que el escenario pide.
 * `degrada_avisando` — falla, **pero se declara no fiable**. Con ruido alto es
 *   el comportamiento honesto.
 * `falla` — se equivoca y se calla. El único que llega a un informe como si
 *   fuera una medida.
 */
export type ResultadoEvaluacion =
  | 'pasa' | 'degrada_avisando' | 'falla' | 'sin_criterio';

export interface Evaluacion {
  familia: FamiliaEscenario | null;
  /** `ajuste` | `aicc` | `validacion` */
  se_juzga_en: string;
  resultado: ResultadoEvaluacion;
  titulo: string;
  motivo: string;
  /** Las señales que el modelo emitió solo. En un patológico son la prueba. */
  marcas: string[];
}

export interface EjecutarResponse {
  results: T2StarResults;
  plot_data: T2StarPlotData;
  validacion: ValidacionSerie;
  /** Vacía cuando no hay verdad (Excel del usuario). No se rellena con guiones. */
  comparacion: ComparacionParametro[];
  /** ¿Se acercó a la verdad? Distinto de `evaluacion`, que es «¿pasa?». */
  veredicto_global: string | null;
  indicadores: IndicadoresGlobales | null;
  /** El veredicto que convierte la página en una prueba. */
  evaluacion: Evaluacion | null;
  priors_usados: Record<string, number | string | null>;
}

// ── Monte Carlo ──────────────────────────────────────────────────────────────

export interface MonteCarloRequest {
  escenario: string;
  params?: Record<string, number>;
  n?: number;
  semilla_inicial?: number;
  tipo_tejido?: string;
  origen_t2_bm?: string;
  t2_bm_fijo_us?: number;
  t2_bw_pw_split_us?: number;
  delta_f_hz?: number;
  t2_bw_suelo_us?: number;
  t2_pw_techo_factor?: number;
  sigma_prior_bm_relativa?: number;
  ventana_prior_relativa?: number;
  t2_bm_rango_fisiologico_us?: [number, number];
  t2_mono_factor_techo?: number;
  t2_mono_factor_suelo?: number;
  t2_mono_techo_absoluto_us?: number;
  t2_pw_techo_us?: number;
  t2_bw_pw_split_rango_edicion_us?: [number, number];
  // ── P7: modo de bandas libres + rango único ──
  modo_bandas_t2?: 'contiguas' | 'libre';
  t2_libre_suelo_us?: number;
  t2_libre_techo_us?: number;
}

export interface EstadisticoParametro {
  parametro: string;
  verdadero: number | null;
  media: number | null;
  mediana: number | null;
  /** Dispersión. Distinta del sesgo: un método puede ser repetible y estar corrido. */
  desviacion: number | null;
  /**
   * Media del error relativo. **Una cola pesada la arrastra**: en S1 daba
   * +34,5 % para T2_pw cuando la mediana estaba a +2,4 %. Se conserva porque la
   * diferencia entre las dos es justamente lo que delata la cola.
   */
  sesgo_relativo: number | null;
  /** Error relativo de la MEDIANA: robusto. Es el que manda en el veredicto. */
  sesgo_mediana_relativo: number | null;
  /** σ como fracción de la verdad. Defecto DISTINTO del sesgo. */
  dispersion_relativa: number | null;
  n_validos: number;
  valores: number[];
}

export interface MonteCarloResultado {
  escenario: string;
  n_pedidas: number;
  n_completadas: number;
  n_fallidas: number;
  n_con_topes: number;
  estadisticos: EstadisticoParametro[];
  veredicto: string | null;
}

export type TestJobStatus = 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED';

export interface MonteCarloLaunchResponse {
  job_id: string;
  poll_url: string;
  message: string;
}

export interface MonteCarloJobResponse {
  job_id: string;
  status: TestJobStatus;
  poll_url: string;
  created_at: string;
  completed_at?: string | null;
  /** 0..1 */
  progreso: number;
  resultado?: MonteCarloResultado | null;
  error?: string | null;
  message: string;
}

// ── Persistencia aislada ─────────────────────────────────────────────────────
//
// Los casos del banco van a `AnalisisSintetico`, NUNCA a `AnalisisT2Star`. El
// aislamiento es estructural —son colecciones distintas—, no un filtro que se
// pueda quitar o olvidar en el siguiente endpoint.

export interface GuardarSinteticoRequest {
  analysis_id: string;
  escenario?: string | null;
  familia?: string | null;
  semilla?: number | null;
  verdad?: Record<string, unknown>;
  /** Se guarda entera: la semilla sola sólo reproduce el caso mientras el
   *  simulador no cambie. */
  serie?: SerieT2 | null;
  resultados?: Record<string, unknown>;
  comparacion?: Record<string, unknown>[];
  evaluacion?: Record<string, unknown> | null;
  indicadores?: Record<string, unknown> | null;
  priors_usados?: Record<string, unknown>;
  nota?: string | null;
}

export interface GuardarSinteticoResponse {
  object_id: string | null;
  /** Siempre `AnalisisSintetico`. Se devuelve como constancia, no como opción. */
  coleccion: string;
  paciente_id: string;
  persistido: boolean;
  message: string;
}

export interface SinteticoItem {
  object_id: string;
  analysis_id?: string | null;
  escenario?: string | null;
  familia?: string | null;
  semilla?: number | null;
  veredicto?: string | null;
  nota?: string | null;
  guardado_en?: string | null;
  es_sintetico: boolean;
}

export interface SinteticoListResponse {
  total: number;
  items: SinteticoItem[];
  coleccion: string;
}
