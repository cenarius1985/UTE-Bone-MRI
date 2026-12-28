/**
 * Las filas de las tablas del reporte web de un análisis T2*.
 *
 * POR QUÉ UN MÓDULO DE FUNCIONES PURAS
 * ------------------------------------
 * Lo que imprime la página (`ReportResults`) es lo que hay que poder comprobar
 * con un análisis en mano: qué se lee de cada pool, qué dice el veredicto, qué
 * priors actuaron y cuáles no. Aquí no hay React —sólo documentos → filas—, y
 * los tests (`tests/reporteT2Filas.test.ts`) los pasean por análisis reales de
 * la base (2026-12-10), uno por modo de médula.
 *
 * Cada lectura sale de su módulo (lecturaPools, veredictoAicc, priorsFormat,
 * topes): es la misma que hace el informe PDF del servidor, para que la web y
 * el PDF digan lo mismo del mismo documento.
 */

import { fmtSenal } from 'components/admin/tricomponent/formatSenal';
import {
  ajusteDelValor,
  calcPorosidad,
  fracAguaSobreTotal,
  POOL_VACIO_PCT,
  piClasicoDesdeSenal,
  porosidadPorGrupo,
  sigmaPoolPreferido,
} from 'components/admin/tricomponent/metricasExport';
import { priorsPorEstado, type PriorsContexto } from 'components/admin/tricomponent/priorsFormat';
import { cargarPIConfig } from 'components/admin/tricomponent/PIEcoSelector';
import { lecturasDeTopes, poolDeParam, type TopeInfo } from 'components/admin/tricomponent/topes';
import {
  filasAncla,
  lecturaDePool,
  t2BmCongelado,
  type FilaClaveValor,
  type PoolTricomp,
} from 'components/admin/reporte-t2/lecturaPools';
import { fmtDeltaAicc, nombreModelo, veredictoAicc } from 'components/admin/reporte-t2/veredictoAicc';
import type { AnalysisHistoryItem, ModelMetric, T2StarResults } from 'types/tricomponent.types';

export const DASH = '—';

/**
 * Una fila de las tablas del reporte.
 *
 * `notas` lleva lo que acompaña al valor (podado, en el límite, congelado…) en
 * líneas propias debajo: el número queda legible y su lectura, al lado.
 */
export interface FilaReporte {
  etiqueta: string;
  valor: string;
  notas: string[];
  /** Ruta interna a la que lleva el valor, si tiene adónde ir. */
  enlace?: string;
}

export function filasDePares(pares: FilaClaveValor[]): FilaReporte[] {
  return pares.map(([etiqueta, valor]) => ({ etiqueta, valor, notas: [] }));
}

// ── Formato ──────────────────────────────────────────────────────────────────

const finito = (v: number | null | undefined): number | null =>
  typeof v === 'number' && isFinite(v) ? v : null;

export function fmtMs(us: number | null | undefined, dec = 3): string {
  const v = finito(us);
  return v === null ? DASH : `${(v / 1000).toFixed(dec)} ms`;
}

/**
 * Un porcentaje tal como viaja en el documento. Las fracciones del ajuste
 * (BW, PW, BM) y la de grasa de la ROI de médula vienen en % (0–100); la
 * heurística que había aquí (`v <= 1 ? v*100 : v`) convertía un 0,8 % real en
 * 80 %.
 */
export function fmtPct(v: number | null | undefined, dec = 1): string {
  const x = finito(v);
  return x === null ? DASH : `${x.toFixed(dec)} %`;
}

export function fmtNum(v: number | null | undefined, dec = 4): string {
  const x = finito(v);
  return x === null ? DASH : x.toFixed(dec);
}

/**
 * Un T2* con su ± 1σ, igual que las tarjetas del gráfico («13.246 ± 0.911 ms»).
 * Sin σ guardada, el valor solo: nunca la σ de OTRO ajuste pegada a este valor.
 */
export function fmtMsSigma(us: number | null | undefined, std: number | null | undefined): string {
  const v = finito(us);
  const s = finito(std);
  if (v === null) return DASH;
  return s === null ? fmtMs(v) : `${(v / 1000).toFixed(3)} ± ${(s / 1000).toFixed(3)} ms`;
}

