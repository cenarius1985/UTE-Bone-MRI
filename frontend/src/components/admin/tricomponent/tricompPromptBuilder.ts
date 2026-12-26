/**
 * tricompPromptBuilder
 * ====================
 * Construye los prompts y el `context` que el frontend manda a la API LLM
 * desde la página `/admin/analisis-t2`.
 *
 * Sigue el plan documentado en `documentacion/context-llm-analisis-t2.md`
 * (§5 prompts, §5.c context, §10 guardas de overflow).
 *
 * Dos plantillas:
 *   • Cortical (3-Componentes + Chemical Shift) — buildCorticalPrompt
 *   • Mono (médula / tejido / grasa)            — buildMonoPrompt
 *
 * El selector entre ambas se hace por `modelo_principal` del resultado.
 */

import type {
  T2StarPlotData,
  T2StarResults,
  TipoTejido,
} from 'types/tricomponent.types';


// ── Tipos públicos ────────────────────────────────────────────────────────────

export interface TricompMeta {
  analysisId: string;
  pacienteId?: string;
  fecha?: string;
  hora?: string;
  algoritmo?: string;
  tipoTejido: TipoTejido;
  // Modo de definición del TEJIDO + espacio de la serie (feature Mapa T2)
  modoTejido?: string;                 // 'circulo' | 'libre' | 'pixeles'
  seleccionPercentil?: number | null;  // P% de píxeles más rápidos (modo pixeles)
  seleccionNPixeles?: number | null;
  seleccionUmbralT2Us?: number | null;
  usarAlineadas?: boolean;             // true = serie alineada; false = cruda
}


/**
 * Bloque que describe cómo se definió el TEJIDO y el espacio de la serie
 * (crudo/alineado). Para el modo "Mapa T2 (decaimiento rápido)" incluye el
 * caveat científico clave: seleccionar el P% de T2 más corto REDUCE la grasa por
 * construcción → una fracción BM baja es ESPERADA, no un error de ROI.
 */
function buildSeleccionSection(meta: TricompMeta): string {
  const espacio = meta.usarAlineadas == null
    ? ''
    : `\n- Espacio de la serie: ${meta.usarAlineadas
        ? 'ALINEADA (registrada por movimiento)'
        : 'CRUDA (sin alinear — el sujeto no se movió; sin manipular la imagen)'}`;

  if (meta.modoTejido !== 'pixeles') {
    return `\nDEFINICIÓN DEL TEJIDO\n- Método: ROI geométrica (${meta.modoTejido ?? 'círculo/polígono'})${espacio}\n`;
  }

  const p = meta.seleccionPercentil;
  const n = meta.seleccionNPixeles;
  const umbral = meta.seleccionUmbralT2Us;
  return `\nDEFINICIÓN DEL TEJIDO — MODO "MAPA T2 (DECAIMIENTO RÁPIDO)"
- El TEJIDO NO es una ROI geométrica: es el ${p != null ? `${p}% ` : ''}de píxeles con T2 más corto${
    umbral != null ? ` (umbral T2 ≤ ${umbral.toFixed(0)} µs)` : ''
  }${n != null ? `, ${n} píxeles` : ''}.${espacio}
- CAVEAT CIENTÍFICO (crítico para la interpretación): seleccionar por T2 corto
  REDUCE la grasa/médula POR CONSTRUCCIÓN. Por lo tanto una fracción BM (bone
  marrow) baja aquí es ESPERADA y NO indica una ROI mal posicionada. La
  composición reportada corresponde a los vóxeles corticales más "puros" y
  DEPENDE de P (no es intrínseca del tejido ni comparable entre sujetos con P
  distinto). NO leas la caída de grasa como fisiología.
`;
}

export interface SignalSummary {
  te_min_us: number | null;
  te_max_us: number | null;
  n_echoes: number;
  snr_first_db: number | null;
  snr_last_db: number | null;
  n_high_snr: number;          // # ecos con SNR > 10 dB
  sigma_ruido: number | null;
  noise_floor: number | null;
}


// ── Rangos físicos esperados (a 0.55 T) ──────────────────────────────────────

const RANGE_BW_US: [number, number]  = [30, 1500];      // 0.03 – 1.5 ms
const RANGE_PW_US: [number, number]  = [500, 10_000];   // 0.5 – 10 ms
const RANGE_BM_US: [number, number]  = [5_000, 200_000]; // 5 – 200 ms

