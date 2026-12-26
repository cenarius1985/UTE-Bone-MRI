/**
 * Las filas que arma el reporte web de un análisis T2*, con documentos reales.
 *
 * POR QUÉ ESTO MERECÍA TESTS
 * --------------------------
 * La página sólo pinta estas filas, así que lo que está mal se decide aquí.
 * Sobre el reporte de dd0477, tal como estaba desplegado el 2026-12-10:
 *
 *   «Priors del modelo —»                          (una sola línea, vacía)
 *   «T2* BM (médula — ajustado libre (P7)) 21.912 ms»  (no se ajustó: ancla congelada)
 *   «Fiabilidad ⚠ NO FIABLE — en el límite: f_pw@max(1)»  (la marca cruda, sin decir qué pool dejó sin señal)
 *   «T2* mono-exponencial · Cortical —» / «R² mono —» / «RMSE mono —»  (siempre vacías en cortical)
 *
 * Los cuatro casos son análisis reales de la base (2026-12-10), uno por modo
 * de médula:
 *
 *   dd0477   recálculo: bandas libres + ancla declarada (congelada), BM podado
 *   578cdb   original híbrido: bandas libres + ancla medida congelada, sin veredicto guardado
 *   adfd63   recálculo por píxeles del mapa T2: bandas contiguas + ancla medida recortada
 *   f3c267   análisis de julio: tres priors, T2_bw clavado en el límite
 */

import { describe, expect, it } from 'vitest';

import { fmtSenal } from 'components/admin/tricomponent/formatSenal';
import type { AnalysisHistoryItem, ModelMetric, T2StarResults } from 'types/tricomponent.types';
import {
  ajustePublicado,
  contextoPriors,
  filasDelAjuste,
  filasDeIdentificacion,
  filasDeIndices,
  filasDePools,
  filasDePriors,
  fmtPct,
  textoRoiDelTejido,
  textoSeleccionDelTejido,
  textoVistaPreviaDelOrigen,
  type FilaReporte,
} from 'components/admin/reporte-t2/filasReporte';

const resultados = (r: Partial<T2StarResults>): T2StarResults => r as unknown as T2StarResults;
const delHistorial = (m: Partial<AnalysisHistoryItem>): AnalysisHistoryItem => m as unknown as AnalysisHistoryItem;

const metrica = (
  name: string,
  t2_us: number | null,
  t2_std_us: number | null,
  fraccion_pct: number | null,
  extra: Partial<ModelMetric> = {},
): ModelMetric => ({
  name, t2_us, t2_std_us, fraccion_pct, r2: null, rmse: null, color: null, extra: {}, ...extra,
});

const fila = (etiqueta: string, valor: string, notas: string[] = [], enlace?: string): FilaReporte =>
  ({ etiqueta, valor, notas, ...(enlace ? { enlace } : {}) });

// ── t2r_20261204_151708_dd0477 ──
const TE16 = [30, 50, 100, 200, 500, 600, 800, 1000, 2500, 4000, 8000, 10000, 12200, 16000, 20000, 25000];
/** La rejilla de 12 ecos de los análisis de julio (adfd63 y f3c267). */
const TE12 = [30, 60, 100, 200, 500, 1000, 2500, 4000, 8000, 12200, 20000, 25000];
const SENAL16 = [
  9.607370913961918e-05, 8.82798260957521e-05, 9.990763183234395e-05, 9.672461624910695e-05,
  8.859232747777094e-05, 8.442694706900511e-05, 8.178671950806728e-05, 7.84921760221609e-05,
  6.252186437538307e-05, 4.935512451113262e-05, 3.347588562974124e-05, 3.501839751152147e-05,
  3.345262484799605e-05, 2.281220003492161e-05, 1.958551614910492e-05, 1.549048779782336e-05,
];
const DD0477 = resultados({
  modelo_principal: '3-Comp-CS', converged: true, fiable: false,
  params_en_tope: ['f_pw@max(1)'], pool_podado: ['BM'],
  modelo_recomendado: '2-Comp-CS', delta_aicc: 5.109444369335051,
  veredicto_modelos: "'2-Comp-CS' mejor con evidencia moderada (dAICc=5.1).",
  t2_w_us: 2629.7829505208138, t2_bm_2comp_us: 12923.65469355497, r2_bicomp: 0.9896680050506416,
  r2_tricomp: 0.9891699189291974, rmse_tricomp: 3.119900930746966e-06,
  t2_bw_us: 2104.2553033080158, t2_pw_us: 15374.617655064068, t2_bm_us: 21912.272727272724,
  fraccion_bw: 41.348684404632735, fraccion_pw: 58.65131559536727, fraccion_bm: 0,
  origen_t2_bm: 'libre', t2_bm_congelado: true, t2_bm_ancla_us: 21912.272727272724,
  serie_monotona: true, n_imagenes: 16,
  datos_te_us: TE16, datos_promedio_tejido: SENAL16,
  priors_usados: {
    origen_t2_bm: 'fijo', congelar_ancla_medida: false, t2_bm_fijo_us: 21912.272727272724,
    t2_bw_pw_split_us: 1500, delta_f_hz: 82, t2_bw_suelo_us: 30, t2_pw_techo_factor: 2,
    ventana_prior_relativa: 0.5, t2_bm_rango_fisiologico_us: [10000, 120000],
    t2_mono_factor_techo: 8, t2_mono_factor_suelo: 0.5, t2_mono_techo_absoluto_us: 300000,
    t2_pw_techo_us: 40000, t2_bw_pw_split_rango_edicion_us: [300, 30000], modo_bandas_t2: 'libre',
    t2_libre_suelo_us: 30, t2_libre_techo_us: 120000,
  },
});
const DD0477_METRICS: ModelMetric[] = [
  metrica('3-Comp+CS LSQ — Short', 2104.25530315449, 1024.0640378779972, 41.09234387676123, { amplitud: 3.965437036468214e-05 }),
  metrica('3-Comp+CS LSQ — Long', 15374.617655407672, 6242.74265580016, 58.90765612323877, { amplitud: 5.684625876372273e-05 }),
  metrica('3-Comp+CS LSQ — BM', 21912.272727272724, null, 0, { amplitud: 0, t2_congelado: true }),
  metrica('2-Comp+CS LSQ — Water', 2629.7829505208138, null, 28.92959084540938, { amplitud: 2.7514216709312175e-05 }),
  metrica('2-Comp+CS LSQ — BM', 12923.65469355497, null, 71.07040915459062, { amplitud: 6.759330436258781e-05 }),
  metrica('3-Comp+CS MLE — Short', 2104.2553033080158, 2676.643370160195, 41.348684404632735, { amplitud: 3.9918982287461873e-05 }),
  metrica('3-Comp+CS MLE — Long', 15374.617655064068, 14723.897258325615, 58.65131559536727, { amplitud: 5.6623345146272216e-05 }),
  metrica('3-Comp+CS MLE — BM', 21912.272727272724, null, 0, { amplitud: 0, t2_congelado: true }),
];
const DD0477_META = delHistorial({
  analysis_id: 't2r_20261204_151708_dd0477', algoritmo: 'cs', tipo_tejido: 'cortical', usar_alineadas: true,
  usar_mle_rician: true, modelo_principal: '3-Comp-CS', fecha_reconstruccion: '2026-09-21',
  carpeta_reconstruccion: '221657_TIBIA-20000921234058', modo_tejido: 'libre', etiqueta_roi: 'ROI 4',
  roi_indice: 3, sitio_anatomico: 'tibia', sitio_anatomico_origen: 'analisis',
  recalculo_de: 't2_20260926_114653_aa3675',
});