/** Un TE de la rejilla: en ms a partir de 1 ms, si no en µs. */
export function fmtTe(us: number | null | undefined): string {
  const v = finito(us);
  if (v === null) return DASH;
  return v >= 1000 ? `${(v / 1000).toFixed(2).replace(/\.?0+$/, '')} ms` : `${v} µs`;
}

// Lo adimensional (SNR en dB): un decimal. Las magnitudes de SEÑAL usan
// fmtSenal, que no asume la escala: ver formatSenal.ts.
export function fmt1(v: number | null | undefined): string {
  const x = finito(v);
  return x === null ? DASH : x.toFixed(1);
}

export function capitalizar(texto: string): string {
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

export function tejidoLabel(t?: string | null): string {
  const map: Record<string, string> = {
    cortical: 'Cortical', medula: 'Médula', tejido: 'Tejido', grasa: 'Grasa',
  };
  return t ? (map[t] ?? t) : DASH;
}

/** Hora HH:MM:SS desde carpeta "HHMMSS_<id>". */
export function horaDeCarpeta(folder?: string | null): string {
  const seis = (folder ?? '').slice(0, 6);
  if (!/^\d{6}$/.test(seis)) return DASH;
  return `${seis.slice(0, 2)}:${seis.slice(2, 4)}:${seis.slice(4, 6)}`;
}

/** El modelo con su nombre: «3-Comp-CS (tricomponente)». */
export function nombreModeloLargo(modelo?: string | null): string {
  const m = (modelo ?? '').trim();
  if (!m) return DASH;
  const nombre = nombreModelo(m);
  return nombre ? `${m} (${nombre})` : m === 'Mono' ? 'Mono-exponencial' : m;
}

/** Minúscula inicial cuando la segunda letra es minúscula (protege «T2*», «Δf»). */
function enMinuscula(texto: string): string {
  const segunda = texto.charAt(1);
  if (!/^[A-Z]$/.test(texto.charAt(0)) || !(/^[a-z]$/.test(segunda) || segunda === ' ')) return texto;
  return texto.charAt(0).toLowerCase() + texto.slice(1);
}

// ── Identificación ───────────────────────────────────────────────────────────

type CamposDeSeleccion = Pick<
  AnalysisHistoryItem,
  'modo_tejido' | 'seleccion_percentil' | 'seleccion_umbral_t2_us' | 'seleccion_n_pixeles' | 'seleccion_origen'
>;

/**
 * Cómo se eligió el tejido, con lo que lo define. Los tres modos de la base
 * (2026-12-10): círculo (2 736), polígono libre (1 210) y píxeles por
 * decaimiento rápido (555: 536 del mapa T2 y 19 de las líneas de segmentación).
 */
export function textoSeleccionDelTejido(m: CamposDeSeleccion): string | null {
  const modo = m.modo_tejido ?? null;
  let texto: string | null = null;
  if (modo === 'circulo') {
    texto = 'círculo';
  } else if (modo === 'libre') {
    texto = 'polígono libre';
  } else if (modo === 'pixeles') {
    texto = m.seleccion_origen === 'lineas_segmentacion'
      ? 'píxeles de las líneas de segmentación'
      : m.seleccion_origen === 'capas_t2' ? 'capa cortical' : m.seleccion_origen === 'franjas_t2' ? 'franja continua'
      : m.seleccion_origen === 'reloj_t2' ? 'sector del reloj cortical'
      : 'píxeles con decaimiento rápido';
    const partes: string[] = [];
    if (m.seleccion_percentil != null) partes.push(`percentil ${m.seleccion_percentil}`);
    if (m.seleccion_n_pixeles != null) partes.push(`${m.seleccion_n_pixeles} píxeles`);
    const umbral = finito(m.seleccion_umbral_t2_us);
    if (umbral !== null) partes.push(`T2 ≤ ${umbral.toFixed(0)} µs`);
    if (partes.length > 0) texto += ` · ${partes.join(' · ')}`;
  } else if (modo) {
    texto = modo;
  }
  return texto;
}

/** La ROI del tejido: su nombre (o «ROI n») y cómo se eligió. */
export function textoRoiDelTejido(m: AnalysisHistoryItem): string | null {
  const etiqueta = m.etiqueta_roi?.trim() || null;
  const nombre = etiqueta ?? (m.roi_indice != null ? `ROI ${m.roi_indice + 1}` : null);
  const forma = textoSeleccionDelTejido(m);
  if (nombre && forma) return `${nombre} · ${forma}`;
  return nombre ?? forma;
}

/**
 * Lo que se dice con la vista previa de un recálculo: la imagen que se muestra
 * no es suya. Un recálculo se re-ajusta con las series ya extraídas y no
 * guarda vista previa propia; se le sirve la de su análisis original —son las
 * mismas ROIs—, como en el PDF. null en un análisis original. No nombra el id:
 * es el de la fila «Recálculo de» de más arriba, y en una cadena de dos saltos
 * el dueño de la imagen es el original del final.
 */
export function textoVistaPreviaDelOrigen(meta: AnalysisHistoryItem | null): string | null {
  const recalculo = meta?.recalculo_de?.trim() || null;
  if (!recalculo) return null;
  return 'Vista previa del análisis original: un recálculo se re-ajusta con las series ya extraídas y no guarda una propia — son las mismas ROIs.';
}

const ORIGEN_SITIO: Record<string, string> = {
  analisis: 'declarado en el análisis',
  registro: 'del registro del sujeto',
};

/**
 * Qué análisis es y sobre qué se ajustó: original o recálculo (y de cuál), su
 * lote, el sitio anatómico que le vale a ESTE análisis, la ROI del tejido y su
 * reconstrucción.
 *
 * El sitio es el efectivo del análisis (análisis > registro): la tabla «Datos
 * del sujeto» de arriba trae el de la ficha, que es declarativo.
 */
export function filasDeIdentificacion(meta: AnalysisHistoryItem | null): FilaReporte[] {
  if (!meta) return [];
  const filas: FilaReporte[] = [];
  const recalculo = meta.recalculo_de?.trim() || null;
  filas.push({ etiqueta: 'Tipo de análisis', valor: recalculo ? 'Recálculo' : 'Análisis original', notas: [] });
  if (recalculo) {
    filas.push({
      etiqueta: 'Recálculo de',
      valor: recalculo,
      notas: [],
      enlace: `/admin/reporte-t2/${recalculo}`,
    });
  }
  const lote = meta.batch_id?.trim() || null;
  if (lote) {
    const singular = recalculo ? 'recálculo' : 'análisis';
    const plural = recalculo ? 'recálculos' : 'análisis';
    const total = finito(meta.batch_total);
    const cuanto = total === null
      ? 'en lote'
      : total === 1
        ? `1 ${singular} en lote`
        : `${total.toFixed(0)} ${plural} lanzados juntos`;
    filas.push({ etiqueta: 'Lote de lanzamiento', valor: `${cuanto} · ${lote}`, notas: [] });
  }
  const sitio = meta.sitio_anatomico?.trim() || null;
  const origen = ORIGEN_SITIO[meta.sitio_anatomico_origen ?? ''] ?? '';
  filas.push({
    etiqueta: 'Sitio anatómico del análisis',
    valor: sitio
      ? `${capitalizar(sitio)}${origen ? ` (${origen})` : ''}`
      : 'no declarado en el análisis',
    notas: [],
  });
  const roi = textoRoiDelTejido(meta);
  if (roi) filas.push({ etiqueta: 'ROI del tejido', valor: roi, notas: [] });
  filas.push(
    { etiqueta: 'Carpeta recon.', valor: meta.carpeta_reconstruccion || DASH, notas: [] },
    {
      etiqueta: 'Fecha / hora recon.',
      valor: `${meta.fecha_reconstruccion || DASH} · ${horaDeCarpeta(meta.carpeta_reconstruccion)}`,
      notas: [],
    },
    { etiqueta: 'Algoritmo', valor: meta.algoritmo ? meta.algoritmo.toUpperCase() : DASH, notas: [] },
    { etiqueta: 'Imágenes alineadas', valor: meta.usar_alineadas ? 'Sí' : 'No', notas: [] },
    { etiqueta: 'Tipo de tejido', valor: tejidoLabel(meta.tipo_tejido), notas: [] },
  );
  return filas;
}

// ── El ajuste ────────────────────────────────────────────────────────────────

/**
 * El ajuste cuyo T2* publicó el análisis, reconocido por el valor y no por una
 * preferencia a ciegas (ver `ajusteDelValor`). null si el gráfico no guardó
 * ningún ajuste que haya dado estos valores.
 */
export function ajustePublicado(
  results: T2StarResults,
  metrics: ModelMetric[] | null,
): 'MLE' | 'LSQ' | null {
  return ajusteDelValor(metrics, 'Short', results.t2_bw_us)
    ?? ajusteDelValor(metrics, 'Long', results.t2_pw_us)
    ?? ajusteDelValor(metrics, 'BM', results.t2_bm_us);
}

/**
 * Lo que dice el documento sobre el ajuste: modelo, fiabilidad (diciendo qué
 * parámetro quedó en el límite y qué significa), veredicto del criterio de
 * información y poda.
 */
export function filasDelAjuste(
  results: T2StarResults | null,
  meta: AnalysisHistoryItem | null,
  metrics?: ModelMetric[] | null,
): FilaReporte[] {
  if (!results) return [];
  const filas: FilaReporte[] = [];
  const topes = results.params_en_tope ?? [];
  const lecturaTopes = [...lecturasDeTopes(topes, results.pool_podado), ...(results.motivos_fiabilidad ?? [])];
  const n = topes.length;

  filas.push({
    etiqueta: 'Modelo principal',
    valor: nombreModeloLargo(results.modelo_principal || meta?.modelo_principal),
    notas: [],
  });
  const ajuste = ajustePublicado(results, metrics ?? null);
  if (ajuste) {
    filas.push({
      etiqueta: 'Ajuste publicado por',
      valor: ajuste === 'MLE' ? 'máxima verosimilitud (MLE)' : 'mínimos cuadrados (LSQ)',
      notas: [],
    });
  }
  // 'Convergencia' sólo dice que el optimizador terminó. La fiabilidad —que
  // ningún parámetro haya quedado pegado a un límite— es un dato distinto y
  // es el que decide si los números de abajo significan algo.
  filas.push({
    etiqueta: 'Convergencia',
    valor: results.converged ? '✓ Convergió' : '⚠ No convergió',
    notas: [],
  });
  const enElLimite = `${n} ${n === 1 ? 'parámetro' : 'parámetros'} en el límite`;
  if (results.fiable === false) {
    filas.push({
      etiqueta: 'Fiabilidad del ajuste',
      valor: n > 0 ? `⚠ NO FIABLE — ${enElLimite}` : '⚠ NO FIABLE',
      // 20 análisis de la base están marcados no fiables sin guardar la causa.
      notas: lecturaTopes.length > 0 ? lecturaTopes : ['Marcado como no fiable; el análisis no guardó la causa.'],
    });
  } else if (results.fiable === true) {
    filas.push({ etiqueta: 'Fiabilidad del ajuste', valor: '✓ Ningún parámetro en el límite', notas: lecturaTopes });
  } else if (n > 0) {
    filas.push({
      etiqueta: 'Fiabilidad del ajuste',
      valor: `⚠ ${enElLimite} — el análisis no guardó la marca de fiabilidad`,
      notas: lecturaTopes,
    });
  } else {
    filas.push({ etiqueta: 'Fiabilidad del ajuste', valor: DASH, notas: [] });
  }
  // Pregunta DISTINTA de la fiabilidad: un ajuste puede converger sin
  // parámetros en el límite sobre una serie que no decae —y entonces ningún
  // modelo la describe, por bueno que salga el R².
  if (results.serie_monotona === false) {
    filas.push({
      etiqueta: 'Decaimiento de la serie',
      valor: '⚠ La señal no decrece de forma monótona',
      notas: [results.aviso_decaimiento
        ?? 'ningún modelo puede ajustarla con sentido por bueno que salga el R²'],
    });
  }
  // El veredicto con su escala: «ΔAICc = 5.11» solo no decide nada. Cuando el
  // recomendado es el bi-componente, sus T2* son los números que el lector va
  // a querer al lado del veredicto — no a otra tabla.
  const veredicto = veredictoAicc(results);
  if (results.modelo_recomendado) {
    const nombre = nombreModelo(results.modelo_recomendado);
    const partes: string[] = [nombre ? `${results.modelo_recomendado} (${nombre})` : results.modelo_recomendado];
    const delta = finito(results.delta_aicc);
    if (delta !== null) partes.push(`ΔAICc = ${fmtDeltaAicc(delta)}`);
    if (veredicto?.frase) partes.push(veredicto.frase);
    if (results.modelo_recomendado.startsWith('2-Comp') && finito(results.t2_w_us) !== null) {
      partes.push(`T2* agua ${fmtMs(results.t2_w_us)}`
        + (finito(results.t2_bm_2comp_us) !== null ? ` / médula ${fmtMs(results.t2_bm_2comp_us, 2)}` : ''));
    }
    filas.push({
      etiqueta: 'Modelo recomendado (AICc)',
      valor: partes.join('  ·  '),
      // El texto del veredicto sólo se guarda desde 2026-11: 4 127 de los 4 501
      // análisis traen los números y no la frase.
      notas: veredicto?.deducido
        ? [`${veredicto.texto} — deducido del ΔAICc y del modelo recomendado: este análisis no guardó el texto del veredicto.`]
        : [],
    });
  }
  // Poda por parsimonia (modo libre): distingue "el AICc eliminó el pool"
  // del pool que salió ~0 % por sí solo — en el reporte impreso no hay
  // cards que lo aclaren, la fila tiene que bastar.
  const podados = results.pool_podado ?? [];
  if (podados.length > 0) {
    filas.push({
      etiqueta: 'Poda por AICc',
      valor: `Pool ${podados.join(', ')} eliminado por parsimonia (ΔAICc ≤ 2, fracción fijada en 0)`,
      notas: [],
    });
  }
  filas.push({
    etiqueta: 'N.º de imágenes',
    valor: results.n_imagenes != null ? String(results.n_imagenes) : DASH,
    notas: [],
  });
  return filas;
}

// ── Priors ───────────────────────────────────────────────────────────────────

/**
 * Lo que el ajuste necesita saber del análisis para separar sus priors: si es
 * cortical (el mono no es su modelo), de dónde salió el T2* de médula y si ese
 * T2* quedó congelado.
 */
export function contextoPriors(
  results: T2StarResults,
  meta: AnalysisHistoryItem | null,
  metrics?: ModelMetric[] | null,
): PriorsContexto {
  const modelo = meta?.modelo_principal ?? results.modelo_principal;
  return {
    esCortical: meta ? meta.tipo_tejido === 'cortical' : !(modelo === 'Mono'),
    anclaMedida: results.priors_usados?.origen_t2_bm === 'roi_medula'
      || results.origen_t2_bm === 'roi_medula'
      || results.modelo_prior_medula != null,
    congelado: t2BmCongelado(results, metrics ?? null),
  };
}

/**
 * Los priors del análisis por lo que hicieron en SU ajuste. Se guardan todos
 * los del panel, pero el ajuste no consulta todos; imprimirlos en una sola
 * línea sugería que moverlos cambia algo.
 */
export function filasDePriors(results: T2StarResults, ctx: PriorsContexto): FilaReporte[] {
  const { actuaron, sinEfecto } = priorsPorEstado(results.priors_usados, ctx);
  if (actuaron.length === 0 && sinEfecto.length === 0) {
    return [{ etiqueta: 'Priors del ajuste', valor: 'no registrados en este análisis', notas: [] }];
  }
  const filas: FilaReporte[] = [{
    etiqueta: 'Priors que actuaron en el ajuste',
    valor: actuaron.length > 0
      ? actuaron.map((p) => `${p.etiqueta} ${p.valor}`).join('  ·  ')
      : 'ninguno',
    notas: [],
  }];
  for (const grupo of sinEfecto) {
    filas.push({
      etiqueta: `Priors sin efecto · ${enMinuscula(grupo.motivo)}`,
      valor: grupo.items.join('  ·  '),
      notas: [],
    });
  }
  return filas;
}

// ── Los tres pools ───────────────────────────────────────────────────────────

type SubPool = 'Short' | 'Long' | 'BM';

const SUB: Record<PoolTricomp, SubPool> = { BW: 'Short', PW: 'Long', BM: 'BM' };

/** El T2* o la amplitud del propio pool: los que se pegan al número. */
const esValorDePool = (pool: PoolTricomp, param: string): boolean =>
  /^(T2_|S_)/i.test(param) && poolDeParam(param) === pool;

/**
 * La marca pegada al valor. Dice el LÍMITE y de qué lado, no sólo que hay un
 * problema: «pegado al máximo del rango (1500)» permite reconocer el número de
 * la tabla como ese mismo límite.
 */
function etiquetaEnLinea(t: TopeInfo): string {
  if (!t.limite) return `[${t.param}: en el límite del rango de búsqueda — NO ES UNA MEDIDA]`;
  const lado = t.lado === 'min' ? 'MÍNIMO' : 'MÁXIMO';
  const unidad = /^T2_/i.test(t.param) ? ' µs' : '';
  return `[${t.param} EN EL ${lado} ${t.limite}${unidad} — NO ES UNA MEDIDA]`;
}

function filaPool(
  pool: PoolTricomp,
  etiqueta: string,
  r: T2StarResults,
  metrics: ModelMetric[] | null,
): FilaReporte {
  const valor = pool === 'BW' ? r.t2_bw_us : pool === 'PW' ? r.t2_pw_us : r.t2_bm_us;
  const fraccion = pool === 'BM'
    ? r.fraccion_bm
    : fracAguaSobreTotal(pool === 'BW' ? r.fraccion_bw : r.fraccion_pw, r.fraccion_bm);
  // Congelada en el ancla: el T2* no se ajustó, así que no lleva σ de este ajuste.
  const congelado = pool === 'BM' && t2BmCongelado(r, metrics);
  const sigma = congelado ? null : sigmaPoolPreferido(metrics, SUB[pool], valor);
  const lectura = lecturaDePool({
    pool,
    fraccionPct: fraccion,
    podados: r.pool_podado,
    congelado,
    topes: r.params_en_tope,
    t2Us: valor,
    stdUs: sigma,
  });
  // El propio T2* pegado a un límite va pegado al número —es lo que se copia—;
  // el resto de la lectura, en las líneas de abajo. El orden de las marcas se
  // conserva: la de límites se sustituye en su sitio por la de los que quedan.
  const propios = lectura.limites.filter((l) => esValorDePool(pool, l.info.param));
  const resto = lectura.limites.filter((l) => !propios.includes(l));
  const sinEtiqueta = resto.length > 0 ? `en el límite: ${resto.map((l) => l.texto).join(', ')}` : '';
  const notas = lectura.marcas
    .map((m) => (m.startsWith('en el límite:') ? sinEtiqueta : m))
    .filter((m) => m !== '');
  const etiquetas = propios.map((l) => ` ${etiquetaEnLinea(l.info)}`).join('');
  return {
    etiqueta,
    valor: `${fmtMsSigma(valor, sigma)}${etiquetas}  ·  frac ${fmtPct(fraccion)}`,
    notas,
  };
}

/**
 * Los tres T2* del tricomponente con su fracción sobre el total de la señal y
 * su lectura, y de dónde salió el de médula.
 *
 * Todos los ajustes —tri-componente y mono— corren sobre la MISMA señal: la
 * ROI de TEJIDO, que es el tipo elegido en el análisis. Sin decirlo, "T2*
 * mono-exponencial 12.202 ms" no dice de qué; BW/PW/BM son los tres pools en
 * que ese mismo tejido se descompone, no tejidos distintos.
 */
export function filasDePools(
  results: T2StarResults,
  metrics: ModelMetric[] | null,
  meta: AnalysisHistoryItem | null = null,
): FilaReporte[] {
  const tejido = meta?.tipo_tejido ? tejidoLabel(meta.tipo_tejido) : null;
  const sufijoTejido = tejido ? ` · ${tejido}` : '';
  return [
    filaPool('BW', `T2* BW (agua ligada)${sufijoTejido}`, results, metrics),
    filaPool('PW', `T2* PW (agua de poro)${sufijoTejido}`, results, metrics),
    filaPool('BM', `T2* BM (médula)${sufijoTejido}`, results, metrics),
    ...filasDePares(filasAncla(results, metrics)),
  ];
}

// ── Índices derivados, calidad del ajuste y mono ─────────────────────────────

/**
 * Porosidad y PI clásico (con los mismos helpers que las tarjetas y el Excel:
 * metricasExport.ts), R² y RMSE, y el ajuste mono-exponencial cuando aplica.
 */
export function filasDeIndices(
  results: T2StarResults,
  metrics: ModelMetric[] | null,
  meta: AnalysisHistoryItem | null = null,
): FilaReporte[] {
  const filas: FilaReporte[] = [];
  const esTricomp = (meta?.modelo_principal ?? results.modelo_principal) === '3-Comp-CS';
  // El RMSE es una magnitud de SEÑAL, y la intensidad MR es arbitraria (ver
  // formatSenal): en valor absoluto no significa nada y salía como "0.00". Se
  // expresa relativo al primer eco, igual que el gráfico.
  const s0Tejido = finito(results.datos_promedio_tejido?.[0]);
  const fmtRmse = (v: number | null | undefined): string => {
    const x = finito(v);
    return x === null || s0Tejido === null || s0Tejido === 0 ? DASH : `${fmtSenal(x / s0Tejido, 4)} · S/S₀`;
  };
  if (esTricomp) {
    // La porosidad sale del MISMO ajuste que publicó las fracciones de al lado —
    // el cuyo T2* es el de `results` —, nunca de otro que corrió sobre los
    // mismos datos (ver ajusteDelValor).
    const ajuste = ajusteDelValor(metrics, 'Short', results.t2_bw_us)
      ?? ajusteDelValor(metrics, 'Long', results.t2_pw_us);
    const porosidad = ((ajuste && metrics) ? porosidadPorGrupo(metrics, ajuste) : null)
      ?? calcPorosidad(results.fraccion_bw, results.fraccion_pw);
    filas.push({
      etiqueta: 'Porosidad · S_short / (S_short + S_long)',
      valor: porosidad !== null
        ? fmtPct(porosidad)
        // El cociente describiría el hueco del ajuste, no el hueso.
        : `sin calcular — uno de los dos pools de agua quedó con menos de ${POOL_VACIO_PCT} % de la señal`,
      notas: [],
    });
    // PI clásico dual-eco con los ecos de la rejilla elegidos (los canónicos si
    // no se cambió nada). Los TEs usados viajan en la fila: nadie compara 12,2
    // ms con 2,2 ms.
    const teUs = results.datos_te_us ?? [];
    const piCfg = cargarPIConfig(teUs);
    const pi = piCfg
      ? piClasicoDesdeSenal(teUs, results.datos_promedio_tejido ?? [], piCfg.teCortoUs, piCfg.teLargoUs)
      : null;
    if (pi?.pi !== null && pi?.pi !== undefined) {
      filas.push({
        etiqueta: 'PI clásico dual-eco',
        valor: `${pi.pi.toFixed(2)} %  ·  S(${fmtTe(pi.teLargoEfectivoUs)}) / S(${fmtTe(pi.teCortoEfectivoUs)}) · 100`,
        notas: [],
      });
    }
    filas.push(
      { etiqueta: 'R² tri-componente', valor: fmtNum(results.r2_tricomp), notas: [] },
      { etiqueta: 'RMSE tri-componente', valor: fmtRmse(results.rmse_tricomp), notas: [] },
    );
    // R² del bi-componente: el que compitió por el veredicto de arriba (se
    // guarda desde 2026-11; antes no viaja).
    if (finito(results.r2_bicomp) !== null) {
      filas.push({ etiqueta: 'R² bi-componente', valor: fmtNum(results.r2_bicomp), notas: [] });
    }
  }
  const tejido = meta?.tipo_tejido ? tejidoLabel(meta.tipo_tejido) : null;
  const sufijoTejido = tejido ? ` · ${tejido}` : '';
  const esCortical = meta ? meta.tipo_tejido === 'cortical' : esTricomp;
  if (finito(results.t2_mono_us) !== null) {
    // Tejidos no corticales: aquí el mono-exponencial es un resultado del análisis.
    filas.push(
      { etiqueta: `T2* mono-exponencial${sufijoTejido}`, valor: fmtMs(results.t2_mono_us), notas: [] },
      { etiqueta: 'R² mono', valor: fmtNum(results.r2_mono), notas: [] },
      { etiqueta: 'RMSE mono', valor: fmtRmse(results.rmse_mono), notas: [] },
    );
  } else if (esCortical) {
    // En hueso cortical el mono no es el modelo y el análisis no lo publica
    // (`t2_medula_us` sólo se guarda para tejidos no corticales): los 4 501
    // análisis de la base traen las tres filas en «—».
    filas.push({
      etiqueta: 'Ajuste mono-exponencial',
      valor: 'no se publica en tejido cortical: no es el modelo del hueso (sólo corre como referencia del ajuste)',
      notas: [],
    });
  } else {
    filas.push({ etiqueta: 'T2* mono-exponencial', valor: DASH, notas: [] });
  }
  return filas;
}
