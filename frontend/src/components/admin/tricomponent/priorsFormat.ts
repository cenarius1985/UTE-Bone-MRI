/**
 * Formateo de `priors_usados` para display (Etapa P4, runbook
 * actualizacion-core-analisis-t2.md).
 *
 * Un solo sitio decide cómo se leen los priores en el panel de resultados, el
 * reporte imprimible, el PDF y el historial. Los análisis previos al
 * 2026-08-15 sólo traen los 3 primeros campos: los que falten no se muestran
 * (— no se inventan valores que no se usaron).
 */

export type PriorsDict = Record<string, number | string | number[] | boolean | null> | null | undefined;

export interface PriorFormateado {
  clave: string;
  /** Etiqueta corta para chips/listas. */
  etiqueta: string;
  /** Valor formateado con unidad, o null si el análisis no lo trae. */
  valor: string | null;
}

const num = (v: unknown, dec = 1): string | null =>
  typeof v === 'number' && isFinite(v) ? v.toFixed(dec) : null;

export function formatearPriors(p: PriorsDict): PriorFormateado[] {
  if (!p) return [];
  const out: PriorFormateado[] = [];

  const push = (clave: string, etiqueta: string, valor: string | null) => {
    if (valor !== null) out.push({ clave, etiqueta, valor });
  };

  push('t2_bm_fijo_us', 'T2* médula (ancla)',
    typeof p.t2_bm_fijo_us === 'number'
      ? `${(p.t2_bm_fijo_us / 1000).toFixed(1)} ms${p.origen_t2_bm === 'roi_medula' ? ' (medido en ROI)' : ' (fijado)'}`
      : p.origen_t2_bm === 'roi_medula' ? 'medido en ROI' : null);
  // µs → ms: la frontera viaja en µs (1500) y se muestra en ms (1.5) —
  // antes se imprimía el crudo con etiqueta ms ("1500.00 ms").
  push('t2_bw_pw_split_us', 'Frontera BW/PW',
    num(p.t2_bw_pw_split_us, 1) != null
      ? `${((p.t2_bw_pw_split_us as number) / 1000).toFixed(2)} ms` : null);
  push('delta_f_hz', 'Δf agua-grasa', num(p.delta_f_hz, 1) != null ? `${num(p.delta_f_hz, 1)} Hz` : null);
  push('t2_bw_suelo_us', 'Suelo ultracorto', num(p.t2_bw_suelo_us, 0) != null ? `${num(p.t2_bw_suelo_us, 0)} µs` : null);
  push('t2_pw_techo_factor', 'Techo PW', num(p.t2_pw_techo_factor, 1) != null ? `split × ${num(p.t2_pw_techo_factor, 1)}` : null);
  push('sigma_prior_bm_relativa', 'σ relativa prior MAP', num(p.sigma_prior_bm_relativa, 2));
  push('ventana_prior_relativa', 'Ventana prior BM',
    num(p.ventana_prior_relativa, 2) != null ? `± ${(num(p.ventana_prior_relativa, 2)!)}` : null);
  if (Array.isArray(p.t2_bm_rango_fisiologico_us) && p.t2_bm_rango_fisiologico_us.length === 2) {
    const [lo, hi] = p.t2_bm_rango_fisiologico_us as number[];
    if (isFinite(lo) && isFinite(hi)) {
      out.push({ clave: 't2_bm_rango_fisiologico_us', etiqueta: 'Rango fisiológico BM',
                 valor: `${lo / 1000}–${hi / 1000} ms` });
    }
  }
  push('t2_mono_factor_techo', 'Mono techo', num(p.t2_mono_factor_techo, 1) != null ? `${num(p.t2_mono_factor_techo, 1)}× TE` : null);
  push('t2_mono_factor_suelo', 'Mono suelo', num(p.t2_mono_factor_suelo, 2) != null ? `${num(p.t2_mono_factor_suelo, 2)}× TE` : null);
  push('t2_mono_techo_absoluto_us', 'Mono tope abs.',
    num(p.t2_mono_techo_absoluto_us, 0) != null ? `${(p.t2_mono_techo_absoluto_us as number) / 1000} ms` : null);
  // ── P6: sólo si el análisis los trae (los previos a P6 no los tienen).
  // µs → ms: mismo arreglo que la frontera — el tope viaja en µs (40000) y
  // antes se imprimía crudo ("40000.0 ms" en vez de "40.0 ms").
  push('t2_pw_techo_us', 'Tope explícito PW',
    num(p.t2_pw_techo_us, 1) != null && (p.t2_pw_techo_us as number) > 0
      ? `${((p.t2_pw_techo_us as number) / 1000).toFixed(1)} ms` : null);
  if (Array.isArray(p.t2_bw_pw_split_rango_edicion_us) && p.t2_bw_pw_split_rango_edicion_us.length === 2) {
    const [lo, hi] = p.t2_bw_pw_split_rango_edicion_us as number[];
    if (isFinite(lo) && isFinite(hi)) {
      out.push({ clave: 't2_bw_pw_split_rango_edicion_us', etiqueta: 'Edición frontera BW/PW',
                 valor: `${lo / 1000}–${hi / 1000} ms` });
    }
  }
  // ── P7: el modo manda sobre cómo se leen los demás. En libre, el rango
  // único sustituye a frontera/techo/ventana y hay que verlo primero.
  if (p.modo_bandas_t2 === 'libre') {
    out.unshift({ clave: 'modo_bandas_t2', etiqueta: 'Modo de bandas',
                  valor: `LIBRE — T2* ∈ [${(p.t2_libre_suelo_us as number ?? 30) / 1000}, ` +
                         `${((p.t2_libre_techo_us as number ?? 120000) / 1000).toFixed(0)}] ms` });
  }

  return out;
}

