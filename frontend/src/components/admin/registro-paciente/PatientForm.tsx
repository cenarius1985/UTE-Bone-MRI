/**
 * PatientForm — formulario de paciente 100% dirigido por definiciones
 * (Etapa 6 del runbook campos-dinamicos).
 *
 * Renderiza los campos desde `CampoPaciente` (núcleo + dinámicos activos,
 * ordenados por sección/orden): un campo desactivado desaparece del alta y
 * uno nuevo aparece sin tocar código. El núcleo conserva sus widgets
 * especiales (radio sexo, checkboxes condición con 'Ninguna' excluyente,
 * IMC derivado readonly, notas textarea). Números SIEMPRE con step="any"
 * (precisión completa — runbook §1.2-bis).
 */

'use client';
import { useUiText } from 'components/Language';
import { useEffect, useMemo, useState } from 'react';
import { RegistroPacienteService } from 'services/registro-paciente.service';
import type { CampoPaciente, PacienteCreate } from 'types/patient';

interface Props {
  onSubmit: (data: PacienteCreate) => void;
  loading?: boolean;
  initialData?: Partial<PacienteCreate>;
  submitLabel?: string;
  onCancel?: () => void;
}

/** Claves que no se renderizan como input (sistema / derivados). */
const SIN_INPUT = new Set(['codigo_estudio']);

const TITULO_SECCION: Record<string, string> = {
  demografico: 'Datos demográficos',
  estilo_vida: 'Actividad física',
  analisis: 'Parámetros de análisis (opcionales — se incorporan en distintas etapas)',
  otros: 'Otros',
  sistema: 'Sistema',
};

/** Defaults del alta (comportamiento histórico del formulario). */
function defaultsPara(defs: CampoPaciente[]): Record<string, any> {
  const d: Record<string, any> = {
    dias_ejercicio_semana: 0,
    horas_ejercicio_dia: 0,
    toma_farmaco: false,
    condicion_riesgo: [],
    fecha_adquisicion: new Date().toISOString().slice(0, 10),
  };
  for (const c of defs) {
    if (d[c.field_key] !== undefined) continue;
    if (c.tipo_campo === 'select' && c.es_nucleo && c.opciones?.length) d[c.field_key] = c.opciones[0];
    if (c.tipo_campo === 'multiselect' && d[c.field_key] === undefined) d[c.field_key] = [];
    if (c.tipo_campo === 'booleano' && c.es_nucleo && d[c.field_key] === undefined) d[c.field_key] = false;
  }
  return d;
}

