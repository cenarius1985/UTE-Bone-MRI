/**
 * El veredicto del criterio de información (AICc), dicho con su escala.
 *
 * POR QUÉ ESTO MERECE TESTS
 * -------------------------
 * «Modelo recomendado: 2-Comp-CS · ΔAICc = 5.11» no decide nada sin la escala:
 * 5,11 ¿es mucho o poco? La escala es la del núcleo (`comparar_modelos_ic`) y
 * el reporte tiene que usar la MISMA — un umbral distinto en la vista sería una
 * segunda regla que nadie escribió.
 *
 * El texto del veredicto sólo se guarda desde 2026-11: de los 4 501 análisis de
 * la base (2026-12-10), 4 127 traen modelo recomendado y ΔAICc pero no el
 * texto. Para esos el veredicto se deduce. Las combinaciones de aquí son las
 * que hay en la base, sin excepción.
 */

import { describe, expect, it } from 'vitest';

import {
  fmtDeltaAicc,
  fraseEvidencia,
  nivelDelTexto,
  nivelEvidencia,
  nombreModelo,
  veredictoAicc,
} from 'components/admin/reporte-t2/veredictoAicc';

describe('la escala del núcleo: 2 y 7', () => {
  it('por debajo de 2 los modelos no se distinguen', () => {
    expect(nivelEvidencia(0)).toBe('indistinguibles');
    expect(nivelEvidencia(1.999)).toBe('indistinguibles');
    expect(nivelEvidencia(-1.5)).toBe('indistinguibles');
  });

  it('desde 2 evidencia moderada; desde 7 fuerte — el signo no importa', () => {
    expect(nivelEvidencia(2)).toBe('moderada');
    // Un 6,96 es MODERADO: el texto guardado lo escribe «dAICc=7.0».
    expect(nivelEvidencia(6.96)).toBe('moderada');
    expect(nivelEvidencia(7)).toBe('fuerte');
    expect(nivelEvidencia(-7)).toBe('fuerte');
    expect(nivelEvidencia(-4.2)).toBe('moderada');
  });

  it('sin dato no hay nivel ni número', () => {
    expect(nivelEvidencia(null)).toBeNull();
    expect(nivelEvidencia(undefined)).toBeNull();
    expect(nivelEvidencia(NaN)).toBeNull();
    expect(nivelEvidencia(Infinity)).toBeNull();
    expect(fmtDeltaAicc(null)).toBe('—');
    expect(fmtDeltaAicc(NaN)).toBe('—');
  });

  it('ΔAICc con dos decimales y signo', () => {
    // t2r_20261204_151708_dd0477, tal como viaja en el documento.
    expect(fmtDeltaAicc(5.109444369335051)).toBe('+5.11');
    expect(fmtDeltaAicc(-0.5)).toBe('−0.50');
    expect(fmtDeltaAicc(0)).toBe('+0.00');
  });
});

describe('el nivel que dice el texto guardado', () => {
  it('lo lee antes que el ΔAICc: el texto escribe el número con un decimal', () => {
    // Dos análisis de la base: «moderada (dAICc=7.0)» con ΔAICc = 6,96. El
    // núcleo lo decidió moderado; el número redondeado diría fuerte.
    expect(nivelDelTexto("'2-Comp-CS' mejor con evidencia moderada (dAICc=7.0).")).toBe('moderada');
  });

  it('los tres niveles', () => {
    expect(nivelDelTexto("Modelos INDISTINGUIBLES (dAICc < 2). Por parsimonia se recomienda '2-Comp-CS' (5 parametros)."))
      .toBe('indistinguibles');
    expect(nivelDelTexto("'3-Comp-CS' mejor con evidencia fuerte (dAICc=9.3).")).toBe('fuerte');
    expect(nivelDelTexto('otra cosa')).toBeNull();
  });
});

describe('cómo se nombra el modelo', () => {
  it('por el prefijo, con o sin sufijo', () => {
    expect(nombreModelo('2-Comp-CS')).toBe('bi-componente');
    expect(nombreModelo('3-Comp-CS')).toBe('tricomponente');
    expect(nombreModelo('Mono')).toBeNull();
    expect(nombreModelo(null)).toBeNull();
  });

  it('la frase corta de la evidencia', () => {
    expect(fraseEvidencia('moderada', '2-Comp-CS')).toBe('evidencia moderada a favor del bi-componente');
    expect(fraseEvidencia('fuerte', '3-Comp-CS')).toBe('evidencia fuerte a favor del tricomponente');
    expect(fraseEvidencia('indistinguibles', '2-Comp-CS'))
      .toBe('los modelos no se distinguen (ΔAICc < 2): por parsimonia se recomienda el bi-componente');
    expect(fraseEvidencia(null, '2-Comp-CS')).toBe('');
  });
});

