/**
 * Tamaño con que se muestra en pantalla una imagen de mapa agrandada sin
 * interpolar (el zoom en la máscara): cada píxel original como un bloque de
 * un número entero de píxeles, todos iguales, y el mayor que cabe.
 *
 * LO QUE AQUÍ SE PROTEGE
 * ----------------------
 * · El bloque es entero: el ancho se reparte exacto en píxeles originales.
 * · Aprovecha el sitio: con más ancho disponible, la imagen no se encoge; y
 *   crece de a un píxel original por vez.
 * · Nunca baja del tamaño con que viene la imagen; si ni así cabe, no se fija
 *   ancho (null) y la imagen se reduce al sitio.
 * · Sin caja (imagen completa) se conservan enteros los píxeles de la imagen.
 * · Una imagen que no fue agrandada un número entero de veces no se mide por
 *   bloques originales (saldrían disparejos): se conservan sus píxeles.
 */

import { describe, expect, it } from 'vitest';

import { anchoDeBloques } from 'components/admin/mapas-t2/tamanoDeImagen';

// Mapa real: la caja de 37 px de la sesión 2026-07-20/073544_TIBIA-20000611162950
// agrandada 14 veces → 518 px de imagen.
const NATURAL = 518;
const CAJA = 37;

describe('anchoDeBloques — el zoom en la máscara', () => {
  it('cada píxel original, un bloque entero de píxeles', () => {
    for (const ancho of [518, 540, 568, 600, 650, 718, 900, 1100, 1500]) {
      const w = anchoDeBloques(NATURAL, ancho, CAJA);
      if (w == null) continue;
      expect(w % CAJA).toBe(0);
      expect(w).toBeLessThanOrEqual(ancho);
      expect(w).toBeGreaterThanOrEqual(NATURAL);
    }
  });

  it('toma el bloque entero más grande que cabe', () => {
    expect(anchoDeBloques(NATURAL, 518, CAJA)).toBe(518);      // 14 px por píxel: justo
    expect(anchoDeBloques(NATURAL, 568, CAJA)).toBe(555);      // 15
    expect(anchoDeBloques(NATURAL, 718, CAJA)).toBe(703);      // 19
    expect(anchoDeBloques(NATURAL, 1100, CAJA)).toBe(1073);    // 29
  });

  it('no baja del tamaño con que viene la imagen', () => {
    expect(anchoDeBloques(NATURAL, 517, CAJA)).toBeNull();     // no cabe entera
    expect(anchoDeBloques(NATURAL, 300, CAJA)).toBeNull();
  });

  it('sin caja (imagen completa): píxeles enteros de la imagen', () => {
    expect(anchoDeBloques(256, 718, null)).toBe(512);          // ×2
    expect(anchoDeBloques(256, 300, null)).toBe(256);          // ×1
    expect(anchoDeBloques(256, 200, null)).toBeNull();         // no cabe entera
    expect(anchoDeBloques(518, 1100, null)).toBe(1036);        // ×2
  });

  it('imagen agrandada un número no entero de veces: sus píxeles, enteros', () => {
    expect(anchoDeBloques(518, 1100, 250)).toBe(1036);         // 518/250 = 2,07: no por bloques
    expect(anchoDeBloques(518, 600, 250)).toBe(518);
  });

  it('con más ancho disponible nunca sale más chica', () => {
    let anterior = 0;
    for (const ancho of [300, 400, 500, 518, 555, 600, 700, 800, 1000, 1400]) {
      const w = anchoDeBloques(NATURAL, ancho, CAJA) ?? 0;
      expect(w).toBeGreaterThanOrEqual(anterior);
      anterior = w;
    }
  });

  it('sin medidas válidas, nada', () => {
    expect(anchoDeBloques(0, 600, CAJA)).toBeNull();
    expect(anchoDeBloques(NATURAL, 0, CAJA)).toBeNull();
    expect(anchoDeBloques(NATURAL, 600, 0)).toBe(518);         // caja 0 = sin caja
    expect(anchoDeBloques(Number.NaN, 600, CAJA)).toBeNull();
  });
});
