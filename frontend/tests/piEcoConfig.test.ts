/**
 * Qué dos ecos usa el PI clásico dual-eco cuando el navegador no guardó ninguno.
 *
 * POR QUÉ ESTO MERECÍA TESTS
 * --------------------------
 * `cargarPIConfig` no tenía ninguno, y tenía un defecto que no se veía en el
 * código: la preferencia se leía con `Number(localStorage.getItem(clave))`, y
 * una clave SIN guardar devuelve `null`... que `Number` convierte en 0. Como 0
 * es un número finito, «el eco más cercano a 0» ganaba para los DOS TEs, y el
 * eco largo terminaba en el último de la rejilla (25 ms) en lugar del canónico
 * de 12,2 ms —justo lo que el propio componente anuncia debajo del selector.
 *
 * Se comprobó en el navegador sobre el reporte del 2026-12-10: las cuatro
 * claves del PI en `localStorage` eran `null`.
 */

import { describe, expect, it } from 'vitest';

import {
  TE_LARGO_CANONICO_US,
  cargarPIConfig,
} from 'components/admin/tricomponent/PIEcoSelector';

/** La rejilla de t2r_20261204_151708_dd0477 (16 ecos, con el canónico de 12,2 ms). */
const REJILLA = [30, 50, 100, 200, 500, 600, 800, 1000, 2500, 4000, 8000, 10000, 12200, 16000, 20000, 25000];

const sinPreferencia = (): null => null;
const conPreferencia = (valores: Record<string, string>) => (clave: string): string | null =>
  valores[clave] ?? null;

describe('sin preferencia guardada: los canónicos', () => {
  it('corto = el primer eco, largo = el de 12,2 ms — aunque haya ecos más largos', () => {
    expect(cargarPIConfig(REJILLA, sinPreferencia))
      .toEqual({ teCortoUs: 30, teLargoUs: TE_LARGO_CANONICO_US });
  });

  it('antes el eco largo caía al último de la rejilla', () => {
    // El defecto: `Number(null) === 0` pedía «el eco más cercano a 0» para los
    // dos TEs y el largo terminaba en 25 000 µs.
    expect(Number(null)).toBe(0);
    expect(TE_LARGO_CANONICO_US).toBe(12_200);
    expect(cargarPIConfig(REJILLA, sinPreferencia)?.teLargoUs).not.toBe(25000);
  });

  it('sin el `localStorage` del navegador tampoco se cae', () => {
    // Servidor y pruebas: `localStorage` no existe. Sin preferencias válidas
    // vuelve lo canónico, que es lo que devuelve el lector por defecto.
    expect(cargarPIConfig(REJILLA)?.teLargoUs).toBe(12200);
  });
});

describe('cuando la rejilla no trae el eco canónico', () => {
  it('usa el más cercano', () => {
    // Sin 12 200 µs: 16 000 está a 3 800 y 8 000 a 4 200.
    const rejilla = [30, 60, 100, 200, 500, 1000, 2500, 4000, 8000, 16000, 25000];
    expect(cargarPIConfig(rejilla, sinPreferencia)).toEqual({ teCortoUs: 30, teLargoUs: 16000 });
  });
});

describe('con preferencia guardada', () => {
  it('manda la preferencia', () => {
    const leer = conPreferencia({
      'analisis-t2.pi.teCortoUs': '50',
      'analisis-t2.pi.teLargoUs': '8000',
    });
    expect(cargarPIConfig(REJILLA, leer)).toEqual({ teCortoUs: 50, teLargoUs: 8000 });
  });

  it('si el eco guardado ya no está en la rejilla, el más cercano', () => {
    const leer = conPreferencia({
      'analisis-t2.pi.teCortoUs': '45',     // protocolo nuevo sin el eco de 45 µs → 50
      'analisis-t2.pi.teLargoUs': '11500',  // → 12 200 (|11500 − 12200| < |10000 − 11500|)
    });
    expect(cargarPIConfig(REJILLA, leer)).toEqual({ teCortoUs: 50, teLargoUs: 12200 });
    // A la misma distancia de dos ecos se queda con el primero.
    expect(cargarPIConfig(REJILLA, conPreferencia({ 'analisis-t2.pi.teCortoUs': '40' })))
      .toEqual({ teCortoUs: 30, teLargoUs: 12200 });
  });

  it('sólo uno guardado: el otro queda en su canónico', () => {
    const leer = conPreferencia({ 'analisis-t2.pi.teLargoUs': '16000' });
    expect(cargarPIConfig(REJILLA, leer)).toEqual({ teCortoUs: 30, teLargoUs: 16000 });
  });
});

describe('preferencia guardada que no sirve', () => {
  it('vacía o no numérica: se ignora y quedan los canónicos', () => {
    expect(cargarPIConfig(REJILLA, conPreferencia({ 'analisis-t2.pi.teCortoUs': '', 'analisis-t2.pi.teLargoUs': '   ' })))
      .toEqual({ teCortoUs: 30, teLargoUs: 12200 });
    expect(cargarPIConfig(REJILLA, conPreferencia({ 'analisis-t2.pi.teLargoUs': 'abc' })))
      .toEqual({ teCortoUs: 30, teLargoUs: 12200 });
  });
});

describe('rejilla insuficiente', () => {
  it('menos de dos ecos: no hay PI dual-eco', () => {
    expect(cargarPIConfig([], sinPreferencia)).toBeNull();
    expect(cargarPIConfig([30], sinPreferencia)).toBeNull();
  });
});
