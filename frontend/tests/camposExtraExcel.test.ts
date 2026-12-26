/**
 * Tests del helper de columnas dinámicas del export Excel (Etapa 7
 * campos-dinamicos): defs activas + inactivas con datos, orden, cabeceras
 * con unidad, claves huérfanas y celdas sin redondear.
 */
import { describe, expect, it } from 'vitest';

import {
  buildCamposExtraColumns,
  formatCampoExtraCell,
} from '../src/services/registro-paciente.service';
import type { CampoPaciente } from '../src/types/patient';

function def(fk: string, extra: Partial<CampoPaciente> = {}): CampoPaciente {
  return {
    object_id: 'x', field_key: fk, label: fk, tipo_campo: 'numero',
    requerido: false, orden: 0, seccion: 'otros', activo: true,
    es_nucleo: false, storage: 'campos_extra', origen: 'pi',
    ...extra,
  } as CampoPaciente;
}

describe('buildCamposExtraColumns', () => {
  it('incluye activas y ordena por orden, con unidad en la cabecera', () => {
    const cols = buildCamposExtraColumns(
      [def('b', { orden: 20, label: 'B' }), def('a', { orden: 10, label: 'A', unidad: 'mm' })],
      [{ campos_extra: {} }],
    );
    expect(cols.map(c => c.header)).toEqual(['A (mm)', 'B']);
  });

  it('excluye inactivas SIN datos e incluye inactivas CON datos', () => {
    const defs = [
      def('sin_datos', { activo: false }),
      def('con_datos', { activo: false, label: 'Histórica' }),
    ];
    const cols = buildCamposExtraColumns(defs, [{ campos_extra: { con_datos: 1.2345 } }]);
    expect(cols.map(c => c.fieldKey)).toEqual(['con_datos']);
  });

  it('ignora defs del núcleo (storage columna)', () => {
    const cols = buildCamposExtraColumns(
      [def('edad', { storage: 'columna', es_nucleo: true })],
      [{ campos_extra: {} }],
    );
    expect(cols).toEqual([]);
  });

  it('claves con datos sin def salen como columna cruda al final', () => {
    const cols = buildCamposExtraColumns(
      [def('a', { label: 'A' })],
      [{ campos_extra: { zombi: 9 } }],
    );
    expect(cols.map(c => c.header)).toEqual(['A', 'zombi']);
  });

  it('sin defs (API caída) exporta las claves presentes en los datos', () => {
    const cols = buildCamposExtraColumns([], [{ campos_extra: { x: 1, y: 2 } }]);
    expect(cols.map(c => c.fieldKey)).toEqual(['x', 'y']);
  });
});

describe('formatCampoExtraCell', () => {
  it('numeros pasan crudos, sin redondear (precisión completa)', () => {
    expect(formatCampoExtraCell(1.234567890123)).toBe(1.234567890123);
  });
  it('booleanos y listas legibles; null vacío', () => {
    expect(formatCampoExtraCell(true)).toBe('Si');
    expect(formatCampoExtraCell(false)).toBe('No');
    expect(formatCampoExtraCell(['a', 'b'])).toBe('a, b');
    expect(formatCampoExtraCell(null)).toBe('');
  });
});
