/**
 * Elección de ecos y de escala del Índice de Porosidad dual-eco de mapas-t2:
 *   PI(x,y) = 100 · S(TE largo) / S(TE corto)   (señal cruda, por píxel)
 *
 * Sin React ni red: lo usan `PiMapPanel` / `PiMapsSection` y lo cubren las
 * pruebas (`tests/mapasT2PiConfig.test.ts`). Es el mismo contrato que
 * `PIEcoSelector` de analisis-t2:
 *
 * - Los TEs se eligen de la rejilla de ecos DEFINIDOS del recon, nunca se
 *   tipean. Defaults canónicos a 0,55 T: corto = primer eco (el UTE), largo =
 *   eco más cercano a 12 200 µs (en-fase agua-grasa). La última elección queda
 *   sticky por localStorage y se re-ancla a la rejilla si el protocolo cambia.
 * - La escala del mapa es la natural del índice, 0–100 %, la misma en todos
 *   los mapas; `auto` (p5–p95 del propio mapa) se pide expresamente.
 * - El PI se ve sin pulsar nada: al abrir, un mapa sin PI (o con el PI pintado
 *   en otra escala, o sin el zoom en la máscara) se genera solo; uno hecho con
 *   otros ecos se muestra como está y el botón ofrece recalcular con los
 *   elegidos.
 * - El encuadre de la imagen (zoom en la máscara o imagen completa) es la
 *   preferencia de vista de todo el módulo (`encuadreConfig.ts`); aquí sólo
 *   viaja con cada cálculo.
 */

import type { Encuadre, PiEscala, PiOverlayResponse } from 'types/mapasT2.types';

import { ENCUADRE_POR_DEFECTO, encuadreGuardado } from 'components/admin/mapas-t2/encuadreConfig';


const TE_CORTO_KEY = 'mapas-t2.pi.teCortoUs';
const TE_LARGO_KEY = 'mapas-t2.pi.teLargoUs';
const ESCALA_KEY = 'mapas-t2.pi.escala';

/** TE largo canónico a 0,55 T: primer en-fase agua-grasa (1/82 Hz ≈ 12,2 ms). */
export const TE_LARGO_CANONICO_US = 12200;

/** Escala por defecto del mapa: la natural del índice. */
export const ESCALA_PI_POR_DEFECTO: PiEscala = '0-100';

export interface PiTes {
  corto: number;
  largo: number;
}

/** Una elección completa de un cálculo: los dos ecos, la escala y el encuadre. */
export interface PiCalculo extends PiTes {
  escala: PiEscala;
  encuadre: Encuadre;
}

export function ecoMasCercano(tes: number[], objetivo: number): number {
  return tes.reduce((best, t) =>
    Math.abs(t - objetivo) < Math.abs(best - objetivo) ? t : best);
}

/** Defaults canónicos + sticky validado contra la rejilla disponible. */
export function cargarTes(tes: number[]): PiTes {
  const cortoCanonico = tes[0];
  const largoCanonico = ecoMasCercano(tes, TE_LARGO_CANONICO_US);
  let corto = cortoCanonico;
  let largo = largoCanonico;
  try {
    const c = Number(localStorage.getItem(TE_CORTO_KEY));
    const l = Number(localStorage.getItem(TE_LARGO_KEY));
    if (Number.isFinite(c) && c > 0) corto = ecoMasCercano(tes, c);
    if (Number.isFinite(l) && l > 0) largo = ecoMasCercano(tes, l);
  } catch { /* sin localStorage: quedan los canónicos */ }
  // Rejilla que cambió y dejó los dos ecos iguales o invertidos: el PI saldría
  // indefinido o negativo. Se vuelve a los canónicos.
  if (!(corto < largo)) {
    corto = cortoCanonico;
    largo = largoCanonico;
  }
  if (corto === largo) largo = tes[tes.length - 1];
  return { corto, largo };
}

export function guardarTes({ corto, largo }: PiTes) {
  try {
    localStorage.setItem(TE_CORTO_KEY, String(corto));
    localStorage.setItem(TE_LARGO_KEY, String(largo));
  } catch { /* best-effort */ }
}

/** La última escala elegida; cualquier otra cosa guardada cae a la natural. */
export function cargarEscala(): PiEscala {
  try {
    return localStorage.getItem(ESCALA_KEY) === 'auto' ? 'auto' : ESCALA_PI_POR_DEFECTO;
  } catch { /* sin localStorage */ }
  return ESCALA_PI_POR_DEFECTO;
}

export function guardarEscala(escala: PiEscala) {
  try {
    localStorage.setItem(ESCALA_KEY, escala);
  } catch { /* best-effort */ }
}

