'use client';

import { useUiText } from 'components/Language';
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  MdPersonAdd, MdCheckCircle, MdError, MdRefresh,
  MdDownload, MdTableChart, MdEdit, MdAdd, MdDelete,
  MdVisibility, MdClose, MdAttachFile, MdCloudUpload, MdCloudDownload, MdStorage, MdCloudQueue,
  MdTune,
} from 'react-icons/md';
import Swal from 'sweetalert2';
import Card from 'components/card';

import PatientForm from 'components/admin/registro-paciente/PatientForm';
import FolderScanner, { ScanResultTable } from 'components/admin/registro-paciente/FolderScanner';
import TeInputModal from 'components/admin/registro-paciente/TeInputModal';
import UploadProgress from 'components/admin/registro-paciente/UploadProgress';
import OrganizerPreview from 'components/admin/registro-paciente/OrganizerPreview';
import PatientFilesPanel from 'components/admin/registro-paciente/PatientFilesPanel';
import CamposEstudioPanel from 'components/admin/registro-paciente/CamposEstudioPanel';
import RegistroPacienteGuide from 'components/admin/registro-paciente/RegistroPacienteGuide';
import {
  PacientesFilterBar, PacientesPaginator, filtrarPacientes, hayFiltrosActivos,
} from 'components/admin/registro-paciente/PacientesFilterBar';

import { RegistroPacienteService } from 'services/registro-paciente.service';
import { RemoteSyncService } from 'services/remote-sync.service';
import type {
  FinalizeResult, PacienteCreate, PacienteResponse, PacienteUpdate, PacientesFiltros,
  ScanResult, TeAsignacion,
} from 'types/patient';
import { PACIENTES_FILTROS_VACIOS } from 'types/patient';

// ── Stepper ───────────────────────────────────────────────────────────────────

const STEPS = ['Datos paciente', 'Seleccionar archivos', 'Confirmar', 'Cargando', 'Completado'] as const;

function Stepper({ current }: { current: number }) {
  const uiText = useUiText();
  return (
    <ol className="flex flex-wrap items-center gap-0 text-xs mb-5">
      {STEPS.map((label, i) => (
        <li key={i} className="flex items-center">
          <span className={[
            'flex h-7 w-7 items-center justify-center rounded-full font-bold text-xs transition-colors',
            i < current ? 'bg-brand-500 text-white'
              : i === current ? 'bg-brand-100 text-brand-600 ring-2 ring-brand-400 dark:bg-brand-900/40'
                : 'bg-gray-100 text-gray-400 dark:bg-navy-700',
          ].join(' ')}>
            {i < current ? '✓' : i + 1}
          </span>
          <span className={`hidden sm:block mx-1.5 text-xs ${i === current ? 'font-semibold text-gray-700 dark:text-white' : 'text-gray-400'}`}>
            {uiText(label)}
          </span>
          {i < STEPS.length - 1 && (
            <span className={`mx-1 ${i < current ? 'text-brand-300' : 'text-gray-200 dark:text-navy-600'}`}>›</span>
          )}
        </li>
      ))}
    </ol>
  );
}

// ── Tabla de pacientes registrados ────────────────────────────────────────────

