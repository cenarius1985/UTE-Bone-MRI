// ── Excel del banco de pruebas: plantilla y lectura ──────────────────────────
//
// DOS CAPAS DE VALIDACIÓN, Y NINGUNA SOBRA
// ----------------------------------------
// - **Aquí, por celda**: qué fila y qué columna está mal. Es lo que permite
//   arreglarlo. «Fichero inválido» obliga a adivinar.
// - **En el backend, por serie**: si la serie decae, si el TE está fuera del
//   protocolo, si σ es estimable. Ese es el contrato del modelo y vive donde
//   vive el modelo — duplicarlo aquí sería garantizar que los dos se separen.
//
// LA PLANTILLA SE GENERA CON DATOS SIMULADOS DE VERDAD
// ----------------------------------------------------
// El ejemplo no se escribe a mano: se pide al backend una serie sana real
// (`S1`, semilla fija). Así la plantilla **no puede desviarse de la física** del
// modelo, y quien la abra ve una serie que el ajuste recupera de verdad. Unos
// números inventados a mano se desincronizarían en el primer cambio del modelo,
// y en silencio.

import { BancoService } from 'services/banco.service';
import type { SerieT2 } from 'types/banco.types';

/** Semilla fija: la plantilla debe ser la misma cada vez que se descarga. */
const SEMILLA_PLANTILLA = 20260722;
const ESCENARIO_PLANTILLA = 'S1_tricomponente_sano';

export interface ColumnaPlantilla {
  nombre: string;
  campo: keyof SerieT2;
  unidad: string;
  obligatoria: boolean;
  que_es: string;
  error_tipico: string;
}

/**
 * Las columnas del contrato, con los mismos nombres que escribe el extractor y
 * que espera el backend. Cambiar un nombre aquí rompe la carga: es un contrato,
 * no una etiqueta.
 */
export const COLUMNAS: ColumnaPlantilla[] = [
  {
    nombre: 'TE', campo: 'te_us', unidad: 'µs', obligatoria: true,
    que_es: 'Tiempo de eco. Uno por fila.',
    error_tipico: 'Escribirlo en milisegundos. 12,2 ms son 12200 µs, no 12,2.',
  },
  {
    nombre: 'Promedio', campo: 'promedio', unidad: 'u.a.', obligatoria: true,
    que_es: 'Señal media dentro de la ROI de tejido.',
    error_tipico: 'Dejar celdas vacías en los ecos largos en vez de poner su valor real.',
  },
  {
    nombre: 'STD Ruido', campo: 'std_ruido', unidad: 'u.a.', obligatoria: true,
    que_es: 'Desviación típica del FONDO de la imagen (aire, fuera del cuerpo).',
    error_tipico: 'Poner aquí la dispersión del tejido. Ver el aviso de abajo: NO son lo mismo.',
  },
  {
    nombre: 'Promedio Ruido', campo: 'promedio_ruido', unidad: 'u.a.', obligatoria: false,
    que_es: 'Media del fondo. Permite despejar el número efectivo de canales.',
    error_tipico: 'Dejarla en blanco no rompe nada; se asume 1 canal.',
  },
  {
    nombre: 'Desviación Estándar', campo: 'desviacion_estandar', unidad: 'u.a.', obligatoria: false,
    que_es: 'Dispersión DENTRO de la ROI de tejido. Sólo dibuja las barras de error.',
    error_tipico: 'Confundirla con "STD Ruido". Ver el aviso de abajo.',
  },
  {
    nombre: 'Promedio Medula', campo: 'promedio_medula', unidad: 'u.a.', obligatoria: false,
    que_es: 'Señal de la ROI de médula. Sólo si el prior de T2* de médula se mide.',
    error_tipico: 'Rellenarla sin tener una ROI de médula de verdad.',
  },
  {
    nombre: 'STD Medula', campo: 'std_medula', unidad: 'u.a.', obligatoria: false,
    que_es: 'Dispersión de la ROI de médula.',
    error_tipico: '—',
  },
];

const OBLIGATORIAS = COLUMNAS.filter((c) => c.obligatoria).map((c) => c.nombre);

/**
 * El aviso que más cara ha costado. Va en la plantilla y va aquí, porque
 * confundir estas dos columnas produce resultados que **parecen razonables y no
 * lo son** — pasó durante el desarrollo del propio core y sólo se deshizo con un
 * fantasma de verdad conocida.
 */
