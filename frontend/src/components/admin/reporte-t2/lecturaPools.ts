/**
 * Lectura de los pools de un análisis para el reporte: qué significa cada
 * número (podado, vacío, congelado, en el límite, sin restricción) y de dónde
 * salió el T2* de médula.
 *
 * POR QUÉ
 * -------
 * `T2* de médula = 21,912 ms` quiere decir cosas distintas según cómo salió:
 * es la medida del bi-componente de la ROI de médula cuando el ajuste la
 * congeló en esa ancla, un valor declarado a mano cuando el ancla es fija, o
 * un número sin respaldo cuando el pool no tiene señal. El valor solo no lo
 * dice, y la vista leía «ajustado libre» en un T2* que no se había ajustado.
 *
 * Es la misma lectura que hace el informe PDF del servidor (`_lectura_de_pool`,
 * `_filas_ancla`), para que la web y el PDF digan lo mismo del mismo documento.
 *
 * CÓMO SE SABE SI EL T2* DE MÉDULA QUEDÓ CONGELADO
 * -------------------------------------------------
 * Por tres fuentes, porque ninguna alcanza sola:
 *   1. `t2_bm_congelado` del documento — sólo se guarda desde 2026-11;
 *   2. `origen_t2_bm === 'fijo'` — el ancla declarada siempre se congela;
 *   3. `t2_congelado` de la métrica de médula del gráfico — la traen todos los
 *      análisis con gráfico guardado.
 * `origen_t2_bm` NO sirve para lo demás: en el modo híbrido (bandas libres más
 * ancla) dice `libre` aunque el T2* de médula esté fijo. Medido en la base del
 * 2026-12-10: 615 análisis congelados según la métrica frente a 371 con la
 * marca del documento — 248 que sólo se ven por la tercera fuente.
 */

import { metricaDelValor, POOL_VACIO_PCT } from 'components/admin/tricomponent/metricasExport';
import {
  fraccionesSinDeterminar,
  parsearTopes,
  POOL_TXT,
  poolDeParam,
  poolsDelTope,
  textoTope,
  type PoolTricomp,
  type TopeInfo,
} from 'components/admin/tricomponent/topes';
import type { ModelMetric, T2StarResults } from 'types/tricomponent.types';

export { POOL_TXT, textoTope };
export type { PoolTricomp };

const finito = (v: number | null | undefined): number | null =>
  typeof v === 'number' && isFinite(v) ? v : null;

/**
 * Las marcas de límite que dejan sin señal o en el borde a ESTE pool. Recorre
 * la lista completa: un parámetro puede venir en los dos bordes.
 */
export function topesDelPool(pool: PoolTricomp, topes?: string[] | null): TopeInfo[] {
  return parsearTopes(topes).filter((t) => poolsDelTope(t).includes(pool));
}

/** Una marca de límite del pool, con su texto corto («T2_bw en el mínimo (1500 µs)»). */
export interface LimiteDelPool {
  info: TopeInfo;
  texto: string;
}

export interface LecturaPool {
  /** Marcas en orden de precedencia; vacío si el pool no tiene nada que decir. */
  marcas: string[];
  /** Las marcas unidas por « · »; '' si no hay ninguna. */
  texto: string;
  /**
   * Las marcas de límite del pool, una por una —las que `marcas` une en
   * «en el límite: …»—. Para pegar al valor las suyas propias y dejar el resto
   * en la lectura, sin repetirlas.
   */
  limites: LimiteDelPool[];
}

/**
 * Qué se puede leer de un pool. El orden es el del PDF:
 *   podado → vacío → congelado → en el límite → sin determinar → ±1σ > T2*.
 * «Podado» y «vacío» no van juntos: la poda es una decisión (ΔAICc ≤ 2) y
 * reemplaza al «vacío» que habría dicho el porcentaje solo.
 *
 * «Sin determinar»: la fracción del pool tocó los dos bordes en el análisis
 * (`fraccionesSinDeterminar`). Sus dos marcas se leen como una sola, porque
 * por separado dicen cosas opuestas.
 */
