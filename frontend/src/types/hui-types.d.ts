import { UserRole } from './user.types';

export {};

declare global {
  /**
   * Now declare things that go in the global namespace,
   * or augment existing declarations in the global namespace.
   */

  interface RoutesType {
    name: string;
    layout: string;
    icon: JSX.Element | string;
    path: string;
    secondary?: boolean | undefined;
    /** Sección del menú lateral. Sin ella, la ruta se pinta suelta arriba. */
    seccion?: string;
    allowedRoles?: UserRole[];
    /**
     * Ruta de sólo título: da su nombre al navbar en páginas que no tienen
     * entrada propia en el menú (p. ej. el reporte de un análisis). No lleva
     * enlace en el menú lateral.
     */
    soloTitulo?: boolean | undefined;
  }
}