describe('el veredicto de un análisis', () => {
  it('con texto guardado se muestra el del análisis, tal cual', () => {
    // t2r_20261204_151708_dd0477
    const v = veredictoAicc({
      veredicto_modelos: "'2-Comp-CS' mejor con evidencia moderada (dAICc=5.1).",
      delta_aicc: 5.109444369335051,
      modelo_recomendado: '2-Comp-CS',
    });
    expect(v).toEqual({
      texto: "'2-Comp-CS' mejor con evidencia moderada (dAICc=5.1).",
      nivel: 'moderada',
      deducido: false,
      frase: 'evidencia moderada a favor del bi-componente',
    });
  });

  it('con texto guardado, el nivel es el del texto aunque el número redondeado diga otra cosa', () => {
    const v = veredictoAicc({
      veredicto_modelos: "'2-Comp-CS' mejor con evidencia moderada (dAICc=7.0).",
      delta_aicc: 6.96,
      modelo_recomendado: '2-Comp-CS',
    });
    expect(v.nivel).toBe('moderada');
    expect(v.deducido).toBe(false);
  });

  it('sin texto: se deduce — bi-componente con evidencia moderada (1 558 análisis)', () => {
    // El original híbrido t2_20261006_224030_578cdb no trae veredicto.
    const v = veredictoAicc({ veredicto_modelos: null, delta_aicc: 4.3637578654496565, modelo_recomendado: '2-Comp-CS' });
    expect(v.deducido).toBe(true);
    expect(v.texto).toBe('El criterio de información recomienda el bi-componente (ΔAICc = +4.36 a su favor): evidencia moderada.');
    expect(v.nivel).toBe('moderada');
  });

  it('sin texto: bi-componente con evidencia fuerte (2 414 análisis)', () => {
    const v = veredictoAicc({ veredicto_modelos: null, delta_aicc: 12.3, modelo_recomendado: '2-Comp-CS' });
    expect(v.texto).toBe('El criterio de información recomienda el bi-componente (ΔAICc = +12.30 a su favor): evidencia fuerte.');
    expect(v.nivel).toBe('fuerte');
  });

  it('sin texto: modelos indistinguibles, gana el bi-componente por parsimonia (138 análisis)', () => {
    const v = veredictoAicc({ veredicto_modelos: null, delta_aicc: 0.5, modelo_recomendado: '2-Comp-CS' });
    expect(v.nivel).toBe('indistinguibles');
    expect(v.texto).toBe('Modelos indistinguibles (ΔAICc menor que 2): por parsimonia se recomienda el bi-componente.');
    expect(v.texto).not.toContain('evidencia');
  });

  it('sin texto: el tricomponente ajusta apenas mejor y aun así gana el simple (96 análisis)', () => {
    const v = veredictoAicc({ veredicto_modelos: null, delta_aicc: -0.5, modelo_recomendado: '2-Comp-CS' });
    expect(v.nivel).toBe('indistinguibles');
    expect(v.texto).toBe(
      'Con ΔAICc = −0.50 a favor del tricomponente los modelos no se distinguen (diferencia menor que 2): '
      + 'gana el más simple, el bi-componente.',
    );
  });

  it('sin texto: tricomponente recomendado, moderado (178) y fuerte (117)', () => {
    expect(veredictoAicc({ veredicto_modelos: null, delta_aicc: -4.2, modelo_recomendado: '3-Comp-CS' }).texto)
      .toBe('El criterio de información recomienda el tricomponente (ΔAICc = −4.20 a su favor): evidencia moderada.');
    expect(veredictoAicc({ veredicto_modelos: null, delta_aicc: -9, modelo_recomendado: '3-Comp-CS' }).texto)
      .toBe('El criterio de información recomienda el tricomponente (ΔAICc = −9.00 a su favor): evidencia fuerte.');
  });

  it('lo que el núcleo no hace no se viste de parsimonia', () => {
    // Tricomponente recomendado con el ΔAICc a favor del bi-componente: no
    // existe en la base. Si apareciera, se dice que no se distinguen y ya.
    const v = veredictoAicc({ veredicto_modelos: null, delta_aicc: 0.5, modelo_recomendado: '3-Comp-CS' })!;
    expect(v.texto).toContain('los modelos no se distinguen');
    expect(v.frase).toBe('los modelos no se distinguen (ΔAICc < 2)');
  });

  it('tricomponente recomendado por menos de 2 no deja un «null» donde iría la evidencia', () => {
    // Tampoco existe en la base. Antes salía «…a su favor): null.».
    const v = veredictoAicc({ veredicto_modelos: null, delta_aicc: -0.4, modelo_recomendado: '3-Comp-CS' })!;
    expect(v.texto).toBe('El criterio de información recomienda el tricomponente (ΔAICc = −0.40 a su favor).');
    expect(v.texto).not.toContain('null');
    expect(v.nivel).toBe('indistinguibles');
  });

  it('sin texto NI con qué deducir no se inventa un veredicto', () => {
    expect(veredictoAicc({ veredicto_modelos: null, delta_aicc: null, modelo_recomendado: null })).toBeNull();
    // Modelo recomendado sin ΔAICc…
    expect(veredictoAicc({ veredicto_modelos: null, delta_aicc: null, modelo_recomendado: '2-Comp-CS' })).toBeNull();
    // …ni ΔAICc sin modelo de los dos:
    expect(veredictoAicc({ veredicto_modelos: null, delta_aicc: 5.1, modelo_recomendado: 'Mono' })).toBeNull();
    expect(veredictoAicc({ veredicto_modelos: '   ', delta_aicc: 5.1, modelo_recomendado: 'Mono' })).toBeNull();
  });

  it('un texto guardado que no dice el nivel toma el del ΔAICc', () => {
    const v = veredictoAicc({ veredicto_modelos: 'Dos modelos evaluados', delta_aicc: 9.5, modelo_recomendado: '2-Comp-CS' })!;
    expect(v.nivel).toBe('fuerte');
    expect(v.texto).toBe('Dos modelos evaluados.');
  });
});
