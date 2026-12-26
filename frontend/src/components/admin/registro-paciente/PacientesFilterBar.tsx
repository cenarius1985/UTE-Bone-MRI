'use client';

import { useUiText } from 'components/Language';
/**
 * PacientesFilterBar / PacientesPaginator
 * =======================================
 * Filtros y paginación del listado de pacientes de /admin/registro-paciente.
 *
 * - Local (Mongo vía Parse): los filtros viajan al backend (`q`, `sexo`,
 *   `edad_min/max`, `sitio`) y el paginador usa el `total` de la consulta
 *   filtrada. Es la fuente de verdad.
 * - Remoto (Neon): la lista llega completa; se filtra client-side con
 *   `filtrarPacientes()`, que espeja la semántica del backend (substring
 *   case-insensitive sobre código/sitio/notas/enlace + edad exacta si el
 *   texto es numérico + rangos exactos).
 */

import { useEffect, useRef, useState } from 'react';
import { MdSearch, MdClose } from 'react-icons/md';
import type { PacientesFiltros, PacienteResponse } from 'types/patient';
import { PACIENTES_FILTROS_VACIOS } from 'types/patient';

/** ¿Hay algún filtro activo? (para el botón limpiar y el estado vacío) */
export function hayFiltrosActivos(f: PacientesFiltros): boolean {
  return !!(f.q.trim() || f.sexo || f.sitio || f.edadMin != null || f.edadMax != null);
}

/**
 * Filtrado client-side para el origen REMOTO — misma semántica que el
 * backend: substring case-insensitive sobre codigo/sitio/notas/enlace,
 * edad exacta si el texto es numérico, igualdad exacta en sexo/sitio,
 * rango inclusivo en edad.
 */
export function filtrarPacientes(
  pacientes: PacienteResponse[],
  f: PacientesFiltros,
): PacienteResponse[] {
  const q = f.q.trim().toLowerCase();
  return pacientes.filter(p => {
    if (q) {
      const enTexto =
        p.codigo_estudio?.toLowerCase().includes(q)
        || p.sitio_anatomico?.toLowerCase().includes(q)
        || p.notas?.toLowerCase().includes(q)
        || p.enlace?.toLowerCase().includes(q)
        || (/^\d+$/.test(q) && p.edad === Number(q));
      if (!enTexto) return false;
    }
    if (f.sexo && p.sexo !== f.sexo) return false;
    if (f.sitio && p.sitio_anatomico !== f.sitio) return false;
    if (f.edadMin != null && p.edad < f.edadMin) return false;
    if (f.edadMax != null && p.edad > f.edadMax) return false;
    return true;
  });
}

// ── Barra de filtros ──────────────────────────────────────────────────────────

const Q_DEBOUNCE_MS = 400;