export default function PatientForm({ onSubmit, loading, initialData, submitLabel, onCancel }: Props) {
  const uiText = useUiText();
  const [defs, setDefs] = useState<CampoPaciente[] | null>(null);
  const [defsError, setDefsError] = useState<string | null>(null);
  const [valores, setValores] = useState<Record<string, any>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    RegistroPacienteService.listCampos(true)
      .then(r => {
        const activos = [...r.campos].sort((a, b) => a.orden - b.orden);
        setDefs(activos);
        const base = defaultsPara(activos);
        if (initialData) {
          const { campos_extra, ...nucleo } = initialData;
          Object.assign(base, nucleo, campos_extra ?? {});
        }
        setValores(base);
      })
      .catch(e => setDefsError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const activos = useMemo(
    () => (defs ?? []).filter(c => !SIN_INPUT.has(c.field_key)),
    [defs],
  );

  // imc visible solo si sus dependencias están activas
  const visibles = useMemo(() => activos.filter(c => {
    if (!c.depende_de?.length) return true;
    const claves = new Set(activos.map(a => a.field_key));
    return c.depende_de.every(dep => claves.has(dep));
  }), [activos]);

  const secciones = useMemo(() => {
    const orden: string[] = [];
    for (const c of visibles) if (!orden.includes(c.seccion)) orden.push(c.seccion);
    return orden;
  }, [visibles]);

  const set = (k: string, v: any) => {
    setValores(f => ({ ...f, [k]: v }));
    setErrors(e => { const n = { ...e }; delete n[k]; return n; });
  };

  const toggleMulti = (c: CampoPaciente, opcion: string) => {
    const cur: string[] = valores[c.field_key] ?? [];
    // 'Ninguna' excluyente (condicion_riesgo del núcleo)
    if (c.field_key === 'condicion_riesgo' && opcion === 'Ninguna') return set(c.field_key, ['Ninguna']);
    const sin = c.field_key === 'condicion_riesgo' ? cur.filter(x => x !== 'Ninguna') : cur;
    set(c.field_key, sin.includes(opcion) ? sin.filter(x => x !== opcion) : [...sin, opcion]);
  };

  function validate(): boolean {
    const e: Record<string, string> = {};
    for (const c of visibles) {
      const v = valores[c.field_key];
      const vacio = v == null || v === '' || (Array.isArray(v) && v.length === 0);
      if (c.field_key === 'imc') continue; // derivado
      if (c.requerido && vacio) { e[c.field_key] = 'Campo requerido'; continue; }
      if (vacio) continue;
      if (c.tipo_campo === 'numero') {
        const n = Number(v);
        if (Number.isNaN(n)) e[c.field_key] = 'Número inválido';
        else if (c.min != null && n < c.min) e[c.field_key] = `Mínimo ${c.min}`;
        else if (c.max != null && n > c.max) e[c.field_key] = `Máximo ${c.max}`;
      }
    }
    setErrors(e);
    return Object.keys(e).length === 0;
  }

  function handleSubmit(ev: React.FormEvent) {
    ev.preventDefault();
    if (!defs || !validate()) return;
    const nucleo: Record<string, any> = {};
    const extra: Record<string, any> = {};
    for (const c of defs) {
      const v = valores[c.field_key];
      if (v === undefined || v === '' || c.field_key === 'imc') continue;
      if (c.storage === 'campos_extra') extra[c.field_key] = v;
      else nucleo[c.field_key] = v;
    }
    onSubmit({ ...nucleo, campos_extra: extra } as PacienteCreate);
  }

  const inputCls = (k: string) =>
    `w-full rounded-lg border px-3 py-2 text-sm dark:bg-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-400 ${errors[k] ? 'border-red-400' : 'border-gray-200 dark:border-navy-600'}`;

  if (defsError) {
    return <p className="text-sm text-red-500">{uiText("No se pudieron cargar los campos del estudio:")} {defsError}</p>;
  }
  if (!defs) {
    return <p className="text-sm text-gray-400">{uiText("Cargando campos del estudio…")}</p>;
  }

  const etiqueta = (c: CampoPaciente) => (
    <label className="mb-1 block text-xs font-semibold text-gray-600 dark:text-gray-300">
      {c.label}
      {c.unidad && <span className="ml-1 font-normal text-gray-400">({c.unidad})</span>}
      {c.requerido ? <span className="text-red-500"> *</span>
        : <span className="ml-1 font-normal text-gray-400">{uiText("opcional")}</span>}
    </label>
  );

  const renderCampo = (c: CampoPaciente) => {
    const v = valores[c.field_key];

    // ── Renderers especiales del núcleo ──────────────────────────────────
    if (c.field_key === 'imc') {
      const imc = valores.peso_kg && valores.talla_cm
        ? valores.peso_kg / Math.pow(valores.talla_cm / 100, 2) : null;
      return (
        <div key={c.field_key}>
          {etiqueta(c)}
          <div className="flex h-9 items-center rounded-lg border border-gray-200 bg-gray-50 px-3 text-sm dark:border-navy-600 dark:bg-navy-800 dark:text-gray-300">
            {imc != null
              ? <><span className="font-bold text-brand-600 dark:text-brand-400">{imc.toFixed(2)}</span><span className="ml-1 text-xs text-gray-400">kg/m² (se guarda completo)</span></>
              : <span className="text-gray-400">—</span>}
          </div>
        </div>
      );
    }
    if (c.field_key === 'sexo') {
      return (
        <div key={c.field_key}>
          {etiqueta(c)}
          <div className="flex gap-4 pt-2">
            {(c.opciones ?? ['M', 'F']).map(s => (
              <label key={s} className="flex items-center gap-2 cursor-pointer text-sm">
                <input type="radio" checked={v === s} onChange={() => set(c.field_key, s)} className="accent-brand-500" />
                {s === 'M' ? uiText("Masculino") : s === 'F' ? uiText("Femenino") : s}
              </label>
            ))}
          </div>
        </div>
      );
    }
    if (c.field_key === 'notas') {
      return (
        <div key={c.field_key} className="sm:col-span-2">
          {etiqueta(c)}
          <textarea rows={2} maxLength={500} className={inputCls(c.field_key)} value={v ?? ''}
            onChange={e => set(c.field_key, e.target.value || undefined)} placeholder={uiText("Observaciones del operador…")} />
        </div>
      );
    }

    // ── Widgets genéricos por tipo ───────────────────────────────────────
    switch (c.tipo_campo) {
      case 'numero':
        return (
          <div key={c.field_key}>
            {etiqueta(c)}
            <input type="number" step="any"
              {...(c.min != null ? { min: c.min } : {})}
              {...(c.max != null ? { max: c.max } : {})}
              className={inputCls(c.field_key)} value={v ?? ''}
              onChange={e => set(c.field_key, e.target.value === '' ? undefined : Number(e.target.value))}
              placeholder={c.min != null || c.max != null ? `${c.min ?? ''}–${c.max ?? ''}` : '—'} />
            {c.descripcion && <p className="mt-0.5 text-[10px] text-gray-400">{uiText(c.descripcion)}</p>}
            {errors[c.field_key] && <p className="mt-0.5 text-xs text-red-500">{errors[c.field_key]}</p>}
          </div>
        );
      case 'select':
        return (
          <div key={c.field_key}>
            {etiqueta(c)}
            <select className={inputCls(c.field_key)} value={v ?? ''}
              onChange={e => set(c.field_key, e.target.value || undefined)}>
              {!c.es_nucleo && <option value="">—</option>}
              {(c.opciones ?? []).map(o => <option key={o} value={o}>{o}</option>)}
            </select>
            {errors[c.field_key] && <p className="mt-0.5 text-xs text-red-500">{errors[c.field_key]}</p>}
          </div>
        );
      case 'multiselect':
        return (
          <div key={c.field_key} className="sm:col-span-2">
            {etiqueta(c)}
            <div className="flex flex-wrap gap-3 pt-1">
              {(c.opciones ?? []).map(o => (
                <label key={o} className="flex items-center gap-1.5 cursor-pointer text-sm">
                  <input type="checkbox" checked={(v ?? []).includes(o)}
                    onChange={() => toggleMulti(c, o)} className="accent-brand-500" />
                  {o}
                </label>
              ))}
            </div>
            {errors[c.field_key] && <p className="mt-0.5 text-xs text-red-500">{errors[c.field_key]}</p>}
          </div>
        );
      case 'booleano':
        return (
          <div key={c.field_key}>
            {etiqueta(c)}
            <div className="flex gap-4 pt-2">
              {([true, false] as const).map(b => (
                <label key={String(b)} className="flex items-center gap-2 cursor-pointer text-sm">
                  <input type="radio" checked={v === b} onChange={() => set(c.field_key, b)} className="accent-brand-500" />
                  {b ? uiText("Sí") : 'No'}
                </label>
              ))}
            </div>
            {errors[c.field_key] && <p className="mt-0.5 text-xs text-red-500">{errors[c.field_key]}</p>}
          </div>
        );
      case 'fecha':
        return (
          <div key={c.field_key}>
            {etiqueta(c)}
            <input type="date" className={inputCls(c.field_key)} value={v ?? ''}
              onChange={e => set(c.field_key, e.target.value || undefined)} />
            {errors[c.field_key] && <p className="mt-0.5 text-xs text-red-500">{errors[c.field_key]}</p>}
          </div>
        );
      default: // texto
        return (
          <div key={c.field_key} className={c.field_key === 'enlace' ? 'sm:col-span-2' : ''}>
            {etiqueta(c)}
            <input type="text" maxLength={c.field_key === 'enlace' ? 200 : undefined}
              className={inputCls(c.field_key)} value={v ?? ''}
              onChange={e => set(c.field_key, e.target.value || undefined)}
              placeholder={c.field_key === 'enlace' ? '0000-000' : (uiText(c.descripcion) ?? '')} />
            {errors[c.field_key] && <p className="mt-0.5 text-xs text-red-500">{errors[c.field_key]}</p>}
          </div>
        );
    }
  };

  return (
    <form onSubmit={handleSubmit} noValidate className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      {secciones.map((s, i) => (
        <div key={s} className="contents">
          {i > 0 && (
            <div className="sm:col-span-2 mt-2">
              <p className="mb-2 border-b border-gray-200 pb-1 text-xs font-semibold text-gray-500 dark:border-navy-600 dark:text-gray-400">
                {TITULO_SECCION[s] ?? s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, ' ')}
              </p>
            </div>
          )}
          {visibles.filter(c => c.seccion === s).map(renderCampo)}
        </div>
      ))}

      <div className="sm:col-span-2 flex justify-end gap-3">
        {onCancel && (
          <button type="button" onClick={onCancel}
            className="rounded-xl border border-gray-300 px-5 py-2 text-sm font-semibold text-gray-600 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-300 dark:hover:bg-navy-700 transition-colors">
            {uiText("Cancelar")}
          </button>
        )}
        <button type="submit" disabled={loading}
          className="rounded-xl bg-brand-500 px-6 py-2 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-50 transition-colors">
          {loading ? uiText("Guardando…") : (submitLabel ?? uiText("Registrar paciente →"))}
        </button>
      </div>
    </form>
  );
}
