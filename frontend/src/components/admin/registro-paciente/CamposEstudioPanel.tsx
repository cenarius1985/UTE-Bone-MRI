/**
 * CamposEstudioPanel — gestión de las definiciones de campos del registro
 * de pacientes (Etapa 5 del runbook campos-dinamicos).
 *
 * Patrón tomado de transapp (Preguntas/PreguntasNuevo) adaptado:
 *  - Tabla ordenada con ↑↓, toggle activo, editar, borrar (solo dinámicos).
 *  - Núcleo (badge): re-etiquetable/reordenable/desactivable; sin borrado en
 *    duro ni cambio de tipo. `codigo_estudio` es de sistema (sin acciones).
 *  - Alta/edición con field_key auto-slug del label (editable antes de
 *    guardar, INMUTABLE después) y preview del widget según tipo.
 */

'use client';

import { useUiText } from 'components/Language';
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  MdAdd, MdArrowDownward, MdArrowUpward, MdClose, MdCloudDownload, MdDelete,
  MdEdit, MdInfoOutline, MdLock, MdRefresh, MdVisibility, MdVisibilityOff,
} from 'react-icons/md';
import Swal from 'sweetalert2';

import { RegistroPacienteService } from 'services/registro-paciente.service';
import { RemoteSyncService } from 'services/remote-sync.service';
import type {
  CampoPaciente, CampoPacienteCreate, TipoCampoPaciente,
} from 'types/patient';

/** Payload para replicar una def en el remoto (sin claves locales de Parse). */
function aPayloadRemoto(c: CampoPaciente): Record<string, unknown> {
  const { object_id: _o, created_at: _c, ...def } = c;
  return { ...def, updated_at: c.updated_at ?? new Date().toISOString() };
}

const TIPOS: { value: TipoCampoPaciente; label: string }[] = [
  { value: 'texto',       label: 'Texto' },
  { value: 'numero',      label: 'Número' },
  { value: 'select',      label: 'Selección única' },
  { value: 'multiselect', label: 'Selección múltiple' },
  { value: 'booleano',    label: 'Sí / No' },
  { value: 'fecha',       label: 'Fecha' },
];

const NUEVA_SECCION = '__nueva__';

/** label → slug [a-z0-9_] (sin acentos, inicia con letra, máx 50). */
function slugify(label: string): string {
  const s = label
    .normalize('NFD').replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 50);
  return /^[a-z]/.test(s) ? s : (s ? `c_${s}`.slice(0, 50) : '');
}

interface FormState {
  field_key: string;
  keyTouched: boolean;
  label: string;
  tipo_campo: TipoCampoPaciente;
  opcionesTexto: string;   // una opción por línea
  unidad: string;
  min: string;
  max: string;
  requerido: boolean;
  seccion: string;
  nuevaSeccion: string;
  descripcion: string;
}

const FORM_VACIO: FormState = {
  field_key: '', keyTouched: false, label: '', tipo_campo: 'texto',
  opcionesTexto: '', unidad: '', min: '', max: '', requerido: false,
  seccion: 'otros', nuevaSeccion: '', descripcion: '',
};