export function PacientesFilterBar({
  filtros,
  onChange,
}: {
  filtros: PacientesFiltros;
  onChange: (f: PacientesFiltros) => void;
}) {
  const uiText = useUiText();
  // El texto se deba localmente: no golpea la API en cada tecla.
  const [qLocal, setQLocal] = useState(filtros.q);
  const firstRender = useRef(true);

  useEffect(() => {
    if (firstRender.current) { firstRender.current = false; return; }
    const t = setTimeout(() => onChange({ ...filtros, q: qLocal }), Q_DEBOUNCE_MS);
    return () => clearTimeout(t);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [qLocal]);

  // Sincronizar si los filtros se limpian por fuera (botón limpiar).
  useEffect(() => {
    if (filtros.q === '' && qLocal !== '') setQLocal('');
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filtros.q]);

  const inputCls = 'rounded-lg border border-gray-200 bg-white px-2.5 py-1.5 text-xs text-gray-700 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-brand-500 dark:border-navy-600 dark:bg-navy-700 dark:text-gray-200';
  const labelCls = 'flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-gray-400';

  return (
    <div className="flex flex-wrap items-end gap-2.5">
      {/* Búsqueda textual */}
      <div className="relative min-w-[220px] flex-1">
        <label className={labelCls}>{uiText("Buscar")}</label>
        <div className="relative">
          <MdSearch className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
          <input
            type="text"
            value={qLocal}
            onChange={e => setQLocal(e.target.value)}
            placeholder={uiText("Código, sitio, notas, enlace o edad…")}
            className={`${inputCls} w-full pl-8`}
          />
          {qLocal && (
            <button
              onClick={() => setQLocal('')}
              title={uiText("Limpiar búsqueda")}
              className="absolute right-2 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600"
            >
              <MdClose className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Sexo */}
      <div className={labelCls}>
        {uiText("Sexo")}
        <select
          value={filtros.sexo}
          onChange={e => onChange({ ...filtros, sexo: e.target.value as PacientesFiltros['sexo'] })}
          className={inputCls}
        >
          <option value="">{uiText("Todos")}</option>
          <option value="M">M</option>
          <option value="F">F</option>
        </select>
      </div>

      {/* Sitio anatómico */}
      <div className={labelCls}>
        {uiText("Sitio")}
        <select
          value={filtros.sitio}
          onChange={e => onChange({ ...filtros, sitio: e.target.value as PacientesFiltros['sitio'] })}
          className={inputCls}
        >
          <option value="">{uiText("Todos")}</option>
          <option value="Tibia">Tibia</option>
          <option value="Radio">{uiText("Radio")}</option>
          <option value="Tibia+Radio">Tibia+Radio</option>
        </select>
      </div>

      {/* Rango de edad */}
      <div className={labelCls}>
        {uiText("Edad (años)")}
        <div className="flex items-center gap-1">
          <input
            type="number"
            min={0}
            max={120}
            value={filtros.edadMin ?? ''}
            onChange={e => {
              const v = e.target.value;
              onChange({ ...filtros, edadMin: v === '' ? null : Math.max(0, Math.min(120, Number(v))) });
            }}
            placeholder={uiText("desde")}
            className={`${inputCls} w-20`}
          />
          <span className="text-gray-400">–</span>
          <input
            type="number"
            min={0}
            max={120}
            value={filtros.edadMax ?? ''}
            onChange={e => {
              const v = e.target.value;
              onChange({ ...filtros, edadMax: v === '' ? null : Math.max(0, Math.min(120, Number(v))) });
            }}
            placeholder={uiText("hasta")}
            className={`${inputCls} w-20`}
          />
        </div>
      </div>

      {/* Limpiar */}
      {hayFiltrosActivos(filtros) && (
        <button
          onClick={() => { setQLocal(''); onChange({ ...PACIENTES_FILTROS_VACIOS }); }}
          className="flex items-center gap-1 rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs font-medium text-gray-500 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-400 dark:hover:bg-navy-700"
        >
          <MdClose className="h-3.5 w-3.5" /> {uiText("Limpiar filtros")}
        </button>
      )}
    </div>
  );
}

// ── Paginador ─────────────────────────────────────────────────────────────────

/**
 * Paginación del listado. `total` es el total de la CONSULTA FILTRADA
 * (backend local) o del filtrado client-side (remoto) — nunca el length
 * de la página actual.
 */
export function PacientesPaginator({
  page,
  pageSize,
  total,
  onPage,
  onPageSize,
}: {
  page: number;
  pageSize: number;
  total: number;
  onPage: (p: number) => void;
  onPageSize: (n: number) => void;
}) {
  const uiText = useUiText();
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const desde = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const hasta = Math.min(page * pageSize, total);

  // Números de página con elipsis: 1 … 4 [5] 6 … 12
  const paginas: (number | '…')[] = [];
  for (let i = 1; i <= totalPages; i++) {
    if (i === 1 || i === totalPages || Math.abs(i - page) <= 1) paginas.push(i);
    else if (paginas[paginas.length - 1] !== '…') paginas.push('…');
  }

  const btn = (active?: boolean, disabled?: boolean) =>
    `flex h-7 min-w-7 items-center justify-center rounded-lg px-2 text-xs font-medium transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${
      active
        ? 'bg-brand-500 text-white'
        : 'border border-gray-200 text-gray-600 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-300 dark:hover:bg-navy-700'
    }`;

  if (total === 0) return null;

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
      <p className="text-xs text-gray-400">
        {uiText("Mostrando")} <span className="font-semibold text-gray-600 dark:text-gray-300">{desde}–{hasta}</span> {uiText("de")}{' '}
        <span className="font-semibold text-gray-600 dark:text-gray-300">{total}</span> {uiText("paciente")}{total === 1 ? '' : 's'}
      </p>
      <div className="flex items-center gap-1.5">
        <select
          value={pageSize}
          onChange={e => onPageSize(Number(e.target.value))}
          title={uiText("Pacientes por página")}
          className="rounded-lg border border-gray-200 bg-white px-2 py-1 text-xs text-gray-600 focus:outline-none focus:ring-2 focus:ring-brand-500 dark:border-navy-600 dark:bg-navy-700 dark:text-gray-300"
        >
          {[20, 50, 100].map(n => <option key={n} value={n}>{n} / pág.</option>)}
        </select>
        <button onClick={() => onPage(1)} disabled={page <= 1} className={btn()} title={uiText("Primera página")}>«</button>
        <button onClick={() => onPage(page - 1)} disabled={page <= 1} className={btn()} title={uiText("Página anterior")}>‹</button>
        {paginas.map((p, i) =>
          p === '…'
            ? <span key={`e${i}`} className="px-1 text-xs text-gray-400">…</span>
            : <button key={p} onClick={() => onPage(p)} className={btn(p === page)}>{p}</button>,
        )}
        <button onClick={() => onPage(page + 1)} disabled={page >= totalPages} className={btn()} title={uiText("Página siguiente")}>›</button>
        <button onClick={() => onPage(totalPages)} disabled={page >= totalPages} className={btn()} title={uiText("Última página")}>»</button>
      </div>
    </div>
  );
}