export function lecturaDePool(e: {
  pool: PoolTricomp;
  /** Fracción publicada del pool, en % del total de la señal. */
  fraccionPct?: number | null;
  podados?: string[] | null;
  /** true si el T2* del pool no se ajustó (ancla congelada). */
  congelado?: boolean | null;
  topes?: string[] | null;
  t2Us?: number | null;
  stdUs?: number | null;
}): LecturaPool {
  const marcas: string[] = [];
  const frac = finito(e.fraccionPct);
  if (e.podados?.includes(e.pool)) {
    marcas.push('podado: la fracción quedó fijada en 0 por parsimonia');
  } else if (frac !== null && frac < POOL_VACIO_PCT) {
    marcas.push(`vacío: menos de ${POOL_VACIO_PCT} % de la señal; su T2* no es medible`);
  }
  if (e.congelado) marcas.push('congelado: fijado en el ancla, sin ajuste');
  const sinDeterminar = fraccionesSinDeterminar(e.topes);
  const propia = sinDeterminar.find((param) => poolDeParam(param) === e.pool) ?? null;
  const limites = topesDelPool(e.pool, e.topes)
    .filter((t) => t.param !== propia)
    .map((info) => ({ info, texto: textoTope(info) }));
  if (limites.length > 0) marcas.push(`en el límite: ${limites.map((l) => l.texto).join(', ')}`);
  if (propia) marcas.push(`sin determinar: ${propia} en los dos bordes (0 y 1) — los dos ajustes no coinciden`);
  const t2 = finito(e.t2Us);
  const std = finito(e.stdUs);
  if (std !== null && t2 !== null && t2 > 0 && std > t2) {
    marcas.push('±1σ > T2*: el ajuste no lo restringe');
  }
  return { marcas, texto: marcas.join(' · '), limites };
}

type ResultadosDeMedula = Pick<
  T2StarResults,
  'origen_t2_bm' | 't2_bm_congelado' | 't2_bm_us' | 't2_bm_ancla_us' | 'modelo_prior_medula'
  | 't2_medula_medido_us' | 'priors_usados'
>;

/** ¿El T2* de médula quedó fijo en un ancla, sin ajustarse? */
export function t2BmCongelado(results: ResultadosDeMedula, metrics?: ModelMetric[] | null): boolean {
  if (results.origen_t2_bm === 'fijo' || results.t2_bm_congelado === true) return true;
  return metricaDelValor(metrics ?? null, 'BM', results.t2_bm_us)?.t2_congelado === true;
}

export interface LecturaMedula {
  congelado: boolean;
  /** De dónde salió el T2* de médula, en palabras. */
  origen: string;
  /** El ancla en µs si el ajuste la dejó escrita (declarada o medida). */
  anclaUs: number | null;
  /**
   * Con el T2* congelado: true si el ancla se midió, false si se declaró;
   * null si no está congelado o el documento no dice de dónde salió.
   */
  medida: boolean | null;
}

/**
 * De dónde salió el T2* de médula. El origen se lee de los priors (el que se
 * pidió) antes que del documento, que en el modo híbrido anota `libre`.
 */
export function lecturaMedula(results: ResultadosDeMedula, metrics?: ModelMetric[] | null): LecturaMedula {
  const congelado = t2BmCongelado(results, metrics);
  const pedido = results.priors_usados?.origen_t2_bm;
  // Lo que se pidió manda sobre lo que anota el documento: con el ancla
  // declarada en bandas libres el documento también dice «libre».
  const origen = [pedido, results.origen_t2_bm].find(
    (o): o is 'roi_medula' | 'libre' | 'fijo' => o === 'roi_medula' || o === 'libre' || o === 'fijo',
  ) ?? null;
  // Con el ancla declarada el ajuste no mide la ROI de médula (el núcleo lo
  // salta), así que una medida guardada no sería el ancla: declarada manda.
  const declarada = origen === 'fijo';
  const medida = !declarada && (origen === 'roi_medula'
    || results.modelo_prior_medula != null
    || results.t2_medula_medido_us != null);
  const ventana = finito(results.priors_usados?.ventana_prior_relativa as number | null | undefined);
  const conVentana = ventana !== null ? ` (ventana ± ${Math.round(ventana * 100)} %)` : '';

  let texto: string;
  if (congelado && medida) {
    texto = 'congelado en el ancla medida en la ROI de médula del propio sujeto — no se ajustó';
  } else if (congelado && declarada) {
    texto = 'congelado en el ancla fija declarada antes de ajustar — no se ajustó';
  } else if (congelado) {
    // Congelado sin origen registrado: no se le atribuye a nadie.
    texto = 'congelado en el ancla — no se ajustó';
  } else if (origen === 'roi_medula') {
    texto = `ajustado alrededor del valor medido en la ROI de médula del propio sujeto${conVentana}`;
  } else if (origen === 'libre') {
    texto = 'ajustado libre, sin ancla';
  } else {
    texto = 'sin origen registrado';
  }
  return {
    congelado, origen: texto, anclaUs: finito(results.t2_bm_ancla_us),
    medida: congelado ? (medida ? true : declarada ? false : null) : null,
  };
}

