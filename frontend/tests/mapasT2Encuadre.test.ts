/**
 * Encuadre de las imágenes de mapas-t2: la preferencia que se recuerda entre
 * páginas, el pie que dice qué recorte tiene una imagen y cómo se lee el
 * encuadre que cada análisis tiene guardado.
 *
 * LO QUE AQUÍ SE PROTEGE
 * ----------------------
 * · Todas las imágenes abren con el zoom en la máscara; «imagen completa» sólo
 *   si se elige, y esa elección se recuerda.
 * · Un análisis que no registró encuadre (anterior al zoom) cuenta como imagen
 *   completa: así la página sabe que tiene que rehacer su imagen al abrirlo.
 * · El pie dice cuántos píxeles de la imagen original ocupa la caja.
 * · Mientras una imagen se rehace para pasar al encuadre elegido, el aviso dice
 *   a cuál va (la imagen anterior no se enseña entre medio).
 */

import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import {
  AYUDA_ENCUADRE, ENCUADRE_POR_DEFECTO, TEXTO_ENCUADRE, avisoDeEncuadre, cargarEncuadre,
  encuadreDeMetadata, encuadreDelOverlay, encuadreGuardado, guardarEncuadre, pieDeEncuadre,
  recorteDeMetadata,
} from 'components/admin/mapas-t2/encuadreConfig';

// Node no trae localStorage: un Map en memoria, con la misma firma.
let almacen = new Map<string, string>();
beforeEach(() => {
  almacen = new Map();
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: {
      getItem: (k: string) => almacen.get(k) ?? null,
      setItem: (k: string, v: string) => { almacen.set(k, String(v)); },
    },
  });
});
afterEach(() => { delete (globalThis as { localStorage?: unknown }).localStorage; });

// La caja real de la sesión piloto (43 px de lado en los 256×256 reconstruidos).
const CAJA_PILOTO = { y0: 92, y1: 135, x0: 85, x1: 128 };


describe('encuadreConfig — preferencia', () => {
  it('por defecto todas las imágenes van con el zoom en la máscara', () => {
    expect(ENCUADRE_POR_DEFECTO).toBe('mascara');
    expect(cargarEncuadre()).toBe('mascara');
  });

  it('recuerda «imagen completa» sólo si se pidió; cualquier otra cosa cae al zoom', () => {
    guardarEncuadre('completa');
    expect(cargarEncuadre()).toBe('completa');
    almacen.set('mapas-t2.encuadre', 'zoom');
    expect(cargarEncuadre()).toBe('mascara');
  });

  it('sin localStorage queda el zoom', () => {
    delete (globalThis as { localStorage?: unknown }).localStorage;
    expect(cargarEncuadre()).toBe('mascara');
    expect(() => guardarEncuadre('completa')).not.toThrow();
  });

  it('el selector ofrece las dos opciones y su ayuda explica la caja', () => {
    expect(TEXTO_ENCUADRE.mascara).toBe('En la máscara (automático)');
    expect(TEXTO_ENCUADRE.completa).toBe('Imagen completa');
    expect(AYUDA_ENCUADRE).toContain('30 % de margen');
    expect(AYUDA_ENCUADRE).toContain('sin interpolar');
  });
});

describe('encuadreConfig — el pie de la imagen', () => {
  it('con el zoom dice el tamaño de la caja en píxeles de la imagen original', () => {
    expect(pieDeEncuadre('mascara', CAJA_PILOTO)).toBe('Zoom en la máscara · 43 × 43 px de la imagen original');
  });

  it('sin caja (el servidor no la trae) sólo dice que está encuadrada', () => {
    expect(pieDeEncuadre('mascara', null)).toBe('Zoom en la máscara');
    expect(pieDeEncuadre('mascara', undefined)).toBe('Zoom en la máscara');
  });

  it('con la imagen completa lo dice, aunque traiga una caja', () => {
    expect(pieDeEncuadre('completa', CAJA_PILOTO)).toBe('Imagen completa');
  });
});

