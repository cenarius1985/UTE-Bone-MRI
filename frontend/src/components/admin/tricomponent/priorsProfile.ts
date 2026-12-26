// ── Perfil de priors persistente: cargarlo sin fiarse de su forma ────────────
//
// El perfil vive en el backend como JSON libre (`GET /priors/active`), así que
// al volver a la UI no se le puede exigir forma: un perfil guardado antes de
// P6 no trae `t2_pw_techo_us`, y uno del futuro podría traer campos que este
// panel aún no conoce. Aquí se rellena con los DEFECTOS todo lo que falte o
// venga con tipo inesperado — cargar un perfil no debe poder tumbar la página.
//
// Lo usan el análisis clínico y el banco de pruebas: los dos arrancan su panel
// donde quedó el último perfil guardado, que es lo que hace cierta la frase
// «los mismos priors que producción».

import { engineDefaults, type Engine } from 'types/t2Engine';
import { PRIORS_DEFECTO, type PriorsValores } from './PriorsPanel';

const num = (v: unknown, defecto: number): number =>
  typeof v === 'number' ? v : defecto;

const par = (v: unknown, defecto: [number, number]): [number, number] =>
  Array.isArray(v) && v.length === 2
    ? [Number(v[0]), Number(v[1])]
    : [...defecto];

const bool = (v: unknown, defecto: boolean): boolean =>
  typeof v === 'boolean' ? v : defecto;

export function priorsDesdePerfil(v: Record<string, unknown>): PriorsValores {
  return {
    ...(v.engine && typeof v.engine==='object' && !Array.isArray(v.engine)
      ? {engine:{...engineDefaults,...v.engine as Engine}} : {}),
    t2_bm_fijo_us: num(v.t2_bm_fijo_us, PRIORS_DEFECTO.t2_bm_fijo_us),
    t2_bw_pw_split_us: num(v.t2_bw_pw_split_us, PRIORS_DEFECTO.t2_bw_pw_split_us),
    delta_f_hz: num(v.delta_f_hz, PRIORS_DEFECTO.delta_f_hz),
    t2_bw_suelo_us: num(v.t2_bw_suelo_us, PRIORS_DEFECTO.t2_bw_suelo_us),
    t2_pw_techo_factor: num(v.t2_pw_techo_factor, PRIORS_DEFECTO.t2_pw_techo_factor),
    sigma_prior_bm_relativa: num(v.sigma_prior_bm_relativa, PRIORS_DEFECTO.sigma_prior_bm_relativa),
    ventana_prior_relativa: num(v.ventana_prior_relativa, PRIORS_DEFECTO.ventana_prior_relativa),
    t2_bm_rango_fisiologico_us: par(v.t2_bm_rango_fisiologico_us,
                                     PRIORS_DEFECTO.t2_bm_rango_fisiologico_us),
    t2_mono_factor_techo: num(v.t2_mono_factor_techo, PRIORS_DEFECTO.t2_mono_factor_techo),
    t2_mono_factor_suelo: num(v.t2_mono_factor_suelo, PRIORS_DEFECTO.t2_mono_factor_suelo),
    t2_mono_techo_absoluto_us: num(v.t2_mono_techo_absoluto_us,
                                    PRIORS_DEFECTO.t2_mono_techo_absoluto_us),
    // P6: tope explícito + rango de edición de la frontera (perfiles viejos →
    // defectos, sin romper la carga).
    t2_pw_techo_us: num(v.t2_pw_techo_us, PRIORS_DEFECTO.t2_pw_techo_us),
    t2_bw_pw_split_rango_edicion_us: par(v.t2_bw_pw_split_rango_edicion_us,
                                          PRIORS_DEFECTO.t2_bw_pw_split_rango_edicion_us),
    // P7: modo de bandas + rango libre (perfiles pre-P7 → contiguas/defectos).
    modo_bandas_t2: v.modo_bandas_t2 === 'contiguas' ? 'contiguas' : 'libre',
    t2_libre_suelo_us: num(v.t2_libre_suelo_us, PRIORS_DEFECTO.t2_libre_suelo_us),
    t2_libre_techo_us: num(v.t2_libre_techo_us, PRIORS_DEFECTO.t2_libre_techo_us),
    // Congelar el ancla medido (perfiles previos a la feature → false).
    congelar_ancla_medida: bool(v.congelar_ancla_medida,
                                PRIORS_DEFECTO.congelar_ancla_medida),
  };
}