// ── t2_20261006_224030_578cdb ──
// El MLE que publica el análisis salió flojo (R² 0,786): agua ligada en 0 % y
// agua de poro con ±1σ más del doble de su T2*. Sin marca `t2_bm_congelado`
// ni texto de veredicto: anteriores a noviembre.
const HIBRIDO = resultados({
  modelo_principal: '3-Comp-CS', converged: true, fiable: false,
  params_en_tope: ['f_bw@min(0)'], pool_podado: null,
  modelo_recomendado: '2-Comp-CS', delta_aicc: 4.3637578654496565, veredicto_modelos: null,
  t2_w_us: null, t2_bm_2comp_us: null, r2_bicomp: null,
  r2_tricomp: 0.7857940779448376, rmse_tricomp: 9.169660270056369e-06,
  t2_bw_us: 551.895298945497, t2_pw_us: 22019.40225885755, t2_bm_us: 22015.396710683744,
  fraccion_bw: 0, fraccion_pw: 100, fraccion_bm: 87.60403481053274,
  origen_t2_bm: 'libre', t2_bm_congelado: null, t2_bm_ancla_us: 22015.396710683744,
  modelo_prior_medula: 'bi-comp', t2_medula_medido_us: 22015.396710683744,
  r2_prior_medula: 0.9857406251947162, t2_w_medula_us: 17282.39878632108,
  fraccion_grasa_medula: 82.0241115876147,
  serie_monotona: null, n_imagenes: 16,
  datos_te_us: TE16, datos_promedio_tejido: SENAL16,
  priors_usados: { ...DD0477.priors_usados, origen_t2_bm: 'roi_medula', congelar_ancla_medida: true, t2_bm_fijo_us: null },
});
const HIBRIDO_METRICS: ModelMetric[] = [
  metrica('3-Comp+CS LSQ — Short', 551.895298945497, 34160.06545394045, 100, { amplitud: 2.8708986963799106e-05 }),
  metrica('3-Comp+CS LSQ — Long', 22019.402260047915, 276.54195881591545, 0, { amplitud: 0 }),
  metrica('3-Comp+CS LSQ — BM', 22015.396710683744, null, 63.84700362039379, { amplitud: 5.070071579598033e-05, t2_congelado: true }),
  metrica('3-Comp+CS MLE — Short', 551.895298945497, null, 0, { amplitud: 0 }),
  metrica('3-Comp+CS MLE — Long', 22019.40225885755, 49192.949403630504, 100, { amplitud: 8.036598825391298e-06 }),
  metrica('3-Comp+CS MLE — BM', 22015.396710683744, null, 87.60403481053274, { amplitud: 5.679577769838211e-05, t2_congelado: true }),
  // El gráfico trae también los ajustes de la ROI de médula: no son pools del análisis.
  metrica('Marrow Prior', 20965.60975827309, 5343.633003454069, null),
  metrica('Marrow Prior Bi-Comp', 22015.396710683744, null, 82.0241115876147),
];
const HIBRIDO_META = delHistorial({
  analysis_id: 't2_20261006_224030_578cdb', algoritmo: 'cs', tipo_tejido: 'cortical', usar_alineadas: true,
  modelo_principal: '3-Comp-CS', fecha_reconstruccion: '2026-09-21',
  carpeta_reconstruccion: '221657_TIBIA-20000921234058', modo_tejido: 'circulo', etiqueta_roi: 'ROI 3',
  roi_indice: 2, sitio_anatomico: 'tibia', sitio_anatomico_origen: 'analisis',
  batch_id: 't2batch_20261006_224030_893594', batch_total: 3, recalculo_de: null,
});

