/**
 * Los priors de un análisis, separados por si actuaron en SU ajuste.
 *
 * POR QUÉ ESTO MERECE TESTS
 * -------------------------
 * Un análisis guarda TODOS los priors del panel, pero el ajuste no consulta
 * todos: en bandas libres la frontera y los techos derivados se anulan, la
 * ventana del ancla sólo existe con ancla medida, y los del mono-exponencial
 * no son parte del modelo cortical. El reporte los imprimía en una sola línea
 * («Priors del modelo —» en los análisis viejos), lo que sugería que moverlos
 * cambia algo.
 *
 * Cada motivo tiene que salir de lo que hace el núcleo. Los casos son análisis
 * reales de la base del 2026-12-10, uno por modo de médula:
 *
 *   dd0477   bandas libres + ancla declarada (congelada)
 *   578cdb   híbrido: bandas libres + ancla medida congelada
 *   adfd63   bandas contiguas + ancla medida congelada
 *   f3c267   análisis de julio: sólo tres priors guardados
 */

import { describe, expect, it } from 'vitest';

import {
  formatearPriors,
  priorsLineaCompacta,
  priorsPorEstado,
  type PriorsContexto,
  type PriorsDict,
} from 'components/admin/tricomponent/priorsFormat';

// ── t2r_20261204_151708_dd0477 — bandas libres, ancla declarada ──
const DD0477: PriorsDict = {
  congelar_ancla_medida: false, delta_f_hz: 82, modo_bandas_t2: 'libre', origen_t2_bm: 'fijo',
  t2_bm_fijo_us: 21912.272727272724, t2_bm_rango_fisiologico_us: [10000, 120000],
  t2_bw_pw_split_rango_edicion_us: [300, 30000], t2_bw_pw_split_us: 1500, t2_bw_suelo_us: 30,
  t2_libre_suelo_us: 30, t2_libre_techo_us: 120000, t2_mono_factor_suelo: 0.5,
  t2_mono_factor_techo: 8, t2_mono_techo_absoluto_us: 300000, t2_pw_techo_factor: 2,
  t2_pw_techo_us: 40000, ventana_prior_relativa: 0.5,
};
const DD0477_CTX: PriorsContexto = { esCortical: true, anclaMedida: false, congelado: true };

// ── t2_20261006_224030_578cdb — híbrido: bandas libres + ancla medida congelada ──
const HIBRIDO: PriorsDict = {
  ...DD0477,
  congelar_ancla_medida: true, origen_t2_bm: 'roi_medula', t2_bm_fijo_us: null,
};
const HIBRIDO_CTX: PriorsContexto = { esCortical: true, anclaMedida: true, congelado: true };

// ── t2r_20260830_163949_adfd63 — bandas contiguas + ancla medida congelada ──
// El ancla se midió en 16,96 ms y el rango fisiológico [30, 120] ms la recortó
// a 30 ms: ahí el rango SÍ actuó.
const ADFD63: PriorsDict = {
  congelar_ancla_medida: true, delta_f_hz: 82, modo_bandas_t2: 'contiguas', origen_t2_bm: 'roi_medula',
  t2_bm_fijo_us: null, t2_bm_rango_fisiologico_us: [30000, 120000],
  t2_bw_pw_split_rango_edicion_us: [300, 30000], t2_bw_pw_split_us: 15000, t2_bw_suelo_us: 30,
  t2_libre_suelo_us: 30, t2_libre_techo_us: 300000, t2_mono_factor_suelo: 0.5,
  t2_mono_factor_techo: 8, t2_mono_techo_absoluto_us: 300000, t2_pw_techo_factor: 2,
  t2_pw_techo_us: 0, ventana_prior_relativa: 0.5,
};

// ── t2_20260724_160625_f3c267 — análisis de julio ──
const JULIO: PriorsDict = { delta_f_hz: 82, origen_t2_bm: 'fijo', t2_bm_fijo_us: 50000, t2_bw_pw_split_us: 1500 };

/** `etiqueta valor` de cada prior, para leer la lista como la verá el usuario. */
const lineas = (items: { etiqueta: string; valor: string | null }[]): string[] =>
  items.map((i) => `${i.etiqueta} ${i.valor}`);