const TISSUE_RANGES_US: Record<TipoTejido, [number, number]> = {
  cortical: [30, 3_000],     // mono cortical es informativo si está en 0.03-3 ms
  medula:   [30_000, 80_000],
  tejido:   [10_000, 50_000],
  grasa:    [50_000, 200_000],
};

const TISSUE_LABELS: Record<TipoTejido, string> = {
  cortical: 'cortical',
  medula:   'médula ósea',
  tejido:   'tejido blando',
  grasa:    'grasa',
};


// ── Guardas de formato ──────────────────────────────────────────────────────

/**
 * Formatea un valor T2* en µs marcando overflow / NaN / fuera de rango.
 * Las marcas `⚠ ...` viajan textualmente al prompt para que el modelo no
 * tome el valor crudo como hallazgo fisiológico.
 */
export function fmtUsOrSuspicious(
  v: number | null | undefined,
  range: [number, number],
): string {
  if (v == null) return '— (faltante)';
  if (!Number.isFinite(v)) return '— (NaN)';
  if (v > 1e9) return `${v.toExponential(2)} µs  ⚠ (overflow numérico — descartar)`;
  if (v < range[0] * 0.3) return `${v.toFixed(1)} µs  ⚠ (fuera de rango, debajo de ${range[0]} µs esperable)`;
  if (v > range[1] * 3)   return `${v.toFixed(1)} µs  ⚠ (fuera de rango, sobre ${range[1]} µs esperable)`;
  return `${v.toFixed(1)} µs`;
}

export function fmtPctOrSuspicious(
  v: number | null | undefined,
  label: string,
  opts: { warnLow?: number; warnHigh?: number; lowMsg?: string; highMsg?: string },
): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const txt = `${v.toFixed(1)}%`;
  if (opts.warnLow != null && v < opts.warnLow) return `${txt}  ⚠ (${opts.lowMsg ?? label + ' demasiado bajo'})`;
  if (opts.warnHigh != null && v > opts.warnHigh) return `${txt}  ⚠ (${opts.highMsg ?? label + ' demasiado alto'})`;
  return txt;
}

export function fmtR2OrSuspicious(v: number | null | undefined, threshold = 0.90): string {
  if (v == null || !Number.isFinite(v)) return '— (NaN)';
  if (v < threshold) return `${v.toFixed(4)}  ⚠ (R² bajo — ajuste no confiable, esperable > ${threshold})`;
  return v.toFixed(4);
}

function fmtMs(usValue: number | null | undefined, decimals = 2): string {
  if (usValue == null || !Number.isFinite(usValue)) return '—';
  return (usValue / 1000).toFixed(decimals) + ' ms';
}

/**
 * Bloque del ANCLA DE MÉDULA medida en la ROI del sujeto (modo roi_medula).
 *
 * El T2* BM del ajuste cortical no cae de ninguna parte: está acotado a ±50 %
 * de una MEDIDA independiente en la ROI de médula. Sin este bloque, el modelo
 * redacta sobre el pool BM sin saber de dónde salió su ventana — y con el
 * ancla legado (mono, sesgado por la oscilación de la grasa) puede dar por
 * buena una ventana que viene de un estimador viciado.
 */
function buildAnclaMedulaSection(results: T2StarResults): string {
  if (!results.modelo_prior_medula) return '';
  const esBicomp = results.modelo_prior_medula === 'bi-comp';
  const agua = results.t2_w_medula_us != null
    ? `\n  T2* agua medular: ${fmtMs(results.t2_w_medula_us)}    Fracción grasa de la ROI de médula: ${
        results.fraccion_grasa_medula != null ? results.fraccion_grasa_medula.toFixed(1) + '%' : '—'}`
    : '';
  const aviso = results.aviso_prior_medula
    ? `\n  ⚠ Avisos de verificación: ${results.aviso_prior_medula}`
    : '';
  return `
ANCLA DE MÉDULA — verificación del T2* BM (medida independiente en la ROI de médula)
  Modelo del ancla: ${esBicomp
    ? 'BI-COMPONENTE agua+grasa con shift químico (82 Hz) — mide la oscilación, sin sesgo'
    : 'MONO (legado) — SESGO conocido: absorbe la oscilación de la grasa como decaimiento aparente'}
  T2* grasa medular: ${fmtMs(results.t2_medula_medido_us)}    R² del ancla: ${fmtR2OrSuspicious(results.r2_prior_medula, 0.5)}${agua}${aviso}
  El pool BM del ajuste cortical está acotado a ±50 % de ese ancla (ventana del prior).
  → El T2* BM del ajuste y el ancla son DOS lecturas de la misma grasa: si
    coinciden, el pool describe contaminación real por volumen parcial; si el
    pool queda lejos del ancla, el ajuste está absorbiendo otra cosa (agua
    larga, eco con ganancia distinta) — reportalo como discrepancia del ajuste,
    no como dos tejidos distintos. Con ancla MONO legado, ponderá el T2* BM con
    margen: su ventana viene de un estimador sesgado.
`;
}