/** Línea compacta "etiqueta valor · etiqueta valor" para el PDF. */
export function priorsLineaCompacta(p: PriorsDict): string | null {
  const f = formatearPriors(p);
  if (f.length === 0) return null;
  return f.map(x => `${x.etiqueta} ${x.valor}`).join(' · ');
}

// ── Priors que actuaron y priors guardados que no ─────────────────────────────
//
// Un análisis guarda TODOS los priors del panel, pero el ajuste no consulta
// todos: en bandas libres la frontera y los techos derivados se anulan; la
// ventana del ancla sólo existe con ancla medida en la ROI; los del
// mono-exponencial no aplican a un análisis cortical. Imprimirlos a todos en
// una sola línea sugería que moverlos cambia algo. Es la misma lectura que hace
// el informe PDF (`_filas_priors`): los que actuaron por un lado y, por otro,
// los guardados sin efecto, cada uno con su motivo.

/** Priors que el ajuste NO consulta en bandas libres (los anula el propio modo). */
const ANULADOS_EN_LIBRE = new Set([
  't2_bw_pw_split_us', 't2_bw_suelo_us', 't2_pw_techo_factor', 't2_pw_techo_us', 'sigma_prior_bm_relativa', 'ventana_prior_relativa',
]);

export interface PriorsContexto {
  /** Hueso cortical: el ajuste es el tricomponente. Si no, mono-exponencial. */
  esCortical: boolean;
  /** El ajuste se pidió con ancla medida en la ROI de médula del sujeto. */
  anclaMedida: boolean;
  /** El T2* de médula quedó congelado en el ancla. */
  congelado: boolean;
}

export interface PriorSinEfecto {
  motivo: string;
  /** Cada prior con su valor, p. ej. `frontera BW/PW (1.50 ms)`. */
  items: string[];
}

/**
 * Por qué un prior guardado no actuó en ESTE ajuste; '' si actuó.
 *
 * Cada motivo sale de lo que hace el núcleo con ese prior (`ajustar_modelo_triexponencial_cs`
 * y el cálculo del ancla de médula en `utils_relajacion`):
 *
 *   • análisis mono-exponencial (tejido no cortical): sólo corren los priors
 *     del mono; las bandas y el ancla de médula no se consultan;
 *   • análisis cortical: los del mono no se listan (el mono no es el modelo);
 *   • bandas libres: los tres T2* buscan en el rango único, así que la
 *     frontera, el suelo, el techo derivado y el tope de poro se anulan;
 *   • ventana del ancla: sólo existe con ancla medida en la ROI, y sólo si el
 *     T2* de médula se ajusta (congelado, no hay ventana que consultar);
 *   • rango fisiológico: recorta el ancla MEDIDA antes del ajuste —también en
 *     el híbrido de bandas libres con ancla congelada— y es el límite de T2*
 *     de médula cuando no hay ancla. No se consulta con ancla declarada (se
 *     valida contra su rango de edición) ni en bandas libres sin ancla medida;
 *   • rango de edición de la frontera: sólo acota lo que se puede teclear.
 */
