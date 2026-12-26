/**
 * llmPromptBuilder (mapas-t2)
 * ============================
 * Construye el prompt y el `context` que el frontend manda a la API LLM
 * desde la página `/admin/mapas-t2`, sobre la tabla comparativa
 * "Métrica | Total | Water | Fat".
 *
 * Sigue el plan documentado en `documentacion/context-llm-mapas-t2.md`
 * (§4 prompt, §4.b context, §17 guardas de overflow para tabla pixel-wise).
 *
 * Hay UNA sola plantilla (a diferencia de tricomponente que tiene dos):
 * comparativa Total/Water/Fat sobre la misma máscara cortical.
 */

import type { ComparisonResponse, ComparisonRow } from 'types/mapasT2.types';


// ── Tipos públicos ────────────────────────────────────────────────────────────

export interface MapasT2Meta {
  t2Id?: string;
  t2WaterId?: string;
  t2FatId?: string;
  segmentationId?: string;
  pacienteId?: string;
  date?: string;
  folder?: string;
  algoritmo?: string;
  // Modelos opcionales por mapa (para incluir en el prompt si están disponibles)
  modeloTotal?: string;
  modeloWater?: string;
  modeloFat?: string;
}


// ── Cache key ────────────────────────────────────────────────────────────────

/**
 * `cmp:{t2_id||_}:{t2w_id||_}:{t2f_id||_}` — ver §2 del doc.
 * Determinístico, estable entre sesiones, cambia si se regenera cualquier mapa.
 */
export function mapasT2CacheKey(
  t2Id?: string | null,
  t2WaterId?: string | null,
  t2FatId?: string | null,
): string {
  return `cmp:${t2Id || '_'}:${t2WaterId || '_'}:${t2FatId || '_'}`;
}


// ── Formato con marcas de overflow / saturación ──────────────────────────────

/**
 * Detecta condiciones físicamente imposibles para hueso cortical a 0.55 T y
 * las marca con `⚠ ...` antes de inyectarse al prompt. El modelo recibe el
 * texto literal con la advertencia y por lo tanto no puede reportar el valor
 * crudo como hallazgo fisiológico.
 *
 * Reglas (ver §17.a del doc):
 *   • > 10^9 µs   → overflow numérico (T2 → ∞)
 *   • == 200000   → saturado contra el upper bound del optimizador
 *   • NaN / null  → faltante
 *   • |v| < 1     → sospechoso (T2 nulo en píxel real)
 */
export function fmtMapasT2Overflow(v: unknown, isIntegerMetric = false): string {
  if (v === null || v === undefined) return '— (faltante)';
  const n = typeof v === 'number' ? v : Number(v);
  if (!Number.isFinite(n)) return '— (NaN)';
  if (isIntegerMetric) return Math.round(n).toLocaleString('es-CL');
  if (Math.abs(n) > 1e9) return `${n.toExponential(2)}  ⚠ (probable overflow)`;
  if (Math.abs(n - 200_000) < 0.01) return `${n.toFixed(2)}  ⚠ (saturado al upper bound 200 ms)`;
  return n.toFixed(2);
}

function isIntegerMetric(metric: string): boolean {
  return metric === 'n_pixels_cortical' || metric === 'n_pixels_fitted';
}


// ── Detección de anomalías para banderita UI ─────────────────────────────────

export interface MapasT2AnomalyReport {
  count: number;
  reasons: string[];
}

/**
 * Recorre la comparison y aplica las reglas de §17:
 *   1. Cualquier T2 > 200 ms (200000 µs) en hueso cortical → físicamente inválido.
 *   2. p75 o p95 == 200000 → saturación.
 *   3. mean / median > 5 (asimetría extrema) → outliers degradan el promedio.
 *   4. R² < 0.5 → ajuste pobre.
 *   5. n_fitted < 70% de n_cortical → muchos píxeles no convergieron.
 *   6. NaN o overflow > 1e9.
 */