// ── t2r_20260830_163949_adfd63 ──
const ADFD63 = resultados({
  modelo_principal: '3-Comp-CS', converged: true, fiable: false,
  params_en_tope: ['f_bw@min(0)'], pool_podado: null,
  modelo_recomendado: '2-Comp-CS', delta_aicc: 6.04152727534364, veredicto_modelos: null,
  r2_tricomp: 0.9737798995196327, rmse_tricomp: 4.749479399214286e-06,
  t2_bw_us: 3230.377129093613, t2_pw_us: 22780.72273725195, t2_bm_us: 30000,
  fraccion_bw: 0, fraccion_pw: 100, fraccion_bm: 27.072707922367723,
  origen_t2_bm: 'fijo', t2_bm_congelado: null, t2_bm_ancla_us: 30000,
  modelo_prior_medula: 'bi-comp', t2_medula_medido_us: 16957.40717907512,
  r2_prior_medula: 0.9899351955917821, t2_w_medula_us: 34057.213720544285,
  fraccion_grasa_medula: 70.49178877861654, aviso_prior_medula: 'medido fuera del rango fisiológico — recortado',
  n_imagenes: 12,
  datos_te_us: TE12,
  datos_promedio_tejido: [0.0001082451551490905, 1e-4, 1e-4, 1e-4, 1e-4, 9e-5, 8e-5, 7e-5, 6e-5, 5e-5, 3e-5, 2e-5],
  priors_usados: {
    origen_t2_bm: 'roi_medula', congelar_ancla_medida: true, t2_bm_fijo_us: null, t2_bw_pw_split_us: 15000,
    delta_f_hz: 82, t2_bw_suelo_us: 30, t2_pw_techo_factor: 2, ventana_prior_relativa: 0.5,
    t2_bm_rango_fisiologico_us: [30000, 120000], t2_mono_factor_techo: 8, t2_mono_factor_suelo: 0.5,
    t2_mono_techo_absoluto_us: 300000, t2_pw_techo_us: 0, t2_bw_pw_split_rango_edicion_us: [300, 30000],
    modo_bandas_t2: 'contiguas', t2_libre_suelo_us: 30, t2_libre_techo_us: 300000,
  },
});
const ADFD63_METRICS: ModelMetric[] = [
  metrica('3-Comp+CS MLE — Short', 3230.377129093613, null, 0, { amplitud: 0 }),
  metrica('3-Comp+CS MLE — Long', 22780.72273725195, 3338.865209353256, 100, { amplitud: 7.824240214791663e-05 }),
  metrica('3-Comp+CS MLE — BM', 30000, null, 27.072707922367723, { amplitud: 2.9045829622195348e-05 }),
];
const ADFD63_META = delHistorial({
  analysis_id: 't2r_20260830_163949_adfd63', algoritmo: 'cs', tipo_tejido: 'cortical', usar_alineadas: true,
  modelo_principal: '3-Comp-CS', fecha_reconstruccion: '2026-07-20',
  carpeta_reconstruccion: '210245_TIBIA-20000709164342', modo_tejido: 'pixeles', etiqueta_roi: 'Mapa T2',
  roi_indice: 0, seleccion_percentil: 70, seleccion_umbral_t2_us: 22306.421875, seleccion_n_pixeles: 38,
  sitio_anatomico: 'peroné', sitio_anatomico_origen: 'analisis',
  batch_id: 'recalc_20260830_160100', batch_total: 851, recalculo_de: 't2_20260823_152747_42c7a8',
});

// ── t2_20260724_160625_f3c267 ──
const JULIO = resultados({
  modelo_principal: '3-Comp-CS', converged: true, fiable: false,
  params_en_tope: ['T2_bw@max(1500)'], pool_podado: null,
  modelo_recomendado: '2-Comp-CS', delta_aicc: -0.18584725371368904, veredicto_modelos: null,
  r2_tricomp: 0.9951791888117121, rmse_tricomp: 1.7607958139740056e-06,
  t2_bw_us: 1500, t2_pw_us: 13246.39063613203, t2_bm_us: 50000,
  fraccion_bw: 23.505752666179486, fraccion_pw: 76.49424733382052, fraccion_bm: 10.266601371051049,
  origen_t2_bm: 'fijo', t2_bm_ancla_us: 50000, n_imagenes: 12,
  datos_te_us: TE12,
  datos_promedio_tejido: [
    7.472152188151645e-05, 7.704607112548099e-05, 7.695704950422693e-05, 7.65901766918922e-05,
    7.037899418859385e-05, 6.82886703333889e-05, 4.95231019718071e-05, 3.668390309030656e-05,
    2.530204220910001e-05, 2.718019655171352e-05, 1.269596032216214e-05, 1.133126012903701e-05,
  ],
  priors_usados: { origen_t2_bm: 'fijo', t2_bm_fijo_us: 50000, t2_bw_pw_split_us: 1500, delta_f_hz: 82 },
});
const JULIO_METRICS: ModelMetric[] = [
  metrica('3-Comp+CS MLE — Short', 1500, null, 23.505752666179486),
  metrica('3-Comp+CS MLE — Long', 13246.39063613203, 910.9095629911125, 76.49424733382052),
  metrica('3-Comp+CS MLE — BM', 50000, null, 10.266601371051049),
];
const JULIO_META = delHistorial({
  analysis_id: 't2_20260724_160625_f3c267', algoritmo: 'cs', tipo_tejido: 'cortical', usar_alineadas: true,
  modelo_principal: '3-Comp-CS', fecha_reconstruccion: '2026-07-20',
  carpeta_reconstruccion: '030611_TIBIA-20000611144936', modo_tejido: 'circulo',
  etiqueta_roi: null, roi_indice: null, sitio_anatomico: null, sitio_anatomico_origen: null,
  batch_id: null, batch_total: null, recalculo_de: null,
});

