/**
 * El prompt del banco.
 *
 * POR QUÉ MERECE TESTS SI LA RESPUESTA LA DA UN LLM
 * -------------------------------------------------
 * Precisamente **porque** la respuesta la da un LLM. La salida del modelo no es
 * determinista y no se puede fijar en un test; lo único que se controla es lo
 * que se le manda. Si una regla desaparece del prompt por un refactor, la
 * calidad de las respuestas se degrada **poco a poco y en silencio** — y nadie
 * lo notaría hasta leer un resumen que adorna un ajuste roto.
 *
 * Así que aquí se defiende el CONTENIDO del prompt, que es la parte
 * determinista: que la verdad llegue, que los topes lleguen, que las reglas
 * anti-adorno estén, y que la pregunta cambie según la familia del escenario.
 *
 * La condición de salida de la Etapa 5 —que la IA no adorne un ajuste roto— se
 * verificó leyendo cinco respuestas reales. Estos tests protegen el insumo de
 * aquella verificación, no la repiten.
 */

import { describe, expect, it } from 'vitest';

import { buildBancoContext, buildBancoPrompt } from 'components/admin/banco/bancoPromptBuilder';
import type {
  ComparacionParametro, Evaluacion, IndicadoresGlobales,
} from 'types/banco.types';
import type { T2StarResults } from 'types/tricomponent.types';

const RESULTS = {
  modelo_principal: '3-Comp-CS',
  t2_bw_us: 289.3, t2_pw_us: 6144.5, t2_bm_us: 50000,
  r2_tricomp: 0.9993, params_en_tope: [], fiable: true,
} as unknown as T2StarResults;

const INDICADORES: IndicadoresGlobales = {
  r2_tricomp: 0.9993, r2_mono: 0.82, r2_bicomp: 0.997,
  modelo_recomendado: '3-Comp-CS', delta_aicc: -4.2,
  n_topes: 0, params_en_tope: [], fiable: true,
  serie_monotona: true, snr_medio_db: 34.7,
  modo_ajuste: 'roi+cong+libre (5 par) · ancla 62.2 ms', t2_bm_ancla_us: 62191,
};

const COMPARACION: ComparacionParametro[] = [
  { parametro: 'T2_bw', verdadero: 280, ajustado: 289.3,
    error_relativo: 0.033, veredicto: 'ok' },
];

const evaluacion = (over: Partial<Evaluacion> = {}): Evaluacion => ({
  familia: 'sano', se_juzga_en: 'ajuste', resultado: 'pasa',
  titulo: 'PASA · recupera la verdad', motivo: 'Todos dentro de tolerancia.',
  marcas: [], ...over,
});

const construir = (
  ev: Evaluacion, comparacion = COMPARACION, meta = {}, ind = INDICADORES,
) => buildBancoPrompt(RESULTS, null, comparacion, ev, ind,
  { origen_t2_bm: 'fijo', t2_bm_fijo_us: 50000 },
  { analysisId: 'SIM-x', escenario: 'S1_tricomponente_sano', titulo: 'Sano',
    familia: 'sano', espera: 'recupera los 3 T2*', semilla: 42, ...meta });

describe('la pregunta que se hace NO es la clínica', () => {
  it('pregunta si el modelo acertó, no qué significa el T2*', () => {
    const p = construir(evaluacion());
    expect(p).toMatch(/ACERTÓ EL MODELO/);
    expect(p).toMatch(/No hagas interpretación clínica/);
  });

  it('prohíbe la lectura fisiológica: estos datos no son de nadie', () => {
    expect(construir(evaluacion())).toMatch(/fisiológica/);
  });
});

describe('lo que se le da para poder atribuir un error', () => {
  it('la verdad, con su error relativo', () => {
    const p = construir(evaluacion());
    expect(p).toMatch(/VERDAD CONTRA AJUSTE/);
    expect(p).toContain('T2_bw');
    expect(p).toMatch(/3\.3 %/);
  });

  it('los priors usados, para culpar a un supuesto y no describir números', () => {
    const p = construir(evaluacion());
    expect(p).toMatch(/PRIORS USADOS/);
    expect(p).toContain('origen_t2_bm');
    expect(p).toMatch(/prior mal elegido|prior explica la desviación/);
  });

  it('los topes y la fiabilidad', () => {
    const p = construir(evaluacion(),
      COMPARACION, {}, { ...INDICADORES, n_topes: 2, fiable: false,
        params_en_tope: ['S_bw@min(0)', 'S_pw@min(0)'] });
    expect(p).toContain('S_bw@min(0)');
    expect(p).toMatch(/Fiable:\s+NO/);
  });

  it('las marcas que el modelo emitió por su cuenta', () => {
    const p = construir(evaluacion({
      marcas: ['el ajuste se declara NO fiable', 'la serie no decae'] }));
    expect(p).toContain('el ajuste se declara NO fiable');
    expect(p).toContain('la serie no decae');
  });

  it('y dice explícitamente cuando NO emitió ninguna', () => {
    // El silencio tiene que ser visible: es la diferencia entre un fallo
    // avisado y uno que llega a un informe como si fuera medida.
    expect(construir(evaluacion({ marcas: [] })))
      .toMatch(/MARCAS: ninguna/);
  });
});

