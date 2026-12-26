/**
 * Al reprocesar un sujeto con la misma máscara quedan, en la misma sesión, dos
 * análisis por serie («T2 Water» ×2, «T2 Fat» ×2, «Sep A/G» ×2). Con la etiqueta
 * sola no se distinguen ni en el historial ni en las pestañas del detalle.
 *
 * LO QUE AQUÍ SE PROTEGE
 * ----------------------
 * La etiqueta de un análisis repetido lleva su hora de creación; la de uno que
 * no se repite queda como siempre. Y una sesión con más de una separación
 * agua/grasa lo dice, porque los mapas Water/Fat de cada separación no se
 * mezclan entre sí (misma regla que el Excel).
 *
 * Además: la misma sesión rehecha con la separación que entra a hmrGC con los
 * ecos complejos deja, otra vez, dos «Sep A/G» y dos «T2 Water». La marca φ
 * distingue los que nacieron de esa separación, y el texto emergente de una
 * separación dice qué entró a hmrGC.
 */

import { describe, expect, it } from 'vitest';

import {
  HistoryItem, avisoSeparaciones, entradaHmrgcDe, etiquetaConHora, etiquetasRepetidas, fmtDate,
  horaCorta, naceDeSeparacionConFase, separacionesConFase, tituloDeAnalisis,
} from 'components/admin/mapas-t2/historyUtils';

function item(parcial: Partial<HistoryItem> & Pick<HistoryItem, 'kind' | 'object_id' | 'job_id' | 'paciente_id'>): HistoryItem {
  return { ...parcial } as HistoryItem;
}

const total = item({ kind: 't2_map', object_id: 'a', job_id: 't2_20261209_202044_e40349', paciente_id: 'p', serie: 'total', created_at: '2026-12-09T20:20:44' });
const aguaVieja = item({ kind: 't2_map', object_id: 'b', job_id: 't2w_20261209_202110_ef4395', paciente_id: 'p', serie: 'water', created_at: '2026-12-09T20:21:10', wf_separation_ref: 'wf_20261209_202044_f19eb8' });
const aguaNueva = item({ kind: 't2_map', object_id: 'c', job_id: 't2w_20261209_230129_96ff65', paciente_id: 'p', serie: 'water', created_at: '2026-12-09T23:01:29', wf_separation_ref: 'wf_20261209_230056_871f94' });
const grasaVieja = item({ kind: 't2_map', object_id: 'd', job_id: 't2f_20261209_202110_5ecd38', paciente_id: 'p', serie: 'fat', created_at: '2026-12-09T20:21:10' });
const grasaNueva = item({ kind: 't2_map', object_id: 'e', job_id: 't2f_20261209_230129_4a0aad', paciente_id: 'p', serie: 'fat', created_at: '2026-12-09T23:01:29' });
const sepVieja = item({ kind: 'wf', object_id: 'f', job_id: 'wf_20261209_202044_f19eb8', paciente_id: 'p', created_at: '2026-12-09T20:20:44' });
const sepNueva = item({ kind: 'wf', object_id: 'g', job_id: 'wf_20261209_230056_871f94', paciente_id: 'p', created_at: '2026-12-09T23:00:56' });
const segmentacion = item({ kind: 'segmentation', object_id: 'h', job_id: 'seg_20261209_202042_5df363', paciente_id: 'p', created_at: '2026-12-09T20:20:42' });

// La misma sesión, rehecha con una separación que entra a hmrGC con los ecos
// complejos y otra por magnitud: mismas etiquetas, otra entrada. Las
// separaciones viejas no registraron el dato (no traen los campos).
const sepCompleja = item({ kind: 'wf', object_id: 'i', job_id: 'wf_20261210_015128_6d3aad', paciente_id: 'p', created_at: '2026-12-10T01:51:28', entrada_hmrgc: 'complejo', fase_preservada: true });
const aguaCompleja = item({ kind: 't2_map', object_id: 'j', job_id: 't2w_20261210_015336_bdc2e4', paciente_id: 'p', serie: 'water', created_at: '2026-12-10T01:53:36', wf_separation_ref: 'wf_20261210_015128_6d3aad' });
const grasaCompleja = item({ kind: 't2_map', object_id: 'k', job_id: 't2f_20261210_015336_4a9f0', paciente_id: 'p', serie: 'fat', created_at: '2026-12-10T01:53:36', wf_separation_ref: 'wf_20261210_015128_6d3aad' });
const sepPorMagnitud = item({ kind: 'wf', object_id: 'l', job_id: 'wf_20261210_020001_000001', paciente_id: 'p', created_at: '2026-12-10T02:00:01', entrada_hmrgc: 'magnitud', fase_preservada: false });
const sesionRehecha = [total, aguaVieja, aguaCompleja, grasaVieja, grasaCompleja, sepVieja, sepCompleja, sepPorMagnitud, segmentacion];