describe('identificación del análisis', () => {
  it('recálculo: de cuál es, su sitio y su ROI', () => {
    const filas = filasDeIdentificacion(DD0477_META);
    expect(filas).toEqual([
      fila('Tipo de análisis', 'Recálculo'),
      // El original tiene su propio reporte: el id lleva a él.
      fila('Recálculo de', 't2_20260926_114653_aa3675', [], '/admin/reporte-t2/t2_20260926_114653_aa3675'),
      fila('Sitio anatómico del análisis', 'Tibia (declarado en el análisis)'),
      fila('ROI del tejido', 'ROI 4 · polígono libre'),
      fila('Carpeta recon.', '221657_TIBIA-20000921234058'),
      fila('Fecha / hora recon.', '2026-09-21 · 22:16:57'),
      fila('Algoritmo', 'CS'),
      fila('Imágenes alineadas', 'Sí'),
      fila('Tipo de tejido', 'Cortical'),
    ]);
  });

  it('original lanzado en lote', () => {
    expect(filasDeIdentificacion(HIBRIDO_META).slice(0, 4)).toEqual([
      fila('Tipo de análisis', 'Análisis original'),
      fila('Lote de lanzamiento', '3 análisis lanzados juntos · t2batch_20261006_224030_893594'),
      fila('Sitio anatómico del análisis', 'Tibia (declarado en el análisis)'),
      fila('ROI del tejido', 'ROI 3 · círculo'),
    ]);
  });

  it('recálculo masivo por píxeles del mapa T2', () => {
    expect(filasDeIdentificacion(ADFD63_META).slice(0, 6)).toEqual([
      fila('Tipo de análisis', 'Recálculo'),
      fila('Recálculo de', 't2_20260823_152747_42c7a8', [], '/admin/reporte-t2/t2_20260823_152747_42c7a8'),
      fila('Lote de lanzamiento', '851 recálculos lanzados juntos · recalc_20260830_160100'),
      fila('Sitio anatómico del análisis', 'Peroné (declarado en el análisis)'),
      fila('ROI del tejido', 'Mapa T2 · píxeles con decaimiento rápido · percentil 70 · 38 píxeles · T2 ≤ 22306 µs'),
      fila('Carpeta recon.', '210245_TIBIA-20000709164342'),
    ]);
  });

  it('análisis de julio: sin sitio, sin etiqueta de ROI, sin lote — no se inventa ninguno', () => {
    expect(filasDeIdentificacion(JULIO_META)).toEqual([
      fila('Tipo de análisis', 'Análisis original'),
      fila('Sitio anatómico del análisis', 'no declarado en el análisis'),
      fila('ROI del tejido', 'círculo'),
      fila('Carpeta recon.', '030611_TIBIA-20000611144936'),
      fila('Fecha / hora recon.', '2026-07-20 · 03:06:11'),
      fila('Algoritmo', 'CS'),
      fila('Imágenes alineadas', 'Sí'),
      fila('Tipo de tejido', 'Cortical'),
    ]);
  });

  it('lote de uno, o sin total guardado', () => {
    const base = { ...JULIO_META, modo_tejido: 'circulo' };
    expect(filasDeIdentificacion(delHistorial({ ...base, batch_id: 'b1', batch_total: 1 }))[1])
      .toEqual(fila('Lote de lanzamiento', '1 análisis en lote · b1'));
    expect(filasDeIdentificacion(delHistorial({ ...base, batch_id: 'b2', batch_total: null }))[1])
      .toEqual(fila('Lote de lanzamiento', 'en lote · b2'));
  });

  it('el sitio heredado del registro se dice', () => {
    const filas = filasDeIdentificacion(delHistorial({ ...JULIO_META, sitio_anatomico: 'peroné', sitio_anatomico_origen: 'registro' }));
    expect(filas[1]).toEqual(fila('Sitio anatómico del análisis', 'Peroné (del registro del sujeto)'));
  });

  it('sin historial no hay filas', () => {
    expect(filasDeIdentificacion(null)).toEqual([]);
  });
});