describe('las reglas anti-adorno', () => {
  it('la regla 0 manda empezar por lo roto', () => {
    const p = construir(evaluacion());
    expect(p).toMatch(/UN RESUMEN QUE SUENA BIEN SOBRE UN AJUSTE ROTO ES PEOR/);
  });

  it('dice que un tope NO es una medida', () => {
    expect(construir(evaluacion())).toMatch(/UN PARÁMETRO EN TOPE NO ES UNA MEDIDA/);
  });

  it('dice que un R² alto no rescata un ajuste con topes', () => {
    expect(construir(evaluacion()))
      .toMatch(/R² ALTO NO RESCATA/);
  });

  it('le prohíbe revisar el veredicto: sólo lo explica', () => {
    // Pedirle que vote añadiría una fuente de error donde ya hay una respuesta
    // determinista, y encima irreproducible.
    expect(construir(evaluacion())).toMatch(/NO REVISES EL VEREDICTO/);
  });
});

describe('la pregunta cambia con la familia', () => {
  it('en un patológico avisa de que las desviaciones son LO ESPERADO', () => {
    const p = construir(evaluacion({ familia: 'patologico' }), COMPARACION,
      { familia: 'patologico' });
    expect(p).toMatch(/PATOLÓGICO/);
    expect(p).toMatch(/LO ESPERADO/);
    expect(p).toMatch(/HABERLO\s+MARCADO/);
    expect(p).toMatch(/DATOS ROTOS A PROPÓSITO/);
  });

  it('en un sano exige recuperar la verdad aunque el R² sea alto', () => {
    const p = construir(evaluacion());
    expect(p).toMatch(/ESTE ESCENARIO ES SANO/);
    expect(p).toMatch(/aunque el R² sea alto/);
    expect(p).not.toMatch(/LO ESPERADO/);
  });

  it('explica qué significa cada resultado del veredicto', () => {
    const p = construir(evaluacion({ resultado: 'degrada_avisando' }));
    expect(p).toMatch(/comportamiento honesto/);

    const q = construir(evaluacion({ resultado: 'falla' }));
    expect(q).toMatch(/NO AVISÓ/);
  });
});

describe('sin verdad no se finge que la hay', () => {
  it('lo dice y redirige a juzgar la calidad, no el acierto', () => {
    const p = buildBancoPrompt(RESULTS, null, [], null, INDICADORES, {},
      { analysisId: 'SIM-EXCEL-mis_datos.xlsx', fichero: 'mis_datos.xlsx' });
    expect(p).toMatch(/SIN VERDAD CONOCIDA/);
    expect(p).toMatch(/NO se puede afirmar si el modelo acertó/);
    expect(p).toMatch(/no es un fallo de la página/);
    expect(p).toContain('mis_datos.xlsx');
  });

  it('no inventa una tabla de comparación con guiones', () => {
    const p = buildBancoPrompt(RESULTS, null, [], null, INDICADORES, {},
      { analysisId: 'SIM-x' });
    expect(p).not.toMatch(/VERDAD CONTRA AJUSTE/);
  });
});

describe('el contexto que se persiste', () => {
  it('va marcado como sintético', () => {
    // Un histórico de IA sobre fantasmas no puede confundirse con uno sobre
    // pacientes, ni siquiera en la caché.
    const c = buildBancoContext(RESULTS, COMPARACION, evaluacion(), INDICADORES,
      {}, { analysisId: 'SIM-x', escenario: 'S1', familia: 'sano', semilla: 42 });
    expect(c.es_sintetico).toBe(true);
    expect(c.kind).toBe('banco-modelo-t2');
    expect(c.consumer_ref).toBe('tri:SIM-x');
  });

  it('guarda el veredicto y la comparación para poder auditarlo después', () => {
    const c = buildBancoContext(RESULTS, COMPARACION, evaluacion(), INDICADORES,
      {}, { analysisId: 'SIM-x' });
    expect((c.veredicto as any).resultado).toBe('pasa');
    expect((c.comparacion as any[])[0].parametro).toBe('T2_bw');
  });
});
