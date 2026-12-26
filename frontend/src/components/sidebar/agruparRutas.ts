/**
 * Agrupación de las rutas del menú lateral.
 *
 * Vive fuera del componente porque es **lógica pura** y ahí se puede probar sin
 * levantar un DOM, sin sesión de Parse y sin router. Dentro del componente
 * habría que montar las tres cosas para comprobar una regla de ordenación.
 */

import type { UserRole } from 'types/user.types';

/** Puede filtrar por rol, por layout, o por lo que haga falta más adelante. */
export type EsVisible = (route: RoutesType) => boolean;

/**
 * ¿Lleva enlace en el menú lateral?
 *
 * Es la regla completa del menú, fuera del componente para poder probarla:
 * los tres layouts con menú, el rol si la ruta lo restringe, y **no** las rutas
 * de sólo título (nombres de páginas que se abren desde otro sitio, como el
 * reporte de un análisis).
 */
export function entraEnElMenu(route: RoutesType, userRole: UserRole | null): boolean {
  const conLayout = route.layout === '/admin' || route.layout === '/auth' || route.layout === '/rtl';
  const sinRolPara = !(route.allowedRoles && (!userRole || !route.allowedRoles.includes(userRole)));
  return conLayout && sinRolPara && !route.soloTitulo;
}

export interface RutasAgrupadas {
  /** Las que no declaran sección. Se pintan arriba, sin cabecera. */
  sueltas: RoutesType[];
  /** `[nombre, rutas]` en el orden en que la sección aparece en el array. */
  secciones: [string, RoutesType[]][];
}

/**
 * Agrupa **preservando el orden del array**, que es la única fuente de verdad
 * del orden del menú. Una segunda lista con el orden de las secciones habría que
 * mantenerla sincronizada con `routes.tsx`, y se desincronizaría en la primera
 * ruta que alguien añadiera.
 *
 * Una sección cuyas rutas se filtran **todas** no aparece: una cabecera que no
 * despliega nada parece un fallo de la aplicación.
 */
export function agruparRutas(
  routes: RoutesType[],
  esVisible: EsVisible,
): RutasAgrupadas {
  const sueltas: RoutesType[] = [];
  const mapa = new Map<string, RoutesType[]>();

  routes.filter(esVisible).forEach((route) => {
    if (!route.seccion) {
      sueltas.push(route);
      return;
    }
    if (!mapa.has(route.seccion)) mapa.set(route.seccion, []);
    mapa.get(route.seccion)!.push(route);
  });

  // Map conserva el orden de inserción, así que esto es «primera aparición».
  return { sueltas, secciones: Array.from(mapa.entries()) };
}

/**
 * ¿Se pinta desplegada?
 *
 * La sección que contiene la página abierta se muestra **siempre** desplegada,
 * aunque el usuario la hubiera cerrado: si no, navegar a una página dejaría su
 * grupo cerrado y el menú parecería haber perdido dónde estás.
 */
export function seccionAbierta(
  seccion: string,
  rutas: RoutesType[],
  cerradas: string[],
  esRutaActiva: (path: string) => boolean,
): boolean {
  if (rutas.some((r) => esRutaActiva(r.path))) return true;
  return !cerradas.includes(seccion);
}