describe('cómo se eligió el tejido', () => {
  it('los tres modos de la base', () => {
    expect(textoSeleccionDelTejido(DD0477_META)).toBe('polígono libre');
    expect(textoSeleccionDelTejido(HIBRIDO_META)).toBe('círculo');
    expect(textoSeleccionDelTejido(ADFD63_META))
      .toBe('píxeles con decaimiento rápido · percentil 70 · 38 píxeles · T2 ≤ 22306 µs');
  });

  it('las líneas de segmentación se distinguen del mapa T2', () => {
    expect(textoSeleccionDelTejido({ modo_tejido: 'pixeles', seleccion_origen: 'lineas_segmentacion', seleccion_n_pixeles: 120 }))
      .toBe('píxeles de las líneas de segmentación · 120 píxeles');
  });

  it('sin modo guardado no se afirma nada; un modo nuevo se muestra tal cual', () => {
    expect(textoSeleccionDelTejido({ modo_tejido: null })).toBeNull();
    expect(textoRoiDelTejido(delHistorial({ modo_tejido: null, roi_indice: 1 }))).toBe('ROI 2');
    expect(textoSeleccionDelTejido({ modo_tejido: 'nuevo' })).toBe('nuevo');
  });
});

describe('el ajuste: modelo, fiabilidad y veredicto', () => {
  it('dd0477: las filas en su orden', () => {
    expect(filasDelAjuste(DD0477, DD0477_META, DD0477_METRICS).map((f) => f.etiqueta)).toEqual([
      'Modelo principal', 'Ajuste publicado por', 'Convergencia', 'Fiabilidad del ajuste',
      'Modelo recomendado (AICc)', 'Poda por AICc', 'N.º de imágenes',
    ]);
  });

  it('el modelo con su nombre, y qué ajuste publicó los valores', () => {
    const filas = filasDelAjuste(DD0477, DD0477_META, DD0477_METRICS);
    expect(filas[0]).toEqual(fila('Modelo principal', '3-Comp-CS (tricomponente)'));
    expect(filas[1]).toEqual(fila('Ajuste publicado por', 'máxima verosimilitud (MLE)'));
    expect(filas[2]).toEqual(fila('Convergencia', '✓ Convergió'));
    expect(ajustePublicado(DD0477, DD0477_METRICS)).toBe('MLE');
  });

  it('la fiabilidad dice qué marca hay y qué pool dejó sin señal', () => {
    const f = filasDelAjuste(DD0477, DD0477_META, DD0477_METRICS)[3];
    expect(f.valor).toBe('⚠ NO FIABLE — 1 parámetro en el límite');
    expect(f.notas).toHaveLength(1);
    expect(f.notas[0]).toContain('f_pw en el máximo (1)');
    expect(f.notas[0]).toContain('el pool de médula (BM) quedó sin señal');
    expect(f.notas[0]).toContain('es la marca que deja la poda por parsimonia');
  });

  it('el veredicto con su escala, los T2* del bi-componente y sin nota cuando está guardado', () => {
    const f = filasDelAjuste(DD0477, DD0477_META, DD0477_METRICS)[4];
    expect(f.valor).toBe(
      '2-Comp-CS (bi-componente)  ·  ΔAICc = +5.11  ·  evidencia moderada a favor del bi-componente  ·  '
      + 'T2* agua 2.630 ms / médula 12.92 ms',
    );
    expect(f.notas).toEqual([]);
  });

  it('poda y número de imágenes', () => {
    const filas = filasDelAjuste(DD0477, DD0477_META, DD0477_METRICS);
    expect(filas[5]).toEqual(fila('Poda por AICc', 'Pool BM eliminado por parsimonia (ΔAICc ≤ 2, fracción fijada en 0)'));
    expect(filas[6]).toEqual(fila('N.º de imágenes', '16'));
  });

  it('sin texto de veredicto guardado: se deduce y se dice', () => {
    // 4 127 de los 4 501 análisis de la base guardan los números y no la frase.
    const f = filasDelAjuste(HIBRIDO, HIBRIDO_META, HIBRIDO_METRICS).find((x) => x.etiqueta === 'Modelo recomendado (AICc)')!;
    expect(f.valor).toBe('2-Comp-CS (bi-componente)  ·  ΔAICc = +4.36  ·  evidencia moderada a favor del bi-componente');
    expect(f.notas).toEqual([
      'El criterio de información recomienda el bi-componente (ΔAICc = +4.36 a su favor): evidencia moderada.'
      + ' — deducido del ΔAICc y del modelo recomendado: este análisis no guardó el texto del veredicto.',
    ]);
  });

  it('ΔAICc ligeramente a favor del tricomponente: no se distinguen y gana el simple', () => {
    const f = filasDelAjuste(JULIO, JULIO_META, JULIO_METRICS).find((x) => x.etiqueta === 'Modelo recomendado (AICc)')!;
    expect(f.valor).toContain('ΔAICc = −0.19');
    expect(f.valor).toContain('los modelos no se distinguen (ΔAICc < 2): por parsimonia se recomienda el bi-componente');
    // Sin amplitudes guardadas del bi-componente no hay T2* que poner al lado.
    expect(f.valor).not.toContain('T2* agua');
  });

  it('no fiable sin causa guardada: se dice, no se inventa', () => {
    // 20 análisis de la base están marcados no fiables sin ninguna marca.
    const f = filasDelAjuste(resultados({ ...DD0477, fiable: false, params_en_tope: [] }), DD0477_META, DD0477_METRICS)
      .find((x) => x.etiqueta === 'Fiabilidad del ajuste')!;
    expect(f.valor).toBe('⚠ NO FIABLE');
    expect(f.notas).toEqual(['Marcado como no fiable; el análisis no guardó la causa.']);
  });

  it('fiable sin parámetros en el límite; y sin la marca de fiabilidad pero con límites', () => {
    const metrics = DD0477_METRICS.filter((m) => m.t2_us !== 1500);
    const fiable = filasDelAjuste(resultados({ ...JULIO, fiable: true, params_en_tope: [] }), JULIO_META, metrics)
      .find((x) => x.etiqueta === 'Fiabilidad del ajuste')!;
    expect(fiable).toEqual(fila('Fiabilidad del ajuste', '✓ Ningún parámetro en el límite'));
    const sinMarca = filasDelAjuste(resultados({ ...JULIO, fiable: null }), JULIO_META, JULIO_METRICS)
      .find((x) => x.etiqueta === 'Fiabilidad del ajuste')!;
    expect(sinMarca.valor).toBe('⚠ 1 parámetro en el límite — el análisis no guardó la marca de fiabilidad');
    expect(sinMarca.notas[0]).toContain('T2_bw en el máximo (1500 µs)');
  });

  it('la serie que no decae avisa; sin poda no hay fila de poda', () => {
    const filas = filasDelAjuste(
      resultados({ ...HIBRIDO, serie_monotona: false, aviso_decaimiento: 'sube en los ecos 3 y 4' }),
      HIBRIDO_META, HIBRIDO_METRICS);
    const decae = filas.find((x) => x.etiqueta === 'Decaimiento de la serie')!;
    expect(decae.valor).toBe('⚠ La señal no decrece de forma monótona');
    expect(decae.notas).toEqual(['sube en los ecos 3 y 4']);
    expect(filas.some((x) => x.etiqueta === 'Poda por AICc')).toBe(false);
  });

  it('sin resultados no hay filas', () => {
    expect(filasDelAjuste(null, DD0477_META, DD0477_METRICS)).toEqual([]);
  });
});