describe('etiquetasRepetidas — qué etiquetas aparecen más de una vez en la sesión', () => {
  it('en una sesión reprocesada son las series repetidas, no las únicas', () => {
    const repetidas = etiquetasRepetidas([total, aguaVieja, aguaNueva, grasaVieja, grasaNueva, sepVieja, sepNueva, segmentacion]);
    expect([...repetidas].sort()).toEqual(['Sep A/G', 'T2 Fat', 'T2 Water']);
  });

  it('en una sesión normal (una sola vez cada serie) no hay ninguna', () => {
    expect([...etiquetasRepetidas([total, aguaNueva, grasaNueva, sepNueva, segmentacion])]).toEqual([]);
  });

  it('con lista vacía no hay ninguna', () => {
    expect(etiquetasRepetidas([]).size).toBe(0);
  });
});

describe('etiquetaConHora — la hora distingue el análisis repetido', () => {
  it('la etiqueta que se repite lleva la hora de creación', () => {
    const repetidas = etiquetasRepetidas([aguaVieja, aguaNueva]);
    expect(etiquetaConHora(aguaVieja, repetidas)).toBe(`T2 Water · ${horaCorta(aguaVieja.created_at)}`);
    expect(etiquetaConHora(aguaNueva, repetidas)).toBe(`T2 Water · ${horaCorta(aguaNueva.created_at)}`);
    expect(etiquetaConHora(aguaVieja, repetidas)).not.toBe(etiquetaConHora(aguaNueva, repetidas));
  });

  it('la etiqueta que no se repite queda como siempre, sin hora', () => {
    const repetidas = etiquetasRepetidas([total, aguaNueva, grasaNueva]);
    expect(etiquetaConHora(total, repetidas)).toBe('T2 Total');
    expect(etiquetaConHora(aguaNueva, repetidas)).toBe('T2 Water');
  });

  it('sin fecha de creación no se inventa una hora', () => {
    const sinFecha = item({ kind: 't2_map', object_id: 'x', job_id: 't2w_1', paciente_id: 'p', serie: 'water' });
    const otra = item({ kind: 't2_map', object_id: 'y', job_id: 't2w_2', paciente_id: 'p', serie: 'water', created_at: '2026-12-09T23:01:29' });
    const repetidas = etiquetasRepetidas([sinFecha, otra]);
    expect(etiquetaConHora(sinFecha, repetidas)).toBe('T2 Water');
  });
});

describe('horaCorta', () => {
  it('devuelve hora y minuto, en el mismo formato de hora que el listado', () => {
    // ICU separa la hora de «p. m.» con espacios duros (\u00a0): por eso \s y no un espacio.
    expect(horaCorta('2026-12-09T23:01:29')).toMatch(/^\d{1,2}:\d{2}(\s(a\.|p\.)\sm\.)?$/);
    // Es la misma hora que la fecha completa del listado: el sufijo del chip no
    // puede decir una cosa y la fecha de la sesión otra.
    expect(fmtDate('2026-12-09T23:01:29')).toContain(horaCorta('2026-12-09T23:01:29'));
  });

  it('sin fecha devuelve cadena vacía', () => {
    expect(horaCorta(null)).toBe('');
    expect(horaCorta(undefined)).toBe('');
  });

  it('una fecha inválida no lanza', () => {
    expect(() => horaCorta('no-es-una-fecha')).not.toThrow();
  });
});

describe('avisoSeparaciones — la sesión con más de una separación agua/grasa lo dice', () => {
  it('con dos separaciones avisa y cuenta dos', () => {
    const aviso = avisoSeparaciones([total, aguaVieja, aguaNueva, grasaVieja, grasaNueva, sepVieja, sepNueva, segmentacion]);
    expect(aviso).not.toBe('');
    expect(aviso).toContain('2 separaciones');
  });

  it('con una sola separación, o sin ninguna, no hay aviso', () => {
    expect(avisoSeparaciones([total, aguaNueva, grasaNueva, sepNueva, segmentacion])).toBe('');
    expect(avisoSeparaciones([total, aguaNueva, grasaNueva, segmentacion])).toBe('');
    expect(avisoSeparaciones([])).toBe('');
  });
});