/** Los ecos con los que se calculó un PI; null si el guardado no los trae. */
export function tesDelPi(res: Pick<PiOverlayResponse, 'params'>): PiTes | null {
  const { te_corto_us: corto, te_largo_us: largo } = res.params;
  return corto != null && largo != null ? { corto, largo } : null;
}

/** Texto corto del rango con que se pintó un PI: sale en la etiqueta del mapa. */
export function etiquetaEscalaPi(res: Pick<PiOverlayResponse, 'params'>): string {
  const { escala, vmin_pi: vmin, vmax_pi: vmax } = res.params;
  if (escala === '0-100') return '0–100 %';
  // Sin `escala` registrado = PI anterior al dato: siempre se pintó p5–p95.
  if (escala !== 'manual') return 'escala automática (p5–p95)';
  if (vmin != null && vmax != null) {
    return `rango ${vmin.toLocaleString('es-CL', { maximumFractionDigits: 1 })}–${vmax.toLocaleString('es-CL', { maximumFractionDigits: 1 })} %`;
  }
  return 'escala automática (p5–p95)';
}

/** Encuadre con el que está pintado un PI guardado. Los anteriores al
 *  encuadre no lo registran: su imagen está completa. */
export function encuadreDelPi(res: Pick<PiOverlayResponse, 'params'>): Encuadre {
  return encuadreGuardado(res.params?.encuadre);
}

/**
 * Si al abrir un mapa su PI hay que generarlo antes de mostrarlo. Tres casos:
 * que todavía no tenga PI, que el que tiene esté pintado con otra escala que
 * la elegida (el color sigue la preferencia de vista; los valores no cambian),
 * o que esté sin el encuadre elegido (zoom en la máscara o imagen completa).
 *
 * Los Ecos NO cuentan: un PI hecho con otros ecos es una elección a propósito
 * y se muestra como está — el botón ofrece recalcular con los elegidos.
 */
export function hayQueGenerarPi(
  previo: PiOverlayResponse | null | undefined,
  escala: PiEscala,
  encuadre: Encuadre = ENCUADRE_POR_DEFECTO,
): boolean {
  if (!previo) return true;
  return (previo.params?.escala ?? 'auto') !== escala || encuadreDelPi(previo) !== encuadre;
}

/** Si el PI que se ve fue calculado con otros ecos que los elegidos. */
export function tesDistintosALosElegidos(
  res: Pick<PiOverlayResponse, 'params'>,
  tes: PiTes,
): boolean {
  const t = tesDelPi(res);
  return t == null || t.corto !== tes.corto || t.largo !== tes.largo;
}

/**
 * Qué mapas se generan al abrir la página y con qué ecos. Entra todo mapa sin
 * PI o con el PI pintado en otra escala; de un PI ya hecho se conservan SUS
 * ecos (sólo cambia el color) y de uno nuevo salen los elegidos (`ini`). Sale
 * un grupo por elección distinta, para lanzar un cálculo por grupo.
 */
export function planDeApertura(
  mapas: Array<{ id: string; previo: PiOverlayResponse | null }>,
  ini: PiTes,
  escala: PiEscala,
  encuadre: Encuadre = ENCUADRE_POR_DEFECTO,
): Array<{ sel: PiCalculo; ids: string[] }> {
  return agruparCalculos(
    mapas
      .filter((m) => hayQueGenerarPi(m.previo, escala, encuadre))
      .map((m) => ({ id: m.id, tes: (m.previo && tesDelPi(m.previo)) || ini })),
    escala,
    encuadre,
  );
}

/** Un cálculo por cada combinación distinta de ecos (misma escala y mismo
 *  encuadre en todos). */
export function agruparCalculos(
  entradas: Array<{ id: string; tes: PiTes }>,
  escala: PiEscala,
  encuadre: Encuadre = ENCUADRE_POR_DEFECTO,
): Array<{ sel: PiCalculo; ids: string[] }> {
  const grupos = new Map<string, { sel: PiCalculo; ids: string[] }>();
  for (const { id, tes } of entradas) {
    const clave = `${tes.corto}|${tes.largo}`;
    if (!grupos.has(clave)) grupos.set(clave, { sel: { ...tes, escala, encuadre }, ids: [] });
    grupos.get(clave)!.ids.push(id);
  }
  return [...grupos.values()];
}

export function fmtTe(us: number): string {
  return us >= 1000
    ? `${(us / 1000).toLocaleString('es-CL', { minimumFractionDigits: 3 })} ms`
    : `${us} µs`;
}