function fmtNum(v: number | null | undefined, decimals = 2): string {
  if (v == null || !Number.isFinite(v)) return '—';
  return v.toFixed(decimals);
}


// ── Resumen de calidad de señal ──────────────────────────────────────────────

export function computeSignalSummary(
  results: T2StarResults,
  plotData: T2StarPlotData | null,
): SignalSummary {
  const te = results.datos_te_us ?? [];
  const teSorted = [...te].sort((a, b) => a - b);
  const te_min_us = teSorted.length ? teSorted[0] : null;
  const te_max_us = teSorted.length ? teSorted[teSorted.length - 1] : null;
  const n_echoes = te.length;

  const snr = plotData?.snr_db ?? [];
  // SNR puede no estar ordenado por TE — emparejamos por índice asumiendo que
  // plot_data y results comparten ordenamiento (es la convención del backend).
  const snr_first_db = snr.length ? snr[0] : null;
  const snr_last_db = snr.length ? snr[snr.length - 1] : null;
  const n_high_snr = snr.filter(v => Number.isFinite(v) && v > 10).length;

  return {
    te_min_us,
    te_max_us,
    n_echoes,
    snr_first_db,
    snr_last_db,
    n_high_snr,
    sigma_ruido: plotData?.sigma_ruido ?? null,
    noise_floor: plotData?.noise_floor ?? null,
  };
}


// ── Detección de anomalías (para banderita opcional en UI) ───────────────────

export interface AnomalyReport {
  count: number;
  reasons: string[];
}

