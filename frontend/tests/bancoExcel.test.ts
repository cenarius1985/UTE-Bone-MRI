/**
 * Lectura de Excel del banco de pruebas.
 *
 * LO QUE SE DEFIENDE, EN PALABRAS DEL RUNBOOK
 * -------------------------------------------
 * - «La plantilla que se descarga **se puede volver a subir** sin errores.»
 * - «Un Excel malo **falla con el motivo**, no en silencio.»
 *
 * Hasta ahora eso estaba comprobado sólo por un arnés externo que no quedaba en
 * ningún sitio. Un test que no corre con la suite no defiende nada al mes
 * siguiente.
 *
 * POR QUÉ NO SE PRUEBA `descargarPlantilla` ENTERA
 * ------------------------------------------------
 * Pide al backend la serie de ejemplo, así que exigiría el stack levantado y
 * convertiría un test unitario en uno de integración que falla por motivos
 * ajenos. Lo que sí se prueba es el **viaje de ida y vuelta**: se construye un
 * libro con las mismas columnas que escribe la plantilla y se comprueba que el
 * lector lo acepta y devuelve los mismos números.
 *
 * LO IMPORTANTE ES QUE SEPA RECHAZAR
 * ----------------------------------
 * Un lector que aceptara cualquier cosa pasaría igual de bien un test de «lee un
 * fichero bueno». Lo que lo distingue de uno correcto es que **localice** el
 * fallo: fila, columna y motivo.
 */

import { describe, expect, it } from 'vitest';
import * as XLSX from 'xlsx';

import { BancoExcel, COLUMNAS } from 'services/bancoExcel.service';

/** Un `File` a partir de un libro, que es lo que recibe el lector en el navegador. */
function comoFile(wb: XLSX.WorkBook, nombre = 'prueba.xlsx'): File {
  const buf = XLSX.write(wb, { type: 'array', bookType: 'xlsx' }) as ArrayBuffer;
  return new File([buf], nombre);
}

function libro(filas: Record<string, unknown>[], hoja = 'Datos'): XLSX.WorkBook {
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(filas), hoja);
  return wb;
}

/** Una serie sana de 12 ecos, con las mismas columnas que la plantilla. */
const SERIE_BUENA = [
  20, 50, 100, 200, 500, 1000, 2500, 4000, 8000, 12200, 20000, 25000,
].map((te, i) => ({
  'TE': te,
  'Promedio': 100 * Math.exp(-te / 6000) + 5,
  'STD Ruido': 1.31,
  'Promedio Ruido': 1.64,
  'Desviación Estándar': 2.5 + i * 0.1,
}));

describe('la plantilla se puede volver a subir', () => {
  it('lee las 12 filas sin un solo error', async () => {
    const r = await BancoExcel.leerExcel(comoFile(libro(SERIE_BUENA)));
    const errores = r.problemas.filter((p) => p.gravedad === 'error');
    expect(errores).toEqual([]);
    expect(r.n_filas).toBe(12);
    expect(r.serie).not.toBeNull();
  });

  it('los números sobreviven al viaje por Excel', async () => {
    const r = await BancoExcel.leerExcel(comoFile(libro(SERIE_BUENA)));
    expect(r.serie!.te_us).toEqual(SERIE_BUENA.map((f) => f['TE']));
    r.serie!.promedio.forEach((v, i) => {
      expect(v).toBeCloseTo(SERIE_BUENA[i]['Promedio'] as number, 6);
    });
  });

  it('conserva las columnas opcionales cuando están completas', async () => {
    const r = await BancoExcel.leerExcel(comoFile(libro(SERIE_BUENA)));
    expect(r.serie!.std_ruido).toHaveLength(12);
    expect(r.serie!.desviacion_estandar).toHaveLength(12);
  });

  it('prefiere la hoja "Datos" cuando el libro trae varias', async () => {
    const wb = libro(SERIE_BUENA, 'Ejemplo');
    XLSX.utils.book_append_sheet(
      wb, XLSX.utils.json_to_sheet(SERIE_BUENA.slice(0, 4)), 'Datos');
    const r = await BancoExcel.leerExcel(comoFile(wb));
    expect(r.hoja).toBe('Datos');
    expect(r.n_filas).toBe(4);
  });
});

