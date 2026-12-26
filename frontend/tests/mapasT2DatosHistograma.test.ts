/**
 * Los datos del histograma «Distribución T2* (µs)» tienen que poder cruzarse
 * por el id del sujeto de prueba.
 *
 * LO QUE AQUÍ SE PROTEGE
 * ----------------------
 * La carpeta de reconstrucción se llama `HHMMSS_<codigo_estudio>`: el prefijo
 * horario identifica la ADQUISICIÓN, no al sujeto —un sujeto tiene una carpeta
 * por adquisición—. Cruzar por la carpeta completa separa lo que es el mismo
 * sujeto; el id del sujeto es la carpeta sin ese prefijo.
 *
 * Y la tabla del histograma tiene que reproducir los bins TAL COMO el gráfico:
 * `bins_us` trae los BORDES (uno más que `counts`), así que el bin i va de
 * `bins_us[i]` a `bins_us[i + 1]`.
 */

import { describe, expect, it } from 'vitest';

import {
  CABECERA_HISTOGRAMA,
  filasComoTexto,
  filasDeHistograma,
  totalesDeHistograma,
} from 'components/admin/mapas-t2/histogramData';
import { idSujetoDe } from 'components/admin/mapas-t2/historyUtils';
import { MapasT2Service } from 'services/mapasT2.service';

describe('idSujetoDe — el id del sujeto es la carpeta sin el prefijo horario', () => {
  it('quita HHMMSS_ del nombre real de la reconstrucción', () => {
    expect(idSujetoDe({ carpeta_reconstruccion: '221657_TIBIA-20000921234058' }))
      .toBe('TIBIA-20000921234058');
  });

  it('no quita dígitos que no sean exactamente seis seguidos de guion bajo', () => {
    expect(idSujetoDe({ carpeta_reconstruccion: 'TIBIA-20000921234058' }))
      .toBe('TIBIA-20000921234058');
    expect(idSujetoDe({ carpeta_reconstruccion: '12345_TIBIA-1' })).toBe('12345_TIBIA-1');
  });

  it('los phantoms de prueba conservan lo que sigue a _Paciente-', () => {
    expect(idSujetoDe({ carpeta_reconstruccion: '160000_Paciente-999' })).toBe('999');
  });

  it('si el backend ya manda id_sujeto, manda el backend', () => {
    expect(idSujetoDe({ id_sujeto: 'X-1', carpeta_reconstruccion: '221657_TIBIA-1' })).toBe('X-1');
  });

  it('sin carpeta devuelve cadena vacía (nunca lanza)', () => {
    expect(idSujetoDe({ carpeta_reconstruccion: null })).toBe('');
    expect(idSujetoDe({})).toBe('');
  });
});

const hist = (edges: number[], counts: number[]) => ({ bins_us: edges, counts });