export function detectAnomalies(
  results: T2StarResults,
  signal: SignalSummary,
): AnomalyReport {
  const reasons: string[] = [];
  const isCortical = results.modelo_principal.includes('3-Comp');

  if (isCortical) {
    if (results.t2_bw_us != null && (results.t2_bw_us < RANGE_BW_US[0] * 0.3 || results.t2_bw_us > RANGE_BW_US[1] * 3))
      reasons.push('T2* bound water fuera de rango físico');
    if (results.t2_pw_us != null && (results.t2_pw_us < RANGE_PW_US[0] * 0.3 || results.t2_pw_us > RANGE_PW_US[1] * 3))
      reasons.push('T2* pore water fuera de rango físico');
    if (results.t2_bm_us != null && (results.t2_bm_us < RANGE_BM_US[0] * 0.3 || results.t2_bm_us > RANGE_BM_US[1] * 3))
      reasons.push('T2* bone marrow fuera de rango físico');
    if (results.fraccion_bm != null && results.fraccion_bm > 50)
      reasons.push('Contaminación de médula > 50% (ROI mal posicionada)');
    if (results.fraccion_bw != null && results.fraccion_bw < 3)
      reasons.push('Bound water no detectado (< 3%)');
    if (results.r2_tricomp != null && results.r2_tricomp < 0.90)
      reasons.push('R² tri-componente < 0.90');
  } else {
    if (results.r2_mono != null && results.r2_mono < 0.85)
      reasons.push('R² mono-exponencial bajo');
  }

  // Overflow numérico aplica a ambos modelos
  for (const k of ['t2_bw_us', 't2_pw_us', 't2_bm_us', 't2_mono_us'] as const) {
    const v = results[k];
    if (v != null && Number.isFinite(v) && v > 1e9)
      reasons.push(`Overflow numérico en ${k}`);
  }

  if (!results.converged) reasons.push('El optimizador no convergió');
  if (results.n_imagenes < 4) reasons.push('Menos de 4 TEs (insuficiente)');

  // Parámetros pegados a los límites del espacio de búsqueda.
  //
  // Esto es MÁS grave que una no-convergencia, y menos evidente: el optimizador
  // termina bien y el R² puede salir excelente, pero el valor devuelto es el
  // límite fijado en el código, no una medida. Si el LLM no lo sabe, redactará
  // una interpretación clínica segura de sí misma sobre un número inventado.
  if (results.fiable === false && (results.params_en_tope ?? []).length > 0) {
    const lista = (results.params_en_tope ?? []).join(', ');
    reasons.push(
      `Parámetros pegados a los límites del ajuste (${lista || 'ver detalle'}): ` +
        `su valor es el límite del rango permitido, NO una medida. ` +
        `No interpretar esos parámetros como resultados.`,
    );
  }

  // La serie no decae. Va PRIMERO en gravedad: si los datos no son un
  // decaimiento, no hay T2* que interpretar y todo lo demás —R² alto incluido—
  // es ruido con buena presentación. Sin esto, el LLM veía "fracción BW = 0%" y
  // lo explicaba como un hallazgo del hueso, cuando describe los datos.
  if (results.serie_monotona === false) {
    reasons.push(
      `LOS DATOS NO SON UN DECAIMIENTO. ${results.aviso_decaimiento ?? ''} ` +
        `Un T2* es monótono decreciente por definición, así que una subida en ` +
        `los ecos cortos es imposible físicamente y apunta a la ADQUISICIÓN ` +
        `(eco más corto perdiendo señal, movimiento o cambio de ganancia entre ` +
        `ecos, normalización por eco), no al ajuste. ` +
        `CONSECUENCIA QUE HAY QUE EXPLICAR: el agua ligada vive en T2* ≈ ` +
        `0.3–0.5 ms, o sea que su firma está justo en esos primeros ecos; si ` +
        `ahí la señal sube, el ajuste no puede verla y su fracción se va a 0%. ` +
        `Ese 0% describe los DATOS, no el hueso — no interpretarlo como ` +
        `ausencia real de agua ligada. Recomendar revisar la adquisición antes ` +
        `que cualquier lectura de resultados.`,
    );
  }

  // El tricomponente no compensa sus parámetros extra.
  if (results.modelo_recomendado === '2-Comp-CS') {
    reasons.push(
      `Por criterio de información (AICc) los datos NO respaldan tres pools: ` +
        `${results.veredicto_modelos ?? 'se recomienda el modelo de 2 componentes'}. ` +
        `No afirmar separación entre bound water y pore water.`,
    );
  }

  if (signal.snr_last_db != null && signal.snr_last_db < 0)
    reasons.push('Último eco bajo el piso de ruido');

  return { count: reasons.length, reasons };
}


// ── Prompts ──────────────────────────────────────────────────────────────────

