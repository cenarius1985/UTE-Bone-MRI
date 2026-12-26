/**
 * Agrupación del menú lateral.
 *
 * POR QUÉ ESTO MERECE TESTS
 * -------------------------
 * Agrupar el menú toca la navegación de **toda** la plataforma, no sólo del
 * banco. Y las páginas viven detrás de login, así que no se puede comprobar con
 * una captura: lo único que se puede verificar de forma repetible es la lógica,
 * y por eso se sacó del componente.
 *
 * Lo que se defiende es sobre todo la **regla 1**: la sección de la página
 * abierta no se puede quedar colapsada. Es el fallo que convertiría el
 * agrupamiento en un estorbo — navegas a una página y el menú parece haber
 * perdido dónde estás.
 */

import { afterEach, describe, expect, it, vi } from 'vitest';

import { agruparRutas, entraEnElMenu, seccionAbierta } from 'components/sidebar/agruparRutas';
import routes from 'routes';
import type { IRoute } from 'types/navigation';
import { UserRole } from 'types/user.types';
import { getActiveRoute } from 'utils/navigation';

const todo = () => true;
const r = (name: string, path: string, seccion?: string) =>
  ({ name, path, seccion, layout: '/admin', icon: '' }) as unknown as RoutesType;

describe('el orden del array es el orden del menú', () => {
  it('las secciones salen en su orden de primera aparición', () => {
    const { secciones } = agruparRutas([
      r('a', 'a', 'Zeta'), r('b', 'b', 'Alfa'), r('c', 'c', 'Zeta'),
    ], todo);
    // Zeta primero aunque alfabéticamente iría después: manda el array.
    expect(secciones.map(([s]) => s)).toEqual(['Zeta', 'Alfa']);
  });

  it('los enlaces conservan su orden dentro de la sección', () => {
    const { secciones } = agruparRutas([
      r('primero', 'p', 'S'), r('segundo', 's', 'S'),
    ], todo);
    expect(secciones[0][1].map((x) => x.name)).toEqual(['primero', 'segundo']);
  });

  it('las rutas sin sección van sueltas, no a un grupo inventado', () => {
    const { sueltas, secciones } = agruparRutas([
      r('inicio', 'default'), r('otra', 'otra', 'S'),
    ], todo);
    expect(sueltas.map((x) => x.name)).toEqual(['inicio']);
    expect(secciones).toHaveLength(1);
  });
});

describe('una sección vacía no deja cabecera huérfana', () => {
  it('desaparece si el filtro se lleva todas sus rutas', () => {
    // Con filtrado por rol esto pasa de verdad, y una cabecera que no despliega
    // nada parece un fallo de la aplicación.
    const rutas = [r('visible', 'v', 'Queda'), r('oculta', 'o', 'Se va')];
    const { secciones } = agruparRutas(rutas, (x) => x.name !== 'oculta');
    expect(secciones.map(([s]) => s)).toEqual(['Queda']);
  });

  it('si se filtran todas, no queda ninguna sección', () => {
    const { sueltas, secciones } = agruparRutas(
      [r('a', 'a', 'S'), r('b', 'b', 'S')], () => false);
    expect(secciones).toEqual([]);
    expect(sueltas).toEqual([]);
  });
});

describe('la sección de la página abierta NO se puede colapsar', () => {
  const rutas = [r('Banco', 'banco-modelo-t2', 'Administración')];

  it('sigue abierta aunque el usuario la hubiera cerrado', () => {
    const abierta = seccionAbierta(
      'Administración', rutas, ['Administración'],
      (p) => p === 'banco-modelo-t2',      // estás en esa página
    );
    expect(abierta).toBe(true);
  });

  it('pero se respeta el cierre cuando la página está en otro sitio', () => {
    const abierta = seccionAbierta(
      'Administración', rutas, ['Administración'], () => false);
    expect(abierta).toBe(false);
  });

  it('una sección nueva nace ABIERTA', () => {
    // Se recuerda lo CERRADO, no lo abierto. Si fuera al revés, cada ruta que
    // se añadiera nacería escondida para todo el que ya usara la aplicación.
    expect(seccionAbierta('Recién creada', rutas, ['Otra'], () => false))
      .toBe(true);
  });
});