describe('un Excel malo falla CON EL MOTIVO', () => {
  it('localiza cada problema por fila y columna', async () => {
    const wb = libro([
      { 'TE': 500, 'Promedio': 100, 'STD Ruido': 2 },      // fila 2: bien
      { 'TE': 1200, 'Promedio': 'abc', 'STD Ruido': 2 },   // fila 3: no numérico
      { 'TE': -3, 'Promedio': 50, 'STD Ruido': 2 },        // fila 4: TE <= 0
      { 'TE': 4000, 'Promedio': -10, 'STD Ruido': 2 },     // fila 5: señal negativa
      { 'TE': 8000, 'Promedio': '', 'STD Ruido': 2 },      // fila 6: celda vacía
    ]);
    const r = await BancoExcel.leerExcel(comoFile(wb));
    const err = r.problemas.filter((p) => p.gravedad === 'error');

    // Cada uno señalado donde se puede arreglar, no un «fichero inválido».
    expect(err).toContainEqual(expect.objectContaining({
      fila: 3, columna: 'Promedio', motivo: 'No es un número.' }));
    expect(err).toContainEqual(expect.objectContaining({
      fila: 4, columna: 'TE' }));
    expect(err).toContainEqual(expect.objectContaining({
      fila: 5, columna: 'Promedio' }));
    expect(err).toContainEqual(expect.objectContaining({
      fila: 6, columna: 'Promedio' }));

    // Y ningún error de celda puede llegar sin fila: sin ella no se arregla.
    err.filter((p) => p.columna).forEach((p) => expect(p.fila).not.toBeNull());
  });

  it('dice QUÉ columnas obligatorias faltan, no que el fichero es inválido', async () => {
    const r = await BancoExcel.leerExcel(comoFile(libro([{ 'TE': 500, 'Otra': 1 }])));
    expect(r.serie).toBeNull();
    expect(r.problemas[0].columna).toContain('Promedio');
    expect(r.problemas[0].columna).toContain('STD Ruido');
  });

  it('avisa del TE escrito en milisegundos SIN rechazarlo', async () => {
    // 12,2 ms escritos «12.2» en una columna que pide µs. Es el error que
    // produjo el TE de 812 ms en producción. Aviso y no error: un TE de 12 µs
    // es absurdo pero legal, y el banco no está para decidir por nadie.
    const filas = SERIE_BUENA.map((f, i) => (i === 0 ? { ...f, 'TE': 12.2 } : f));
    const r = await BancoExcel.leerExcel(comoFile(libro(filas)));
    const avisos = r.problemas.filter((p) => p.gravedad === 'aviso');
    expect(avisos.some((p) => /milisegundos/.test(p.motivo))).toBe(true);
    expect(r.problemas.filter((p) => p.gravedad === 'error')).toEqual([]);
    expect(r.serie).not.toBeNull();       // se puede ajustar igual
  });

  it('no rellena huecos: descarta la columna opcional entera y lo dice', async () => {
    // Rellenar por interpolación produciría un ajuste sobre datos que el usuario
    // nunca midió y que además parecerían suyos. Usarla a medias desalinearía
    // los ecos sin que se notara.
    const filas = SERIE_BUENA.map((f, i) =>
      i < 6 ? f : { ...f, 'Desviación Estándar': '' });
    const r = await BancoExcel.leerExcel(comoFile(libro(filas)));
    expect(r.serie!.desviacion_estandar).toBeNull();
    expect(r.problemas.some(
      (p) => p.columna === 'Desviación Estándar' && /se ignora entera/.test(p.motivo),
    )).toBe(true);
    expect(r.serie!.promedio).toHaveLength(12);   // lo obligatorio no se toca
  });

  it('un fichero sin filas no se lee en silencio', async () => {
    const r = await BancoExcel.leerExcel(comoFile(libro([])));
    expect(r.serie).toBeNull();
    expect(r.problemas.length).toBeGreaterThan(0);
  });
});

describe('tolerancias que evitan rechazos absurdos', () => {
  it('acepta la cabecera sin acentos y en mayúsculas', async () => {
    const filas = SERIE_BUENA.map((f) => ({
      'te': f['TE'], 'PROMEDIO': f['Promedio'], 'std ruido': f['STD Ruido'],
      'DESVIACION ESTANDAR': f['Desviación Estándar'],
    }));
    const r = await BancoExcel.leerExcel(comoFile(libro(filas)));
    expect(r.problemas.filter((p) => p.gravedad === 'error')).toEqual([]);
    expect(r.serie!.desviacion_estandar).toHaveLength(12);
  });

  it('acepta coma decimal, que en un Excel en español es lo normal', async () => {
    const filas = SERIE_BUENA.map((f) => ({
      ...f, 'Promedio': String(f['Promedio']).replace('.', ','),
    }));
    const r = await BancoExcel.leerExcel(comoFile(libro(filas)));
    expect(r.problemas.filter((p) => p.gravedad === 'error')).toEqual([]);
    expect(r.serie!.promedio[0]).toBeCloseTo(SERIE_BUENA[0]['Promedio'] as number, 4);
  });

  it('ignora las filas vacías del final, que Excel arrastra siempre', async () => {
    const filas = [...SERIE_BUENA,
      { 'TE': '', 'Promedio': '', 'STD Ruido': '' },
      { 'TE': '', 'Promedio': '', 'STD Ruido': '' }];
    const r = await BancoExcel.leerExcel(comoFile(libro(filas)));
    expect(r.n_filas).toBe(12);
    expect(r.problemas.filter((p) => p.gravedad === 'error')).toEqual([]);
  });
});

describe('el contrato de columnas', () => {
  it('las obligatorias son TE, Promedio y STD Ruido', () => {
    const obligatorias = COLUMNAS.filter((c) => c.obligatoria).map((c) => c.nombre);
    expect(obligatorias).toEqual(['TE', 'Promedio', 'STD Ruido']);
  });

  it('las dos columnas que se confunden están documentadas por separado', () => {
    // Confundirlas produjo una conclusión falsa sobre σ durante el desarrollo
    // del core y sólo se deshizo con un fantasma. Si alguien fusionara estas
    // descripciones, el aviso perdería su sentido.
    const std = COLUMNAS.find((c) => c.nombre === 'STD Ruido')!;
    const desv = COLUMNAS.find((c) => c.nombre === 'Desviación Estándar')!;
    expect(std.que_es).toMatch(/FONDO/);
    expect(desv.que_es).toMatch(/ROI de tejido/);
    expect(std.que_es).not.toBe(desv.que_es);
  });
});