describe('el ajuste que publicó los valores', () => {
  it('se reconoce por el número: el LSQ cuando el MLE no dio ese valor', () => {
    const soloLsq = JULIO_METRICS.map((m) => ({ ...m, name: m.name.replace('MLE', 'LSQ') }));
    expect(ajustePublicado(JULIO, soloLsq)).toBe('LSQ');
    expect(filasDelAjuste(JULIO, JULIO_META, soloLsq)[1]).toEqual(fila('Ajuste publicado por', 'mínimos cuadrados (LSQ)'));
  });

  it('sin gráfico guardado no se afirma cuál fue', () => {
    expect(ajustePublicado(JULIO, null)).toBeNull();
    const filas = filasDelAjuste(JULIO, JULIO_META, null);
    expect(filas.some((x) => x.etiqueta === 'Ajuste publicado por')).toBe(false);
  });
});

describe('los priors por lo que hicieron', () => {
  it('dd0477: tres actuaron y el resto queda con su motivo', () => {
    const ctx = contextoPriors(DD0477, DD0477_META, DD0477_METRICS);
    expect(ctx).toEqual({ esCortical: true, anclaMedida: false, congelado: true });
    const filas = filasDePriors(DD0477, ctx);
    expect(filas.map((f) => f.etiqueta)).toEqual([
      'Priors que actuaron en el ajuste',
      'Priors sin efecto · anulados por el modo de bandas libres',
      'Priors sin efecto · no aplica: sólo con ancla medida en la ROI',
      'Priors sin efecto · no consultado en este ajuste',
      'Priors sin efecto · no entra en el ajuste',
    ]);
    expect(filas[0].valor).toBe('Modo de bandas LIBRE — T2* ∈ [0.03, 120] ms  ·  T2* médula (ancla) 21.9 ms (fijado)  ·  Δf agua-grasa 82.0 Hz');
    expect(filas[1].valor).toBe('frontera BW/PW (1.50 ms)  ·  suelo ultracorto (30 µs)  ·  techo PW (split × 2.0)  ·  tope explícito PW (40.0 ms)');
    expect(filas[2].valor).toBe('ventana prior BM (± 0.50)  ·  congelar el ancla medida (no)');
    expect(filas[3].valor).toBe('rango fisiológico BM (10–120 ms)');
    expect(filas[4].valor).toBe('edición frontera BW/PW (0.3–30 ms)');
    expect(filas.every((f) => f.notas.length === 0)).toBe(true);
  });

  it('el contexto sale del análisis: ancla medida y congelada en el híbrido', () => {
    expect(contextoPriors(HIBRIDO, HIBRIDO_META, HIBRIDO_METRICS)).toEqual({ esCortical: true, anclaMedida: true, congelado: true });
    // En un análisis de tejido no cortical el mono sí es el modelo.
    expect(contextoPriors(
      resultados({ ...JULIO, modelo_principal: 'Mono' }), delHistorial({ ...JULIO_META, tipo_tejido: 'medula' }), JULIO_METRICS).esCortical)
      .toBe(false);
    // Sin historial se mira el modelo publicado.
    expect(contextoPriors(resultados({ ...JULIO, modelo_principal: 'Mono' }), null, null).esCortical).toBe(false);
  });

  it('sin priors guardados se dice', () => {
    expect(filasDePriors(resultados({ priors_usados: null }), contextoPriors(DD0477, DD0477_META, DD0477_METRICS))).toEqual([
      fila('Priors del ajuste', 'no registrados en este análisis'),
    ]);
  });
});

