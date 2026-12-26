import React from 'react';

// Icon Imports
import {
  MdAnalytics,
  MdBiotech,
  MdBolt,
  MdDescription,
  MdGrain,
  MdHome,
  MdMap,
  MdScience,
  MdUpload,
  MdWaves,
} from 'react-icons/md';

/**
 * Rutas del panel.
 *
 * EL ARRAY SIGUE SIENDO PLANO, Y ESO ES DELIBERADO
 * ------------------------------------------------
 * Agrupar el menú se hace con un campo `seccion`, **no anidando el array**.
 * Anidarlo habría obligado a tocar `getActiveRoute`, `getActiveNavbar` y el
 * recorrido del sidebar, que hoy asumen una lista plana: tres sitios donde
 * romper la navegación de toda la plataforma a cambio de una cabecera.
 *
 * Con un campo, el agrupamiento ocurre al pintar y nada más cambia.
 *
 * EL ORDEN DE ESTE ARRAY ES EL ORDEN DEL MENÚ
 * -------------------------------------------
 * Tanto el de las secciones como el de los enlaces dentro de cada una. Una sola
 * fuente de verdad: para mover algo de sitio se mueve aquí, y no hay una segunda
 * lista de orden que se pueda desincronizar.
 *
 * Las rutas SIN `seccion` se pintan sueltas arriba, antes de las cabeceras.
 */

const SECCION_ADQUISICION = 'Adquisición';
const SECCION_ANALISIS = 'Análisis';
const SECCION_ADMINISTRACION = 'Administración';

const routes = [
  // Sin sección: es el punto de entrada, no pertenece a ningún grupo.
  {
    name: 'Main Dashboard',
    layout: '/admin',
    path: 'default',
    icon: <MdHome className="h-6 w-6" />,
  },

  // ── Adquisición ──────────────────────────────────────────────────────────
  // En el orden real del flujo: primero entran los datos, luego se reconstruyen,
  // luego se inspecciona la secuencia.
  {
    name: 'Registro y Carga MRI',
    layout: '/admin',
    path: 'registro-paciente',
    seccion: SECCION_ADQUISICION,
    icon: <MdUpload className="h-6 w-6" />,
  },
  {
    name: 'Reconstrucción MRI',
    layout: '/admin',
    path: 'reconstruccion-radial',
    seccion: SECCION_ADQUISICION,
    icon: <MdWaves className="h-6 w-6" />,
  },
  {
    name: 'Otras Reconstrucciones',
    layout: '/admin',
    path: 'otras-reconstrucciones',
    seccion: SECCION_ADQUISICION,
    icon: <MdScience className="h-6 w-6" />,
  },
  {
    name: 'Secuencias UTE',
    layout: '/admin',
    path: 'secuencias-ute',
    seccion: SECCION_ADQUISICION,
    icon: <MdBolt className="h-6 w-6" />,
  },

  // ── Análisis ─────────────────────────────────────────────────────────────
  // Lo que se hace SOBRE datos de pacientes.
  {
    name: 'Análisis T2*',
    layout: '/admin',
    path: 'analisis-t2',
    seccion: SECCION_ANALISIS,
    icon: <MdAnalytics className="h-6 w-6" />,
  },
  // El reporte de un análisis (/admin/reporte-t2/<id>) se abre desde el
  // historial, no desde el menú. Sin esta ruta el navbar lo anunciaba como
  // «Main Dashboard»: es de sólo título y no lleva enlace.
  {
    name: 'Reporte T2*',
    layout: '/admin',
    path: 'reporte-t2',
    seccion: SECCION_ANALISIS,
    soloTitulo: true,
    icon: <MdDescription className="h-6 w-6" />,
  },
  {
    name: 'Mapas T2 (Cortical)',
    layout: '/admin',
    path: 'mapas-t2',
    seccion: SECCION_ANALISIS,
    icon: <MdMap className="h-6 w-6" />,
  },
  {
    name: 'Segmentación Ósea',
    layout: '/admin',
    path: 'segmentacion',
    seccion: SECCION_ANALISIS,
    icon: <MdGrain className="h-6 w-6" />,
  },

  // ── Administración ───────────────────────────────────────────────────────
  // Herramientas que NO tocan datos de pacientes: trabajan con datos simulados.
  // Que estén juntas y separadas de «Análisis» no es orden por gusto — es la
  // distinción entre mirar a un sujeto y probar el instrumento.
  {
    name: 'Banco de pruebas T2',
    layout: '/admin',
    path: 'banco-modelo-t2',
    seccion: SECCION_ADMINISTRACION,
    icon: <MdBiotech className="h-6 w-6" />,
  },
  {
    name: 'Simulador KomaMRI',
    layout: '/admin',
    path: 'koma-simulador',
    seccion: SECCION_ADMINISTRACION,
    icon: <MdScience className="h-6 w-6" />,
  },

  // 'Gestión Usuarios' se movió al engranaje ⚙ del navbar (admin/super-admin).
  // Ruta sigue activa en /admin/user-management; ya no aparece en el sidebar.
];
export default routes;