export const AVISO_COLUMNAS =
  '⚠️ "STD Ruido" y "Desviación Estándar" NO son intercambiables. ' +
  '"STD Ruido" es la dispersión del FONDO de la imagen (aire): como el fondo de ' +
  'una imagen de magnitud sigue una Rayleigh, vale 0,655·σ y NO σ — el código ya ' +
  'lo corrige, así que hay que dar el valor medido tal cual. "Desviación ' +
  'Estándar" es la dispersión DENTRO de la ROI de tejido y sólo dibuja las ' +
  'barras de error. Poner una donde va la otra da un ajuste plausible y ' +
  'equivocado, que es el peor resultado posible.';

// ── Problemas localizados ────────────────────────────────────────────────────

export interface ProblemaCelda {
  /** Fila del Excel tal y como la numera Excel. `null` = problema del fichero. */
  fila: number | null;
  columna: string | null;
  valor: string;
  motivo: string;
  gravedad: 'error' | 'aviso';
}

export interface LecturaExcel {
  serie: SerieT2 | null;
  problemas: ProblemaCelda[];
  n_filas: number;
  hoja: string;
}

/** Acepta coma decimal: en un Excel en español es lo normal, no un error. */
function aNumero(bruto: unknown): number | null {
  if (bruto == null || bruto === '') return null;
  if (typeof bruto === 'number') return isFinite(bruto) ? bruto : null;
  const limpio = String(bruto).trim().replace(/\s/g, '').replace(',', '.');
  if (limpio === '') return null;
  const v = Number(limpio);
  return isFinite(v) ? v : null;
}

/**
 * Normaliza cabeceras para que un acento o una mayúscula no rompan la carga:
 * «Desviación Estándar», «DESVIACION ESTANDAR» y «desviacion estandar» son la
 * misma columna, y rechazar un fichero por eso sería absurdo.
 *
 * Los diacríticos se quitan filtrando por punto de código (U+0300–U+036F) en vez
 * de con una clase de regex: escribir ese rango como caracteres literales mete
 * marcas combinantes **invisibles** en el fuente, imposibles de revisar y fáciles
 * de romper en el primer copiar y pegar.
 */
function normalizar(s: string): string {
  const sinAcentos = Array.from(s.normalize('NFD'))
    .filter((ch) => {
      const c = ch.codePointAt(0) ?? 0;
      return c < 0x0300 || c > 0x036f;
    })
    .join('');
  return sinAcentos.toLowerCase().trim().replace(/\s+/g, ' ');
}

