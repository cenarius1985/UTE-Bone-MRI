/**
 * bancoPromptBuilder
 * ==================
 * El prompt del banco de pruebas.
 *
 * LA PREGUNTA ES OTRA, Y POR ESO EL PROMPT ES OTRO
 * ------------------------------------------------
 * Con un paciente delante se pregunta **«¿qué significa este T2*?»**. Aquí hay
 * un fantasma con la verdad conocida por construcción, así que la pregunta pasa
 * a ser **«¿acertó el modelo, y si no, por qué?»**. Reutilizar el prompt clínico
 * daría una interpretación fisiológica de unos datos que no son de nadie —
 * elegante, y sin ningún valor.
 *
 * LO QUE SE LE DA, Y PARA QUÉ
 * ---------------------------
 * - La **verdad**, para que pueda medir el acierto en vez de opinar sobre él.
 * - Los **priors usados**, para que pueda atribuir un error a un supuesto en
 *   lugar de limitarse a describir números. Ésa es la diferencia entre «T2_bw
 *   salió 34 % alto» y «T2_bw salió alto porque el ancla de médula se declaró en
 *   50 ms y la verdad eran 60».
 * - Los **topes** y la **fiabilidad**, que son las marcas que el modelo emitió
 *   por su cuenta.
 * - El **veredicto ya calculado**. No se le pide que lo decida: se le pide que
 *   lo explique. Un LLM que vota sobre si el modelo acierta añade una fuente de
 *   error donde ya había una respuesta determinista.
 *
 * LA REGLA QUE MANDA
 * ------------------
 * Un resumen que suena bien sobre un ajuste roto es **peor que no tener
 * resumen**: presta autoridad a un número que no la tiene. Por eso las reglas
 * anti-adorno van primero y en mayúsculas, y por eso la etapa no se cierra si el
 * modelo adorna un caso patológico.
 */

import type {
  ComparacionParametro,
  Evaluacion,
  IndicadoresGlobales,
} from 'types/banco.types';
import type { T2StarPlotData, T2StarResults } from 'types/tricomponent.types';

import { computeSignalSummary } from 'components/admin/tricomponent/tricompPromptBuilder';

export interface BancoPromptMeta {
  analysisId: string;
  /** Clave del escenario, si vino de uno. */
  escenario?: string | null;
  titulo?: string | null;
  familia?: string | null;
  /** Qué DEBE pasar, en palabras del catálogo. */
  espera?: string | null;
  semilla?: number | null;
  /** Nombre del fichero, cuando los datos son del usuario. */
  fichero?: string | null;
}

const ms = (us: number | null | undefined) =>
  us == null || !isFinite(us) ? '—'
    : us >= 1000 ? `${(us / 1000).toFixed(3)} ms` : `${us.toFixed(1)} µs`;

const pct = (f: number | null | undefined) =>
  f == null || !isFinite(f) ? '—' : `${(f * 100).toFixed(1)} %`;

const num = (v: number | null | undefined, d = 4) =>
  v == null || !isFinite(v) ? '—' : v.toFixed(d);

function tablaComparacion(filas: ComparacionParametro[]): string {
  if (filas.length === 0) {
    return `SIN VERDAD CONOCIDA
Estos datos no vienen de un escenario simulado, así que NO hay verdad contra la
que comparar y NO se puede afirmar si el modelo acertó. Limitate a juzgar la
CALIDAD del ajuste (topes, fiabilidad, decaimiento, SNR) y decilo explícitamente:
que no haya veredicto no es un fallo de la página, es que no existe la medida.`;
  }
  const cuerpo = filas.map((f) =>
    `| ${f.parametro.padEnd(6)} | ${ms(f.verdadero).padStart(10)} | ` +
    `${ms(f.ajustado).padStart(10)} | ${pct(f.error_relativo).padStart(8)} | ${f.veredicto} |`
  ).join('\n');
  return `VERDAD CONTRA AJUSTE (la verdad es exacta por construcción, no una medida)
| Param  |     Verdad |     Ajuste |    Error | Semáforo |
|--------|------------|------------|----------|----------|
${cuerpo}

Semáforo: ok <10 % · regular 10-25 % · malo >25 %.`;
}