describe('tituloDeAnalisis — el texto emergente identifica el análisis', () => {
  it('lleva etiqueta, id, fecha y, si es un mapa separado, su separación', () => {
    const titulo = tituloDeAnalisis(aguaNueva);
    expect(titulo).toContain('T2 Water');
    expect(titulo).toContain('t2w_20261209_230129_96ff65');
    expect(titulo).toContain('wf_20261209_230056_871f94');
  });

  it('un mapa Total o una segmentación no menciona separación', () => {
    expect(tituloDeAnalisis(total)).not.toContain('separación');
    expect(tituloDeAnalisis(segmentacion)).toContain('seg_20261209_202042_5df363');
  });

  it('sin fecha de creación no la inventa', () => {
    const sinFecha = item({ kind: 'wf', object_id: 'z', job_id: 'wf_1', paciente_id: 'p' });
    expect(tituloDeAnalisis(sinFecha)).toBe(
      'Sep A/G · wf_1 · hmrGC: sólo magnitud (sin fase); anterior al registro del dato',
    );
  });

  it('una separación dice qué entró a hmrGC; un mapa o una segmentación no lo dicen', () => {
    expect(tituloDeAnalisis(sepCompleja)).toContain('hmrGC: ecos complejos con fase');
    expect(tituloDeAnalisis(sepPorMagnitud)).toContain('hmrGC: sólo magnitud (sin fase)');
    expect(tituloDeAnalisis(sepVieja)).toContain('anterior al registro del dato');
    expect(tituloDeAnalisis(total)).not.toContain('hmrGC');
    expect(tituloDeAnalisis(aguaCompleja)).not.toContain('hmrGC');
  });
});

describe('entradaHmrgcDe — qué entró a hmrGC, según lo que la separación registró', () => {
  it('la que registró fase conservada entró por los ecos complejos', () => {
    expect(entradaHmrgcDe(sepCompleja)).toBe('complejo');
    expect(entradaHmrgcDe(sepPorMagnitud)).toBe('magnitud');
  });

  it('la anterior al registro del dato no recibe un dato que no dejó', () => {
    expect(entradaHmrgcDe(sepVieja)).toBe('sin_registro');
  });

  it('si el servidor manda la entrada pero no el dato de fase, manda la entrada', () => {
    expect(entradaHmrgcDe(item({ kind: 'wf', object_id: 'm', job_id: 'wf_2', paciente_id: 'p', entrada_hmrgc: 'complejo' }))).toBe('complejo');
    expect(entradaHmrgcDe(item({ kind: 'wf', object_id: 'n', job_id: 'wf_3', paciente_id: 'p', entrada_hmrgc: 'magnitud' }))).toBe('sin_registro');
  });
});

describe('separacionesConFase / naceDeSeparacionConFase — la marca φ alcanza a la separación y a sus mapas', () => {
  it('en la sesión rehecha es la separación compleja, y no las otras dos', () => {
    const conFase = separacionesConFase(sesionRehecha);
    expect([...conFase]).toEqual(['wf_20261210_015128_6d3aad']);
    expect(naceDeSeparacionConFase(sepCompleja, conFase)).toBe(true);
    expect(naceDeSeparacionConFase(sepPorMagnitud, conFase)).toBe(false);
    expect(naceDeSeparacionConFase(sepVieja, conFase)).toBe(false);
  });

  it('los mapas Water/Fat llevan la marca de la separación de la que nacieron', () => {
    const conFase = separacionesConFase(sesionRehecha);
    expect(naceDeSeparacionConFase(aguaCompleja, conFase)).toBe(true);
    expect(naceDeSeparacionConFase(grasaCompleja, conFase)).toBe(true);
    expect(naceDeSeparacionConFase(aguaVieja, conFase)).toBe(false);
  });

  it('un mapa Total, una segmentación o un mapa sin separación no llevan marca', () => {
    const conFase = new Set(['wf_20261209_202044_f19eb8']);
    expect(naceDeSeparacionConFase(total, conFase)).toBe(false);
    expect(naceDeSeparacionConFase(grasaVieja, conFase)).toBe(false);
    expect(naceDeSeparacionConFase(segmentacion, conFase)).toBe(false);
  });

  it('en una sesión sin separaciones complejas no hay ninguna', () => {
    expect(separacionesConFase([total, aguaVieja, sepVieja, segmentacion]).size).toBe(0);
    expect(separacionesConFase([]).size).toBe(0);
  });
});