function buildCorticalPrompt(
  results: T2StarResults,
  signal: SignalSummary,
  meta: TricompMeta,
): string {
  const compMonoSection =
    results.t2_mono_us != null && results.r2_mono != null
      ? `
COMPARACIÓN CON MODELO MONO
  T2* mono  = ${fmtMs(results.t2_mono_us)}    R²_mono = ${fmtR2OrSuspicious(results.r2_mono, 0.85)}
  ΔR² (tri − mono) = ${
    results.r2_tricomp != null && results.r2_mono != null
      ? (results.r2_tricomp - results.r2_mono).toFixed(4)
      : '—'
  }
  → si ΔR² > 0.02, el modelo tri agrega valor real
  → si ΔR² < 0.005, el modelo mono ya describe bien la señal`
      : '';

  return `Eres un asistente científico que ayuda a investigadores de MRI a interpretar
ajustes T2* multi-componente en hueso cortical. Analizá los resultados del
modelo 3-Componentes + Chemical Shift y entregá un pre-análisis estructurado
en español.

CONTEXTO DEL ESTUDIO (investigación — sujetos de prueba, NO pacientes)
- Sujeto de prueba: ${meta.pacienteId ?? '—'}
- Fecha / hora: ${meta.fecha ?? '—'} ${meta.hora ?? ''}
- Algoritmo de reconstrucción: ${meta.algoritmo ?? '—'}
- Tipo de tejido: cortical
- Modelo principal: ${results.modelo_principal}
- ID análisis: ${meta.analysisId}
${buildSeleccionSection(meta)}
RESULTADOS DEL AJUSTE 3-COMPONENTES + CS
| Componente            | T2*                                              | Fracción                                                                                                                |
|-----------------------|--------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------|
| Bound water (BW)      | ${fmtUsOrSuspicious(results.t2_bw_us, RANGE_BW_US)} | ${fmtPctOrSuspicious(results.fraccion_bw, 'bound water', { warnLow: 3, lowMsg: 'BW no detectado — ROI puede ser sólo médula' })} |
| Pore water (PW)       | ${fmtUsOrSuspicious(results.t2_pw_us, RANGE_PW_US)} | ${fmtPctOrSuspicious(results.fraccion_pw, 'pore water', {})}                                                            |
| Bone marrow (BM)      | ${fmtUsOrSuspicious(results.t2_bm_us, RANGE_BM_US)} | ${fmtPctOrSuspicious(results.fraccion_bm, 'contaminación BM', { warnHigh: 50, highMsg: 'contaminación severa — ROI mal posicionada' })} |

Rangos físicos esperables a 0.55 T:
  · BW: ${RANGE_BW_US[0]}-${RANGE_BW_US[1]} µs (agua ligada a colágeno)
  · PW: ${RANGE_PW_US[0]}-${RANGE_PW_US[1]} µs (poros canaliculares)
  · BM: ${RANGE_BM_US[0]}-${RANGE_BM_US[1]} µs (médula — esto es CONTAMINACIÓN, no señal cortical)

Bondad de ajuste:
  R²    = ${fmtR2OrSuspicious(results.r2_tricomp, 0.90)}
  RMSE  = ${fmtNum(results.rmse_tricomp, 2)}
  Converged: ${results.converged ? 'Sí' : 'No  ⚠ (el optimizador no convergió)'}
  Fiable:    ${results.fiable === false ? 'No. ' + [...(results.params_en_tope ?? []), ...(results.motivos_fiabilidad ?? [])].join(', ') : results.fiable === true ? 'Sí' : '—'}
  TEs ajustados: ${results.n_imagenes}${results.n_imagenes < 4 ? '  ⚠ (insuficiente para tri-componente)' : ''}
  ¿Es un decaimiento?: ${results.serie_monotona === false ? `NO  ⛔ ${results.aviso_decaimiento ?? 'la señal sube en los ecos cortos'}` : results.serie_monotona === true ? 'Sí (monótono decreciente donde debe serlo)' : '—'}
${buildAnclaMedulaSection(results)}${compMonoSection}

CALIDAD DE LA SEÑAL
  TE rango: ${fmtMs(signal.te_min_us)} – ${fmtMs(signal.te_max_us)} (${signal.n_echoes} ecos)
  SNR del primer eco: ${fmtNum(signal.snr_first_db, 1)} dB
  SNR del último eco: ${fmtNum(signal.snr_last_db, 1)} dB${(signal.snr_last_db ?? 0) < 0 ? '  ⚠ (bajo el piso de ruido)' : ''}
  TEs con SNR > 10 dB: ${signal.n_high_snr} de ${signal.n_echoes}
  σ ruido global: ${fmtNum(signal.sigma_ruido, 2)}
  Piso de ruido (σ·√(π/2)): ${fmtNum(signal.noise_floor, 2)}

REGLAS DE VALIDACIÓN PREVIA
0. REGLA QUE MANDA SOBRE TODAS LAS DEMÁS — si "¿Es un decaimiento?" dice NO,
   los datos no son un decaimiento T2* y NINGÚN parámetro ajustado es
   interpretable, por alto que sea el R². Empezá el informe por ahí, atribuilo
   a la ADQUISICIÓN (no al ajuste ni a la ROI) y recomendá revisarla antes que
   cualquier lectura de resultados. En ese caso la regla 3 NO aplica: una fracción de
   agua ligada en 0% es la consecuencia esperable de que los ecos cortos —donde
   vive el bound water, T2* ≈ 0.3–0.5 ms— estén corruptos, y describe los DATOS,
   no el hueso. No la reportes como ausencia real de agua ligada ni como ROI mal
   puesta.
1. T2* fuera de rango físico debe reportarse como ARTEFACTO, no como hallazgo.
   Los valores marcados con "⚠" en la tabla ya están advertidos.
2. fraccion_bm > 30% indica ROI MAL POSICIONADA (incluye demasiada médula);
   los T2* de BW/PW pierden confiabilidad.
3. fraccion_bw < 5% en una ROI cortical sana es raro — probablemente la
   ROI no captura la pared cortical sino la cavidad medular.
4. R² < 0.90 → el modelo no describe bien la señal; sugerir revisar la ROI
   o probar con MLE en lugar de LSQ (o viceversa).
5. Si MLE y LSQ dieron T2* notablemente distintos (> 20%), preferir MLE en
   regímenes de bajo SNR (cortical UTE típicamente sub-1ms).
6. Si un valor parece físicamente imposible (overflow, NaN, fuera de rango),
   NO intentes interpretarlo como resultado — es un fallo numérico.${
  meta.modoTejido === 'pixeles'
    ? `
7. IMPORTANTE (modo Mapa T2): las reglas 2 y 3 NO aplican igual — el TEJIDO se
   seleccionó por T2 corto, así que una fracción BM baja es ESPERADA (no ROI mal
   posicionada) y la composición depende de P. Aclaralo explícitamente.`
    : ''
}

TAREA
1. Interpretación física de BW, PW y BM (¿corteza sana? ¿microestructura
   comprometida? ¿simplemente contaminación?). Si hay bloque ANCLA DE MÉDULA,
   contrastá el T2* BM del ajuste contra el ancla medido como se indica ahí.
2. Calidad del ajuste (R², convergencia, ΔR² vs mono si aplica).
3. Calidad de la ROI (contaminación BM, fracciones razonables).
4. Calidad de la señal (SNR del primer eco, # de TEs útiles).
5. Sugerencias concretas: redibujar ROI, cambiar MLE↔LSQ, revisar
   alineación, agregar TEs más cortos.

Sé conciso (≤ 350 palabras), técnico, NO inventes cifras. Cerrá con:
"Pre-análisis automatizado — aproximación de resultados de investigación."
`;
}