export function detectMapasT2Anomalies(cmp: ComparisonResponse | null): MapasT2AnomalyReport {
  const reasons: string[] = [];
  if (!cmp) return { count: 0, reasons };

  const byMetric = new Map<string, ComparisonRow>();
  for (const r of cmp.rows) byMetric.set(r.metrica, r);

  const cols: Array<{ key: 'total' | 'water' | 'fat'; label: string; present: boolean }> = [
    { key: 'total', label: 'Total', present: !!cmp.t2_id },
    { key: 'water', label: 'Water', present: !!cmp.t2_water_id },
    { key: 'fat',   label: 'Fat',   present: !!cmp.t2_fat_id },
  ];

  const num = (v: unknown): number | null => {
    if (v === null || v === undefined) return null;
    const n = typeof v === 'number' ? v : Number(v);
    return Number.isFinite(n) ? n : null;
  };

  for (const c of cols) {
    if (!c.present) continue;
    const mean   = num(byMetric.get('t2_mean_us')?.[c.key]);
    const median = num(byMetric.get('t2_median_us')?.[c.key]);
    const p75    = num(byMetric.get('t2_p75_us')?.[c.key]);
    const p95    = num(byMetric.get('t2_p95_us')?.[c.key]);
    const r2     = num(byMetric.get('r2_mean')?.[c.key]);
    const std    = num(byMetric.get('t2_std_us')?.[c.key]);
    const nCort  = num(byMetric.get('n_pixels_cortical')?.[c.key]);
    const nFit   = num(byMetric.get('n_pixels_fitted')?.[c.key]);

    if (mean != null && Math.abs(mean) > 1e9)
      reasons.push(`${c.label}: t2_mean_us = ${mean.toExponential(2)} (overflow numérico)`);
    if (p95 != null && Math.abs(p95) > 1e9)
      reasons.push(`${c.label}: t2_p95_us = ${p95.toExponential(2)} (overflow numérico)`);
    if (mean != null && mean > 200_000 && Number.isFinite(mean) && Math.abs(mean) < 1e9)
      reasons.push(`${c.label}: t2_mean_us = ${mean.toFixed(0)} µs supera el rango físico de cortical (>200 ms)`);
    if (p75 != null && Math.abs(p75 - 200_000) < 0.01)
      reasons.push(`${c.label}: t2_p75_us saturado contra el upper bound 200 ms`);
    if (p95 != null && Math.abs(p95 - 200_000) < 0.01)
      reasons.push(`${c.label}: t2_p95_us saturado contra el upper bound 200 ms`);
    if (mean != null && median != null && median > 0 && Math.abs(mean / median) > 5)
      reasons.push(`${c.label}: media (${mean.toExponential(2)}) >> mediana (${median.toFixed(0)}) — outliers extremos`);
    if (r2 != null && r2 < 0.5)
      reasons.push(`${c.label}: R² = ${r2.toFixed(2)} muy bajo — el modelo no describe la señal`);
    if (std === null)
      reasons.push(`${c.label}: t2_std_us no calculable (NaN — indica overflow en la distribución)`);
    if (nCort != null && nFit != null && nCort > 0 && nFit / nCort < 0.7)
      reasons.push(`${c.label}: sólo ${nFit}/${nCort} píxeles ajustaron (${((nFit/nCort)*100).toFixed(0)}%)`);
  }

  return { count: reasons.length, reasons };
}


// ── Formato de la tabla markdown ─────────────────────────────────────────────

function renderComparisonMarkdownTable(cmp: ComparisonResponse): string {
  const cols: Array<{ key: 'total' | 'water' | 'fat'; label: string; present: boolean }> = [
    { key: 'total', label: 'Total', present: !!cmp.t2_id },
    { key: 'water', label: 'Water', present: !!cmp.t2_water_id },
    { key: 'fat',   label: 'Fat',   present: !!cmp.t2_fat_id },
  ];
  const presentCols = cols.filter(c => c.present);
  if (presentCols.length === 0) return '(sin columnas — ningún mapa disponible)';

  const header = '| Métrica           | ' + presentCols.map(c => c.label.padEnd(40)).join(' | ') + ' |';
  const sep    = '|-------------------|' + presentCols.map(() => '-'.repeat(42)).join('|') + '|';

  const rows = cmp.rows.map(row => {
    const isInt = isIntegerMetric(row.metrica);
    const cells = presentCols.map(c => fmtMapasT2Overflow(row[c.key], isInt).padEnd(40));
    return `| ${row.metrica.padEnd(17)} | ${cells.join(' | ')} |`;
  });

  return [header, sep, ...rows].join('\n');
}


// ── Prompt principal ────────────────────────────────────────────────────────

