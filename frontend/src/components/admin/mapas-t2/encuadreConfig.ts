/**
 * Encuadre de las imágenes de mapas-t2: el zoom en la máscara (por defecto) o
 * la imagen completa.
 *
 * Sin React ni red (lo cubren las pruebas, `tests/mapasT2Encuadre.test.ts`):
 * aquí viven la preferencia que se recuerda entre páginas, el pie que dice qué
 * recorte tiene una imagen, y cómo se lee el encuadre que cada análisis tiene
 * guardado. Las imágenes las rehace el backend: overlay T2* (`overlay`), mapa
 * PI (`pi-overlay`), vista previa de la segmentación (`preview`) y collage
 * (`collage`), siempre con el parámetro `encuadre`.
 */

import type { Encuadre, RecorteMascara } from 'types/mapasT2.types';


const ENCUADRE_KEY = 'mapas-t2.encuadre';

/** Todas las imágenes abren encuadradas en la máscara. */
export const ENCUADRE_POR_DEFECTO: Encuadre = 'mascara';

export const TEXTO_ENCUADRE: Record<Encuadre, string> = {
  mascara: 'En la máscara (automático)',
  completa: 'Imagen completa',
};

export const AYUDA_ENCUADRE =
  'En la máscara: cada imagen se recorta a una caja cuadrada alrededor de la segmentación, ' +
  'con 30 % de margen a cada lado, y se agranda sin interpolar. La caja sale del tamaño real ' +
  'del hueso, así que un hueso pequeño se ve del mismo tamaño que uno grande. Imagen completa: ' +
  'el campo de visión entero. Los mapas de una misma sesión comparten la misma caja.';

/** El último encuadre elegido; cualquier otra cosa guardada cae al zoom. */
export function cargarEncuadre(): Encuadre {
  try {
    return localStorage.getItem(ENCUADRE_KEY) === 'completa' ? 'completa' : ENCUADRE_POR_DEFECTO;
  } catch { /* sin localStorage */ }
  return ENCUADRE_POR_DEFECTO;
}

export function guardarEncuadre(encuadre: Encuadre) {
  try {
    localStorage.setItem(ENCUADRE_KEY, encuadre);
  } catch { /* best-effort */ }
}

/**
 * Encuadre con que quedó pintada una imagen, a partir de lo que registró el
 * backend. Los análisis anteriores al encuadre no lo registran: su imagen
 * está completa.
 */
export function encuadreGuardado(valor: unknown): Encuadre {
  return valor === 'mascara' ? 'mascara' : 'completa';
}

/**
 * Pie de una imagen: qué se está viendo. Con el zoom, el tamaño de la caja en
 * píxeles de la imagen original (el dato que viaja como `recorte`); sin él,
 * sólo que está encuadrada.
 */
export function pieDeEncuadre(
  encuadre: Encuadre,
  recorte: RecorteMascara | null | undefined,
): string {
  if (encuadre === 'completa') return 'Imagen completa';
  if (!recorte) return 'Zoom en la máscara';
  const alto = recorte.y1 - recorte.y0;
  const ancho = recorte.x1 - recorte.x0;
  return `Zoom en la máscara · ${alto} × ${ancho} px de la imagen original`;
}

/** El recuadro del metadata.json de cada tipo de análisis que dice con qué
 *  encuadre y con qué caja quedó pintada su imagen principal. */
function recuadroDe(
  kind: 'segmentation' | 'wf' | 't2_map',
  meta: Record<string, unknown> | null | undefined,
): Record<string, unknown> | null {
  if (!meta) return null;
  const bloque = meta[kind === 'segmentation' ? 'preview' : kind === 'wf' ? 'collage' : 'imagenes'];
  return bloque && typeof bloque === 'object' ? bloque as Record<string, unknown> : null;
}

/** Encuadre con que quedó pintada la imagen principal de un análisis. Los
 *  anteriores al encuadre no lo registran: su imagen está completa. */
export function encuadreDeMetadata(
  kind: 'segmentation' | 'wf' | 't2_map',
  meta: Record<string, unknown> | null | undefined,
): Encuadre {
  return encuadreGuardado(recuadroDe(kind, meta)?.encuadre);
}

/** Una caja bien formada (cuatro números finos), o null si no lo es. */
function recorteValido(valor: unknown): RecorteMascara | null {
  if (!valor || typeof valor !== 'object') return null;
  const { y0, y1, x0, x1 } = valor as Record<string, unknown>;
  if (![y0, y1, x0, x1].every((v) => typeof v === 'number' && Number.isFinite(v))) return null;
  return { y0: y0 as number, y1: y1 as number, x0: x0 as number, x1: x1 as number };
}

/** La caja con que quedó pintada la imagen principal de un análisis (el
 *  `recorte` del mismo recuadro); null si el análisis no la registró. */
export function recorteDeMetadata(
  kind: 'segmentation' | 'wf' | 't2_map',
  meta: Record<string, unknown> | null | undefined,
): RecorteMascara | null {
  return recorteValido(recuadroDe(kind, meta)?.recorte);
}

/** Lo que se le avisa al usuario mientras la imagen se rehace para pasar al
 *  encuadre elegido. */
export function avisoDeEncuadre(encuadre: Encuadre): string {
  return encuadre === 'mascara' ? 'Encuadrando en la máscara…' : 'Volviendo a la imagen completa…';
}

/** Con qué está pintado el overlay T2* guardado de un mapa (lo devuelve
 *  `GET /t2-map/{id}/stats`); `completa` si el servidor no lo trae. */
export function encuadreDelOverlay(
  stats: { overlay_params?: { encuadre?: Encuadre | null } | null } | null | undefined,
): Encuadre {
  return encuadreGuardado(stats?.overlay_params?.encuadre);
}