describe('los tres pools con su lectura', () => {
  it('dd0477: σ mayor que el T2*, médula podada y congelada', () => {
    expect(filasDePools(DD0477, DD0477_METRICS, DD0477_META)).toEqual([
      fila('T2* BW (agua ligada) · Cortical', '2.104 ± 2.677 ms  ·  frac 41.3 %', ['±1σ > T2*: el ajuste no lo restringe']),
      fila('T2* PW (agua de poro) · Cortical', '15.375 ± 14.724 ms  ·  frac 58.7 %', ['en el límite: f_pw en el máximo (1)']),
      fila('T2* BM (médula) · Cortical', '21.912 ms  ·  frac 0.0 %', [
        'podado: la fracción quedó fijada en 0 por parsimonia',
        'congelado: fijado en el ancla, sin ajuste',
        'en el límite: f_pw en el máximo (1)',
      ]),
      fila('Origen del T2* de médula', 'congelado en el ancla fija declarada antes de ajustar — no se ajustó'),
      fila('Ancla de T2* de médula', '21.91 ms — congelada: no se ajustó (5 parámetros libres)'),
    ]);
  });

  it('578cdb: agua ligada vacía, agua de poro sin restricción, médula congelada en la medida', () => {
    expect(filasDePools(HIBRIDO, HIBRIDO_METRICS, HIBRIDO_META)).toEqual([
      fila('T2* BW (agua ligada) · Cortical', '0.552 ms  ·  frac 0.0 %', [
        'vacío: menos de 0.5 % de la señal; su T2* no es medible',
        'en el límite: f_bw en el mínimo (0)',
      ]),
      fila('T2* PW (agua de poro) · Cortical', '22.019 ± 49.193 ms  ·  frac 12.4 %', ['±1σ > T2*: el ajuste no lo restringe']),
      fila('T2* BM (médula) · Cortical', '22.015 ms  ·  frac 87.6 %', ['congelado: fijado en el ancla, sin ajuste']),
      fila('Origen del T2* de médula', 'congelado en el ancla medida en la ROI de médula del propio sujeto — no se ajustó'),
      fila('Ancla de T2* de médula', '22.02 ms — congelada: no se ajustó (5 parámetros libres)'),
      fila('Ancla medida — modelo', 'bi-componente: agua de médula + grasa con desplazamiento químico'),
      fila('Ancla medida — T2* de médula (pool lento), antes del recorte fisiológico', '22.02 ms'),
      fila('Ancla medida — R² del ajuste de la ROI de médula', '0.9857'),
      fila('Ancla medida — T2* del agua de médula (pool rápido)', '17.28 ms'),
      fila('Ancla medida — fracción de la señal lenta en la ROI', '82.0 %'),
    ]);
  });

  it('adfd63: el ancla medida se recortó, y el aviso viaja', () => {
    const filas = filasDePools(ADFD63, ADFD63_METRICS, ADFD63_META);
    expect(filas.slice(0, 3)).toEqual([
      fila('T2* BW (agua ligada) · Cortical', '3.230 ms  ·  frac 0.0 %', [
        'vacío: menos de 0.5 % de la señal; su T2* no es medible',
        'en el límite: f_bw en el mínimo (0)',
      ]),
      fila('T2* PW (agua de poro) · Cortical', '22.781 ± 3.339 ms  ·  frac 72.9 %'),
      fila('T2* BM (médula) · Cortical', '30.000 ms  ·  frac 27.1 %', ['congelado: fijado en el ancla, sin ajuste']),
    ]);
    expect(filas.at(-1)).toEqual(fila('Ancla medida — aviso', '⚠ medido fuera del rango fisiológico — recortado'));
  });

  it('el propio T2* en el límite va pegado al número —es lo que se copia—', () => {
    // t2_20260724_160625_f3c267: 49 de 80 análisis tenían T2_bm clavado en un tope.
    const [bw, pw, bm] = filasDePools(JULIO, JULIO_METRICS, JULIO_META);
    expect(bw).toEqual(fila('T2* BW (agua ligada) · Cortical', '1.500 ms [T2_bw EN EL MÁXIMO 1500 µs — NO ES UNA MEDIDA]  ·  frac 21.1 %'));
    // No se repite abajo como «en el límite»: ya está dicho al lado del número.
    expect(bw.notas).toEqual([]);
    expect(pw).toEqual(fila('T2* PW (agua de poro) · Cortical', '13.246 ± 0.911 ms  ·  frac 68.6 %'));
    expect(bm).toEqual(fila('T2* BM (médula) · Cortical', '50.000 ms  ·  frac 10.3 %', ['congelado: fijado en el ancla, sin ajuste']));
  });

  it('un límite propio y otro de fracción: el propio arriba, el otro abajo, en su orden', () => {
    const r = resultados({ ...JULIO, params_en_tope: ['f_bw@max(1)', 'T2_pw@max(40000)'] });
    const [, pw] = filasDePools(r, JULIO_METRICS, JULIO_META);
    expect(pw.valor).toBe('13.246 ± 0.911 ms [T2_pw EN EL MÁXIMO 40000 µs — NO ES UNA MEDIDA]  ·  frac 68.6 %');
    expect(pw.notas).toEqual(['en el límite: f_bw en el máximo (1)']);
  });

  it('sin historial las etiquetas no llevan tejido', () => {
    expect(filasDePools(JULIO, JULIO_METRICS, null)[0].etiqueta).toBe('T2* BW (agua ligada)');
  });
});

