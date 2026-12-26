/**
 * Ancho con que se muestra en pantalla una imagen de mapa agrandada sin
 * interpolar (el zoom en la máscara).
 *
 * LO QUE AQUÍ SE PROTEGE
 * ----------------------
 * · Cada píxel original queda como un bloque cuadrado de un número ENTERO de
 *   píxeles de pantalla, todos iguales: la imagen se ve nítida, sin bloques
 *   disparejos.
 * · Se toma el bloque entero más grande que cabe en el ancho disponible: la
 *   imagen aprovecha el sitio y crece con la ventana.
 * · Nunca por debajo del tamaño con que trae la imagen el servidor; si ni así
 *   cabe, no se fija ancho (la imagen se reduce al sitio).
 *
 * El servidor agrandó la caja de la máscara un número entero de veces (`zoom`
 * = ancho de la imagen ÷ lado de la caja): por eso el bloque se mide en
 * píxeles originales. Sin caja —o si la imagen no fue agrandada un número
 * entero de veces— se conservan enteros los píxeles de la imagen (×1, ×2…).
 */

/** El ancho en px, o null si no cabe a tamaño entero (se muestra al ancho del
 *  sitio, reducida). */
export function anchoDeBloques(natural: number, ancho: number, caja: number | null): number | null {
  if (!(natural > 0) || !(ancho > 0) || !Number.isFinite(natural) || !Number.isFinite(ancho)) return null;
  const hayCaja = caja != null && caja > 0 && Number.isFinite(caja);
  const zoom = hayCaja ? (natural as number) / (caja as number) : Number.NaN;
  const porBloque = hayCaja && Math.abs(zoom - Math.round(zoom)) < 1e-6;
  const unidad = porBloque ? (caja as number) : natural;
  const minimo = porBloque ? Math.round(zoom) : 1;
  const enteros = Math.floor(ancho / unidad + 1e-9);
  return enteros >= minimo ? unidad * enteros : null;
}