function buildMonoPrompt(
  results: T2StarResults,
  signal: SignalSummary,
  meta: TricompMeta,
): string {
  const range = TISSUE_RANGES_US[meta.tipoTejido];
  const tissueLabel = TISSUE_LABELS[meta.tipoTejido];
  const r2Threshold = meta.tipoTejido === 'cortical' ? 0.85 : 0.90;

  return `Eres un asistente científico que ayuda a investigadores de MRI a interpretar
ajustes T2* mono-exponenciales. Analizá los resultados.

CONTEXTO (investigación — sujetos de prueba, NO pacientes)
- Sujeto de prueba: ${meta.pacienteId ?? '—'}
- Fecha / hora: ${meta.fecha ?? '—'} ${meta.hora ?? ''}
- Algoritmo: ${meta.algoritmo ?? '—'}
- Tipo de tejido: ${tissueLabel}
- Modelo: ${results.modelo_principal}
- ID análisis: ${meta.analysisId}
${buildSeleccionSection(meta)}
RESULTADOS
  T2* = ${fmtUsOrSuspicious(results.t2_mono_us, range)}
        (esperable para ${tissueLabel}: ${range[0]}-${range[1]} µs)
  R²  = ${fmtR2OrSuspicious(results.r2_mono, r2Threshold)}
  RMSE = ${fmtNum(results.rmse_mono, 2)}
  Converged: ${results.converged ? 'Sí' : 'No  ⚠ (el optimizador no convergió)'}
  Fiable:    ${results.fiable === false ? 'No. ' + [...(results.params_en_tope ?? []), ...(results.motivos_fiabilidad ?? [])].join(', ') : results.fiable === true ? 'Sí' : '—'}
  TEs ajustados: ${results.n_imagenes}

CALIDAD DE LA SEÑAL
  TE rango: ${fmtMs(signal.te_min_us)} – ${fmtMs(signal.te_max_us)} (${signal.n_echoes} ecos)
  SNR primer eco: ${fmtNum(signal.snr_first_db, 1)} dB
  SNR último eco: ${fmtNum(signal.snr_last_db, 1)} dB${(signal.snr_last_db ?? 0) < 0 ? '  ⚠ (bajo el piso de ruido)' : ''}
  TEs con SNR > 10 dB: ${signal.n_high_snr} de ${signal.n_echoes}
  σ ruido: ${fmtNum(signal.sigma_ruido, 2)}
  Piso de ruido (σ·√(π/2)): ${fmtNum(signal.noise_floor, 2)}

RANGOS FISIOLÓGICOS A 0.55 T (referencia)
  · Médula:  30000-80000 µs (30-80 ms)
  · Tejido:  10000-50000 µs (10-50 ms)
  · Grasa:   > 50000 µs (>50 ms)
  · Cortical (mono, informativo): 100-3000 µs

TAREA
1. ¿El T2* está dentro del rango fisiológico esperado para ${tissueLabel}?
2. ¿El R² indica buen ajuste? Si R² < ${r2Threshold}, sugerir causas
   (ROI mal posicionada, SNR bajo, dos compartimentos no resueltos).
3. ¿El SNR del último eco es suficiente (> 5 dB)? Si no, el ajuste tiene
   poca información para T2 largos.
4. Sugerencias: probar ROI más amplia/estrecha, MLE en vez de LSQ, o
   re-adquirir con más TEs.
5. Si los valores están marcados con "⚠" reportalos como artefactos
   numéricos, no como hallazgos fisiológicos.

Conciso (≤ 250 palabras). NO inventes cifras. Cerrá con:
"Pre-análisis automatizado — aproximación de resultados de investigación."
`;
}