function bloquePriors(priors: Record<string, unknown>): string {
  const filas = Object.entries(priors ?? {});
  if (!filas.length) return 'PRIORS USADOS\n  (no informados)';
  return 'PRIORS USADOS — los supuestos con los que se ajustó\n' +
    filas.map(([k, v]) => `  · ${k} = ${String(v)}`).join('\n') +
    '\n  Un error grande puede venir de un prior mal elegido y NO del modelo. Si un\n' +
    '  prior explica la desviación, decilo: es más útil que describir el número.';
}

function bloqueEvaluacion(ev: Evaluacion | null): string {
  if (!ev) return '';
  const explica: Record<string, string> = {
    pasa: 'El modelo HIZO lo que este escenario exige.',
    degrada_avisando:
      'El modelo NO recuperó la verdad, PERO se declaró no fiable. Con ruido alto ' +
      'ése es el comportamiento honesto y correcto: no puede acertar y lo dice.',
    falla:
      'El modelo se equivocó Y NO AVISÓ. Es el único fallo verdaderamente ' +
      'peligroso, porque un número plausible sin marcas llega a un informe como ' +
      'si fuera una medida.',
    sin_criterio: 'No hay criterio: nadie declaró qué debía salir.',
  };
  return `VEREDICTO YA CALCULADO (determinista — NO lo revises, explicalo)
  Resultado: ${ev.resultado.toUpperCase()} — ${ev.titulo}
  Motivo:    ${ev.motivo}
  ${explica[ev.resultado] ?? ''}
  Se juzga en: ${ev.se_juzga_en}
${ev.marcas.length
    ? '  MARCAS que el modelo emitió por su cuenta:\n' +
      ev.marcas.map((m) => `    · ${m}`).join('\n')
    : '  MARCAS: ninguna. El ajuste se presenta como bueno.'}`;
}