describe('bandas libres con ancla declarada (dd0477)', () => {
  const r = priorsPorEstado(DD0477, DD0477_CTX);

  it('actuaron el modo, el ancla declarada y el desplazamiento químico', () => {
    expect(lineas(r.actuaron)).toEqual([
      'Modo de bandas LIBRE — T2* ∈ [0.03, 120] ms',
      'T2* médula (ancla) 21.9 ms (fijado)',
      'Δf agua-grasa 82.0 Hz',
    ]);
  });

  it('la frontera, el suelo, el techo derivado y el tope de poro quedan anulados', () => {
    expect(r.sinEfecto[0]).toEqual({
      motivo: 'Anulados por el modo de bandas libres',
      items: ['frontera BW/PW (1.50 ms)', 'suelo ultracorto (30 µs)', 'techo PW (split × 2.0)', 'tope explícito PW (40.0 ms)'],
    });
  });

  it('sin ancla medida no hay ventana que consultar ni ancla que congelar', () => {
    expect(r.sinEfecto[1]).toEqual({
      motivo: 'No aplica: sólo con ancla medida en la ROI',
      items: ['ventana prior BM (± 0.50)', 'congelar el ancla medida (no)'],
    });
  });

  it('el rango fisiológico no se consulta con ancla declarada', () => {
    expect(r.sinEfecto[2]).toEqual({
      motivo: 'No consultado en este ajuste',
      items: ['rango fisiológico BM (10–120 ms)'],
    });
  });

  it('el rango de edición sólo acota lo que se puede teclear', () => {
    expect(r.sinEfecto[3]).toEqual({
      motivo: 'No entra en el ajuste',
      items: ['edición frontera BW/PW (0.3–30 ms)'],
    });
    expect(r.sinEfecto).toHaveLength(4);
  });

  it('los del mono-exponencial no se listan en un análisis cortical', () => {
    // El mono corre como referencia, pero no es el modelo de hueso cortical.
    expect(formatearPriors(DD0477).some((f) => f.clave.startsWith('t2_mono_'))).toBe(true);
    expect(JSON.stringify(priorsPorEstado(DD0477, DD0477_CTX))).not.toMatch(/[Mm]ono/);
  });
});

describe('el híbrido: bandas libres con ancla medida congelada (578cdb)', () => {
  const r = priorsPorEstado(HIBRIDO, HIBRIDO_CTX);

  it('actúan el modo, el ancla medida, el desplazamiento y congelar el ancla', () => {
    expect(lineas(r.actuaron)).toEqual([
      'Modo de bandas LIBRE — T2* ∈ [0.03, 120] ms',
      'T2* médula (ancla) medido en ROI',
      'Δf agua-grasa 82.0 Hz',
      'Rango fisiológico BM 10–120 ms',
      'Congelar el ancla medida sí',
    ]);
  });

  it('el rango fisiológico SÍ se consulta: recorta el ancla medida antes de congelarla', () => {
    // Núcleo: `t2_long_ref = clip(t2_medido, rango)` corre siempre que hay
    // ancla medida —también en bandas libres, si se pidió congelar—. Decir
    // «no consultado» por el modo libre escondía el recorte.
    expect(r.actuaron.map((a) => a.clave)).toContain('t2_bm_rango_fisiologico_us');
  });

  it('con el ancla congelada la ventana no se consulta', () => {
    expect(r.sinEfecto).toEqual([
      {
        motivo: 'Anulados por el modo de bandas libres',
        items: ['frontera BW/PW (1.50 ms)', 'suelo ultracorto (30 µs)', 'techo PW (split × 2.0)', 'tope explícito PW (40.0 ms)'],
      },
      { motivo: 'No consultado en este ajuste: el ancla quedó congelada', items: ['ventana prior BM (± 0.50)'] },
      { motivo: 'No entra en el ajuste', items: ['edición frontera BW/PW (0.3–30 ms)'] },
    ]);
  });
});

describe('bandas contiguas con ancla medida congelada (adfd63)', () => {
  const r = priorsPorEstado(ADFD63, HIBRIDO_CTX);

  it('actúan el modo, la frontera y su suelo, el techo derivado, el recorte del ancla y congelar', () => {
    expect(lineas(r.actuaron)).toEqual([
      'Modo de bandas contiguas',
      'T2* médula (ancla) medido en ROI',
      'Frontera BW/PW 15.00 ms',
      'Δf agua-grasa 82.0 Hz',
      'Suelo ultracorto 30 µs',
      'Techo PW split × 2.0',
      'Rango fisiológico BM 30–120 ms',
      'Congelar el ancla medida sí',
    ]);
  });

  it('el rango de bandas libres queda guardado sin actuar', () => {
    expect(r.sinEfecto).toEqual([
      { motivo: 'No consultado en este ajuste: el ancla quedó congelada', items: ['ventana prior BM (± 0.50)'] },
      { motivo: 'No entra en el ajuste', items: ['edición frontera BW/PW (0.3–30 ms)'] },
      { motivo: 'No aplica: modo de bandas contiguas', items: ['rango de bandas libres (0.03 – 300 ms)'] },
    ]);
  });
});