export function buildMapasT2Prompt(
  cmp: ComparisonResponse,
  meta: MapasT2Meta,
): string {
  const tableMd = renderComparisonMarkdownTable(cmp);
  const anomalies = detectMapasT2Anomalies(cmp);
  const anomaliesBlock = anomalies.count === 0
    ? '(no se detectaron anomalías numéricas evidentes en el pre-chequeo del frontend)'
    : anomalies.reasons.map(r => `  • ${r}`).join('\n');

  return `Eres un asistente científico que ayuda a investigadores de MRI a interpretar
mapas T2* de hueso cortical. Analizá la tabla comparativa siguiente y entregá
un pre-análisis estructurado en español.

CONTEXTO DEL ESTUDIO
- Paciente: ${meta.pacienteId ?? '—'}
- Reconstrucción: ${meta.date ?? '—'} / ${meta.folder ?? '—'}
- Algoritmo: ${meta.algoritmo ?? '—'}
- Segmentación cortical: ${meta.segmentationId ?? '—'}
- Mapas analizados (sobre la misma máscara cortical):
    · T2 Total:  ${meta.t2Id      ?? '—'}     (modelo: ${meta.modeloTotal ?? '—'})
    · T2 Water:  ${meta.t2WaterId ?? '—'}     (modelo: ${meta.modeloWater ?? '—'})
    · T2 Fat:    ${meta.t2FatId   ?? '—'}     (modelo: ${meta.modeloFat   ?? '—'})

TABLA COMPARATIVA
${tableMd}

REFERENCIA RÁPIDA DE T2* TÍPICOS A 0.55 T (hueso cortical)
- Bound water     ~ 100-500 µs
- Pore water      ~ 1-3 ms (= 1000-3000 µs)
- Marrow fat      ~ 30-120 ms (= 30000-120000 µs)
- Total cortical sano: 200-700 µs (mediana)

PRE-CHEQUEO DE ANOMALÍAS NUMÉRICAS (computado por el frontend)
${anomaliesBlock}

GUÍA DE VALIDACIÓN PREVIA
Antes de interpretar fisiológicamente los valores, verificá su plausibilidad:

1. Cualquier T2* > 200000 µs (200 ms) en hueso cortical es FÍSICAMENTE INVÁLIDO
   y casi siempre indica:
     · Overflow del optimizador (T2 → ∞).
     · Píxeles que tocaron el upper bound del ajuste (200 ms).
     · Contaminación severa de tejido blando no segmentado.

2. Si t2_p75 o t2_p95 son EXACTAMENTE iguales (p.ej. ambos 200000.00), el
   optimizador se clipeó contra el límite superior — el ajuste no es
   confiable en esos píxeles.

3. Si la media difiere de la mediana en > 5×, hay outliers extremos.
   Reportar la MEDIANA como valor de referencia, NO la media.

4. R² < 0.5 indica que el modelo mono no describe la señal — sugerir
   re-correr con \`mono-fat\` o revisar la segmentación cortical.

5. n_pixels_fitted << n_pixels_cortical (< 70%) indica que muchos píxeles
   no convergieron — la segmentación puede estar incluyendo demasiado
   tejido fuera del hueso.

REGLA DE ORO: si un valor parece físicamente imposible, REPORTALO COMO
ARTEFACTO DE AJUSTE, no como hallazgo fisiológico. No intentes interpretar
clínicamente lo que es un fallo numérico.

TAREA
1. Interpretación rápida de los valores (qué dicen sobre el tejido), usando
   la MEDIANA cuando la media esté contaminada por outliers.
2. Consistencia entre Total / Water / Fat:
   - ¿Water y Total reportan T2 cercanos? Diferencias > 100 µs sugieren
     contaminación de grasa que el modelo no separó bien.
   - ¿El Fat es del orden de marrow (30-120 ms)? Si no, revisar la
     separación hmrGC.
3. Hallazgos potencialmente relevantes (T2 fuera de rango, R² bajo,
   n_pixels_fitted << n_pixels_cortical).
4. Sugerencias concretas de pasos siguientes (refinar segmentación,
   re-correr con modelo mono-fat, comparar con baseline).

Sé conciso (≤ 350 palabras), técnico y NO inventes cifras que no estén
en la tabla. Cerrá con la nota:
"Pre-análisis automatizado — aproximación de resultados de investigación."
`;
}


// ── Context (se persiste como context.json en disco) ─────────────────────────

export function buildMapasT2Context(
  cmp: ComparisonResponse,
  meta: MapasT2Meta,
): Record<string, unknown> {
  const anomalies = detectMapasT2Anomalies(cmp);
  return {
    consumer_ref: mapasT2CacheKey(meta.t2Id, meta.t2WaterId, meta.t2FatId),
    kind: 'mapas-t2-comparison',
    paciente_id: meta.pacienteId ?? null,
    date: meta.date ?? null,
    folder: meta.folder ?? null,
    algoritmo: meta.algoritmo ?? null,
    segmentation_id: meta.segmentationId ?? null,
    t2_total_id: meta.t2Id ?? null,
    t2_water_id: meta.t2WaterId ?? null,
    t2_fat_id:   meta.t2FatId ?? null,
    modelos: {
      total: meta.modeloTotal ?? null,
      water: meta.modeloWater ?? null,
      fat:   meta.modeloFat ?? null,
    },
    comparison_rows: cmp.rows.map(r => ({
      metrica: r.metrica,
      total:   normaliseNumeric(r.total),
      water:   normaliseNumeric(r.water),
      fat:     normaliseNumeric(r.fat),
    })),
    anomalies: anomalies.reasons,
  };
}


function normaliseNumeric(v: unknown): number | null | string {
  if (v === null || v === undefined) return null;
  if (typeof v === 'number') return Number.isFinite(v) ? v : String(v);
  const n = Number(v);
  if (Number.isFinite(n)) return n;
  return String(v);
}