/**
 * Entry point — elige la plantilla según el modelo principal.
 */
export function buildTricompPrompt(
  results: T2StarResults,
  plotData: T2StarPlotData | null,
  meta: TricompMeta,
): string {
  const signal = computeSignalSummary(results, plotData);
  return results.modelo_principal.includes('3-Comp')
    ? buildCorticalPrompt(results, signal, meta)
    : buildMonoPrompt(results, signal, meta);
}


/**
 * Context que se persiste como `context.json` junto al análisis. NO se
 * concatena al prompt — sólo queda en disco para auditoría posterior.
 */
export function buildTricompContext(
  results: T2StarResults,
  plotData: T2StarPlotData | null,
  meta: TricompMeta,
): Record<string, unknown> {
  const signal = computeSignalSummary(results, plotData);
  const anomalies = detectAnomalies(results, signal);
  return {
    consumer_ref: `tri:${meta.analysisId}`,
    kind: 'tricomponent-roi',
    tipo_tejido: meta.tipoTejido,
    modelo_principal: results.modelo_principal,
    paciente_id: meta.pacienteId ?? null,
    fecha: meta.fecha ?? null,
    hora: meta.hora ?? null,
    algoritmo: meta.algoritmo ?? null,
    analysis_id: meta.analysisId,
    modo_tejido: meta.modoTejido ?? null,
    seleccion_percentil: meta.seleccionPercentil ?? null,
    seleccion_n_pixeles: meta.seleccionNPixeles ?? null,
    seleccion_umbral_t2_us: meta.seleccionUmbralT2Us ?? null,
    usar_alineadas: meta.usarAlineadas ?? null,
    results: {
      t2_bw_us:     results.t2_bw_us,
      t2_pw_us:     results.t2_pw_us,
      t2_bm_us:     results.t2_bm_us,
      fraccion_bw:  results.fraccion_bw,
      fraccion_pw:  results.fraccion_pw,
      fraccion_bm:  results.fraccion_bm,
      r2_tricomp:   results.r2_tricomp,
      rmse_tricomp: results.rmse_tricomp,
      t2_mono_us:   results.t2_mono_us,
      r2_mono:      results.r2_mono,
      rmse_mono:    results.rmse_mono,
      converged:    results.converged,
      n_imagenes:   results.n_imagenes,
      // Ancla de médula medido en la ROI del sujeto (ver tricompPromptBuilder:
      // alimenta el bloque ANCLA DE MÉDULA del prompt cortical).
      origen_t2_bm:          results.origen_t2_bm ?? null,
      modelo_prior_medula:   results.modelo_prior_medula ?? null,
      t2_medula_medido_us:   results.t2_medula_medido_us ?? null,
      r2_prior_medula:       results.r2_prior_medula ?? null,
      t2_w_medula_us:        results.t2_w_medula_us ?? null,
      fraccion_grasa_medula: results.fraccion_grasa_medula ?? null,
      aviso_prior_medula:    results.aviso_prior_medula ?? null,
    },
    signal_summary: signal,
    anomalies: anomalies.reasons,
  };
}


/**
 * Cache key para el `consumer_ref` del LLM (corresponde con buildTricompContext).
 */
export function tricompCacheKey(analysisId: string): string {
  return `tri:${analysisId}`;
}