describe('ancla medida con ventana (sin congelar)', () => {
  it('congelar pedido que NO aplicó se dice, en vez de contarlo entre los que actuaron', () => {
    // El núcleo sólo congela un ancla que salió del bi-componente; si no, el
    // ajuste corre con la ventana ±50 % y el aviso del ancla lo registra.
    const r = priorsPorEstado(ADFD63, { esCortical: true, anclaMedida: true, congelado: false });
    expect(lineas(r.actuaron)).toContain('Ventana prior BM ± 0.50');
    expect(lineas(r.actuaron)).toContain('Rango fisiológico BM 30–120 ms');
    expect(lineas(r.actuaron)).not.toContain('Congelar el ancla medida sí');
    expect(r.sinEfecto.find((g) => g.motivo.startsWith('Pedido'))).toEqual({
      motivo: 'Pedido, pero no aplicó en este ajuste: el ancla no salió del bi-componente',
      items: ['congelar el ancla medida (sí)'],
    });
    expect(r.sinEfecto.map((g) => g.motivo)).not.toContain('No consultado en este ajuste: el ancla quedó congelada');
  });

  it('sin pedir congelar, la ventana actúa y «congelar: no» también se consulta', () => {
    const r = priorsPorEstado({ ...ADFD63, congelar_ancla_medida: false }, { esCortical: true, anclaMedida: true, congelado: false });
    expect(lineas(r.actuaron)).toEqual(expect.arrayContaining(['Ventana prior BM ± 0.50', 'Congelar el ancla medida no']));
    expect(r.sinEfecto.map((g) => g.motivo)).toEqual(['No entra en el ajuste', 'No aplica: modo de bandas contiguas']);
  });
});

describe('bandas libres puras, sin ancla (6 parámetros libres)', () => {
  const LIBRE: PriorsDict = { ...DD0477, congelar_ancla_medida: false, origen_t2_bm: 'libre', t2_bm_fijo_us: null };

  it('el rango fisiológico y la ventana no se consultan', () => {
    const r = priorsPorEstado(LIBRE, { esCortical: true, anclaMedida: false, congelado: false });
    expect(r.actuaron.map((a) => a.clave)).toEqual(['modo_bandas_t2', 'delta_f_hz']);
    expect(r.sinEfecto.map((g) => g.motivo)).toEqual([
      'Anulados por el modo de bandas libres',
      'No aplica: sólo con ancla medida en la ROI',
      'No consultado en este ajuste',
      'No entra en el ajuste',
    ]);
    // La ventana no es «anulada por el modo»: es que no hay ancla que la use.
    expect(r.sinEfecto[1].items).toEqual(['ventana prior BM (± 0.50)', 'congelar el ancla medida (no)']);
    expect(r.sinEfecto[2].items).toEqual(['rango fisiológico BM (10–120 ms)']);
  });
});

describe('análisis de julio (f3c267): sólo lo que se guardó', () => {
  it('los tres priors que trae actuaron, y no se inventa ningún otro', () => {
    const r = priorsPorEstado(JULIO, { esCortical: true, anclaMedida: false, congelado: true });
    expect(lineas(r.actuaron)).toEqual([
      'T2* médula (ancla) 50.0 ms (fijado)',
      'Frontera BW/PW 1.50 ms',
      'Δf agua-grasa 82.0 Hz',
    ]);
    expect(r.sinEfecto).toEqual([]);
  });
});

describe('análisis mono-exponencial (tejido no cortical)', () => {
  it('sólo actúan los priors del mono', () => {
    const r = priorsPorEstado(DD0477, { esCortical: false, anclaMedida: false, congelado: false });
    expect(lineas(r.actuaron)).toEqual(['Mono techo 8.0× TE', 'Mono suelo 0.50× TE', 'Mono tope abs. 300 ms']);
    const motivos = new Set(r.sinEfecto.map((g) => g.motivo));
    expect([...motivos]).toEqual(['No aplica: ajuste mono-exponencial']);
    // Las bandas, el ancla y su rango, todos juntos bajo el mismo motivo:
    expect(r.sinEfecto[0].items).toEqual([
      'modo de bandas (LIBRE — T2* ∈ [0.03, 120] ms)',
      // La sigla T2* no se pasa a minúsculas:
      'T2* médula (ancla) (21.9 ms (fijado))',
      'frontera BW/PW (1.50 ms)',
      'Δf agua-grasa (82.0 Hz)',
      'suelo ultracorto (30 µs)',
      'techo PW (split × 2.0)',
      'ventana prior BM (± 0.50)',
      'rango fisiológico BM (10–120 ms)',
      'tope explícito PW (40.0 ms)',
      'edición frontera BW/PW (0.3–30 ms)',
      'congelar el ancla medida (no)',
    ]);
  });
});

describe('sin priors guardados', () => {
  it('lista vacía, sin inventar', () => {
    expect(priorsPorEstado(null, DD0477_CTX)).toEqual({ actuaron: [], sinEfecto: [] });
    expect(priorsPorEstado(undefined, DD0477_CTX)).toEqual({ actuaron: [], sinEfecto: [] });
  });
});

describe('la línea compacta sigue igual (otros consumidores)', () => {
  it('`priorsLineaCompacta` no cambió', () => {
    expect(priorsLineaCompacta(JULIO)).toBe('T2* médula (ancla) 50.0 ms (fijado) · Frontera BW/PW 1.50 ms · Δf agua-grasa 82.0 Hz');
    expect(priorsLineaCompacta(null)).toBeNull();
  });
});