describe('encuadreConfig — lo que cada análisis tiene guardado', () => {
  it('sólo «mascara» cuenta como zoom; todo lo demás, como imagen completa', () => {
    expect(encuadreGuardado('mascara')).toBe('mascara');
    expect(encuadreGuardado('completa')).toBe('completa');
    expect(encuadreGuardado(null)).toBe('completa');
    expect(encuadreGuardado(undefined)).toBe('completa');
    expect(encuadreGuardado('otro')).toBe('completa');
  });

  it('lee el recuadro que corresponde a cada tipo de análisis', () => {
    expect(encuadreDeMetadata('segmentation', { preview: { encuadre: 'mascara', recorte: CAJA_PILOTO } })).toBe('mascara');
    expect(encuadreDeMetadata('wf', { collage: { encuadre: 'mascara', recorte: CAJA_PILOTO } })).toBe('mascara');
    expect(encuadreDeMetadata('t2_map', { imagenes: { encuadre: 'mascara', recorte: CAJA_PILOTO } })).toBe('mascara');
  });

  it('los análisis anteriores al zoom (sin el dato) cuentan como imagen completa', () => {
    // Así salían: metadata sin `preview`, sin `collage` ni sin `imagenes`.
    expect(encuadreDeMetadata('segmentation', { input: {}, polygons: {} })).toBe('completa');
    expect(encuadreDeMetadata('wf', { input: {}, files: { collage: 'collage_wf.png' } })).toBe('completa');
    expect(encuadreDeMetadata('t2_map', { input: {}, files: {} })).toBe('completa');
    expect(encuadreDeMetadata('wf', null)).toBe('completa');
  });

  it('un recuadro mal formado no confunde: imagen completa', () => {
    expect(encuadreDeMetadata('segmentation', { preview: 'mascara' })).toBe('completa');
    expect(encuadreDeMetadata('wf', { collage: { encuadre: 'x' } })).toBe('completa');
    expect(encuadreDeMetadata('t2_map', { imagenes: null })).toBe('completa');
  });

  it('la caja con que quedó pintada sale del mismo recuadro; mal formada, no sale', () => {
    expect(recorteDeMetadata('segmentation', { preview: { encuadre: 'mascara', recorte: CAJA_PILOTO } }))
      .toEqual(CAJA_PILOTO);
    expect(recorteDeMetadata('wf', { collage: { encuadre: 'mascara', recorte: CAJA_PILOTO } }))
      .toEqual(CAJA_PILOTO);
    expect(recorteDeMetadata('t2_map', { imagenes: { encuadre: 'completa', recorte: null } })).toBeNull();
    expect(recorteDeMetadata('segmentation', { preview: { encuadre: 'mascara', recorte: { y0: 1 } } })).toBeNull();
    expect(recorteDeMetadata('wf', { collage: { encuadre: 'mascara', recorte: '92:135' } })).toBeNull();
    expect(recorteDeMetadata('segmentation', { input: {} })).toBeNull();
  });

  it('mientras la imagen se rehace, el aviso dice a qué encuadre va', () => {
    expect(avisoDeEncuadre('mascara')).toBe('Encuadrando en la máscara…');
    expect(avisoDeEncuadre('completa')).toBe('Volviendo a la imagen completa…');
  });

  it('el overlay T2* se lee de los parámetros con que está pintado (stats)', () => {
    expect(encuadreDelOverlay({ overlay_params: { encuadre: 'mascara' } })).toBe('mascara');
    expect(encuadreDelOverlay({ overlay_params: { encuadre: null } })).toBe('completa');
    expect(encuadreDelOverlay({ overlay_params: null })).toBe('completa');
    expect(encuadreDelOverlay({})).toBe('completa');
    expect(encuadreDelOverlay(null)).toBe('completa');
  });
});