export const BancoExcel = {
  /**
   * Descarga la plantilla: tres hojas — datos, instrucciones y un ejemplo real.
   *
   * El ejemplo sale del simulador, no de números escritos a mano, para que no
   * pueda desviarse de la física del modelo.
   */
  async descargarPlantilla(): Promise<void> {
    const XLSX = await import('xlsx');

    const sim = await BancoService.simular({
      escenario: ESCENARIO_PLANTILLA,
      semilla: SEMILLA_PLANTILLA,
    });
    const s = sim.serie;

    const filasEjemplo = s.te_us.map((te, i) => {
      const fila: Record<string, number | string> = {};
      COLUMNAS.forEach((c) => {
        const col = s[c.campo] as number[] | null | undefined;
        fila[c.nombre] = col && col[i] != null ? Number(col[i].toFixed(4)) : '';
      });
      fila['TE'] = te;
      return fila;
    });

    // Hoja 1: para rellenar. Lleva los TE del protocolo ya puestos, porque
    // teclearlos a mano es donde aparece el error de escribir milisegundos.
    const filasVacias = s.te_us.map((te) => {
      const fila: Record<string, number | string> = {};
      COLUMNAS.forEach((c) => { fila[c.nombre] = ''; });
      fila['TE'] = te;
      return fila;
    });

    const instrucciones = [
      { Columna: '— CÓMO USAR ESTA PLANTILLA —', Unidad: '', Obligatoria: '',
        'Qué es': 'Rellena la hoja "Datos". Los TE del protocolo ya están puestos; '
                + 'cámbialos si tu serie usa otros. Una fila por eco.',
        'Error típico': '' },
      { Columna: '', Unidad: '', Obligatoria: '', 'Qué es': '', 'Error típico': '' },
      ...COLUMNAS.map((c) => ({
        Columna: c.nombre,
        Unidad: c.unidad,
        Obligatoria: c.obligatoria ? 'SÍ' : 'no',
        'Qué es': c.que_es,
        'Error típico': c.error_tipico,
      })),
      { Columna: '', Unidad: '', Obligatoria: '', 'Qué es': '', 'Error típico': '' },
      { Columna: '⚠️ AVISO IMPORTANTE', Unidad: '', Obligatoria: '',
        'Qué es': AVISO_COLUMNAS, 'Error típico': '' },
      { Columna: '', Unidad: '', Obligatoria: '', 'Qué es': '', 'Error típico': '' },
      { Columna: 'Mínimo de ecos', Unidad: '4', Obligatoria: '',
        'Qué es': 'Con menos de 4 puntos no hay con qué ajustar tres componentes.',
        'Error típico': '' },
      { Columna: 'TE repetido', Unidad: '', Obligatoria: '',
        'Qué es': 'NO es un error: el protocolo puede repetirlo y es un punto más. '
                + 'Sólo avisa si el mismo TE trae señales muy distintas.',
        'Error típico': '' },
      { Columna: 'Sin verdad conocida', Unidad: '', Obligatoria: '',
        'Qué es': 'Con tus datos no hay verdad contra la que comparar, así que no '
                + 'habrá veredicto ni tabla de errores. Sí verás el ajuste, los '
                + 'topes y la fiabilidad, que es lo que dice si el resultado sirve.',
        'Error típico': '' },
    ];

    const wb = XLSX.utils.book_new();

    const wsDatos = XLSX.utils.json_to_sheet(filasVacias);
    wsDatos['!cols'] = COLUMNAS.map((c) => ({ wch: Math.max(12, c.nombre.length + 2) }));
    XLSX.utils.book_append_sheet(wb, wsDatos, 'Datos');

    const wsInstr = XLSX.utils.json_to_sheet(instrucciones);
    wsInstr['!cols'] = [{ wch: 24 }, { wch: 10 }, { wch: 12 }, { wch: 78 }, { wch: 60 }];
    XLSX.utils.book_append_sheet(wb, wsInstr, 'Instrucciones');

    const wsEj = XLSX.utils.json_to_sheet(filasEjemplo);
    wsEj['!cols'] = COLUMNAS.map((c) => ({ wch: Math.max(12, c.nombre.length + 2) }));
    XLSX.utils.book_append_sheet(wb, wsEj, 'Ejemplo');

    XLSX.writeFile(wb, 'plantilla_banco_modelo_t2.xlsx');
  },

  /**
   * Lee un Excel y devuelve la serie, con los problemas **localizados**.
   *
   * Devuelve `serie: null` sólo si no hay nada aprovechable. Si hay problemas
   * pero la tabla se sostiene, devuelve las dos cosas: quien la sube decide.
   */
  async leerExcel(file: File): Promise<LecturaExcel> {
    const XLSX = await import('xlsx');
    const buffer = await file.arrayBuffer();
    const wb = XLSX.read(buffer, { type: 'array' });

    // La hoja "Datos" es la de la plantilla. Si no está, la primera — quien
    // trae su propio fichero no tiene por qué haber usado la plantilla.
    const hoja = wb.SheetNames.includes('Datos') ? 'Datos' : wb.SheetNames[0];
    if (!hoja) {
      return { serie: null, hoja: '', n_filas: 0, problemas: [{
        fila: null, columna: null, valor: file.name, gravedad: 'error',
        motivo: 'El fichero no tiene ninguna hoja legible.' }] };
    }

    const matriz = XLSX.utils.sheet_to_json<unknown[]>(wb.Sheets[hoja], {
      header: 1, blankrows: false, defval: '',
    });
    if (matriz.length < 2) {
      return { serie: null, hoja, n_filas: 0, problemas: [{
        fila: null, columna: null, valor: hoja, gravedad: 'error',
        motivo: `La hoja "${hoja}" no tiene datos: hacen falta una cabecera y al `
              + 'menos una fila.' }] };
    }

    const problemas: ProblemaCelda[] = [];
    const cabecera = (matriz[0] as unknown[]).map((c) => normalizar(String(c ?? '')));

    // ── Cabeceras ──
    const indice = new Map<string, number>();
    COLUMNAS.forEach((c) => {
      const i = cabecera.indexOf(normalizar(c.nombre));
      if (i >= 0) indice.set(c.nombre, i);
    });

    const faltan = OBLIGATORIAS.filter((n) => !indice.has(n));
    if (faltan.length) {
      problemas.push({
        fila: 1, columna: faltan.join(', '), valor: '',
        gravedad: 'error',
        motivo: `Faltan columnas obligatorias en la cabecera: ${faltan.join(', ')}. `
              + 'Descarga la plantilla para ver los nombres exactos.',
      });
      return { serie: null, hoja, n_filas: 0, problemas };
    }

    // ── Celdas ──
    const acum: Record<string, number[]> = {};
    COLUMNAS.forEach((c) => { if (indice.has(c.nombre)) acum[c.nombre] = []; });
    let nFilas = 0;

    for (let f = 1; f < matriz.length; f++) {
      const fila = matriz[f] as unknown[];
      const filaExcel = f + 1;                       // 1-based, cabecera = fila 1

      // Una fila del todo vacía es el final de la tabla, no un error: Excel
      // arrastra filas en blanco con total normalidad.
      const vacia = COLUMNAS.every((c) => {
        const i = indice.get(c.nombre);
        return i == null || fila[i] == null || String(fila[i]).trim() === '';
      });
      if (vacia) continue;

      const valores: Record<string, number> = {};
      let filaUtil = true;

      for (const c of COLUMNAS) {
        const i = indice.get(c.nombre);
        if (i == null) continue;
        const bruto = fila[i];
        const v = aNumero(bruto);

        if (v == null) {
          if (c.obligatoria) {
            problemas.push({
              fila: filaExcel, columna: c.nombre, valor: String(bruto ?? ''),
              gravedad: 'error',
              motivo: String(bruto ?? '').trim() === ''
                ? 'Celda vacía en una columna obligatoria.'
                : 'No es un número.',
            });
            filaUtil = false;
          }
          continue;                                  // opcional vacía: correcto
        }

        if (c.nombre === 'TE' && v <= 0) {
          problemas.push({ fila: filaExcel, columna: 'TE', valor: String(bruto),
            gravedad: 'error', motivo: 'El TE debe ser mayor que cero.' });
          filaUtil = false;
        }
        if (c.nombre === 'Promedio' && v < 0) {
          problemas.push({ fila: filaExcel, columna: 'Promedio', valor: String(bruto),
            gravedad: 'error', motivo: 'La señal no puede ser negativa.' });
          filaUtil = false;
        }
        // El error de teclear milisegundos donde van microsegundos. Es un AVISO
        // y no un error porque un TE de 0,5 µs es absurdo pero legal, y este
        // banco no está para decidir por nadie — sólo para que no pase inadvertido.
        if (c.nombre === 'TE' && v > 0 && v < 50) {
          problemas.push({ fila: filaExcel, columna: 'TE', valor: String(bruto),
            gravedad: 'aviso',
            motivo: `TE de ${v} µs. ¿Están en milisegundos? La columna pide `
                  + `microsegundos: 12,2 ms se escriben 12200.` });
        }
        valores[c.nombre] = v;
      }

      if (!filaUtil) continue;
      Object.keys(acum).forEach((n) => {
        if (valores[n] != null) acum[n].push(valores[n]);
      });
      nFilas++;
    }

    if (nFilas === 0) {
      problemas.push({ fila: null, columna: null, valor: hoja, gravedad: 'error',
        motivo: 'No se pudo leer ninguna fila completa.' });
      return { serie: null, hoja, n_filas: 0, problemas };
    }

    // Una columna opcional a medio rellenar no se envía a medias: se descarta
    // entera y se avisa. Enviarla incompleta desalinearía los ecos en silencio,
    // que es peor que no tenerla.
    const columna = (nombre: string): number[] | null => {
      const v = acum[nombre];
      if (!v || v.length === 0) return null;
      if (v.length !== nFilas) {
        problemas.push({ fila: null, columna: nombre, valor: `${v.length}/${nFilas}`,
          gravedad: 'aviso',
          motivo: `La columna "${nombre}" sólo está rellena en ${v.length} de `
                + `${nFilas} filas, así que se ignora entera: usarla a medias `
                + 'desalinearía los ecos sin que se notara.' });
        return null;
      }
      return v;
    };

    const serie: SerieT2 = {
      te_us: acum['TE'],
      promedio: acum['Promedio'],
      std_ruido: columna('STD Ruido'),
      promedio_ruido: columna('Promedio Ruido'),
      desviacion_estandar: columna('Desviación Estándar'),
      promedio_medula: columna('Promedio Medula'),
      std_medula: columna('STD Medula'),
    };

    return { serie, hoja, n_filas: nFilas, problemas };
  },
};
