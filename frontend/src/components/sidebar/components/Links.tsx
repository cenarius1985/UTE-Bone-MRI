import { useLabels, Language } from 'components/Language';
import type { JSX } from 'react';
/* eslint-disable */
import React, { useState, useEffect, useMemo } from 'react';
import { useCallback } from 'react';
import { usePathname } from 'next/navigation';
import { MdExpandMore } from 'react-icons/md';
import NavLink from 'components/link/NavLink';
import DashIcon from 'components/icons/DashIcon';
import Parse from 'utils/parseClient';
import { UserRole } from 'types/user.types';
import { agruparRutas, entraEnElMenu, seccionAbierta } from '../agruparRutas';

/**
 * Menú lateral, agrupado por secciones.
 *
 * DE DÓNDE SALEN LOS GRUPOS
 * -------------------------
 * Del campo `seccion` de cada ruta, agrupando **en el orden del array**. No hay
 * una segunda lista con el orden de las secciones: tenerla obligaría a
 * mantenerla sincronizada con `routes.tsx` y la primera vez que alguien añadiera
 * una ruta se olvidaría.
 *
 * Las rutas sin `seccion` se pintan sueltas arriba.
 *
 * TRES REGLAS QUE HACEN QUE ESTO NO ESTORBE
 * -----------------------------------------
 * 1. **La sección de la página abierta no se puede colapsar.** Si se pudiera,
 *    navegar a una página dejaría su grupo cerrado y el menú parecería haber
 *    perdido dónde estás.
 * 2. **Se recuerda lo CERRADO, no lo abierto.** Así una sección nueva aparece
 *    abierta por defecto: si se guardara lo abierto, cada ruta que se añadiera
 *    nacería escondida para todo el que ya hubiera usado la aplicación.
 * 3. **Una sección sin enlaces visibles no pinta cabecera.** Con filtrado por
 *    rol puede quedarse vacía, y una cabecera que no despliega nada parece un
 *    fallo.
 */

const CLAVE_CERRADAS = 'sidebar-secciones-cerradas';

export const SidebarLinks = (props: { routes: RoutesType[] }): JSX.Element => {
  const pathname = usePathname();
  const tr = useLabels();
  const [userRole, setUserRole] = useState<UserRole | null>(null);
  const [cerradas, setCerradas] = useState<string[]>([]);

  const { routes } = props;

  useEffect(() => {
    const user = Parse.User.current();
    if (user) {
      const accessLevel = user.get('accessLevel') || 1;
      const role = user.get('role') || (accessLevel >= 4 ? UserRole.ADMIN : UserRole.VIEWER);
      setUserRole(role);
    } else {
      setUserRole(null);
    }
  }, []);

  // Se lee en un efecto y no en el estado inicial: en el render del servidor no
  // hay localStorage, y leerlo allí daría un desajuste de hidratación.
  useEffect(() => {
    try {
      const guardado = window.localStorage.getItem(CLAVE_CERRADAS);
      if (guardado) setCerradas(JSON.parse(guardado));
    } catch {
      // localStorage bloqueado: el menú funciona igual, sólo no recuerda.
    }
  }, []);

  const activeRoute = useCallback(
    (routeName: string) => {
      const segments = pathname?.split('/').filter(Boolean);
      return segments?.includes(routeName);
    },
    [pathname],
  );

  const alternar = useCallback((seccion: string) => {
    setCerradas((prev) => {
      const siguiente = prev.includes(seccion)
        ? prev.filter((s) => s !== seccion)
        : [...prev, seccion];
      try {
        window.localStorage.setItem(CLAVE_CERRADAS, JSON.stringify(siguiente));
      } catch {
        // Sin persistencia, pero el menú sigue respondiendo.
      }
      return siguiente;
    });
  }, []);

  // Qué rutas llevan enlace (layout con menú, rol si lo restringe, no las de
  // sólo título): la regla vive en agruparRutas.ts, donde se puede probar.
  const visible = useCallback(
    (route: RoutesType) => entraEnElMenu(route, userRole),
    [userRole],
  );

  /** Sueltas primero, luego las secciones en el orden en que aparecen. */
  const { sueltas, secciones } = useMemo(
    () => agruparRutas(routes, visible),
    [routes, visible],
  );

  const enlace = (route: RoutesType, key: React.Key) => (
    <NavLink key={key} href={route.layout + '/' + route.path}>
      <div className="relative mb-3 flex hover:cursor-pointer">
        <li className="my-[3px] flex cursor-pointer items-center px-8">
          <span
            className={`${
              activeRoute(route.path) === true
                ? 'font-bold text-brand-500 dark:text-white'
                : 'font-medium text-gray-600'
            }`}
          >
            {route.icon ? route.icon : <DashIcon />}{' '}
          </span>
          <p
            className={`leading-1 ml-4 flex ${
              activeRoute(route.path) === true
                ? 'font-bold text-navy-700 dark:text-white'
                : 'font-medium text-gray-600'
            }`}
          >
            {tr(route.name)}
          </p>
        </li>
        {activeRoute(route.path) ? (
          <div className="absolute right-0 top-px h-9 w-1 rounded-lg bg-brand-500 dark:bg-brand-400" />
        ) : null}
      </div>
    </NavLink>
  );

  return (
    <>
      {sueltas.map((route, i) => enlace(route, `suelta-${i}`))}

      {secciones.map(([seccion, rutas]) => {
        // Regla 1: si la página abierta vive aquí, la sección se muestra
        // desplegada aunque estuviera cerrada.
        const abierta = seccionAbierta(
          seccion, rutas, cerradas, (p) => activeRoute(p) === true);

        return (
          <div key={tr(seccion)} className="mb-1">
            <button
              type="button"
              onClick={() => alternar(seccion)}
              aria-expanded={abierta}
              className="flex w-full items-center gap-1 px-8 py-2 text-left text-[11px]
                         font-bold uppercase tracking-wide text-gray-400
                         hover:text-brand-500 dark:text-gray-500"
            >
              <MdExpandMore
                className={`h-4 w-4 shrink-0 transition-transform ${
                  abierta ? '' : '-rotate-90'
                }`}
              />
              {tr(seccion)}
              {/* Si está cerrada y contiene la página abierta no puede pasar
                  desapercibido — pero eso no ocurre: la regla 1 la abre. */}
            </button>

            {abierta && (
              <div>{rutas.map((route, i) => enlace(route, `${tr(seccion)}-${i}`))}</div>
            )}
          </div>
        );
      })}
    </>
  );
};

export default SidebarLinks;
