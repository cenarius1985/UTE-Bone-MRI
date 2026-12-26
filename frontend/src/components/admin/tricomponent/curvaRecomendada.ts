/**
 * Marcado del veredicto AICc sobre el gráfico y las cards (PRD 13).
 * ==================================================================
 *
 * El backend ajusta 3-Comp y 2-Comp y elige entre ellos por AICc, pero el
 * veredicto viajaba como TEXTO: el modelo recomendado no existía en el
 * curvo. Estos helpers deciden qué curva lleva ★ y qué card dice "podado",
 * a partir de los campos aditivos `modelo_recomendado` y `pool_podado` del
 * plot data — los análisis previos no los traen y simplemente no marcan.
 */

import type { FitCurve, ModelMetric } from 'types/tricomponent.types';

/**
 * ¿Esta curva es la del modelo que el AICc respalda?
 *
 * - '2-Comp-CS' → la curva "2-Comp…" (la referencia LSQ que ganó).
 * - '3-Comp-CS' → la curva "3-Comp… MLE": el estimador cuyos parámetros
 *   alimentan la tabla de resultados (`_extract_results` prefiere el MLE).
 *   Marcar también la LSQ sería duplicar la estrella sobre el mismo modelo.
 *
 * El matching es por prefijo + 'MLE', no por nombre exacto: la etiqueta
 * lleva la reconstrucción real ("3-Comp+SENSE MLE", "2-Comp+RSS LSQ").
 */
export function esCurvaRecomendada(
  fitName: string,
  modeloRecomendado?: string | null,
): boolean {
  if (!modeloRecomendado) return false;
  if (modeloRecomendado === '2-Comp-CS') return fitName.startsWith('2-Comp');
  if (modeloRecomendado === '3-Comp-CS') {
    return fitName.startsWith('3-Comp') && (fitName.includes('MLE') || fitName.includes('MAP'));
  }
  return false;
}

/** Marca todas las curvas recomendadas de una lista (hoy 0 o 1). */
export function curvasRecomendadas(
  fits: FitCurve[],
  modeloRecomendado?: string | null,
): Set<string> {
  const out = new Set<string>();
  fits.forEach((f) => {
    if (esCurvaRecomendada(f.name, modeloRecomendado)) out.add(f.name);
  });
  return out;
}

/** Slot de card del tricomp al que corresponde un pool podado. */
const SUB_DEL_POOL: Record<string, string> = {
  BW: 'Short',
  PW: 'Long',
  BM: 'BM',
};

/**
 * ¿Esta métrica del tricomp es un pool que la poda por AICc eliminó?
 *
 * La fracción podada queda FIJADA en 0 por el core (fracción exactamente en
 * su límite), así que la card la trataría como "pool vacío" genérico. Este
 * helper permite decir la CAUSA: fue una decisión de parsimonia (ΔAICc ≤ 2),
 * no un pool que el ajuste dejó en nada por sí solo.
 */
export function esPoolPodado(
  metricName: string,
  poolPodado?: string[] | null,
): boolean {
  if (!poolPodado || poolPodado.length === 0) return false;
  if (!metricName.startsWith('3-Comp')) return false;
  return poolPodado.some((pool) => {
    const sub = SUB_DEL_POOL[pool];
    return sub != null && metricName.endsWith(`— ${sub}`);
  });
}

/** ¿Hay ALGÚN pool podado en este análisis? (para notas de panel/reporte) */
export function hayPoda(poolPodado?: string[] | null): boolean {
  return !!poolPodado && poolPodado.length > 0;
}

// Re-export menor para quien quiera iterar métricas con la marca.
export type { ModelMetric };
