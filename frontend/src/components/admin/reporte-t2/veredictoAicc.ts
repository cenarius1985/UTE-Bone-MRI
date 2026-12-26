/**
 * Lo que dice el criterio de información (AICc) sobre un análisis, en palabras.
 *
 * POR QUÉ
 * -------
 * El R² del tricomponente siempre será ≥ que el del bi-componente porque tiene
 * parámetros libres de más; por eso el modelo se elige por AICc, que penaliza
 * esa libertad. El reporte mostraba «Modelo recomendado: 2-Comp-CS · ΔAICc =
 * 5.11» y ahí paraba: 5,11 ¿es mucho o poco? Sin la escala, el número no
 * decidió nada.
 *
 * La escala es la del núcleo (`comparar_modelos_ic`):
 *
 *     |ΔAICc| <  2    los modelos no se distinguen; gana el más simple
 *     |ΔAICc| <  7    evidencia moderada
 *     |ΔAICc| ≥  7    evidencia fuerte
 *
 * El texto del veredicto sólo se guarda desde 2026-11: de los 4 501 análisis
 * de la base (2026-12-10), 4 127 traen modelo recomendado y ΔAICc pero NO el
 * texto. Para esos se deduce con las mismas reglas con las que el núcleo lo
 * escribe. Es la misma deducción del informe PDF (`_veredicto_aicc`).
 *
 * `delta_aicc` = AICc(tricomponente) − AICc(bi-componente): positivo, a favor
 * del bi-componente; negativo, a favor del tricomponente.
 */

import type { T2StarResults } from 'types/tricomponent.types';

export type NivelEvidencia = 'indistinguibles' | 'moderada' | 'fuerte';

/** Umbrales del núcleo: por debajo no se distinguen; desde el segundo, fuerte. */
export const UMBRAL_INDISTINGUIBLES = 2;
export const UMBRAL_EVIDENCIA_FUERTE = 7;

const finito = (v: number | null | undefined): number | null =>
  typeof v === 'number' && isFinite(v) ? v : null;

/** Cuánta evidencia hay detrás de una diferencia de AICc; null sin dato. */
export function nivelEvidencia(delta: number | null | undefined): NivelEvidencia | null {
  const d = finito(delta);
  if (d === null) return null;
  const abs = Math.abs(d);
  if (abs < UMBRAL_INDISTINGUIBLES) return 'indistinguibles';
  if (abs < UMBRAL_EVIDENCIA_FUERTE) return 'moderada';
  return 'fuerte';
}

/**
 * El nivel que dice un texto de veredicto guardado; null si no lo dice.
 *
 * Se lee del texto antes que del ΔAICc guardado porque el texto escribe el
 * ΔAICc con UN decimal: un 6,96 sale «dAICc=7.0» y la regla del núcleo lo
 * cuenta como moderado. El texto es lo que el núcleo decidió.
 */
export function nivelDelTexto(texto: string): NivelEvidencia | null {
  if (/indistinguibles|no se distinguen/i.test(texto)) return 'indistinguibles';
  if (/moderada/i.test(texto)) return 'moderada';
  if (/fuerte/i.test(texto)) return 'fuerte';
  return null;
}

/** Cómo se nombra el modelo en el reporte; null si no es uno de los dos. */
export function nombreModelo(recomendado?: string | null): 'bi-componente' | 'tricomponente' | null {
  const r = (recomendado ?? '').trim();
  if (r.startsWith('2-Comp')) return 'bi-componente';
  if (r.startsWith('3-Comp')) return 'tricomponente';
  return null;
}

/** ΔAICc con dos decimales y signo: «+5.11», «−0.42». */
export function fmtDeltaAicc(delta: number | null | undefined): string {
  const d = finito(delta);
  if (d === null) return '—';
  return `${d < 0 ? '−' : '+'}${Math.abs(d).toFixed(2)}`;
}

