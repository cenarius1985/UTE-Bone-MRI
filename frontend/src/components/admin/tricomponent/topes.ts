/**
 * Lectura de `params_en_tope` — para marcar el NÚMERO, no sólo avisar aparte.
 *
 * POR QUÉ ESTE FICHERO
 * --------------------
 * El backend ya detecta que un parámetro quedó pegado a un límite del espacio
 * de búsqueda y lo manda en `params_en_tope`. La UI lo enseñaba en un aviso
 * debajo de la tabla — correcto, pero insuficiente: en la tabla,
 * `T2* Bone Marrow = 45,00 ms` seguía teniendo exactamente la misma cara que un
 * valor ajustado de verdad.
 *
 * Y la cara es lo que viaja. Un número se copia a una hoja de cálculo, a una
 * figura o a un texto sin arrastrar el aviso que estaba tres párrafos más
 * abajo. Por eso la marca tiene que ir pegada al valor.
 *
 * Recordatorio de por qué importa: sobre los análisis guardados, **49 de 80
 * (61 %) tenían `T2_bm` clavado exactamente en un tope** — 180,00 ms repetido
 * 13 veces, 60,00 veintiuna, 45,00 once. Con dos decimales repetidos así no era
 * una medida: era el borde de la caja. Estuvo meses a la vista sin que nadie lo
 * leyera como lo que era.
 *
 * FORMATO
 * -------
 * `detectar_topes()` (utils_relajacion.py) devuelve cadenas de la forma:
 *
 *     'T2_bw@max(1500)'      'S_bm@min(0)'      'T2_bm@min(30000)'
 *
 * Un ancla FIJA nunca aparece aquí: no es un tope, es un valor declarado. Esa
 * distinción se mantiene en el backend a propósito — ver `priors.py`.
 */

export interface TopeInfo {
  /** Nombre del parámetro: 'T2_bw', 'S_pw', … */
  param: string;
  /** Contra qué borde chocó. */
  lado: 'min' | 'max';
  /** El límite, tal como lo escribió el backend (µs o unidades de señal). */
  limite: string;
  /** La cadena original, para mostrarla cruda si hace falta. */
  raw: string;
}

const RE_TOPE = /^([A-Za-z0-9_]+)@(min|max)\(([^)]*)\)$/;

/**
 * Indexa `params_en_tope` por nombre de parámetro.
 *
 * Las entradas que no encajen con el formato se conservan bajo su propia
 * cadena: preferimos mostrar algo sin parsear a tragarnos un aviso porque el
 * backend cambió el formato y nadie actualizó esta expresión regular.
 */
/**
 * Todas las marcas, en el orden en que se guardaron. Es la lista completa:
 * `indexarTopes` agrupa por parámetro y se queda con la última, y un parámetro
 * puede venir en los DOS bordes (ver `fraccionesSinDeterminar`).
 */
export function parsearTopes(topes?: string[] | null): TopeInfo[] {
  const lista: TopeInfo[] = [];
  for (const raw of topes ?? []) {
    const m = RE_TOPE.exec(raw.trim());
    if (m) lista.push({ param: m[1], lado: m[2] as 'min' | 'max', limite: m[3], raw });
    else lista.push({ param: raw, lado: 'max', limite: '', raw });
  }
  return lista;
}

/**
 * Indexa `params_en_tope` por nombre de parámetro (se queda con la última marca
 * de cada uno).
 */
export function indexarTopes(topes?: string[] | null): Map<string, TopeInfo> {
  return new Map(parsearTopes(topes).map((t) => [t.param, t]));
}

export type PoolTricomp = 'BW' | 'PW' | 'BM';

export const POOL_TXT: Record<PoolTricomp, string> = {
  BW: 'agua ligada (BW)',
  PW: 'agua de poro (PW)',
  BM: 'médula (BM)',
};

/**
 * De qué pool es un parámetro. `T2_pw`, `f_pw` y `S_pw` son el T2*, la fracción
 * y la amplitud del MISMO pool (agua de poro): los tres quedan pegados al borde
 * por la misma razón y tienen que marcar al mismo pool.
 *
 * null si el parámetro no nombra un pool (p. ej. `S_0`). Para saber qué pool
 * deja sin señal una marca de `f_*` usar `poolsDelTope`, que no siempre es
 * éste.
 */
export function poolDeParam(param: string): PoolTricomp | null {
  const p = param.toLowerCase();
  if (p.includes('bw')) return 'BW';
  if (p.includes('pw')) return 'PW';
  if (p.includes('bm')) return 'BM';
  return null;
}

/**
 * Los pools que quedan SIN SEÑAL con una marca de fracción (ver `poolsDelTope`).
 */
