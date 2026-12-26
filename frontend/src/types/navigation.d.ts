import { ComponentType, Element } from 'react';
import { UserRole } from './user.types';

export interface IRoute {
  name: string;
  layout: string;
  icon: JSX.Element | string;
  items?: any;
  path: string;
  secondary?: boolean | undefined;
  /** Sección del menú lateral. Sin ella, la ruta se pinta suelta arriba. */
  seccion?: string;
  allowedRoles?: UserRole[];
  /**
   * Ruta de sólo título: da su nombre al navbar en páginas que no tienen
   * entrada propia en el menú (p. ej. el reporte de un análisis). No se pinta
   * como enlace.
   */
  soloTitulo?: boolean | undefined;
}
interface RoutesType {
  name: string;
  layout: string;
  icon: JSX.Element | string;
  path: string;
  secondary?: boolean | undefined;
  /** Sección del menú lateral. Sin ella, la ruta se pinta suelta arriba. */
  seccion?: string;
  allowedRoles?: UserRole[];
  /** Ruta de sólo título: nombra la página en el navbar, sin enlace en el menú. */
  soloTitulo?: boolean | undefined;
}