describe('índices derivados, calidad y mono', () => {
  it('dd0477: porosidad de las amplitudes, PI con el eco canónico, R² y RMSE relativos', () => {
    const filas = filasDeIndices(DD0477, DD0477_METRICS, DD0477_META);
    const ampShort = 3.9918982287461873e-05;
    const ampLong = 5.6623345146272216e-05;
    const pi = (SENAL16[12] / SENAL16[0]) * 100;
    expect(filas).toEqual([
      fila('Porosidad · S_short / (S_short + S_long)', `${((ampShort / (ampShort + ampLong)) * 100).toFixed(1)} %`),
      fila('PI clásico dual-eco', `${pi.toFixed(2)} %  ·  S(12.2 ms) / S(30 µs) · 100`),
      fila('R² tri-componente', '0.9892'),
      fila('RMSE tri-componente', `${fmtSenal(3.119900930746966e-06 / SENAL16[0], 4)} · S/S₀`),
      fila('R² bi-componente', '0.9897'),
      fila('Ajuste mono-exponencial', 'no se publica en tejido cortical: no es el modelo del hueso (sólo corre como referencia del ajuste)'),
    ]);
    expect(pi.toFixed(2)).toBe('34.82');
  });

  it('la porosidad no se calcula sobre un pool de agua vacío', () => {
    // adfd63: el agua ligada está en 0 % — el cociente describiría el hueco del ajuste.
    const f = filasDeIndices(ADFD63, ADFD63_METRICS, ADFD63_META)[0];
    expect(f.valor).toBe('sin calcular — uno de los dos pools de agua quedó con menos de 0.5 % de la señal');
  });

  it('análisis viejo sin los números del bi-componente: no hay fila de su R²', () => {
    const filas = filasDeIndices(JULIO, JULIO_METRICS, JULIO_META);
    expect(filas.map((f) => f.etiqueta)).toEqual([
      'Porosidad · S_short / (S_short + S_long)', 'PI clásico dual-eco', 'R² tri-componente',
      'RMSE tri-componente', 'Ajuste mono-exponencial',
    ]);
    expect(filas[0].valor).toBe('23.5 %');
    // Sin preferencia guardada en el navegador: el eco largo canónico de 12,2 ms.
    const senal = JULIO.datos_promedio_tejido!;
    expect(filas[1]).toEqual(fila(
      'PI clásico dual-eco',
      `${((senal[9] / senal[0]) * 100).toFixed(2)} %  ·  S(12.2 ms) / S(30 µs) · 100`,
    ));
  });

  it('con menos de dos ecos guardados no hay PI dual-eco', () => {
    const filas = filasDeIndices(resultados({ ...JULIO, datos_te_us: [30] }), JULIO_METRICS, JULIO_META);
    expect(filas.some((f) => f.etiqueta === 'PI clásico dual-eco')).toBe(false);
  });

  it('tejido no cortical: el mono-exponencial es un resultado y se publica', () => {
    const filas = filasDeIndices(
      resultados({
        modelo_principal: 'Mono', t2_mono_us: 12200, r2_mono: 0.99, rmse_mono: 5e-7, datos_promedio_tejido: [1e-4],
      }),
      [], delHistorial({ ...JULIO_META, tipo_tejido: 'medula', modelo_principal: 'Mono' }));
    expect(filas).toEqual([
      fila('T2* mono-exponencial · Médula', '12.200 ms'),
      fila('R² mono', '0.9900'),
      fila('RMSE mono', `${fmtSenal(5e-3, 4)} · S/S₀`),
    ]);
  });
});

describe('los porcentajes tal como viajan', () => {
  it('un 0,8 % real no se convierte en 80 %', () => {
    expect(fmtPct(0.809)).toBe('0.8 %');
    expect(fmtPct(41.348684404632735)).toBe('41.3 %');
    expect(fmtPct(87.60403481053274)).toBe('87.6 %');
    expect(fmtPct(null)).toBe('—');
    expect(fmtPct(Number.NaN)).toBe('—');
  });
});

describe('la vista previa de un recálculo', () => {
  it('dice que la imagen es la del análisis original: un recálculo no guarda una propia', () => {
    const texto = textoVistaPreviaDelOrigen(delHistorial({ recalculo_de: 't2_20260926_114653_aa3675' }));
    expect(texto).toContain('análisis original');
    expect(texto).toContain('no guarda una propia');
    // No nombra el id: en una cadena de dos saltos el dueño de la imagen es el
    // original del final, no el recálculo intermedio.
    expect(texto).not.toContain('aa3675');
  });

  it('en un análisis original no se dice nada', () => {
    expect(textoVistaPreviaDelOrigen(delHistorial({ recalculo_de: null }))).toBeNull();
    expect(textoVistaPreviaDelOrigen(delHistorial({ recalculo_de: '  ' }))).toBeNull();
    expect(textoVistaPreviaDelOrigen(delHistorial({}))).toBeNull();
    expect(textoVistaPreviaDelOrigen(null)).toBeNull();
  });
});