function PacientesTable({
  pacientes,
  loading,
  onSelect,
  onEdit,
  onDelete,
  onFiles,
  onRefresh,
  onExport,
  onMigrate,
  onMigrateToLocal,
  origin,
  onChangeOrigin,
  total,
  filtrosActivos = false,
}: {
  pacientes: PacienteResponse[];
  loading: boolean;
  onSelect: (p: PacienteResponse) => void;
  onEdit: (p: PacienteResponse) => void;
  onDelete: (p: PacienteResponse) => void;
  onFiles: (p: PacienteResponse) => void;
  onRefresh: () => void;
  onExport: () => void;
  onMigrate?: (p: PacienteResponse) => void;
  onMigrateToLocal?: (p: PacienteResponse) => void;
  origin: 'local' | 'remoto';
  onChangeOrigin: (o: 'local' | 'remoto') => void;
  /** Total de la consulta filtrada (paginación); si falta, cae al length. */
  total?: number;
  filtrosActivos?: boolean;
}) {
  const uiText = useUiText();
  const [detailPaciente, setDetailPaciente] = useState<PacienteResponse | null>(null);
  const isRemote = origin === 'remoto';
  const totalEfectivo = total ?? pacientes.length;

  const cols = [
    'Codigo estudio', 'Sitio', 'Sexo', 'Edad', 'IMC', 'Deporte',
    'Cond. riesgo', 'Farmaco', 'PI (US)', 'PI (MRI)', 'Ct.Th (US)', 'Ct.Th (MRI)',
    'T2 Corto*', '% corto', '% largo', 'T2 Largo*', 'Fecha adq.', 'Acciones',
  ];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <MdTableChart className="h-4 w-4 shrink-0 text-brand-500" />
          <span className="text-sm font-semibold text-gray-700 dark:text-white">
            {uiText("Pacientes registrados")}
            {totalEfectivo > 0 && (
              <span className="ml-2 rounded-full bg-brand-100 px-2 py-0.5 text-xs font-medium text-brand-600 dark:bg-brand-900/30">
                {totalEfectivo}
              </span>
            )}
          </span>
          {/* Toggle de origen: Local (Mongo) vs Remoto (Neon) */}
          <div className="inline-flex rounded-lg border border-gray-200 p-0.5 dark:border-navy-600">
            <button
              onClick={() => onChangeOrigin('local')}
              className={`flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                origin === 'local'
                  ? 'bg-brand-500 text-white'
                  : 'text-gray-500 hover:bg-gray-100 dark:text-gray-400 dark:hover:bg-navy-700'
              }`}
            >
              <MdStorage className="h-3.5 w-3.5" /> Local
            </button>
            <button
              onClick={() => onChangeOrigin('remoto')}
              className={`flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                origin === 'remoto'
                  ? 'bg-brand-500 text-white'
                  : 'text-gray-500 hover:bg-gray-100 dark:text-gray-400 dark:hover:bg-navy-700'
              }`}
            >
              <MdCloudQueue className="h-3.5 w-3.5" /> {uiText("Remoto")}
            </button>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={onExport}
            disabled={pacientes.length === 0}
            className="flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-gray-200 px-3 py-1.5 text-xs font-medium text-gray-600 hover:bg-gray-50 disabled:opacity-40 dark:border-navy-600 dark:text-gray-300 dark:hover:bg-navy-700"
          >
            <MdDownload className="h-3.5 w-3.5 shrink-0" /> {uiText("Exportar Excel")}
          </button>
          <button
            onClick={onRefresh}
            disabled={loading}
            className="flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-gray-200 px-3 py-1.5 text-xs font-medium text-gray-600 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-300 dark:hover:bg-navy-700"
          >
            <MdRefresh className={`h-3.5 w-3.5 shrink-0 ${loading ? 'animate-spin' : ''}`} />
            {loading ? uiText("Cargando…") : uiText("Actualizar")}
          </button>
        </div>
      </div>

      {pacientes.length === 0 && !loading ? (
        <div className="rounded-xl border border-dashed border-gray-200 p-8 text-center text-sm text-gray-400 dark:border-navy-600">
          {filtrosActivos
            ? uiText("No hay pacientes que coincidan con los filtros.")
            : origin === 'remoto'
              ? uiText("No hay pacientes en el respaldo remoto (Neon).")
              : uiText("No hay pacientes registrados aún.")}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-gray-100 dark:border-navy-700">
          <table className="min-w-full text-xs">
            <thead className="bg-gray-50 dark:bg-navy-800">
              <tr>
                {cols.map(c => (
                  <th key={c} className="px-3 py-2 text-left font-semibold text-gray-500 dark:text-gray-400 whitespace-nowrap">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100 dark:divide-navy-700">
              {pacientes.map(p => (
                <tr key={p.object_id} className="bg-white hover:bg-brand-50 dark:bg-navy-900 dark:hover:bg-navy-800 transition-colors">
                  <td className="px-3 py-2 font-mono text-gray-600 dark:text-gray-300">
                    {p.codigo_estudio.slice(0, 8)}…
                    {Object.keys(p.campos_extra ?? {}).length > 0 && (
                      <span className="ml-1.5 rounded-full bg-brand-100 px-1.5 py-0.5 font-sans text-[9px] font-medium text-brand-600 dark:bg-brand-900/30"
                        title={Object.keys(p.campos_extra!).join(', ')}>
                        +{Object.keys(p.campos_extra!).length} var
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200 whitespace-nowrap">{p.sitio_anatomico}</td>
                  <td className="px-3 py-2">
                    <span className={`rounded-full px-2 py-0.5 font-semibold ${p.sexo === 'M' ? 'bg-blue-100 text-blue-700' : 'bg-pink-100 text-pink-700'}`}>
                      {p.sexo}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200">{p.edad}</td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200">{p.imc != null ? Number(p.imc).toFixed(2) : '—'}</td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200 whitespace-nowrap">{p.nivel_deporte}</td>
                  <td className="px-3 py-2 text-gray-500 dark:text-gray-400 max-w-[120px] truncate" title={p.condicion_riesgo.join(', ')}>
                    {p.condicion_riesgo.join(', ')}
                  </td>
                  <td className="px-3 py-2">
                    <span className={`rounded-full px-2 py-0.5 ${p.toma_farmaco ? 'bg-yellow-100 text-yellow-700' : 'bg-gray-100 text-gray-500'}`}>
                      {p.toma_farmaco ? uiText("Sí") : 'No'}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200 whitespace-nowrap">{p.pi_us ?? '—'}</td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200 whitespace-nowrap">{p.pi_mri ?? '—'}</td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200 whitespace-nowrap">{p.ct_th_us ?? '—'}</td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200 whitespace-nowrap">{p.ct_th_mri ?? '—'}</td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200 whitespace-nowrap">{p.t2_corto ?? '—'}</td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200 whitespace-nowrap">{p.pct_senal_corto != null ? `${p.pct_senal_corto}%` : '—'}</td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200 whitespace-nowrap">{p.pct_senal_largo != null ? `${p.pct_senal_largo}%` : '—'}</td>
                  <td className="px-3 py-2 text-gray-700 dark:text-gray-200 whitespace-nowrap">{p.t2_largo ?? '—'}</td>
                  <td className="px-3 py-2 text-gray-500 dark:text-gray-400 whitespace-nowrap">{p.fecha_adquisicion}</td>
                  <td className="px-3 py-2">
                    <div className="flex items-center gap-1">
                      <button
                        onClick={() => setDetailPaciente(p)}
                        title={uiText("Ver detalle")}
                        className="flex items-center justify-center rounded-lg border border-gray-200 p-1.5 text-gray-500 hover:bg-gray-100 dark:border-navy-600 dark:text-gray-400 dark:hover:bg-navy-700 transition-colors"
                      >
                        <MdVisibility className="h-3.5 w-3.5" />
                      </button>
                      {/* CRUD disponible en AMBOS orígenes (local y remoto) */}
                      <button
                        onClick={() => onEdit(p)}
                        title={uiText("Editar paciente")}
                        className="flex items-center justify-center rounded-lg border border-brand-200 p-1.5 text-brand-500 hover:bg-brand-50 dark:border-brand-800 dark:hover:bg-brand-900/20 transition-colors"
                      >
                        <MdEdit className="h-3.5 w-3.5" />
                      </button>
                      <button
                        onClick={() => onFiles(p)}
                        title={uiText("Archivos adjuntos (MRI/US)")}
                        className="flex items-center justify-center rounded-lg border border-amber-200 p-1.5 text-amber-600 hover:bg-amber-50 dark:border-amber-800 dark:hover:bg-amber-900/20 transition-colors"
                      >
                        <MdAttachFile className="h-3.5 w-3.5" />
                      </button>
                      <button
                        onClick={() => onDelete(p)}
                        title={uiText("Eliminar paciente")}
                        className="flex items-center justify-center rounded-lg border border-red-200 p-1.5 text-red-500 hover:bg-red-50 dark:border-red-800 dark:hover:bg-red-900/20 transition-colors"
                      >
                        <MdDelete className="h-3.5 w-3.5" />
                      </button>
                      {isRemote ? (
                        // En remoto: migrar a LOCAL (inverso). No hay "Cargar" (pipeline local).
                        onMigrateToLocal && (
                          <button
                            onClick={() => onMigrateToLocal(p)}
                            title={uiText("Migrar a local (Mongo)")}
                            className="flex items-center justify-center rounded-lg border border-sky-200 p-1.5 text-sky-600 hover:bg-sky-50 dark:border-sky-800 dark:hover:bg-sky-900/20 transition-colors"
                          >
                            <MdCloudDownload className="h-3.5 w-3.5" />
                          </button>
                        )
                      ) : (
                        <>
                          {onMigrate && (
                            <button
                              onClick={() => onMigrate(p)}
                              title={uiText("Migrar a remoto (Neon)")}
                              className="flex items-center justify-center rounded-lg border border-emerald-200 p-1.5 text-emerald-600 hover:bg-emerald-50 dark:border-emerald-800 dark:hover:bg-emerald-900/20 transition-colors"
                            >
                              <MdCloudUpload className="h-3.5 w-3.5" />
                            </button>
                          )}
                          <button
                            onClick={() => onSelect(p)}
                            title={uiText("Cargar datos MRI")}
                            className="flex items-center gap-1 rounded-lg bg-brand-500 px-2.5 py-1 text-xs font-semibold text-white hover:bg-brand-600 transition-colors whitespace-nowrap"
                          >
                            {uiText("Cargar")}
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Modal detalle paciente */}
      {detailPaciente && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={() => setDetailPaciente(null)}>
          <div className="relative max-h-[90vh] w-full max-w-6xl overflow-y-auto rounded-2xl bg-white p-6 shadow-xl dark:bg-navy-800" onClick={e => e.stopPropagation()}>
            <button onClick={() => setDetailPaciente(null)} className="absolute right-4 top-4 text-gray-400 hover:text-gray-600">
              <MdClose className="h-5 w-5" />
            </button>
            <h3 className="mb-4 text-sm font-bold text-gray-700 dark:text-white">{uiText("Detalle del paciente")}</h3>
            <dl className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-x-4 gap-y-2 text-xs mb-6">
              {([
                ['Codigo estudio', detailPaciente.codigo_estudio],
                ['Sitio anatomico', detailPaciente.sitio_anatomico],
                ['Sexo', detailPaciente.sexo === 'M' ? 'Masculino' : 'Femenino'],
                ['Edad', `${detailPaciente.edad} años`],
                ['Peso', `${detailPaciente.peso_kg} kg`],
                ['Talla', `${detailPaciente.talla_cm} cm`],
                ['IMC', detailPaciente.imc != null ? `${Number(detailPaciente.imc).toFixed(2)} kg/m²` : '—'],
                ['Nivel deporte', detailPaciente.nivel_deporte],
                ['Dias ejercicio/sem', String(detailPaciente.dias_ejercicio_semana)],
                ['Horas ejercicio/dia', String(detailPaciente.horas_ejercicio_dia)],
                ['Condicion riesgo', detailPaciente.condicion_riesgo.join(', ')],
                ['Toma farmaco', detailPaciente.toma_farmaco ? 'Sí' : 'No'],
                ['Fecha adquisicion', detailPaciente.fecha_adquisicion],
                ['FRAX score', detailPaciente.frax_score != null ? `${detailPaciente.frax_score}%` : '—'],
                ['PI (US)', detailPaciente.pi_us != null ? String(detailPaciente.pi_us) : '—'],
                ['PI (MRI)', detailPaciente.pi_mri != null ? String(detailPaciente.pi_mri) : '—'],
                ['Ct.Th (US) mm', detailPaciente.ct_th_us != null ? String(detailPaciente.ct_th_us) : '—'],
                ['Ct.Th (MRI) mm', detailPaciente.ct_th_mri != null ? String(detailPaciente.ct_th_mri) : '—'],
                ['T2 Corto* ms', detailPaciente.t2_corto != null ? String(detailPaciente.t2_corto) : '—'],
                ['% señal corto', detailPaciente.pct_senal_corto != null ? `${detailPaciente.pct_senal_corto}%` : '—'],
                ['% señal largo', detailPaciente.pct_senal_largo != null ? `${detailPaciente.pct_senal_largo}%` : '—'],
                ['T2 Largo* ms', detailPaciente.t2_largo != null ? String(detailPaciente.t2_largo) : '—'],
                ['Enlace', detailPaciente.enlace || '—'],
                ['Notas', detailPaciente.notas || '—'],
                ['Fecha registro', detailPaciente.created_at || '—'],
                // Variables de estudio dinámicas (campos_extra)
                ...Object.entries(detailPaciente.campos_extra ?? {}).map(([k, v]) => [
                  `⚙ ${k.replace(/_/g, ' ')}`,
                  Array.isArray(v) ? v.join(', ')
                    : typeof v === 'boolean' ? (v ? 'Sí' : 'No')
                    : String(v ?? '—'),
                ] as [string, string]),
              ] as [string, string][]).map(([label, value]) => (
                <div key={label} className={label === 'Notas' || label === 'Codigo estudio' ? 'col-span-2' : ''}>
                  <dt className="font-semibold text-gray-500 dark:text-gray-400">{uiText(label)}</dt>
                  <dd className="text-gray-700 dark:text-gray-200 break-all">{value}</dd>
                </div>
              ))}
            </dl>

            {/* Archivos adjuntos (MRI / US × 5 categorías) */}
            <div className="border-t border-gray-200 dark:border-navy-700 pt-4">
              <PatientFilesPanel paciente={detailPaciente} origen={origin} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ── Pagina principal ──────────────────────────────────────────────────────────

export default function RegistroPacientePage() {
  const uiText = useUiText();
  // ── Estado de tabla ──────────────────────────────────────────────────────
  const [pacientes, setPacientes] = useState<PacienteResponse[]>([]);
  const [tableLoading, setTableLoading] = useState(false);
  const [showForm, setShowForm] = useState(false);

  // ── Filtros + paginación (local: server-side en Parse; remoto: client-side) ─
  const [filtros, setFiltros] = useState<PacientesFiltros>(PACIENTES_FILTROS_VACIOS);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [total, setTotal] = useState(0);

  // ── Estado de edicion ──────────────────────────────────────────────────
  const [editingPaciente, setEditingPaciente] = useState<PacienteResponse | null>(null);
  const [editingOrigin, setEditingOrigin] = useState<'local' | 'remoto'>('local');
  const [editLoading, setEditLoading] = useState(false);

  // ── Estado de archivos adjuntos ──────────────────────────────────────────
  const [filesPaciente, setFilesPaciente] = useState<PacienteResponse | null>(null);
  const [showCampos, setShowCampos] = useState(false);

  // ── Estado del wizard ────────────────────────────────────────────────────
  const [step, setStep] = useState(0);
  const [paciente, setPaciente] = useState<PacienteResponse | null>(null);
  const [pacienteLoading, setPacienteLoading] = useState(false);
  const [pacienteError, setPacienteError] = useState<string | null>(null);

  const [scanResult, setScanResult] = useState<ScanResult | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [showTeModal, setShowTeModal] = useState(false);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessionLoading, setSessionLoading] = useState(false);
  const [sessionError, setSessionError] = useState<string | null>(null);

  const [uploadError, setUploadError] = useState<string | null>(null);
  const [finalResult, setFinalResult] = useState<FinalizeResult | null>(null);
  const [estudiosError, setEstudiosError] = useState<string | null>(null);

  // ── Cargar tabla (con filtros y página) ──────────────────────────────────

  const loadPacientes = useCallback(async () => {
    setTableLoading(true);
    try {
      const data = await RegistroPacienteService.listPacientes(
        pageSize, (page - 1) * pageSize, filtros,
      );
      setPacientes(data.pacientes);
      setTotal(data.total);
      // Si la página quedó fuera de rango (p.ej. tras eliminar el último
      // elemento de la última página), volver a la última válida.
      const maxPage = Math.max(1, Math.ceil(data.total / pageSize));
      if (page > maxPage) setPage(maxPage);
    } catch { /* silencioso */ }
    finally { setTableLoading(false); }
  }, [filtros, page, pageSize]);

  useEffect(() => { loadPacientes(); }, [loadPacientes]);

  /** Cambiar filtros siempre devuelve a la página 1. */
  function applyFiltros(f: PacientesFiltros) {
    setFiltros(f);
    setPage(1);
  }

  // ── Origen del listado: local (Mongo) vs remoto (Neon) ──────────────────

  const [viewOrigin, setViewOrigin] = useState<'local' | 'remoto'>('local');
  const [remotos, setRemotos] = useState<PacienteResponse[]>([]);
  const [remotosLoading, setRemotosLoading] = useState(false);

  // Remoto: la lista llega completa → filtrar y paginar client-side con la
  // MISMA semántica que aplica el backend en local (ver filtrarPacientes).
  const remotosFiltrados = useMemo(() => filtrarPacientes(remotos, filtros), [remotos, filtros]);
  const remotosTotal = remotosFiltrados.length;
  // Clamp: al eliminar en remoto el estado page puede quedar fuera de rango.
  const remotosPaginaEfectiva = Math.min(page, Math.max(1, Math.ceil(remotosTotal / pageSize)));
  const remotosPagina = useMemo(
    () => remotosFiltrados.slice((remotosPaginaEfectiva - 1) * pageSize, remotosPaginaEfectiva * pageSize),
    [remotosFiltrados, remotosPaginaEfectiva, pageSize],
  );

  // Neon row → forma PacienteResponse para reusar la tabla.
  const remoteToPaciente = (r: Record<string, any>): PacienteResponse => ({
    object_id: r._id ?? r.codigo_estudio,
    codigo_estudio: r.codigo_estudio,
    sitio_anatomico: r.sitio_anatomico,
    sexo: r.sexo,
    edad: r.edad,
    peso_kg: r.peso_kg,
    talla_cm: r.talla_cm,
    imc: r.imc,
    nivel_deporte: r.nivel_deporte,
    dias_ejercicio_semana: r.dias_ejercicio_semana,
    horas_ejercicio_dia: r.horas_ejercicio_dia,
    condicion_riesgo: r.condicion_riesgo ?? [],
    toma_farmaco: r.toma_farmaco,
    fecha_adquisicion: r.fecha_adquisicion,
    frax_score: r.frax_score,
    notas: r.notas,
    enlace: r.enlace,
    pi_us: r.pi_us,
    pi_mri: r.pi_mri,
    ct_th_us: r.ct_th_us,
    ct_th_mri: r.ct_th_mri,
    t2_corto: r.t2_corto,
    pct_senal_corto: r.pct_senal_corto,
    pct_senal_largo: r.pct_senal_largo,
    t2_largo: r.t2_largo,
    campos_extra: r.campos_extra ?? {},
  } as PacienteResponse);

  function remoteAlert(e: any, titleOk: string) {
    const msg = String(e?.message ?? e);
    const noConfig = /no est[áa] configurado|not configured|422/i.test(msg);
    Swal.fire({
      icon: noConfig ? 'info' : 'warning',
      title: noConfig ? uiText("Almacenamiento remoto no configurado") : titleOk,
      html: noConfig
        ? uiText("Configura el respaldo remoto en <b>⚙ → Almacenamiento remoto</b> para usar la nube.")
        : uiText("Detalle: {{0}}", msg),
      confirmButtonColor: '#422AFB',
    });
  }

  const loadRemotos = useCallback(async () => {
    setRemotosLoading(true);
    try {
      const data = await RemoteSyncService.listPacientes();
      setRemotos((data.pacientes ?? []).map(remoteToPaciente));
    } catch (e: any) {
      setRemotos([]);
      remoteAlert(e, 'No se pudo cargar el respaldo remoto');
    } finally {
      setRemotosLoading(false);
    }
  }, []);

  function handleChangeOrigin(o: 'local' | 'remoto') {
    setViewOrigin(o);
    setPage(1); // los dos orígenes pagan distinto: volver a la primera página
    if (o === 'remoto') loadRemotos();
  }

  async function handleMigrate(p: PacienteResponse) {
    const r = await Swal.fire({
      icon: 'question',
      title: uiText("Migrar a remoto"),
      html: uiText("¿Respaldar el paciente <b>{{0}}…</b> en Neon (nube)?", p.codigo_estudio.slice(0, 8))
        + (Object.keys(p.campos_extra ?? {}).length
          ? uiText("<br/><small class=\"text-gray-500\">Incluye {{0}} variable(s) de estudio: {{1}}</small>", Object.keys(p.campos_extra!).length, Object.keys(p.campos_extra!).join(', '))
          : ''),
      showCancelButton: true,
      confirmButtonText: uiText("Sí, migrar"),
      cancelButtonText: uiText("Cancelar"),
      confirmButtonColor: '#422AFB',
      cancelButtonColor: '#6B7280',
    });
    if (!r.isConfirmed) return;
    try {
      const res = await RemoteSyncService.upsertPaciente(p);
      Swal.fire({
        icon: 'success',
        title: uiText("Migrado a remoto"),
        html: uiText("Neon: <b>{{0}}</b>", res.action ?? 'ok'),
        confirmButtonColor: '#422AFB',
      });
    } catch (e: any) {
      remoteAlert(e, 'No se pudo migrar a remoto');
    }
  }

  // ── Seleccionar paciente existente para cargar ────────────────────────────

  function handleSelectPaciente(p: PacienteResponse) {
    setPaciente(p);
    setStep(1);
    setShowForm(false);
    setScanResult(null);
    setFiles([]);
    setFinalResult(null);
    setSessionId(null);
    setEstudiosError(null);
    setUploadError(null);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  // ── Editar paciente existente ────────────────────────────────────────────

  async function handleEditSubmit(data: PacienteCreate) {
    if (!editingPaciente) return;
    setEditLoading(true);
    try {
      if (editingOrigin === 'remoto') {
        // Editar en remoto = upsert por codigo en Neon (recalcula IMC).
        // Precisión completa (runbook §1.2-bis): sin toFixed al guardar
        const imc =
          data.peso_kg && data.talla_cm
            ? data.peso_kg / Math.pow(data.talla_cm / 100, 2)
            : editingPaciente.imc;
        const merged = { ...editingPaciente, ...data, imc } as PacienteResponse;
        await RemoteSyncService.upsertPaciente(merged);
        setRemotos(prev => prev.map(p => p.codigo_estudio === editingPaciente.codigo_estudio ? merged : p));
        setEditingPaciente(null);
        Swal.fire({ icon: 'success', title: uiText("Paciente remoto actualizado"), text: uiText("Los datos se guardaron en Neon."), confirmButtonColor: '#422AFB' });
      } else {
        const updated = await RegistroPacienteService.updatePaciente(editingPaciente.object_id, data);
        setPacientes(prev => prev.map(p => p.object_id === updated.object_id ? updated : p));
        setEditingPaciente(null);
        Swal.fire({ icon: 'success', title: uiText("Paciente actualizado"), text: uiText("Los datos se guardaron correctamente."), confirmButtonColor: '#422AFB' });
      }
    } catch (e: any) {
      Swal.fire({ icon: 'error', title: uiText("Error al actualizar"), text: uiText(e.message), confirmButtonColor: '#422AFB' });
    } finally {
      setEditLoading(false);
    }
  }

  // ── Eliminar paciente ──────────────────────────────────────────────────

  async function handleDeletePaciente(p: PacienteResponse) {
    const result = await Swal.fire({
      icon: 'warning',
      title: uiText("Eliminar paciente"),
      html: uiText("¿Está seguro de eliminar el paciente con código <b>{{0}}…</b>?<br/><small class=\"text-gray-500\">Esta acción no se puede deshacer.</small>", p.codigo_estudio.slice(0, 8)),
      showCancelButton: true,
      confirmButtonText: uiText("Sí, eliminar"),
      cancelButtonText: uiText("Cancelar"),
      confirmButtonColor: '#EF4444',
      cancelButtonColor: '#6B7280',
    });
    if (!result.isConfirmed) return;
    try {
      if (viewOrigin === 'remoto') {
        await RemoteSyncService.deletePaciente(p.codigo_estudio);
        setRemotos(prev => prev.filter(x => x.codigo_estudio !== p.codigo_estudio));
      } else {
        await RegistroPacienteService.deletePaciente(p.object_id);
        // Recargar (no filtrar el estado): actualiza total y clampea la
        // página si se eliminó el último elemento de la última.
        loadPacientes();
        if (paciente?.object_id === p.object_id) resetWizard();
      }
      Swal.fire({ icon: 'success', title: uiText("Eliminado"), text: uiText("El paciente fue eliminado correctamente."), confirmButtonColor: '#422AFB' });
    } catch (e: any) {
      Swal.fire({ icon: 'error', title: uiText("Error al eliminar"), text: uiText(e.message), confirmButtonColor: '#422AFB' });
    }
  }

  // ── Migrar un paciente REMOTO a LOCAL (inverso de "Migrar a remoto") ──────
  async function handleMigrateToLocal(p: PacienteResponse) {
    // Campos que vienen del remoto (sin codigo_estudio: es la clave, no se cambia).
    const fields = {
      sitio_anatomico: p.sitio_anatomico, sexo: p.sexo, edad: p.edad,
      peso_kg: p.peso_kg, talla_cm: p.talla_cm, nivel_deporte: p.nivel_deporte,
      dias_ejercicio_semana: p.dias_ejercicio_semana, horas_ejercicio_dia: p.horas_ejercicio_dia,
      condicion_riesgo: p.condicion_riesgo, toma_farmaco: p.toma_farmaco,
      fecha_adquisicion: p.fecha_adquisicion, frax_score: p.frax_score, notas: p.notas,
      enlace: p.enlace,
      pi_us: p.pi_us, pi_mri: p.pi_mri, ct_th_us: p.ct_th_us, ct_th_mri: p.ct_th_mri,
      t2_corto: p.t2_corto, pct_senal_corto: p.pct_senal_corto,
      pct_senal_largo: p.pct_senal_largo, t2_largo: p.t2_largo,
      campos_extra: p.campos_extra ?? {},
    };

    // Si ya existe en local, NO se salta: se actualiza el registro local con los
    // datos del remoto (así se sincronizan campos como `enlace` o el análisis MRI
    // que el remoto ya tiene completados y el local aún no).
    //
    // La existencia NO se busca en `pacientes` (la tabla está paginada y
    // filtrada: un falso negativo duplicaría el registro) — se pregunta al
    // backend por coincidencia exacta de código.
    let existente: PacienteResponse | null;
    try {
      existente = await RegistroPacienteService.buscarPorCodigo(p.codigo_estudio);
    } catch (e: any) {
      Swal.fire({
        icon: 'error',
        title: uiText("No se pudo verificar el registro local"),
        text: uiText(e?.message) ?? String(e),
        confirmButtonColor: '#422AFB',
      });
      return;
    }
    if (existente) {
      const r = await Swal.fire({
        icon: 'question',
        title: uiText("Ya existe en local"),
        html: uiText("El paciente <b>{{0}}…</b> ya está en local. ¿Actualizar el registro local con los datos del remoto (incluido <b>enlace</b>)?", p.codigo_estudio.slice(0, 8)),
        showCancelButton: true, confirmButtonText: uiText("Sí, actualizar"), cancelButtonText: uiText("Cancelar"),
        confirmButtonColor: '#422AFB', cancelButtonColor: '#6B7280',
      });
      if (!r.isConfirmed) return;
      try {
        const updated = await RegistroPacienteService.updatePaciente(existente.object_id, fields as PacienteUpdate);
        setPacientes(prev => prev.map(x => x.object_id === updated.object_id ? updated : x));
        Swal.fire({ icon: 'success', title: uiText("Local actualizado"), text: uiText("Los datos del remoto se sincronizaron en el registro local."), confirmButtonColor: '#422AFB' });
      } catch (e: any) {
        Swal.fire({ icon: 'error', title: uiText("No se pudo actualizar el local"), text: uiText(e?.message) ?? String(e), confirmButtonColor: '#422AFB' });
      }
      return;
    }

    const r = await Swal.fire({
      icon: 'question',
      title: uiText("Migrar a local"),
      html: uiText("¿Traer el paciente <b>{{0}}…</b> a la base local (Mongo)? Se conserva el mismo código.", p.codigo_estudio.slice(0, 8)),
      showCancelButton: true, confirmButtonText: uiText("Sí, migrar"), cancelButtonText: uiText("Cancelar"),
      confirmButtonColor: '#422AFB', cancelButtonColor: '#6B7280',
    });
    if (!r.isConfirmed) return;
    try {
      const data: PacienteCreate = { codigo_estudio: p.codigo_estudio, ...fields };
      const local = await RegistroPacienteService.createPaciente(data);
      // Copiar los adjuntos por URL (los binarios quedan en remoto; se avisa).
      let urls = 0, binarios = 0;
      try {
        const ra = await RemoteSyncService.listArchivos(p.codigo_estudio);
        for (const a of ra.archivos) {
          if (a.tipo === 'url' && a.external_url) {
            await RegistroPacienteService.addPatientFileUrl(local.object_id, a.grupo as any, a.categoria as any, a.external_url, a.nombre_original);
            urls++;
          } else binarios++;
        }
      } catch { /* sin adjuntos remotos o no disponible */ }
      await loadPacientes();
      Swal.fire({
        icon: 'success',
        title: uiText("Migrado a local"),
        html: uiText("Paciente creado en local.{{0}}{{1}}", urls ? ` ${urls} enlace(s) copiados.` : '', binarios ? `<br/><small>${binarios} archivo(s) binario(s) permanecen solo en remoto.</small>` : ''),
        confirmButtonColor: '#422AFB',
      });
    } catch (e: any) {
      Swal.fire({ icon: 'error', title: uiText("No se pudo migrar a local"), text: uiText(e?.message) ?? String(e), confirmButtonColor: '#422AFB' });
    }
  }

  // ── Step 0: crear nuevo paciente ─────────────────────────────────────────

  /**
   * Doble salida: tras guardar en local (Mongo), si el respaldo remoto está
   * configurado y activo, pregunta si también respaldar en Neon.
   *  - Sí → local + remoto.  - No → solo local.
   * El guardado local NUNCA depende del remoto: si el remoto falla, se avisa
   * pero el registro local queda intacto.
   */
  async function maybeOfferRemoteBackup(p: PacienteResponse) {
    let cfg;
    try {
      cfg = await RemoteSyncService.getConfig();
    } catch {
      return; // remote-sync-api no disponible → solo local, sin molestar
    }
    if (!cfg.configured || !cfg.enabled) return; // sin respaldo remoto → solo local

    const r = await Swal.fire({
      icon: 'question',
      title: uiText("¿Guardar también en remoto?"),
      html: uiText("El registro se guardó en <b>local (Mongo)</b>.<br/>¿Respaldarlo también en <b>Neon (remoto)</b>?"),
      showCancelButton: true,
      confirmButtonText: uiText("Sí, también remoto"),
      cancelButtonText: uiText("No, solo local"),
      confirmButtonColor: '#422AFB',
      cancelButtonColor: '#6B7280',
    });
    if (!r.isConfirmed) return;

    try {
      const res = await RemoteSyncService.upsertPaciente(p);
      Swal.fire({
        icon: 'success',
        title: uiText("Respaldado en remoto"),
        html: uiText("Origen: <b>Local + Remoto</b><br/><small class=\"text-gray-500\">Neon: {{0}}</small>", res.action ?? 'ok'),
        confirmButtonColor: '#422AFB',
      });
    } catch (e: any) {
      const msg = String(e?.message ?? e);
      const noConfig = /no est[áa] configurado|not configured|422/i.test(msg);
      Swal.fire({
        icon: noConfig ? 'info' : 'warning',
        title: noConfig
          ? uiText("Almacenamiento remoto no configurado")
          : uiText("Guardado local OK, remoto falló"),
        html: noConfig
          ? uiText("El paciente quedó guardado en <b>local</b>. Para respaldarlo en la nube, ") +
            uiText("configura el módulo en <b>⚙ → Almacenamiento remoto</b>.")
          : uiText("El paciente quedó en <b>local</b>. Respaldo remoto: {{0}}", msg),
        confirmButtonColor: '#422AFB',
      });
    }
  }

  async function handlePatientSubmit(data: PacienteCreate) {
    setPacienteLoading(true);
    setPacienteError(null);
    try {
      const p = await RegistroPacienteService.createPaciente(data);
      setPaciente(p);
      // Recargar con los filtros/página vigentes: el nuevo paciente aparece
      // si coincide con ellos (orden -createdAt → tope de la página 1).
      loadPacientes();
      setShowForm(false);
      setStep(1);
      // Doble salida: ofrecer respaldo remoto (no bloquea el flujo local)
      await maybeOfferRemoteBackup(p);
    } catch (e: any) {
      setPacienteError(e.message);
      Swal.fire({ icon: 'error', title: uiText("Error al registrar paciente"), text: uiText(e.message), confirmButtonColor: '#422AFB' });
    } finally {
      setPacienteLoading(false);
    }
  }

  // ── Step 1: escaneo ──────────────────────────────────────────────────────

  function handleScanResult(result: ScanResult, allFiles: File[]) {
    setScanResult(result);
    setFiles(allFiles);
    if (result.estado === 'requiere_intervencion') setShowTeModal(true);
  }

  async function handleTeConfirm(asignaciones: TeAsignacion[]) {
    if (!scanResult) return;
    const updated = await RegistroPacienteService.updateTe(scanResult, asignaciones);
    setScanResult(updated);
    setShowTeModal(false);
  }

  // ── Step 2: upload ───────────────────────────────────────────────────────

  async function handleConfirmAndUpload() {
    if (!paciente || !scanResult) return;
    setSessionLoading(true);
    setSessionError(null);
    try {
      const session = await RegistroPacienteService.createSession({
        paciente_id: paciente.object_id,
        codigo_estudio: paciente.codigo_estudio,
        scan_result: scanResult,
      });
      setSessionId(session.session_id);
      setStep(3);

      const fileMap = new Map(files.map(f => [f.name, f]));
      for (const dat of scanResult.archivos_dat) {
        const f = fileMap.get(dat.nombre);
        if (f) await RegistroPacienteService.uploadFile(session.session_id, f, dat.nombre);
      }
      if (scanResult.archivo_npz) {
        const f = fileMap.get(scanResult.archivo_npz.nombre);
        if (f) await RegistroPacienteService.uploadFile(session.session_id, f, scanResult.archivo_npz.nombre);
      }
      for (const dcm of scanResult.archivos_dcm) {
        const f = fileMap.get(dcm.nombre);
        if (f) await RegistroPacienteService.uploadFile(session.session_id, f, dcm.nombre);
      }

      const result = await RegistroPacienteService.finalizeUpload(session.session_id);
      setFinalResult(result);

      if (result.organizer_result.ok) {
        try {
          await RegistroPacienteService.createEstudio({
            paciente_id: paciente.object_id,
            codigo_estudio: paciente.codigo_estudio,
            archivos_dat: result.organizer_result.archivos_dat_copiados,
            archivo_npz: result.organizer_result.archivo_npz_ktraj,
            ruta_relativa: result.organizer_result.ruta_relativa,
          });
        } catch (e: any) {
          setEstudiosError(`Advertencia: estudio no registrado — ${e.message}`);
          Swal.fire({ icon: 'warning', title: uiText("Estudio no registrado"), text: uiText(e.message), confirmButtonColor: '#422AFB' });
        }
      }
      setStep(4);
      Swal.fire({
        icon: 'success',
        title: uiText("Carga completada"),
        html: uiText("Archivos organizados en <b>{{0}}</b>", result.organizer_result.ruta_relativa),
        confirmButtonColor: '#422AFB',
      });
    } catch (e: any) {
      setSessionError(e.message);
      Swal.fire({ icon: 'error', title: uiText("Error en la carga"), text: uiText(e.message), confirmButtonColor: '#422AFB' });
    } finally {
      setSessionLoading(false);
    }
  }

  function resetWizard() {
    setStep(0); setPaciente(null); setScanResult(null);
    setFinalResult(null); setSessionId(null);
    setEstudiosError(null); setUploadError(null);
    setShowForm(false);
  }

  // ── Render ────────────────────────────────────────────────────────────────

  return (
    <div className="mt-3 flex h-full w-full flex-col gap-5">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-100 dark:bg-brand-900/30">
            <MdPersonAdd className="h-5 w-5 text-brand-600 dark:text-brand-400" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-navy-700 dark:text-white">{uiText("Registro y Carga MRI")}</h1>
            <p className="text-xs text-gray-400">{uiText("Registro de participantes + carga masiva de archivos Siemens")}</p>
          </div>
        </div>
      </div>

      {/* Guía de uso (colapsable) */}
      <RegistroPacienteGuide />

      {/* ── Tabla de pacientes registrados ─────────────────────────────────── */}
      <Card extra="p-5">
        {/* Filtros: local los resuelve Parse (server-side); remoto client-side */}
        <PacientesFilterBar filtros={filtros} onChange={applyFiltros} />

        <div className="my-4 border-t border-gray-100 dark:border-navy-700" />

        <PacientesTable
          pacientes={viewOrigin === 'remoto' ? remotosPagina : pacientes}
          loading={viewOrigin === 'remoto' ? remotosLoading : tableLoading}
          total={viewOrigin === 'remoto' ? remotosTotal : total}
          filtrosActivos={hayFiltrosActivos(filtros)}
          onSelect={handleSelectPaciente}
          onEdit={p => { setEditingPaciente(p); setEditingOrigin(viewOrigin); }}
          onDelete={handleDeletePaciente}
          onFiles={p => setFilesPaciente(p)}
          onRefresh={viewOrigin === 'remoto' ? loadRemotos : loadPacientes}
          onExport={() => {
            if (viewOrigin === 'remoto') {
              if (remotos.length === 0) return;
              RegistroPacienteService.exportExcelFromPacientes(remotos, 'pacientes_remoto')
                .catch(e => remoteAlert(e, 'No se pudo exportar el Excel remoto'));
            } else {
              RegistroPacienteService.exportExcel();
            }
          }}
          onMigrate={handleMigrate}
          onMigrateToLocal={handleMigrateToLocal}
          origin={viewOrigin}
          onChangeOrigin={handleChangeOrigin}
        />

        <PacientesPaginator
          page={viewOrigin === 'remoto' ? remotosPaginaEfectiva : page}
          pageSize={pageSize}
          total={viewOrigin === 'remoto' ? remotosTotal : total}
          onPage={setPage}
          onPageSize={n => { setPageSize(n); setPage(1); }}
        />
      </Card>

      {/* ── Wizard de carga ──────────────────────────────────────────────── */}
      <div id="wizard-card">
      <Card extra="p-6">

        {/* Cabecera del wizard: paciente activo o boton nuevo */}
        <div className="mb-4 flex items-center justify-between">
          {paciente ? (
            <div className="flex items-center gap-3 rounded-xl bg-brand-50 px-4 py-2 dark:bg-brand-900/20">
              <MdCheckCircle className="h-4 w-4 text-brand-500" />
              <div>
                <p className="text-xs font-semibold text-brand-600 dark:text-brand-300">
                  {uiText("Paciente activo")}
                </p>
                <p className="font-mono text-xs text-gray-600 dark:text-gray-300">
                  {paciente.sitio_anatomico} · {paciente.sexo} · {paciente.edad} {uiText("años · IMC")} {paciente.imc != null ? Number(paciente.imc).toFixed(2) : '—'}
                </p>
                <p className="font-mono text-[10px] text-gray-400">{paciente.codigo_estudio}</p>
              </div>
              <button onClick={resetWizard} className="ml-3 text-xs text-gray-400 hover:text-gray-600 underline">
                {uiText("cambiar")}
              </button>
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <p className="text-sm text-gray-500 dark:text-gray-400">
                {uiText("Selecciona un paciente de la tabla o registra uno nuevo.")}
              </p>
              <button
                onClick={() => setShowForm(v => !v)}
                className="flex items-center gap-1.5 rounded-xl bg-brand-500 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-600 transition-colors"
              >
                <MdAdd className="h-4 w-4" /> {uiText("Nuevo paciente")}
              </button>
            </div>
          )}
          <button
            onClick={() => setShowCampos(true)}
            title={uiText("Definir los campos del formulario (crear, quitar, reordenar)")}
            className="flex items-center gap-1.5 rounded-xl border border-gray-200 px-3 py-2 text-xs font-semibold text-gray-600 hover:border-brand-300 hover:text-brand-500 transition-colors dark:border-navy-600 dark:text-gray-300"
          >
            <MdTune className="h-4 w-4" /> {uiText("Campos del estudio")}
          </button>
        </div>

        {/* Formulario nuevo paciente (colapsable) */}
        {showForm && !paciente && (
          <div className="mb-5 rounded-xl border border-brand-200 p-4 dark:border-brand-800/40">
            <h2 className="mb-4 text-sm font-semibold text-gray-600 dark:text-gray-300">{uiText("Datos del participante")}</h2>
            <PatientForm onSubmit={handlePatientSubmit} loading={pacienteLoading} />
            {pacienteError && (
              <div className="mt-3 flex items-center gap-2 rounded-lg bg-red-50 p-3 text-sm text-red-600 dark:bg-red-900/20">
                <MdError className="h-4 w-4" /> {pacienteError}
              </div>
            )}
          </div>
        )}

        {/* Archivos adjuntos del paciente activo (MRI / US × categorías) */}
        {paciente && (
          <div className="mb-5 rounded-xl border border-gray-100 p-4 dark:border-navy-700">
            <PatientFilesPanel paciente={paciente} />
          </div>
        )}

        {/* Stepper (solo cuando hay paciente activo) */}
        {paciente && (
          <>
            <Stepper current={step} />

            {/* Step 1: escaneo */}
            {step === 1 && (
              <div className="space-y-4">
                <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300">{uiText("Seleccionar carpeta de datos")}</h2>
                <FolderScanner onResult={handleScanResult} />
                {scanResult && <ScanResultTable result={scanResult} />}
                {scanResult?.estado === 'listo' && (
                  <div className="flex justify-end">
                    <button onClick={() => setStep(2)}
                      className="rounded-xl bg-brand-500 px-6 py-2 text-sm font-semibold text-white hover:bg-brand-600 transition-colors">
                      {uiText("Continuar →")}
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* Step 2: confirmar */}
            {step === 2 && scanResult && (
              <div className="space-y-4">
                <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300">{uiText("Confirmar y cargar archivos")}</h2>
                <ScanResultTable result={scanResult} />
                {sessionError && (
                  <div className="flex items-center gap-2 rounded-lg bg-red-50 p-3 text-sm text-red-600 dark:bg-red-900/20">
                    <MdError className="h-4 w-4" /> {sessionError}
                  </div>
                )}
                <div className="flex justify-between">
                  <button onClick={() => setStep(1)} className="rounded-xl px-4 py-2 text-sm text-gray-500 hover:bg-gray-100 dark:hover:bg-navy-700">
                    {uiText("← Volver")}
                  </button>
                  <button onClick={handleConfirmAndUpload} disabled={sessionLoading}
                    className="rounded-xl bg-brand-500 px-6 py-2 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-50 transition-colors">
                    {sessionLoading ? uiText("Iniciando…") : uiText("Iniciar carga →")}
                  </button>
                </div>
              </div>
            )}

            {/* Step 3: cargando */}
            {step === 3 && sessionId && (
              <div className="space-y-4">
                <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300">{uiText("Cargando archivos…")}</h2>
                <UploadProgress
                  sessionId={sessionId}
                  onComplete={() => {}}
                  onError={msg => setUploadError(msg)}
                />
                {uploadError && (
                  <div className="flex items-center gap-2 rounded-lg bg-red-50 p-3 text-sm text-red-600 dark:bg-red-900/20">
                    <MdError className="h-4 w-4" /> {uploadError}
                  </div>
                )}
              </div>
            )}

            {/* Step 4: completado */}
            {step === 4 && finalResult && (
              <div className="space-y-4">
                <div className="flex items-center gap-2 text-green-600 dark:text-green-400">
                  <MdCheckCircle className="h-5 w-5" />
                  <h2 className="text-sm font-semibold">{uiText("Carga completada")}</h2>
                </div>
                <OrganizerPreview result={finalResult.organizer_result} />
                {estudiosError && (
                  <div className="rounded-lg bg-yellow-50 p-3 text-xs text-yellow-700 dark:bg-yellow-900/20">{estudiosError}</div>
                )}
                <p className="text-xs text-gray-500 dark:text-gray-400">
                  {uiText("Los archivos están listos en")}{' '}
                  <span className="font-mono font-semibold">{finalResult.organizer_result.ruta_relativa}</span>.
                  Ve a <strong>{uiText("Reconstrucción MRI")}</strong> {uiText("para iniciar la reconstrucción.")}
                </p>
                <button
                  onClick={resetWizard}
                  className="rounded-xl border border-brand-300 px-5 py-2 text-sm font-semibold text-brand-600 hover:bg-brand-50 transition-colors"
                >
                  {uiText("Nueva carga")}
                </button>
              </div>
            )}
          </>
        )}
      </Card>

      </div>

      {/* Modal TE */}
      {showTeModal && scanResult && (
        <TeInputModal
          scanResult={scanResult}
          onConfirm={handleTeConfirm}
          onCancel={() => setShowTeModal(false)}
        />
      )}

      {/* Modal campos del estudio (definiciones dinámicas) */}
      {showCampos && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={() => setShowCampos(false)}>
          <div
            className="relative max-h-[90vh] w-full max-w-5xl overflow-y-auto rounded-2xl bg-white p-6 shadow-xl dark:bg-navy-800"
            onClick={e => e.stopPropagation()}
          >
            <button onClick={() => setShowCampos(false)} className="absolute right-4 top-4 text-gray-400 hover:text-gray-600">
              <MdClose className="h-5 w-5" />
            </button>
            <h3 className="mb-1 flex items-center gap-2 text-sm font-bold text-gray-700 dark:text-white">
              <MdTune className="h-4 w-4 text-brand-500" /> {uiText("Campos del estudio")}
            </h3>
            <p className="mb-4 text-[11px] text-gray-400">
              {uiText("Define las variables del registro de pacientes. Los cambios aplican a registros nuevos; los datos ya guardados nunca se pierden.")}
            </p>
            <CamposEstudioPanel />
          </div>
        </div>
      )}

      {/* Modal archivos adjuntos (MRI / US × 5 categorías) */}
      {filesPaciente && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={() => setFilesPaciente(null)}>
          <div
            className="relative max-h-[90vh] w-full max-w-6xl overflow-y-auto rounded-2xl bg-white p-6 shadow-xl dark:bg-navy-800"
            onClick={e => e.stopPropagation()}
          >
            <button onClick={() => setFilesPaciente(null)} className="absolute right-4 top-4 text-gray-400 hover:text-gray-600">
              <MdClose className="h-5 w-5" />
            </button>
            <h3 className="mb-1 text-sm font-bold text-gray-700 dark:text-white">
              {uiText("Archivos adjuntos —")} {filesPaciente.sitio_anatomico} · {filesPaciente.sexo} · {filesPaciente.edad} {uiText("años")}
            </h3>
            <p className="mb-4 font-mono text-[10px] text-gray-400">{filesPaciente.codigo_estudio}</p>
            <PatientFilesPanel paciente={filesPaciente} origen={viewOrigin} />
          </div>
        </div>
      )}

      {/* Modal editar paciente */}
      {editingPaciente && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={() => setEditingPaciente(null)}>
          <div className="relative max-h-[90vh] w-full max-w-6xl overflow-y-auto rounded-2xl bg-white p-6 shadow-xl dark:bg-navy-800" onClick={e => e.stopPropagation()}>
            <button onClick={() => setEditingPaciente(null)} className="absolute right-4 top-4 text-gray-400 hover:text-gray-600">
              <MdClose className="h-5 w-5" />
            </button>
            <h3 className="mb-1 text-sm font-bold text-gray-700 dark:text-white">{uiText("Editar paciente")}</h3>
            <p className="mb-4 font-mono text-[10px] text-gray-400">{editingPaciente.codigo_estudio}</p>
            <PatientForm
              key={editingPaciente.object_id}
              onSubmit={handleEditSubmit}
              loading={editLoading}
              submitLabel="Guardar cambios"
              onCancel={() => setEditingPaciente(null)}
              initialData={{
                campos_extra: editingPaciente.campos_extra ?? {},
                sitio_anatomico: editingPaciente.sitio_anatomico as any,
                sexo: editingPaciente.sexo as any,
                edad: editingPaciente.edad,
                peso_kg: editingPaciente.peso_kg,
                talla_cm: editingPaciente.talla_cm,
                nivel_deporte: editingPaciente.nivel_deporte as any,
                dias_ejercicio_semana: editingPaciente.dias_ejercicio_semana,
                horas_ejercicio_dia: editingPaciente.horas_ejercicio_dia,
                condicion_riesgo: editingPaciente.condicion_riesgo as any,
                toma_farmaco: editingPaciente.toma_farmaco,
                fecha_adquisicion: editingPaciente.fecha_adquisicion,
                frax_score: editingPaciente.frax_score ?? undefined,
                notas: editingPaciente.notas ?? undefined,
                enlace: editingPaciente.enlace ?? undefined,
                pi_us: editingPaciente.pi_us ?? undefined,
                pi_mri: editingPaciente.pi_mri ?? undefined,
                ct_th_us: editingPaciente.ct_th_us ?? undefined,
                ct_th_mri: editingPaciente.ct_th_mri ?? undefined,
                t2_corto: editingPaciente.t2_corto ?? undefined,
                pct_senal_corto: editingPaciente.pct_senal_corto ?? undefined,
                pct_senal_largo: editingPaciente.pct_senal_largo ?? undefined,
                t2_largo: editingPaciente.t2_largo ?? undefined,
              }}
            />

            {/* Archivos adjuntos (MRI / US × 5 categorías) */}
            <div className="mt-6 border-t border-gray-200 dark:border-navy-700 pt-4">
              <PatientFilesPanel paciente={editingPaciente} origen={editingOrigin} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