function poolsSinSenal(t: TopeInfo): PoolTricomp[] {
  const p = t.param.toLowerCase();
  const limite = Number(t.limite);
  if (p === 'f_bw' && t.lado === 'min' && limite === 0) return ['BW'];
  if (p === 'f_pw' && t.lado === 'min' && limite === 0) return ['PW'];
  if (p === 'f_pw' && t.lado === 'max' && limite === 1) return ['BM'];
  if (p === 'f_bw' && t.lado === 'max' && limite === 1) return ['PW', 'BM'];
  return [];
}

/**
 * A qué pools afecta una marca de límite.
 *
 * Las fracciones del ajuste no son «la parte de cada pool»: reparten la señal
 * por partes (núcleo, `_libre_a_completo`) —
 *
 *     S_bw = S₀ · f_bw          S_pw = S₀ · (1 − f_bw) · f_pw
 *     S_bm = S₀ · (1 − f_bw) · (1 − f_pw)
 *
 * — y `f_pw` es la parte del AGUA RESTANTE (lo que no es agua ligada) que se
 * lleva el agua de poro. Por eso una marca de `f_*` habla de pools que NO son
 * sólo el del nombre:
 *
 *     f_bw@min(0)   agua ligada sin señal
 *     f_pw@min(0)   agua de poro sin señal (todo el agua restante es médula)
 *     f_pw@max(1)   MÉDULA sin señal (todo el agua restante es agua de poro)
 *     f_bw@max(1)   agua de poro y médula sin señal (la ligada se quedó todo)
 *
 * En un máximo, el pool de la propia fracción se queda con toda su parte: es
 * un borde suyo también, y va en la lista. La poda por parsimonia fija esos
 * mismos bordes a propósito (BW → f_bw = 0, PW → f_pw = 0, BM → f_pw = 1), y
 * una fracción que el ajuste dejó vacía cae en el mismo borde. Medido sobre
 * los 4 501 análisis guardados (2026-12-10): 1 863 de las 1 881 marcas
 * `f_pw@max(1)` traen menos de 0,5 % de médula y 1 342 de 1 362 `f_pw@min(0)`
 * menos de 0,5 % de agua de poro. Leerlas sólo por el pool del nombre («agua
 * de poro en el máximo») atribuía la marca al pool equivocado en 1 881 de las
 * 6 257 marcas de la base (30 %), la más común de todas.
 *
 * Las demás marcas (T2_*, S_*) son del pool que nombran; `S_0` y una entrada
 * sin formato, de ninguno.
 */
export function poolsDelTope(t: TopeInfo): PoolTricomp[] {
  const sinSenal = poolsSinSenal(t);
  if (sinSenal.length > 0) {
    const propio = poolDeParam(t.param);
    return t.lado === 'max' && propio ? [propio, ...sinSenal] : sinSenal;
  }
  const propio = poolDeParam(t.param);
  return propio ? [propio] : [];
}

/**
 * Las fracciones que tocaron LOS DOS bordes (0 y 1), por nombre (`f_bw`).
 *
 * Un solo ajuste no puede dejar una fracción en 0 y en 1 a la vez: las marcas
 * se guardan unidas de los dos del análisis, y éstas dicen que no coinciden —
 * uno dejó el pool sin señal y el otro se lo quedó todo. La fracción no queda
 * determinada por los datos, sea cual sea el valor que se publique. En la base
 * del 2026-12-10: 25 análisis, todos con `f_bw`, y el valor publicado de agua
 * ligada entre 0 y 1,5 % — leer sólo la última marca («se llevó toda la señal»)
 * decía justo lo contrario.
 */
export function fraccionesSinDeterminar(topes?: string[] | null): string[] {
  const lados = new Map<string, Set<'min' | 'max'>>();
  for (const t of parsearTopes(topes)) {
    if (!/^f_/i.test(t.param)) continue;
    const s = lados.get(t.param) ?? new Set<'min' | 'max'>();
    s.add(t.lado);
    lados.set(t.param, s);
  }
  return [...lados.entries()].filter(([, s]) => s.size > 1).map(([param]) => param);
}

/** Lo que dice una fracción marcada en los dos bordes; '' si no lo está. */
export function lecturaFraccionSinDeterminar(param: string, topes?: string[] | null): string {
  if (!fraccionesSinDeterminar(topes).includes(param)) return '';
  if (param.toLowerCase() === 'f_bw') {
    return `${param} en los dos bordes (0 y 1): los dos ajustes del análisis no coinciden — en uno el pool de `
      + `${POOL_TXT.BW} no aporta señal y en el otro se llevó toda la señal (sin ${POOL_TXT.PW} ni ${POOL_TXT.BM}); `
      + 'la fracción de agua ligada no queda determinada por los datos';
  }
  if (param.toLowerCase() === 'f_pw') {
    return `${param} en los dos bordes (0 y 1): los dos ajustes del análisis no coinciden — en uno el pool de `
      + `${POOL_TXT.PW} no aporta señal y en el otro se quedó con toda el agua que no es agua ligada `
      + `(sin ${POOL_TXT.BM}); la fracción de agua de poro no queda determinada por los datos`;
  }
  return `${param} en los dos bordes: los dos ajustes del análisis no coinciden — la fracción no queda determinada`;
}