/**
 * La evidencia en una frase corta, para leer junto al modelo recomendado.
 * '' si no hay con qué saberla.
 *
 * En el empate la parsimonia sólo explica la recomendación cuando lo que se
 * recomienda es el modelo simple.
 */
export function fraseEvidencia(nivel: NivelEvidencia | null, recomendado?: string | null): string {
  const nombre = nombreModelo(recomendado) ?? 'modelo recomendado';
  if (nivel === 'indistinguibles') {
    const parsimonia = nombre === 'bi-componente' ? ': por parsimonia se recomienda el bi-componente' : '';
    return `los modelos no se distinguen (ΔAICc < ${UMBRAL_INDISTINGUIBLES})${parsimonia}`;
  }
  if (nivel === 'moderada') return `evidencia moderada a favor del ${nombre}`;
  if (nivel === 'fuerte') return `evidencia fuerte a favor del ${nombre}`;
  return '';
}

type ResultadosAicc = Pick<T2StarResults, 'veredicto_modelos' | 'delta_aicc' | 'modelo_recomendado'>;

export interface Veredicto {
  /** El texto del veredicto: el que guardó el análisis o, si no lo hay, el deducido. */
  texto: string;
  nivel: NivelEvidencia | null;
  /** true si el texto se dedujo (el análisis no guardó ninguno). */
  deducido: boolean;
  /** Frase corta de la evidencia; '' si no hay con qué saberla. */
  frase: string;
}

/**
 * El veredicto de un análisis: el texto guardado si lo hay; si no, el que se
 * deduce de ΔAICc y del modelo recomendado. null si el análisis no guardó con
 * qué decidir (ni texto, ni modelo recomendado con su ΔAICc).
 */
export function veredictoAicc(r: ResultadosAicc): Veredicto | null {
  const guardado = (r.veredicto_modelos ?? '').trim();
  const delta = finito(r.delta_aicc);
  const rec = (r.modelo_recomendado ?? '').trim();
  const nombre = nombreModelo(rec);
  if (guardado) {
    const nivel = nivelDelTexto(guardado) ?? nivelEvidencia(delta);
    return { texto: `${guardado.replace(/[.\s]+$/, '')}.`, nivel, deducido: false, frase: fraseEvidencia(nivel, rec) };
  }
  if (!rec || !nombre || delta === null) return null;
  const nivel = nivelEvidencia(delta);
  const deltaTxt = fmtDeltaAicc(delta);
  const evidencia = nivel === 'moderada' ? 'evidencia moderada' : nivel === 'fuerte' ? 'evidencia fuerte' : null;
  let texto: string;
  if (nombre === 'bi-componente') {
    texto = delta < 0
      // Con ΔAICc negativo el tricomponente ajusta un poco mejor, pero menos de
      // 2 unidades: no se distinguen y gana el más simple.
      ? `Con ΔAICc = ${deltaTxt} a favor del tricomponente los modelos no se distinguen `
        + `(diferencia menor que ${UMBRAL_INDISTINGUIBLES}): gana el más simple, el bi-componente.`
      : nivel === 'indistinguibles'
        ? `Modelos indistinguibles (ΔAICc menor que ${UMBRAL_INDISTINGUIBLES}): por parsimonia se recomienda el bi-componente.`
        : `El criterio de información recomienda el bi-componente (ΔAICc = ${deltaTxt} a su favor): ${evidencia}.`;
  } else {
    texto = delta > 0
      ? `El criterio de información recomienda el tricomponente; con ΔAICc = ${deltaTxt} a favor del bi-componente `
        + `los modelos no se distinguen (diferencia menor que ${UMBRAL_INDISTINGUIBLES}).`
      // La evidencia sólo si la hay: un documento inconsistente (tricomponente
      // recomendado por menos de 2) no deja un «null» donde iría.
      : `El criterio de información recomienda el tricomponente (ΔAICc = ${deltaTxt} a su favor)${evidencia ? `: ${evidencia}` : ''}.`;
  }
  return { texto, nivel, deducido: true, frase: fraseEvidencia(nivel, rec) };
}