function PreviewWidget({ f }: { f: FormState }) {
  const uiText = useUiText();
  const opciones = f.opcionesTexto.split('\n').map(o => o.trim()).filter(Boolean);
  const label = (
    <span className="text-xs font-medium text-gray-600 dark:text-gray-300">
      {uiText(f.label) || '(etiqueta)'}{f.requerido && <span className="text-red-500"> *</span>}
      {f.unidad && <span className="ml-1 text-gray-400">({f.unidad})</span>}
    </span>
  );
  const inputCls = 'mt-1 w-full rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs dark:border-navy-600 dark:bg-navy-800';
  return (
    <div className="rounded-xl border border-dashed border-brand-300 bg-brand-50/40 p-3 dark:border-brand-700 dark:bg-brand-900/10">
      <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-brand-500">{uiText("Vista previa")}</p>
      {uiText(label)}
      {f.tipo_campo === 'texto' && <input className={inputCls} placeholder={uiText("texto…")} disabled />}
      {f.tipo_campo === 'numero' && (
        <input type="number" step="any" className={inputCls} disabled
          placeholder={`${f.min || '—'} … ${f.max || '—'}`} />
      )}
      {f.tipo_campo === 'select' && (
        <select className={inputCls} disabled>
          {(opciones.length ? opciones : ['(opciones…)']).map(o => <option key={o}>{o}</option>)}
        </select>
      )}
      {f.tipo_campo === 'multiselect' && (
        <div className="mt-1 flex flex-wrap gap-2">
          {(opciones.length ? opciones : ['(opciones…)']).map(o => (
            <label key={o} className="flex items-center gap-1 text-xs text-gray-500">
              <input type="checkbox" disabled /> {o}
            </label>
          ))}
        </div>
      )}
      {f.tipo_campo === 'booleano' && (
        <div className="mt-1 flex gap-3 text-xs text-gray-500">
          <label className="flex items-center gap-1"><input type="radio" disabled /> {uiText("Sí")}</label>
          <label className="flex items-center gap-1"><input type="radio" disabled /> No</label>
        </div>
      )}
      {f.tipo_campo === 'fecha' && <input type="date" className={inputCls} disabled />}
    </div>
  );
}

