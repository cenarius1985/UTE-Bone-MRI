export interface MonthCount {
  mes: string;
  n: number;
}

export interface PatientStats {
  total_pacientes: number;
  por_sexo: Record<string, number>;
  /** Sitios MEDIDOS: sujetos con ≥1 análisis por sitio efectivo
   *  (tibia/peroné; un sujeto medido en ambos cuenta en los dos). */
  por_sitio: Record<string, number>;
  /** Sitio declarado en la ficha del registro (no se grafica). */
  por_sitio_registro?: Record<string, number>;
  por_deporte: Record<string, number>;
  por_condicion_riesgo: Record<string, number>;
  porcentaje_farmaco: number;
  edad_media: number;
  edad_min: number;
  edad_max: number;
  imc_medio: number;
  frax_medio: number;
  frax_n: number;
  adquisiciones_por_mes: MonthCount[];
}

export interface StudyStats {
  total_estudios: number;
  por_estado: Record<string, number>;
  estudios_por_mes: MonthCount[];
  media_echos_por_estudio: number;
  tasa_error: number;
}

export interface SitioT2 {
  t2_bw_media: number;
  t2_pw_media: number;
  n: number;
}

export interface T2Stats {
  total_analisis: number;
  convergidos: number;
  porcentaje_convergencia: number;
  t2_bw_media: number;
  t2_bw_sd: number;
  t2_pw_media: number;
  t2_pw_sd: number;
  t2_bm_media: number;
  t2_bm_sd: number;
  t2_mono_media: number;
  t2_mono_sd: number;
  fraccion_bw_media: number;
  fraccion_pw_media: number;
  fraccion_bm_media: number;
  r2_medio: number;
  rmse_medio: number;
  por_algoritmo: Record<string, number>;
  por_modelo: Record<string, number>;
  por_sitio: Record<string, SitioT2>;
  /**
   * PRD 15: transparencia de la agregación. Las medias se calculan SOLO
   * sobre originales no-SIM fiables; estos campos dicen sobre qué n, y
   * cuántos quedaron fuera (recalcs del masivo, banco, no fiables).
   * Opcionales: análisis contra un backend viejo no los trae.
   */
  n_usados?: number;
  n_recalculos?: number;
  n_banco?: number;
  n_fiable?: number;
  n_no_fiable?: number;
  n_sin_evaluar?: number;
  fiables_pct?: number;
  por_recomendado?: Record<string, number>;
  n_sin_veredicto?: number;
  n_pool_podado?: number;
}

export interface MRIDashboardStats {
  pacientes: PatientStats;
  estudios: StudyStats;
  t2star: T2Stats;
  generado_en: string;
}

export const EMPTY_DASHBOARD: MRIDashboardStats = {
  pacientes: {
    total_pacientes: 0, por_sexo: {}, por_sitio: {}, por_deporte: {},
    por_condicion_riesgo: {}, porcentaje_farmaco: 0, edad_media: 0,
    edad_min: 0, edad_max: 0, imc_medio: 0, frax_medio: 0, frax_n: 0,
    adquisiciones_por_mes: [],
  },
  estudios: {
    total_estudios: 0, por_estado: {}, estudios_por_mes: [],
    media_echos_por_estudio: 0, tasa_error: 0,
  },
  t2star: {
    total_analisis: 0, convergidos: 0, porcentaje_convergencia: 0,
    t2_bw_media: 0, t2_bw_sd: 0, t2_pw_media: 0, t2_pw_sd: 0,
    t2_bm_media: 0, t2_bm_sd: 0, t2_mono_media: 0, t2_mono_sd: 0,
    fraccion_bw_media: 0, fraccion_pw_media: 0, fraccion_bm_media: 0,
    r2_medio: 0, rmse_medio: 0, por_algoritmo: {}, por_modelo: {},
    por_sitio: {},
    n_usados: 0, n_recalculos: 0, n_banco: 0, n_fiable: 0,
    n_no_fiable: 0, n_sin_evaluar: 0, fiables_pct: 0,
    por_recomendado: {}, n_sin_veredicto: 0, n_pool_podado: 0,
  },
  generado_en: '',
};