/**
 * La nota de la tarjeta BM cuando el pool está vacío y su T2* quedó congelado:
 * dice de dónde salió el ancla. La tarjeta decía siempre «bi-comp de la ROI de
 * médula», pero 404 análisis de la base (8,8 %, 2026-12-10) usaron un ancla
 * DECLARADA antes de ajustar, que nadie midió. '' si el T2* no está congelado
 * o no hay results: el gráfico vuelve entonces a su texto de siempre.
 */
export function notaBmCongelado(results: ResultadosDeMedula | null | undefined, metrics?: ModelMetric[] | null): string {
  if (!results) return '';
  const { congelado, medida } = lecturaMedula(results, metrics);
  if (!congelado) return '';
  const cierre = ' — sin señal en esta ROI (fracción < 0,5 %).';
  if (medida) return `Congelado en el ancla (bi-comp de la ROI de médula)${cierre}`;
  if (medida === false) return `Congelado en el ancla fija declarada antes de ajustar${cierre}`;
  return `Congelado en el ancla${cierre}`;
}

export type FilaClaveValor = [string, string];

/**
 * Las filas del ancla de médula, como en el PDF: el origen, el valor del ancla
 * y —si el ancla se midió en la ROI del sujeto— cómo salió esa medida.
 */
export function filasAncla(results: T2StarResults, metrics?: ModelMetric[] | null): FilaClaveValor[] {
  const lectura = lecturaMedula(results, metrics);
  const filas: FilaClaveValor[] = [['Origen del T2* de médula', lectura.origen]];
  const ancla = lectura.anclaUs ?? finito(results.priors_usados?.t2_bm_fijo_us as number | null | undefined);
  if (lectura.congelado && ancla !== null) {
    filas.push(['Ancla de T2* de médula', `${(ancla / 1000).toFixed(2)} ms — congelada: no se ajustó (5 parámetros libres)`]);
  }
  if (results.modelo_prior_medula) {
    const modelo = results.modelo_prior_medula === 'bi-comp'
      ? 'bi-componente: agua de médula + grasa con desplazamiento químico'
      : 'mono-exponencial (ancla legada: absorbe la oscilación de la grasa como decaimiento)';
    filas.push(
      ['Ancla medida — modelo', modelo],
      ['Ancla medida — T2* de médula (pool lento), antes del recorte fisiológico', fmtMs(results.t2_medula_medido_us)],
      ['Ancla medida — R² del ajuste de la ROI de médula', fmt4(results.r2_prior_medula)],
    );
    const agua = finito(results.t2_w_medula_us);
    if (agua !== null) filas.push(['Ancla medida — T2* del agua de médula (pool rápido)', fmtMs(agua)]);
    const grasa = finito(results.fraccion_grasa_medula);
    // Viaja en % (S_bm/(S_w+S_bm)·100), como las fracciones del tricomponente.
    if (grasa !== null) {
      filas.push(['Ancla medida — fracción de la señal lenta en la ROI', `${grasa.toFixed(1)} %`]);
    }
    if (results.aviso_prior_medula) filas.push(['Ancla medida — aviso', `⚠ ${results.aviso_prior_medula}`]);
  }
  return filas;
}

const fmtMs = (us: number | null | undefined): string =>
  us == null || !isFinite(us) ? '—' : `${(us / 1000).toFixed(2)} ms`;
const fmt4 = (v: number | null | undefined): string =>
  v == null || !isFinite(v) ? '—' : v.toFixed(4);