export default function CamposEstudioPanel() {
  const uiText = useUiText();
  const [campos, setCampos] = useState<CampoPaciente[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState<FormState | null>(null);   // null = sin formulario
  const [editingKey, setEditingKey] = useState<string | null>(null); // field_key en edición

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const r = await RegistroPacienteService.listCampos();
      setCampos(r.campos);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const secciones = useMemo(
    () => Array.from(new Set(campos.map(c => c.seccion))),
    [campos],
  );

  const editing = editingKey ? campos.find(c => c.field_key === editingKey) ?? null : null;

  // ── Alta / edición ─────────────────────────────────────────────────────────
  const abrirCrear = () => {
    setEditingKey(null);
    setForm({ ...FORM_VACIO, seccion: secciones.includes('otros') ? 'otros' : (secciones[0] ?? 'otros') });
  };

  const abrirEditar = (c: CampoPaciente) => {
    setEditingKey(c.field_key);
    setForm({
      field_key: c.field_key, keyTouched: true, label: c.label,
      tipo_campo: c.tipo_campo, opcionesTexto: (c.opciones ?? []).join('\n'),
      unidad: c.unidad ?? '', min: c.min != null ? String(c.min) : '',
      max: c.max != null ? String(c.max) : '', requerido: c.requerido,
      seccion: c.seccion, nuevaSeccion: '', descripcion: c.descripcion ?? '',
    });
  };

  const setF = (patch: Partial<FormState>) => setForm(f => (f ? { ...f, ...patch } : f));

  const guardar = async () => {
    if (!form) return;
    const seccion = form.seccion === NUEVA_SECCION ? form.nuevaSeccion.trim() : form.seccion;
    const opciones = form.opcionesTexto.split('\n').map(o => o.trim()).filter(Boolean);
    const esSelect = form.tipo_campo === 'select' || form.tipo_campo === 'multiselect';

    if (!form.label.trim()) return void Swal.fire({ icon: 'warning', title: uiText("Falta la etiqueta") });
    if (!seccion) return void Swal.fire({ icon: 'warning', title: uiText("Falta la sección") });
    if (esSelect && opciones.length < 2)
      return void Swal.fire({ icon: 'warning', title: uiText("Se requieren al menos 2 opciones (una por línea)") });
    if (!editingKey && !form.field_key)
      return void Swal.fire({ icon: 'warning', title: uiText("Falta la clave (field_key)") });

    const body: CampoPacienteCreate = {
      field_key: form.field_key,
      label: form.label.trim(),
      tipo_campo: form.tipo_campo,
      ...(esSelect ? { opciones } : {}),
      ...(form.unidad.trim() ? { unidad: form.unidad.trim() } : {}),
      ...(form.tipo_campo === 'numero' && form.min !== '' ? { min: Number(form.min) } : {}),
      ...(form.tipo_campo === 'numero' && form.max !== '' ? { max: Number(form.max) } : {}),
      requerido: form.requerido,
      seccion,
      ...(form.descripcion.trim() ? { descripcion: form.descripcion.trim() } : {}),
    };

    setSaving(true);
    try {
      let guardado: CampoPaciente;
      if (editingKey) {
        const { field_key: _omitido, ...cambios } = body;
        guardado = await RegistroPacienteService.updateCampo(editingKey, cambios);
      } else {
        body.orden = (campos.length ? Math.max(...campos.map(c => c.orden)) : 0) + 10;
        guardado = await RegistroPacienteService.createCampo(body);
      }
      setForm(null);
      setEditingKey(null);
      await load();
      await ofrecerReplicaRemota(guardado);
    } catch (e: any) {
      Swal.fire({ icon: 'error', title: uiText("No se pudo guardar"), text: uiText(e.message) });
    } finally {
      setSaving(false);
    }
  };

  // ── Doble salida: replicar la definición en Neon (opcional) ─────────────
  const ofrecerReplicaRemota = async (c: CampoPaciente) => {
    try {
      const cfg = await RemoteSyncService.getConfig();
      if (!cfg.configured || !cfg.enabled) return; // sin remoto: no preguntar
      const r = await Swal.fire({
        icon: 'question',
        title: uiText("¿Replicar también en remoto?"),
        html: uiText("El campo <b>{{0}}</b> se guardó en local. ¿Replicar la definición en Neon para que MRI-US también la vea?", c.label),
        showCancelButton: true, confirmButtonText: uiText("Sí, replicar"),
        cancelButtonText: uiText("Solo local"), confirmButtonColor: '#422AFB',
      });
      if (!r.isConfirmed) return;
      const res = await RemoteSyncService.upsertCampo(aPayloadRemoto(c));
      Swal.fire({
        icon: 'success', title: uiText("Replicado en remoto"),
        text: res.action === 'skipped_older'
          ? uiText("El remoto ya tenía una versión más reciente (no se pisó).")
          : uiText("Definición {{0}} en Neon.", res.action === 'created' ? 'creada' : 'actualizada'),
        timer: 2500, showConfirmButton: false,
      });
    } catch (e: any) {
      Swal.fire({
        icon: 'warning', title: uiText("Local OK, remoto falló"),
        text: uiText("El campo quedó guardado en local. Remoto: {{0}}", e.message),
      });
    }
  };

  // ── Pull: traer definiciones del remoto (upsert local con LWW) ────────────
  const sincronizarDesdeRemoto = async () => {
    try {
      const { count, campos: remotos } = await RemoteSyncService.listCamposRemotos();
      if (!count) {
        Swal.fire({ icon: 'info', title: uiText("Remoto sin definiciones"), text: uiText("No hay campos en Neon todavía.") });
        return;
      }
      const importables = remotos.map(r => {
        const { _id, _creationTime, ...def } = r as Record<string, unknown>;
        return def;
      });
      const res = await RegistroPacienteService.importCampos(importables);
      await load();
      Swal.fire({
        icon: res.conflictos.length ? 'warning' : 'success',
        title: uiText("Sincronización completada"),
        html: [
          `Creados: <b>${res.creados.length}</b>`,
          `Actualizados: <b>${res.actualizados.length}</b>`,
          `Sin cambios (remoto igual o más viejo): <b>${res.omitidos.length}</b>`,
          res.conflictos.length ? `Conflictos: <b>${res.conflictos.join(', ')}</b>` : '',
        ].filter(Boolean).join('<br/>'),
        confirmButtonColor: '#422AFB',
      });
    } catch (e: any) {
      const noConfig = /no est[áa] configurado|not configured|422/i.test(String(e.message));
      Swal.fire({
        icon: noConfig ? 'info' : 'error',
        title: noConfig ? uiText("Almacenamiento remoto no configurado") : uiText("No se pudo sincronizar"),
        html: noConfig
          ? uiText("Configura el respaldo remoto en <b>⚙ → Almacenamiento remoto</b>.")
          : e.message,
      });
    }
  };

  // ── Acciones de fila ───────────────────────────────────────────────────────
  const toggle = async (c: CampoPaciente) => {
    if (c.activo) {
      const dependientes = campos.filter(d => (d.depende_de ?? []).includes(c.field_key) && d.activo);
      const aviso = dependientes.length
        ? ` Ojo: ${dependientes.map(d => d.label).join(', ')} depende de este campo y se ocultará.`
        : '';
      const r = await Swal.fire({
        title: uiText("¿Quitar \"{{0}}\" del formulario?", c.label),
        text: uiText("Los valores ya guardados se conservan; el campo deja de pedirse en registros nuevos.{{0}}", aviso),
        icon: 'warning', showCancelButton: true,
        confirmButtonText: uiText("Quitar"), cancelButtonText: uiText("Cancelar"), confirmButtonColor: '#E31A1A',
      });
      if (!r.isConfirmed) return;
    }
    try {
      await RegistroPacienteService.toggleCampo(c.field_key);
      await load();
    } catch (e: any) {
      Swal.fire({ icon: 'error', title: uiText("No se pudo cambiar"), text: uiText(e.message) });
    }
  };

  const borrar = async (c: CampoPaciente) => {
    const r = await Swal.fire({
      title: uiText("¿Borrar \"{{0}}\"?", c.label),
      text: uiText("Solo es posible si ningún paciente tiene valor guardado en este campo."),
      icon: 'warning', showCancelButton: true,
      confirmButtonText: uiText("Borrar"), cancelButtonText: uiText("Cancelar"), confirmButtonColor: '#E31A1A',
    });
    if (!r.isConfirmed) return;
    try {
      await RegistroPacienteService.deleteCampo(c.field_key);
      await load();
    } catch (e: any) {
      Swal.fire({
        icon: 'info', title: uiText("No se pudo borrar"),
        text: uiText("{{0}} — puedes desactivarlo (ojo 👁) para quitarlo del formulario sin perder datos.", e.message),
      });
    }
  };

  const mover = async (idx: number, delta: -1 | 1) => {
    const j = idx + delta;
    if (j < 0 || j >= campos.length) return;
    const nuevos = [...campos];
    [nuevos[idx], nuevos[j]] = [nuevos[j], nuevos[idx]];
    setCampos(nuevos); // optimista
    try {
      const r = await RegistroPacienteService.reorderCampos(nuevos.map(c => c.field_key));
      setCampos(r.campos);
    } catch (e: any) {
      Swal.fire({ icon: 'error', title: uiText("No se pudo reordenar"), text: uiText(e.message) });
      await load();
    }
  };

  // ── Render ─────────────────────────────────────────────────────────────────
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-gray-500 dark:text-gray-400">
          {uiText("Los campos")} <span className="font-semibold">{uiText("núcleo")}</span> {uiText("son los del formulario original: puedes quitarlos (ojo), reordenarlos o re-etiquetarlos, pero no borrarlos ni cambiar su tipo. Los campos nuevos guardan su valor en")} <code className="font-mono text-[10px]">campos_extra</code>.
        </p>
        <div className="flex items-center gap-2">
          <button onClick={sincronizarDesdeRemoto}
            title={uiText("Traer definiciones creadas en MRI-US / otro PC (last-write-wins)")}
            className="flex items-center gap-1 rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs text-gray-500 hover:text-brand-500 dark:border-navy-600">
            <MdCloudDownload className="h-3.5 w-3.5" /> {uiText("Sincronizar desde remoto")}
          </button>
          <button onClick={load}
            className="flex items-center gap-1 rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs text-gray-500 hover:text-brand-500 dark:border-navy-600">
            <MdRefresh className="h-3.5 w-3.5" /> {uiText("Recargar")}
          </button>
          <button onClick={abrirCrear}
            className="flex items-center gap-1.5 rounded-xl bg-brand-500 px-3 py-1.5 text-xs font-semibold text-white hover:bg-brand-600">
            <MdAdd className="h-4 w-4" /> {uiText("Nuevo campo")}
          </button>
        </div>
      </div>

      {/* ── Formulario alta/edición ─────────────────────────────────────── */}
      {form && (
        <div className="rounded-xl border border-brand-200 p-4 dark:border-brand-800/40">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-gray-700 dark:text-white">
              {editingKey ? uiText("Editar campo — {{0}}", editingKey) : uiText("Nuevo campo")}
              {editing?.es_nucleo && (
                <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-medium text-amber-700 dark:bg-amber-900/30">{uiText("núcleo")}</span>
              )}
            </h3>
            <button onClick={() => { setForm(null); setEditingKey(null); }}
              className="text-gray-400 hover:text-gray-600"><MdClose className="h-4 w-4" /></button>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="text-xs text-gray-600 dark:text-gray-300">
              {uiText("Etiqueta *")}
              <input value={form.label}
                onChange={e => setF({
                  label: e.target.value,
                  ...(!editingKey && !form.keyTouched ? { field_key: slugify(e.target.value) } : {}),
                })}
                className="mt-1 w-full rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs dark:border-navy-600 dark:bg-navy-800"
                placeholder={uiText("Densidad ósea (DMO)")} />
            </label>

            <label className="text-xs text-gray-600 dark:text-gray-300">
              {uiText("Clave (field_key)")} {editingKey ? uiText("— inmutable") : '*'}
              <input value={form.field_key} disabled={!!editingKey}
                onChange={e => setF({ field_key: slugify(e.target.value), keyTouched: true })}
                className="mt-1 w-full rounded-lg border border-gray-200 px-2.5 py-1.5 font-mono text-xs disabled:bg-gray-100 disabled:text-gray-400 dark:border-navy-600 dark:bg-navy-800 dark:disabled:bg-navy-900"
                placeholder="densidad_osea" />
            </label>

            <label className="text-xs text-gray-600 dark:text-gray-300">
              {uiText("Tipo de campo")} {editing?.es_nucleo && <span className="text-gray-400">{uiText("(núcleo: fijo)")}</span>}
              <select value={form.tipo_campo} disabled={!!editing?.es_nucleo}
                onChange={e => setF({ tipo_campo: e.target.value as TipoCampoPaciente })}
                className="mt-1 w-full rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs disabled:bg-gray-100 disabled:text-gray-400 dark:border-navy-600 dark:bg-navy-800 dark:disabled:bg-navy-900">
                {TIPOS.map(t => <option key={t.value} value={t.value}>{uiText(t.label)}</option>)}
              </select>
            </label>

            <label className="text-xs text-gray-600 dark:text-gray-300">
              {uiText("Sección")}
              <div className="mt-1 flex gap-2">
                <select value={form.seccion} onChange={e => setF({ seccion: e.target.value })}
                  className="w-full rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs dark:border-navy-600 dark:bg-navy-800">
                  {secciones.map(s => <option key={s} value={s}>{s}</option>)}
                  <option value={NUEVA_SECCION}>{uiText("+ Nueva sección…")}</option>
                </select>
                {form.seccion === NUEVA_SECCION && (
                  <input value={form.nuevaSeccion} onChange={e => setF({ nuevaSeccion: e.target.value })}
                    className="w-full rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs dark:border-navy-600 dark:bg-navy-800"
                    placeholder={uiText("nombre de la sección")} />
                )}
              </div>
            </label>

            {(form.tipo_campo === 'select' || form.tipo_campo === 'multiselect') && (
              <label className="text-xs text-gray-600 dark:text-gray-300 sm:col-span-2">
                {uiText("Opciones (una por línea, mínimo 2) *")}
                <textarea value={form.opcionesTexto} rows={3}
                  onChange={e => setF({ opcionesTexto: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs dark:border-navy-600 dark:bg-navy-800"
                  placeholder={uiText("Izquierda\nDerecha")} />
              </label>
            )}

            {form.tipo_campo === 'numero' && (
              <>
                <label className="text-xs text-gray-600 dark:text-gray-300">
                  {uiText("Unidad")}
                  <input value={form.unidad} onChange={e => setF({ unidad: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs dark:border-navy-600 dark:bg-navy-800"
                    placeholder="g/cm²" />
                </label>
                <div className="flex gap-2">
                  <label className="w-full text-xs text-gray-600 dark:text-gray-300">
                    {uiText("Mínimo")}
                    <input type="number" step="any" value={form.min} onChange={e => setF({ min: e.target.value })}
                      className="mt-1 w-full rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs dark:border-navy-600 dark:bg-navy-800" />
                  </label>
                  <label className="w-full text-xs text-gray-600 dark:text-gray-300">
                    {uiText("Máximo")}
                    <input type="number" step="any" value={form.max} onChange={e => setF({ max: e.target.value })}
                      className="mt-1 w-full rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs dark:border-navy-600 dark:bg-navy-800" />
                  </label>
                </div>
              </>
            )}

            <label className="text-xs text-gray-600 dark:text-gray-300 sm:col-span-2">
              {uiText("Descripción / ayuda")}
              <input value={form.descripcion} onChange={e => setF({ descripcion: e.target.value })}
                className="mt-1 w-full rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs dark:border-navy-600 dark:bg-navy-800"
                placeholder={uiText("Texto de ayuda bajo el campo (opcional)")} />
            </label>

            <label className="flex items-center gap-2 text-xs text-gray-600 dark:text-gray-300">
              <input type="checkbox" checked={form.requerido}
                onChange={e => setF({ requerido: e.target.checked })} className="accent-brand-500" />
              {uiText("Obligatorio en registros nuevos")}
            </label>
          </div>

          <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
            <PreviewWidget f={form} />
            <div className="flex items-end justify-end gap-2">
              <button onClick={() => { setForm(null); setEditingKey(null); }}
                className="rounded-xl border border-gray-200 px-4 py-2 text-xs text-gray-500 dark:border-navy-600">
                {uiText("Cancelar")}
              </button>
              <button onClick={guardar} disabled={saving}
                className="rounded-xl bg-brand-500 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-600 disabled:opacity-50">
                {saving ? uiText("Guardando…") : (editingKey ? uiText("Guardar cambios") : uiText("Crear campo"))}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── Tabla de definiciones ───────────────────────────────────────── */}
      {loading ? (
        <p className="py-6 text-center text-xs text-gray-400">{uiText("Cargando definiciones…")}</p>
      ) : error ? (
        <p className="py-6 text-center text-xs text-red-500">{uiText(error)}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-gray-200 text-[10px] uppercase tracking-wide text-gray-400 dark:border-navy-600">
                <th className="px-2 py-2">{uiText("Orden")}</th>
                <th className="px-2 py-2">{uiText("Campo")}</th>
                <th className="px-2 py-2">{uiText("Tipo")}</th>
                <th className="px-2 py-2">{uiText("Sección")}</th>
                <th className="px-2 py-2">{uiText("Detalle")}</th>
                <th className="px-2 py-2">Oblig.</th>
                <th className="px-2 py-2">{uiText("Acciones")}</th>
              </tr>
            </thead>
            <tbody>
              {campos.map((c, i) => {
                const esSistema = c.field_key === 'codigo_estudio';
                return (
                  <tr key={c.field_key}
                    className={`border-b border-gray-100 dark:border-navy-700 ${!c.activo ? 'opacity-45' : ''}`}>
                    <td className="px-2 py-1.5">
                      <div className="flex items-center gap-0.5">
                        <button onClick={() => mover(i, -1)} disabled={i === 0}
                          className="text-gray-300 hover:text-brand-500 disabled:opacity-30">
                          <MdArrowUpward className="h-3.5 w-3.5" />
                        </button>
                        <button onClick={() => mover(i, 1)} disabled={i === campos.length - 1}
                          className="text-gray-300 hover:text-brand-500 disabled:opacity-30">
                          <MdArrowDownward className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </td>
                    <td className="px-2 py-1.5">
                      <span className="font-medium text-gray-700 dark:text-white">{c.label}</span>
                      {c.unidad && <span className="ml-1 text-gray-400">({c.unidad})</span>}
                      {c.es_nucleo && (
                        <span className="ml-1.5 rounded-full bg-amber-100 px-1.5 py-0.5 text-[9px] font-medium text-amber-700 dark:bg-amber-900/30">{uiText("núcleo")}</span>
                      )}
                      {esSistema && (
                        <span className="ml-1 rounded-full bg-gray-100 px-1.5 py-0.5 text-[9px] font-medium text-gray-500 dark:bg-navy-700">{uiText("sistema")}</span>
                      )}
                      <p className="font-mono text-[10px] text-gray-400">{c.field_key}</p>
                    </td>
                    <td className="px-2 py-1.5 text-gray-500">{TIPOS.find(t => t.value === c.tipo_campo)?.label ?? c.tipo_campo}</td>
                    <td className="px-2 py-1.5 text-gray-500">{c.seccion}</td>
                    <td className="px-2 py-1.5 text-gray-400">
                      {c.tipo_campo === 'numero' && (c.min != null || c.max != null) && (
                        <span>{c.min ?? '—'} … {c.max ?? '—'}</span>
                      )}
                      {(c.opciones?.length ?? 0) > 0 && (
                        <span title={c.opciones!.join(', ')}>{c.opciones!.length} {uiText("opciones")}</span>
                      )}
                      {(c.depende_de?.length ?? 0) > 0 && (
                        <span className="flex items-center gap-0.5 text-[10px]">
                          <MdInfoOutline className="h-3 w-3" /> {uiText("depende de")} {c.depende_de!.join(', ')}
                        </span>
                      )}
                    </td>
                    <td className="px-2 py-1.5">{c.requerido ? uiText("Sí") : '—'}</td>
                    <td className="px-2 py-1.5">
                      {esSistema ? (
                        <MdLock className="h-3.5 w-3.5 text-gray-300" title={uiText("Campo de sistema")} />
                      ) : (
                        <div className="flex items-center gap-1.5">
                          <button onClick={() => toggle(c)} title={c.activo ? uiText("Quitar del formulario") : uiText("Reactivar")}
                            className="text-gray-400 hover:text-brand-500">
                            {c.activo ? <MdVisibility className="h-4 w-4" /> : <MdVisibilityOff className="h-4 w-4" />}
                          </button>
                          <button onClick={() => abrirEditar(c)} title={uiText("Editar")}
                            className="text-gray-400 hover:text-brand-500">
                            <MdEdit className="h-4 w-4" />
                          </button>
                          {!c.es_nucleo && (
                            <button onClick={() => borrar(c)} title={uiText("Borrar (solo sin datos)")}
                              className="text-gray-400 hover:text-red-500">
                              <MdDelete className="h-4 w-4" />
                            </button>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