/** El límite dicho corto, con su unidad: «T2_bw en el mínimo (1500 µs)». */
export function textoTope(t: TopeInfo): string {
  if (!t.limite) return `${t.param}: en el límite del rango de búsqueda`;
  const borde = t.lado === 'min' ? 'mínimo' : 'máximo';
  const unidad = /^T2_/i.test(t.param) ? ' µs' : '';
  return `${t.param} en el ${borde} (${t.limite}${unidad})`;
}

/**
 * Qué dice una marca de límite, en palabras: qué pool se queda sin señal (las
 * de fracciones) o que el valor es el borde y no una medida (las demás).
 *
 * «En alguno de los ajustes» porque las marcas se guardan UNIDAS de los dos
 * ajustes del análisis (mínimos cuadrados y máxima verosimilitud): en una
 * minoría corta el borde lo tocó uno y el valor publicado salió del otro.
 *
 * `podados` distingue el pool vacío que DECIDIÓ la poda del que el ajuste
 * dejó en nada por sí solo.
 */
export function lecturaTope(t: TopeInfo, podados?: string[] | null): string {
  if (!t.limite) {
    return `${t.param}: en el límite del rango de búsqueda — es el límite fijado en el análisis, no una medida`;
  }
  const sinSenal = poolsSinSenal(t);
  const esFraccion = /^f_/.test(t.param.toLowerCase());
  if (esFraccion && sinSenal.length > 0) {
    const unico = sinSenal.length === 1 ? sinSenal[0] : null;
    const causa = unico && podados?.includes(unico)
      ? 'es la marca que deja la poda por parsimonia: esa fracción quedó fijada en 0 a propósito'
      : 'el ajuste dejó ese pool vacío';
    if (t.lado === 'min' && unico) {
      return `${t.param} en el mínimo (0): en alguno de los ajustes el pool de ${POOL_TXT[unico]} no aporta señal — ${causa}. `
        + 'El T2* que se le asigna no describe nada';
    }
    if (unico === 'BM') {
      return `${t.param} en el máximo (1): en alguno de los ajustes toda la señal que no es agua ligada fue al agua de poro (PW) `
        + `y el pool de médula (BM) quedó sin señal — ${causa}`;
    }
    return `${t.param} en el máximo (1): en alguno de los ajustes el pool de agua ligada (BW) se llevó toda la señal — `
      + 'agua de poro (PW) y médula (BM) quedaron sin señal';
  }
  const pool = poolDeParam(t.param);
  return `${textoTope(t)}${pool ? ` — ${POOL_TXT[pool]}` : ''}: es el límite fijado en el análisis, no una medida`;
}

/**
 * Las marcas de un análisis, cada una con su lectura, en el orden en que se
 * guardaron. null si el análisis no trae ninguna.
 */
export function lecturasDeTopes(topes?: string[] | null, podados?: string[] | null): string[] {
  const sinDeterminar = fraccionesSinDeterminar(topes);
  const dichas = new Set<string>();
  const lecturas: string[] = [];
  // Se recorre la lista completa: una fracción en los dos bordes se lee UNA
  // vez, donde apareció su primera marca, y no como dos avisos contradictorios.
  for (const t of parsearTopes(topes)) {
    if (sinDeterminar.includes(t.param)) {
      if (dichas.has(t.param)) continue;
      dichas.add(t.param);
      lecturas.push(lecturaFraccionSinDeterminar(t.param, topes));
      continue;
    }
    lecturas.push(lecturaTope(t, podados));
  }
  return lecturas;
}

export function leerTopes(
  topes?: string[] | null,
  podados?: string[] | null,
  sep = ' · ',
): string | null {
  const lecturas = lecturasDeTopes(topes, podados);
  return lecturas.length ? lecturas.join(sep) : null;
}

/**
 * Texto de la marca que acompaña al valor.
 *
 * Dice el LÍMITE y de qué lado, no sólo que hay un problema: «pegado al máximo
 * del rango (1500)» permite reconocer el número de la tabla como ese mismo
 * límite, que es el paso que faltaba para darse cuenta.
 */
export function explicarTope(t: TopeInfo): string {
  if (!t.limite) return `${t.param}: en el límite del rango de búsqueda`;
  const borde = t.lado === 'min' ? 'mínimo' : 'máximo';
  return (
    `${t.param} quedó pegado al ${borde} del rango de búsqueda (${t.limite}). ` +
    `Ese valor es el límite fijado en el análisis, no una medida.`
  );
}