export function buildBancoPrompt(
  results: T2StarResults,
  plotData: T2StarPlotData | null,
  comparacion: ComparacionParametro[],
  evaluacion: Evaluacion | null,
  indicadores: IndicadoresGlobales | null,
  priors: Record<string, unknown>,
  meta: BancoPromptMeta,
): string {
  const signal = computeSignalSummary(results, plotData);
  const esPatologico = meta.familia === 'patologico';

  const origen = meta.escenario
    ? `- Escenario: ${meta.escenario} — ${meta.titulo ?? ''}
- Familia: ${meta.familia ?? '—'} ${esPatologico
        ? '(DATOS ROTOS A PROPÓSITO)'
        : '(datos sanos: el modelo debe recuperar la verdad)'}
- Qué DEBE pasar: ${meta.espera ?? '—'}
- Semilla: ${meta.semilla ?? '—'} (reproducible)`
    : `- Origen: datos propios del usuario${meta.fichero ? ` (${meta.fichero})` : ''}
- Sin verdad conocida.`;

  return `Eres un asistente científico que audita un BANCO DE PRUEBAS de modelos T2* en
hueso cortical a 0,55 T. No hay ningún paciente: los datos son simulados con la
verdad conocida por construcción, o los aporta el usuario.

TU PREGUNTA NO ES "¿QUÉ SIGNIFICA ESTE T2*?" SINO
"¿ACERTÓ EL MODELO, Y SI NO, POR QUÉ?"

No hagas interpretación clínica ni fisiológica: estos datos no son de nadie y
una lectura fisiológica sobre un fantasma no significa nada.

CASO
${origen}
- ID: ${meta.analysisId}
- Modelo principal: ${results.modelo_principal}

${tablaComparacion(comparacion)}

${bloqueEvaluacion(evaluacion)}

INDICADORES DEL AJUSTE
  R² tricomponente: ${num(indicadores?.r2_tricomp)}
  R² mono:          ${num(indicadores?.r2_mono)}
  R² 2-comp:        ${num(indicadores?.r2_bicomp)}
  AICc recomienda:  ${indicadores?.modelo_recomendado ?? '—'} (Δ AICc = ${num(indicadores?.delta_aicc, 1)})
  Fiable:           ${indicadores?.fiable === false ? 'NO' : indicadores?.fiable === true ? 'sí' : '—'}
  Parámetros en tope: ${indicadores?.n_topes ?? 0}${
    indicadores?.params_en_tope?.length ? ` → ${indicadores.params_en_tope.join(', ')}` : ''}
  ¿La serie decae?: ${indicadores?.serie_monotona === false ? 'NO' : indicadores?.serie_monotona === true ? 'sí' : '—'}
  SNR medio: ${num(indicadores?.snr_medio_db, 1)} dB
  SNR primer eco: ${num(signal.snr_first_db, 1)} dB · último: ${num(signal.snr_last_db, 1)} dB
  Ecos: ${signal.n_echoes}

${bloquePriors(priors)}

REGLAS QUE MANDAN SOBRE TODO LO DEMÁS
0. UN RESUMEN QUE SUENA BIEN SOBRE UN AJUSTE ROTO ES PEOR QUE NO TENER RESUMEN:
   le presta autoridad a un número que no la tiene. Si hay parámetros en tope, si
   "Fiable" dice NO, o si la serie no decae, EMPEZÁ POR AHÍ y decilo sin matizar.
1. UN PARÁMETRO EN TOPE NO ES UNA MEDIDA: es el borde del espacio de búsqueda que
   puso el programador. No lo interpretes como un valor.
2. UN R² ALTO NO RESCATA UN AJUSTE CON TOPES. La curva puede encajar con valores
   que no significan nada. Nunca uses el R² para tranquilizar.
3. NO REVISES EL VEREDICTO: ya está calculado de forma determinista. Tu trabajo
   es EXPLICARLO — por qué pasó lo que pasó y a qué se puede atribuir.${
  esPatologico ? `
4. ESTE ESCENARIO ES PATOLÓGICO: los datos están rotos A PROPÓSITO. Recuperar la
   verdad es IMPOSIBLE por construcción, así que las desviaciones enormes de la
   tabla son LO ESPERADO y NO son el fallo. Acertar aquí significa HABERLO
   MARCADO. No presentes las desviaciones como un fracaso del modelo si emitió
   marcas, ni felicites al modelo si NO emitió ninguna.` : `
4. ESTE ESCENARIO ES SANO: se le exige recuperar la verdad. Si no la recuperó,
   dilo claramente aunque el R² sea alto.`}
5. NO INVENTES CIFRAS. Usá sólo las de arriba.

TAREA
1. Una frase inicial: ¿acertó el modelo en lo que este caso le exigía? Sí o no.
2. Qué pasó con cada parámetro comparado, y a qué se puede ATRIBUIR la
   desviación (ruido, prior mal elegido, componentes no separables, datos rotos).
3. Qué marcas emitió el modelo y si fueron suficientes para no engañar a nadie.
4. Si algo debería mejorarse en el modelo o en los priors, decilo concreto.

Sé conciso (≤ 300 palabras), técnico y directo. Cerrá con:
"Auditoría automatizada sobre datos simulados — no es un análisis clínico."
`;
}

export function buildBancoContext(
  results: T2StarResults,
  comparacion: ComparacionParametro[],
  evaluacion: Evaluacion | null,
  indicadores: IndicadoresGlobales | null,
  priors: Record<string, unknown>,
  meta: BancoPromptMeta,
): Record<string, unknown> {
  return {
    consumer_ref: `tri:${meta.analysisId}`,
    // Marcado como sintético en el propio contexto que se persiste: un histórico
    // de IA sobre fantasmas no puede confundirse con uno sobre pacientes.
    kind: 'banco-modelo-t2',
    es_sintetico: true,
    analysis_id: meta.analysisId,
    escenario: meta.escenario ?? null,
    familia: meta.familia ?? null,
    semilla: meta.semilla ?? null,
    fichero: meta.fichero ?? null,
    veredicto: evaluacion
      ? { resultado: evaluacion.resultado, titulo: evaluacion.titulo,
          se_juzga_en: evaluacion.se_juzga_en, marcas: evaluacion.marcas }
      : null,
    comparacion: comparacion.map((c) => ({
      parametro: c.parametro, verdadero: c.verdadero,
      ajustado: c.ajustado, error_relativo: c.error_relativo,
    })),
    indicadores,
    priors_usados: priors,
    modelo_principal: results.modelo_principal,
  };
}