export function motivoPriorSinEfecto(clave: string, p: PriorsDict, ctx: PriorsContexto): string {
  if (!p) return '';
  const libre = p.modo_bandas_t2 === 'libre';
  if (clave.startsWith('t2_mono_')) return ctx.esCortical ? 'No aplica: análisis cortical' : '';
  if (!ctx.esCortical) return 'No aplica: ajuste mono-exponencial';
  const ancla = typeof p.t2_bm_fijo_us === 'number' && isFinite(p.t2_bm_fijo_us);
  if ((clave === 't2_libre_suelo_us' || clave === 't2_libre_techo_us') && !libre) {
    return 'No aplica: modo de bandas contiguas';
  }
  if (((clave === 'ventana_prior_relativa' || clave === 'sigma_prior_bm_relativa') || clave === 'congelar_ancla_medida') && !ctx.anclaMedida) {
    return 'No aplica: sólo con ancla medida en la ROI';
  }
  if (clave === 'congelar_ancla_medida' && p.congelar_ancla_medida === true && !ctx.congelado) {
    // Se pidió con ancla medida y el T2* de médula no quedó fijo: el núcleo
    // sólo congela un ancla que salió del bi-componente; con cualquiera otra
    // corre con la ventana (o libre) y lo deja dicho en `aviso_prior_medula`.
    return 'Pedido, pero no aplicó en este ajuste: el ancla no salió del bi-componente';
  }
  if ((clave === 'ventana_prior_relativa' || clave === 'sigma_prior_bm_relativa') && ctx.congelado) {
    return 'No consultado en este ajuste: el ancla quedó congelada';
  }
  if (ANULADOS_EN_LIBRE.has(clave) && libre) return 'Anulados por el modo de bandas libres';
  const mideAncla = p.origen_t2_bm === 'roi_medula' && (!libre || p.congelar_ancla_medida === true);
  if (clave === 't2_bm_rango_fisiologico_us' && (ancla || (libre && !mideAncla))) {
    return 'No consultado en este ajuste';
  }
  if (clave === 't2_bw_pw_split_rango_edicion_us') return 'No entra en el ajuste';
  return '';
}

/** La inicial sólo baja si la etiqueta no arranca en sigla (T2*, IMC, Δf). */
function enMinuscula(etiqueta: string): string {
  const primera = etiqueta.charAt(0);
  const segunda = etiqueta.charAt(1);
  if (!/^[A-Z]$/.test(primera) || !(/^[a-z]$/.test(segunda) || segunda === ' ')) return etiqueta;
  return primera.toLowerCase() + etiqueta.slice(1);
}

/**
 * Los priors de un análisis, separados por si actuaron en su ajuste.
 *
 * Los del mono-exponencial no se listan en un análisis cortical: no son parte
 * de ese modelo (misma regla que el informe PDF).
 */
export function priorsPorEstado(
  p: PriorsDict,
  ctx: PriorsContexto,
): { actuaron: PriorFormateado[]; sinEfecto: PriorSinEfecto[] } {
  const actuaron: PriorFormateado[] = [];
  const sinEfecto: PriorSinEfecto[] = [];
  if (!p) return { actuaron, sinEfecto };

  const apartar = (motivo: string, item: string) => {
    const grupo = sinEfecto.find((g) => g.motivo === motivo);
    if (grupo) grupo.items.push(item);
    else sinEfecto.push({ motivo, items: [item] });
  };

  const libre = p.modo_bandas_t2 === 'libre';
  // En bandas contiguas `formatearPriors` no emite la línea del modo; se pone
  // primero, porque el modo manda sobre cómo se leen los demás.
  if (ctx.esCortical && p.modo_bandas_t2 != null && !libre) {
    actuaron.push({ clave: 'modo_bandas_t2', etiqueta: 'Modo de bandas', valor: 'contiguas' });
  }
  for (const f of formatearPriors(p)) {
    if (f.clave.startsWith('t2_mono_') && ctx.esCortical) continue;
    const motivo = motivoPriorSinEfecto(f.clave, p, ctx);
    if (motivo) apartar(motivo, `${enMinuscula(f.etiqueta)} (${f.valor})`);
    else actuaron.push(f);
  }

  // Los que `formatearPriors` no lista sueltos: el suelo y el techo del rango
  // libre (en bandas libres van dentro de la línea del modo) y «congelar el
  // ancla medida» (nunca). Se apartan igual que los demás, con su motivo.
  const suelo = p.t2_libre_suelo_us, techo = p.t2_libre_techo_us;
  if (!libre && typeof suelo === 'number' && typeof techo === 'number'
      && isFinite(suelo) && isFinite(techo)) {
    const motivo = motivoPriorSinEfecto('t2_libre_suelo_us', p, ctx);
    apartar(motivo || 'No consultado en este ajuste',
      `rango de bandas libres (${suelo / 1000} – ${(techo / 1000).toFixed(0)} ms)`);
  }
  if (typeof p.congelar_ancla_medida === 'boolean') {
    const valor = p.congelar_ancla_medida ? 'sí' : 'no';
    const motivo = motivoPriorSinEfecto('congelar_ancla_medida', p, ctx);
    if (motivo) apartar(motivo, `congelar el ancla medida (${valor})`);
    else actuaron.push({ clave: 'congelar_ancla_medida', etiqueta: 'Congelar el ancla medida', valor });
  }
  return { actuaron, sinEfecto };
}