describe('filasDeHistograma — una fila por bin y serie', () => {
  it('usa bins_us como BORDES: el bin i va de bins_us[i] a bins_us[i+1]', () => {
    const filas = filasDeHistograma([{
      key: 'water', label: 'Water', color: '#0d9488', t2MapId: 't2w_1',
      hist: hist([10, 20, 40], [3, 1]),
    }]);
    expect(filas).toHaveLength(2);
    expect(filas[0]).toMatchObject({
      serie: 'Water', idAnalisis: 't2w_1', bin: 1, desde: 10, hasta: 20, centro: 15, pixeles: 3,
    });
    expect(filas[1]).toMatchObject({ bin: 2, desde: 20, hasta: 40, centro: 30, pixeles: 1 });
  });

  it('el porcentaje es sobre los píxeles que entran al histograma de ESA serie', () => {
    const [a, b] = filasDeHistograma([{
      key: 'fat', label: 'Fat', color: '#ea580c', t2MapId: 't2f_1',
      hist: hist([0, 1, 2], [3, 1]),
    }]);
    expect(a.pct).toBeCloseTo(75);
    expect(b.pct).toBeCloseTo(25);
  });

  it('sin histograma (aún no cargado) la serie no aporta filas', () => {
    const filas = filasDeHistograma([
      { key: 'total', label: 'Total', color: '#2563eb', t2MapId: 't2_1', hist: null },
      { key: 'fat', label: 'Fat', color: '#ea580c', t2MapId: 't2f_1', hist: hist([0, 1], [2]) },
    ]);
    expect(filas.map((f) => f.serie)).toEqual(['Fat']);
  });

  it('cada serie conserva el id de SU análisis', () => {
    const filas = filasDeHistograma([
      { key: 'water', label: 'Water', color: '#0d9488', t2MapId: 't2w_A', hist: hist([0, 1], [1]) },
      { key: 'fat', label: 'Fat', color: '#ea580c', t2MapId: 't2f_B', hist: hist([0, 1], [1]) },
    ]);
    expect(filas.map((f) => f.idAnalisis)).toEqual(['t2w_A', 't2f_B']);
  });

  it('un histograma con más bordes que conteos se recorta en vez de leer undefined', () => {
    const filas = filasDeHistograma([{
      key: 'total', label: 'Total', color: '#2563eb', t2MapId: 't2_1',
      hist: hist([0, 1, 2, 3], [5]),
    }]);
    expect(filas).toHaveLength(1);
    expect(filas[0].hasta).toBe(1);
    expect(filas[0].pct).toBeCloseTo(100);
  });

  it('un total de cero píxeles no divide por cero', () => {
    const [fila] = filasDeHistograma([{
      key: 'total', label: 'Total', color: '#2563eb', t2MapId: 't2_1',
      hist: hist([0, 1], [0]),
    }]);
    expect(fila.pct).toBe(0);
  });
});

describe('filasComoTexto / totalesDeHistograma', () => {
  const series = [
    { key: 'water' as const, label: 'Water', color: '#0d9488', t2MapId: 't2w_A', hist: hist([0, 10, 30], [3, 1]) },
    { key: 'fat' as const, label: 'Fat', color: '#ea580c', t2MapId: 't2f_B', hist: hist([5, 6], [2]) },
  ];

  it('el texto para copiar lleva cabecera, id del sujeto y un campo por tabulador', () => {
    const lineas = filasComoTexto(filasDeHistograma(series), 'TIBIA-20000921234058').split('\n');
    expect(lineas).toHaveLength(4);
    expect(lineas[0].split('\t')).toEqual([...CABECERA_HISTOGRAMA]);
    expect(lineas[1]).toBe(
      'Water\tTIBIA-20000921234058\tt2w_A\t1\t0.0000\t10.0000\t5.0000\t3\t75.00',
    );
    expect(lineas[3].split('\t')[1]).toBe('TIBIA-20000921234058');
  });

  it('sin sujeto la columna queda vacía (la tabla no pierde la columna)', () => {
    const [, segunda] = filasComoTexto(filasDeHistograma(series)).split('\n');
    expect(segunda.split('\t')[1]).toBe('');
    expect(segunda.split('\t')).toHaveLength(CABECERA_HISTOGRAMA.length);
  });

  it('los totales cuentan los píxeles que entran al histograma de cada serie', () => {
    expect(totalesDeHistograma(series)).toBe('Water: 4 píxeles en 2 bins · Fat: 2 píxeles en 1 bin');
  });
});

describe('URLs de descarga (Excel general e informe PDF)', () => {
  it('el Excel general sin filtros no lleva query', () => {
    expect(MapasT2Service.exportExcelGeneralUrl())
      .toBe('/api/mapas-t2/api/v1/t2-map/export-excel-general');
  });

  it('el Excel general codifica fechas y sujeto', () => {
    expect(MapasT2Service.exportExcelGeneralUrl({ fecha_desde: '2026-12-09', id_sujeto: 'TIBIA-1' }))
      .toBe('/api/mapas-t2/api/v1/t2-map/export-excel-general?fecha_desde=2026-12-09&id_sujeto=TIBIA-1');
  });

  it('el informe PDF descarga por defecto y abre en el navegador con inline', () => {
    expect(MapasT2Service.reportPdfUrl('t2w_1'))
      .toBe('/api/mapas-t2/api/v1/t2-map/t2w_1/report-pdf?inline=0');
    expect(MapasT2Service.reportPdfUrl('t2w_1', true))
      .toBe('/api/mapas-t2/api/v1/t2-map/t2w_1/report-pdf?inline=1');
  });
});