describe('las rutas reales de la plataforma', () => {
  it('todas menos el dashboard declaran sección', () => {
    // Una ruta sin sección se pinta suelta arriba. Si alguien añade una y se le
    // olvida el campo, aparecerá descolgada sobre las cabeceras — este test lo
    // dice antes de que llegue al despliegue.
    const { sueltas } = agruparRutas(routes as RoutesType[], todo);
    expect(sueltas.map((x) => x.path)).toEqual(['default']);
  });

  it('el banco de pruebas está en Administración, como se pidió', () => {
    const { secciones } = agruparRutas(routes as RoutesType[], todo);
    const admin = secciones.find(([s]) => s === 'Administración');
    expect(admin).toBeDefined();
    expect(admin![1].map((x) => x.path)).toContain('banco-modelo-t2');
  });

  it('el banco NO está en Análisis: ahí van las páginas con datos de pacientes', () => {
    // La distinción no es orden por gusto: es mirar a un sujeto frente a probar
    // el instrumento.
    const { secciones } = agruparRutas(routes as RoutesType[], todo);
    const analisis = secciones.find(([s]) => s === 'Análisis');
    expect(analisis![1].map((x) => x.path)).not.toContain('banco-modelo-t2');
  });

  it('no hay rutas duplicadas ni secciones repetidas', () => {
    const { secciones } = agruparRutas(routes as RoutesType[], todo);
    const nombres = secciones.map(([s]) => s);
    expect(new Set(nombres).size).toBe(nombres.length);

    const paths = (routes as RoutesType[]).map((x) => x.path);
    expect(new Set(paths).size).toBe(paths.length);
  });

  it('ninguna ruta se pierde al agrupar', () => {
    // La comprobación que impide que un refactor de la agrupación haga
    // desaparecer una página del menú sin que nadie lo note.
    const { sueltas, secciones } = agruparRutas(routes as RoutesType[], todo);
    const total = sueltas.length + secciones.reduce((n, [, rs]) => n + rs.length, 0);
    expect(total).toBe(routes.length);
  });
});

describe('rutas de sólo título', () => {
  // `findCurrentRoute` sólo trabaja en el navegador: mira si hay `window`.
  afterEach(() => vi.unstubAllGlobals());

  it('el reporte de un análisis se llama por su nombre en el navbar', () => {
    // /admin/reporte-t2/<id> no casaba con ninguna ruta, y el navbar lo
    // anunciaba como «Main Dashboard».
    vi.stubGlobal('window', {});
    const todas = routes as unknown as IRoute[];
    expect(getActiveRoute(todas, '/admin/reporte-t2/t2r_20261204_151708_dd0477')).toBe('Reporte T2*');
    // Las páginas con menú propio conservan el suyo.
    expect(getActiveRoute(todas, '/admin/analisis-t2')).toBe('Análisis T2*');
  });

  it('no llevan enlace en el menú lateral', () => {
    const enlaces = (routes as RoutesType[])
      .filter((x) => entraEnElMenu(x, UserRole.ADMIN))
      .map((x) => x.path);
    expect(enlaces).not.toContain('reporte-t2');
    expect(enlaces).toHaveLength(routes.length - 1);
  });

  it('el rol sigue restringiendo como siempre', () => {
    const soloAdmin = { ...r('Gestión', 'gestion', 'S'), allowedRoles: [UserRole.ADMIN] } as RoutesType;
    expect(entraEnElMenu(soloAdmin, UserRole.ADMIN)).toBe(true);
    expect(entraEnElMenu(soloAdmin, UserRole.VIEWER)).toBe(false);
    expect(entraEnElMenu(soloAdmin, null)).toBe(false);          // sin sesión todavía
    expect(entraEnElMenu(r('Libre', 'libre', 'S'), null)).toBe(true);
  });
});
