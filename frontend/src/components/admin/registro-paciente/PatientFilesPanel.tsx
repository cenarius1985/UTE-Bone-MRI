'use client';

import { useUiText } from 'components/Language';
/**
 * PatientFilesPanel
 * =================
 * Panel de archivos adjuntos para un paciente. Dos grupos (MRI, US) y cinco
 * categorías por grupo (Resultados, Imágenes, Datos crudos, Análisis, Otros).
 *
 * Cada categoría (CategoryBox) permite adjuntar de DOS formas:
 *   - ARCHIVO: dropzone (drag&drop + file picker), sube el binario.
 *   - URL: enlace externo (no se descarga), útil para archivos enormes.
 *
 * Doble salida (igual que el respaldo remoto de pacientes): el adjunto se guarda
 * SIEMPRE en local (tricomponent-api) y, si el respaldo remoto Neon está
 * configurado y activo, se pregunta si guardarlo TAMBIÉN en remoto. La vista
 * combina ambos orígenes con un filtro Local/Remoto y permite migrar un adjunto
 * local existente a remoto.
 *
 * Formatos permitidos: .dcm .jpg .jpeg .pdf .docx .xlsx .xls .png .dat
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Swal from 'sweetalert2';
import {
  MdAttachFile, MdCloudUpload, MdDelete, MdDownload, MdImage, MdInsertDriveFile,
  MdLink, MdOutlineScience, MdPictureAsPdf, MdTableChart, MdUpload,
} from 'react-icons/md';

import { RegistroPacienteService } from 'services/registro-paciente.service';
import { RemoteSyncService, type RemoteArchivo } from 'services/remote-sync.service';
import {
  EXTENSIONES_PERMITIDAS_ARCHIVO,
  type CategoriaArchivo,
  type GrupoArchivo,
  type OrigenArchivo,
  type PacienteArchivo,
  type PacienteResponse,
} from 'types/patient';

// ── Constantes ──────────────────────────────────────────────────────────────

const GRUPOS: Array<{ id: GrupoArchivo; label: string }> = [
  { id: 'mri', label: 'MRI' },
  { id: 'us',  label: 'US' },
];

const CATEGORIAS: Array<{ id: CategoriaArchivo; label: string; desc: string }> = [
  { id: 'resultados',   label: 'Resultados',   desc: 'Reportes finales, valores T2*, PDF de resultados' },
  { id: 'imagenes',     label: 'Imágenes',     desc: 'DICOM, PNG, JPG de las adquisiciones' },
  { id: 'datos_crudos', label: 'Datos crudos', desc: '.dat Siemens, raw data, k-space' },
  { id: 'analisis',     label: 'Análisis',     desc: 'Planillas Excel, cálculos intermedios' },
  { id: 'otros',        label: 'Otros',        desc: 'Documentación, notas, archivos adicionales' },
];

const ACCEPT_ATTR = EXTENSIONES_PERMITIDAS_ARCHIVO.map(e => `.${e}`).join(',');
const BRAND = '#422AFB';

type OrigenFiltro = 'todos' | OrigenArchivo;

// ── Helpers ─────────────────────────────────────────────────────────────────

function humanSize(bytes?: number | null): string {
  if (bytes == null) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function iconForExt(ext?: string | null) {
  const e = (ext ?? '').toLowerCase();
  if (['png', 'jpg', 'jpeg', 'dcm'].includes(e)) return <MdImage className="h-4 w-4" />;
  if (e === 'pdf') return <MdPictureAsPdf className="h-4 w-4" />;
  if (['xlsx', 'xls'].includes(e)) return <MdTableChart className="h-4 w-4" />;
  if (e === 'dat') return <MdOutlineScience className="h-4 w-4" />;
  return <MdInsertDriveFile className="h-4 w-4" />;
}

function extractExt(filename: string): string {
  if (!filename.includes('.')) return '';
  return filename.slice(filename.lastIndexOf('.') + 1).toLowerCase();
}

function extFromUrl(url: string): string | undefined {
  try {
    const path = new URL(url).pathname;
    const ext = extractExt(path);
    return (EXTENSIONES_PERMITIDAS_ARCHIVO as readonly string[]).includes(ext) ? ext : undefined;
  } catch { return undefined; }
}

/** Mapea un doc remoto (Neon) al modelo de UI con origen='remoto'. */
function remoteToArchivo(d: RemoteArchivo): PacienteArchivo {
  return {
    object_id: d._id,
    paciente_id: '',
    codigo_estudio: d.codigo_estudio,
    grupo: d.grupo as GrupoArchivo,
    categoria: d.categoria as CategoriaArchivo,
    // 'drive' (enlace de Google Drive en Neon) se muestra como 'url' en la UI local
    tipo: d.tipo === 'drive' ? 'url' : d.tipo,
    nombre_original: d.nombre_original,
    external_url: d.external_url ?? null,
    extension: d.extension ?? null,
    mime_type: d.mime_type ?? null,
    size_bytes: d.size_bytes ?? null,
    download_url: '',
    origen: 'remoto',
  };
}

// ── Subcomponente: caja de una categoría ────────────────────────────────────

interface CategoryBoxProps {
  grupo:        GrupoArchivo;
  categoria:    CategoriaArchivo;
  archivos:     PacienteArchivo[];
  remoteEnabled: boolean;
  onUpload:     (files: FileList) => void;
  onAddUrl:     (url: string, nombre: string) => Promise<void> | void;
  onDelete:     (file: PacienteArchivo) => void;
  onDownload:   (file: PacienteArchivo) => void;
  onMigrate:    (file: PacienteArchivo) => void;
  uploading:    boolean;
}

function CategoryBox({
  grupo, categoria, archivos, remoteEnabled,
  onUpload, onAddUrl, onDelete, onDownload, onMigrate, uploading,
}: CategoryBoxProps) {
  const uiText = useUiText();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragOver, setDragOver] = useState(false);
  const [mode, setMode] = useState<'file' | 'url'>('file');
  const [urlValue, setUrlValue] = useState('');
  const [nombreValue, setNombreValue] = useState('');
  const [addingUrl, setAddingUrl] = useState(false);

  const meta = CATEGORIAS.find(c => c.id === categoria)!;

  function handleDrop(e: React.DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragOver(false);
    if (e.dataTransfer.files.length) onUpload(e.dataTransfer.files);
  }

  async function submitUrl() {
    const u = urlValue.trim();
    if (!u) return;
    setAddingUrl(true);
    try {
      await onAddUrl(u, nombreValue.trim());
      setUrlValue('');
      setNombreValue('');
    } finally {
      setAddingUrl(false);
    }
  }

  return (
    <div className="rounded-xl border border-gray-200 p-3 dark:border-navy-700">
      <div className="mb-2 flex items-center justify-between">
        <div>
          <p className="text-xs font-semibold text-gray-700 dark:text-gray-200">{uiText(meta.label)}</p>
          <p className="text-[10px] text-gray-400">{uiText(meta.desc)}</p>
        </div>
        <span className="rounded-full bg-brand-100 px-2 py-0.5 text-[10px] font-semibold text-brand-600 dark:bg-brand-900/30">
          {archivos.length}
        </span>
      </div>

      {/* Toggle Archivo / URL */}
      <div className="mb-2 flex rounded-lg bg-gray-100 p-0.5 text-[10px] font-semibold dark:bg-navy-800">
        <button
          type="button"
          onClick={() => setMode('file')}
          className={`flex-1 rounded-md px-2 py-1 transition-colors ${mode === 'file' ? 'bg-white text-brand-600 shadow-sm dark:bg-navy-600 dark:text-white' : 'text-gray-400'}`}
        >
          {uiText("Archivo")}
        </button>
        <button
          type="button"
          onClick={() => setMode('url')}
          className={`flex-1 rounded-md px-2 py-1 transition-colors ${mode === 'url' ? 'bg-white text-brand-600 shadow-sm dark:bg-navy-600 dark:text-white' : 'text-gray-400'}`}
        >
          URL
        </button>
      </div>

      {mode === 'file' ? (
        /* Drop zone */
        <div
          onDragOver={e => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={handleDrop}
          onClick={() => inputRef.current?.click()}
          className={[
            'cursor-pointer rounded-lg border border-dashed px-3 py-4 text-center text-xs transition-colors',
            dragOver
              ? 'border-brand-400 bg-brand-50 dark:bg-brand-900/20'
              : 'border-gray-300 text-gray-400 hover:border-brand-300 hover:bg-gray-50 dark:border-navy-600 dark:hover:bg-navy-800',
          ].join(' ')}
        >
          <MdUpload className="mx-auto mb-1 h-4 w-4" />
          <p>{uploading ? uiText("Subiendo…") : uiText("Arrastra o haz clic para subir")}</p>
          <p className="mt-0.5 text-[10px] text-gray-400">.dcm .jpg .pdf .docx .xlsx .png .dat</p>
          <input
            ref={inputRef}
            type="file"
            multiple
            accept={ACCEPT_ATTR}
            className="hidden"
            onChange={e => { if (e.target.files) onUpload(e.target.files); e.target.value = ''; }}
          />
        </div>
      ) : (
        /* Modo URL */
        <div className="flex flex-col gap-1.5">
          <input
            type="url"
            value={urlValue}
            onChange={e => setUrlValue(e.target.value)}
            placeholder="https://servidor.com/archivo.dcm"
            className="w-full rounded-lg border border-gray-200 px-2 py-1.5 text-xs outline-none focus:border-brand-500 dark:border-navy-600 dark:bg-navy-900 dark:text-white"
          />
          <input
            type="text"
            value={nombreValue}
            onChange={e => setNombreValue(e.target.value)}
            placeholder={uiText("Nombre (opcional)")}
            className="w-full rounded-lg border border-gray-200 px-2 py-1.5 text-xs outline-none focus:border-brand-500 dark:border-navy-600 dark:bg-navy-900 dark:text-white"
          />
          <button
            type="button"
            onClick={submitUrl}
            disabled={addingUrl || !urlValue.trim()}
            className="flex items-center justify-center gap-1 rounded-lg bg-brand-500 px-2 py-1.5 text-[11px] font-semibold text-white hover:bg-brand-600 disabled:opacity-40"
          >
            <MdLink className="h-3.5 w-3.5" /> {addingUrl ? uiText("Agregando…") : uiText("Agregar enlace")}
          </button>
        </div>
      )}

      {/* Lista de archivos */}
      {archivos.length > 0 && (
        <ul className="mt-2 space-y-1">
          {archivos.map(f => (
            <li
              key={`${f.origen}:${f.object_id}`}
              className="flex items-center justify-between gap-2 rounded-lg bg-gray-50 px-2 py-1 text-xs dark:bg-navy-800"
            >
              <div className="flex min-w-0 items-center gap-1.5 text-gray-600 dark:text-gray-300">
                {f.tipo === 'url' ? <MdLink className="h-4 w-4 shrink-0" /> : iconForExt(f.extension)}
                <span className="truncate" title={f.nombre_original}>{f.nombre_original}</span>
                {f.size_bytes != null && (
                  <span className="shrink-0 text-[10px] text-gray-400">{humanSize(f.size_bytes)}</span>
                )}
                {/* Badges origen / tipo */}
                <span
                  className={`shrink-0 rounded px-1 py-0.5 text-[9px] font-semibold ${
                    f.origen === 'remoto'
                      ? 'bg-blue-100 text-blue-700 dark:bg-blue-900/30'
                      : 'bg-gray-200 text-gray-500 dark:bg-navy-700'
                  }`}
                >
                  {f.origen === 'remoto' ? uiText("Remoto") : 'Local'}
                </span>
                {f.tipo === 'url' && (
                  <span className="shrink-0 rounded bg-amber-100 px-1 py-0.5 text-[9px] font-semibold text-amber-700 dark:bg-amber-900/30">
                    URL
                  </span>
                )}
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <button
                  onClick={() => onDownload(f)}
                  title={f.tipo === 'url' ? uiText("Abrir enlace") : uiText("Descargar")}
                  className="rounded p-1 text-brand-500 hover:bg-brand-50 dark:hover:bg-brand-900/20"
                >
                  <MdDownload className="h-3.5 w-3.5" />
                </button>
                {remoteEnabled && f.origen === 'local' && (
                  <button
                    onClick={() => onMigrate(f)}
                    title={uiText("Migrar adjunto a remoto (Neon)")}
                    className="rounded p-1 text-blue-500 hover:bg-blue-50 dark:hover:bg-blue-900/20"
                  >
                    <MdCloudUpload className="h-3.5 w-3.5" />
                  </button>
                )}
                <button
                  onClick={() => onDelete(f)}
                  title={uiText("Eliminar")}
                  className="rounded p-1 text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20"
                >
                  <MdDelete className="h-3.5 w-3.5" />
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ── Componente principal ────────────────────────────────────────────────────

interface Props {
  paciente: PacienteResponse;
  /** Origen del paciente: 'remoto' (Neon) → las operaciones van directo a remoto. */
  origen?: 'local' | 'remoto';
}

export default function PatientFilesPanel({ paciente, origen = 'local' }: Props) {
  const uiText = useUiText();
  const remoteOnly = origen === 'remoto';
  const [archivos, setArchivos] = useState<PacienteArchivo[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [uploadingKeys, setUploadingKeys] = useState<Set<string>>(new Set());
  const [remoteEnabled, setRemoteEnabled] = useState(false);
  const [origenFiltro, setOrigenFiltro] = useState<OrigenFiltro>('todos');

  const pacienteId = paciente.object_id;
  const codigo = paciente.codigo_estudio;

  // Carga combinada: local siempre; remoto si está configurado+activo.
  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      // Archivos locales: se aíslan para que un fallo (p.ej. un paciente que sólo
      // existe en remoto y cuyo object_id es un id de Neon, no de Parse) NO
      // rompa todo el panel ni impida evaluar el remoto.
      let locales: PacienteArchivo[] = [];
      try {
        const localResp = await RegistroPacienteService.listPatientFiles(pacienteId);
        locales = localResp.archivos.map(a => ({ ...a, origen: 'local' as const }));
      } catch { /* sin archivos locales para este paciente (p.ej. sólo remoto) */ }

      let remoteOn = false;
      let remotos: PacienteArchivo[] = [];
      try {
        const cfg = await RemoteSyncService.getConfig();
        remoteOn = cfg.configured && cfg.enabled;
        if (remoteOn) {
          const r = await RemoteSyncService.listArchivos(codigo);
          remotos = r.archivos.map(remoteToArchivo);
        }
      } catch { /* remoto no disponible → solo local, sin romper */ }

      setRemoteEnabled(remoteOn);
      setArchivos([...locales, ...remotos]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [pacienteId, codigo]);

  useEffect(() => { load(); }, [load]);

  // Indexar archivos por grupo+categoría, aplicando el filtro de origen.
  const archivosPorBucket = useMemo(() => {
    const map = new Map<string, PacienteArchivo[]>();
    for (const f of archivos) {
      if (origenFiltro !== 'todos' && f.origen !== origenFiltro) continue;
      const key = `${f.grupo}:${f.categoria}`;
      const arr = map.get(key) ?? [];
      arr.push(f);
      map.set(key, arr);
    }
    return map;
  }, [archivos, origenFiltro]);

  const visibles = useMemo(
    () => archivos.filter(f => origenFiltro === 'todos' || f.origen === origenFiltro),
    [archivos, origenFiltro],
  );

  /** Pregunta si guardar también en remoto. Solo si el respaldo está activo. */
  async function askRemote(): Promise<boolean> {
    if (!remoteEnabled) return false;
    const r = await Swal.fire({
      icon: 'question',
      title: uiText("¿Guardar también en remoto?"),
      text: uiText("El adjunto se guarda siempre en local. ¿Respaldarlo también en Neon?"),
      showCancelButton: true,
      confirmButtonText: uiText("Sí, también remoto"),
      cancelButtonText: uiText("No, solo local"),
      confirmButtonColor: BRAND,
    });
    return r.isConfirmed;
  }

  // ── Subir archivos (batch) ───────────────────────────────────────────────
  async function handleUpload(grupo: GrupoArchivo, categoria: CategoriaArchivo, filesList: FileList) {
    const key = `${grupo}:${categoria}`;
    const permitidas = new Set<string>(EXTENSIONES_PERMITIDAS_ARCHIVO);
    const files = Array.from(filesList);
    const rejected = files.filter(f => !permitidas.has(extractExt(f.name))).map(f => f.name);
    const valid = files.filter(f => permitidas.has(extractExt(f.name)));
    if (rejected.length) setError(`Archivos rechazados (extensión no permitida): ${rejected.join(', ')}`);
    if (!valid.length) return;

    // Paciente remoto: subir SOLO a remoto (no existe registro local).
    const alsoRemote = remoteOnly ? true : await askRemote();
    setUploadingKeys(prev => new Set(prev).add(key));
    const nuevos: PacienteArchivo[] = [];
    for (const file of valid) {
      try {
        if (!remoteOnly) {
          const meta = await RegistroPacienteService.uploadPatientFile(pacienteId, file, grupo, categoria);
          nuevos.push({ ...meta, origen: 'local' });
        }
        if (alsoRemote) {
          try {
            await RemoteSyncService.uploadArchivoToRemote(codigo, file, {
              grupo, categoria, nombre_original: file.name, extension: extractExt(file.name),
            });
          } catch (e) {
            setError(`Remoto falló para ${file.name}: ${e instanceof Error ? e.message : String(e)}`);
          }
        }
      } catch (e) {
        setError(`Error subiendo ${file.name}: ${e instanceof Error ? e.message : String(e)}`);
      }
    }
    if (nuevos.length) setArchivos(prev => [...nuevos, ...prev]);
    if (alsoRemote) await load(); // refresca con los remotos reales
    setUploadingKeys(prev => { const n = new Set(prev); n.delete(key); return n; });
  }

  // ── Agregar por URL ──────────────────────────────────────────────────────
  async function handleAddUrl(grupo: GrupoArchivo, categoria: CategoriaArchivo, url: string, nombre: string) {
    if (!/^https?:\/\//i.test(url)) {
      Swal.fire({ icon: 'warning', title: uiText("URL inválida"), text: uiText("Debe comenzar con http:// o https://"), confirmButtonColor: BRAND });
      return;
    }
    const alsoRemote = remoteOnly ? true : await askRemote();
    try {
      if (!remoteOnly) {
        const meta = await RegistroPacienteService.addPatientFileUrl(pacienteId, grupo, categoria, url, nombre);
        setArchivos(prev => [{ ...meta, origen: 'local' }, ...prev]);
      }
      if (alsoRemote) {
        try {
          await RemoteSyncService.addArchivoUrlToRemote(codigo, {
            grupo, categoria, nombre_original: nombre || url.split('/').pop() || url,
            external_url: url, extension: extFromUrl(url),
          });
          await load();
        } catch (e) {
          setError(`Remoto falló para el enlace: ${e instanceof Error ? e.message : String(e)}`);
        }
      }
    } catch (e) {
      setError(`Error agregando enlace: ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  // ── Descargar / abrir ────────────────────────────────────────────────────
  async function handleDownload(file: PacienteArchivo) {
    if (file.origen === 'remoto') {
      try {
        const d = await RemoteSyncService.getArchivoDownload(file.object_id);
        if (d.url) window.open(d.url, '_blank', 'noopener');
        else setError('El adjunto remoto no tiene URL disponible.');
      } catch (e) {
        setError(`No se pudo obtener el enlace remoto: ${e instanceof Error ? e.message : String(e)}`);
      }
      return;
    }
    // Local: el endpoint sirve el binario (upload) o redirige 302 (url).
    const href = file.tipo === 'url' && file.external_url
      ? file.external_url
      : RegistroPacienteService.getPatientFileDownloadUrl(file.object_id);
    window.open(href, '_blank', 'noopener');
  }

  // ── Eliminar ─────────────────────────────────────────────────────────────
  async function handleDelete(file: PacienteArchivo) {
    const r = await Swal.fire({
      icon: 'warning',
      title: uiText("¿Eliminar \"{{0}}\"?", file.nombre_original),
      text: file.origen === 'remoto' ? uiText("Se eliminará del respaldo remoto (Neon).") : uiText("Se eliminará del almacenamiento local."),
      showCancelButton: true, confirmButtonText: uiText("Eliminar"), cancelButtonText: uiText("Cancelar"),
      confirmButtonColor: '#e11d48',
    });
    if (!r.isConfirmed) return;
    try {
      if (file.origen === 'remoto') await RemoteSyncService.deleteArchivo(file.object_id);
      else await RegistroPacienteService.deletePatientFile(file.object_id);
      setArchivos(prev => prev.filter(f => !(f.object_id === file.object_id && f.origen === file.origen)));
    } catch (e) {
      setError(`Error eliminando: ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  // ── Migrar adjunto local → remoto ────────────────────────────────────────
  async function handleMigrate(file: PacienteArchivo) {
    const r = await Swal.fire({
      icon: 'question', title: uiText("Migrar a remoto"),
      text: uiText("Respaldar \"{{0}}\" en Neon.", file.nombre_original),
      showCancelButton: true, confirmButtonText: uiText("Migrar"), cancelButtonText: uiText("Cancelar"), confirmButtonColor: BRAND,
    });
    if (!r.isConfirmed) return;
    try {
      if (file.tipo === 'url') {
        await RemoteSyncService.addArchivoUrlToRemote(codigo, {
          grupo: file.grupo, categoria: file.categoria, nombre_original: file.nombre_original,
          external_url: file.external_url || '', extension: file.extension || undefined,
        });
      } else {
        // upload: traer el binario del local y subirlo a Neon Object Storage.
        const resp = await fetch(RegistroPacienteService.getPatientFileDownloadUrl(file.object_id));
        if (!resp.ok) throw new Error(`No se pudo leer el binario local (HTTP ${resp.status})`);
        const blob = await resp.blob();
        await RemoteSyncService.uploadArchivoToRemote(codigo, blob as Blob, {
          grupo: file.grupo, categoria: file.categoria, nombre_original: file.nombre_original,
          extension: file.extension || undefined,
        });
      }
      await load();
      Swal.fire({ icon: 'success', title: uiText("Migrado a remoto"), timer: 1800, showConfirmButton: false });
    } catch (e) {
      setError(`Error migrando: ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <MdAttachFile className="h-4 w-4 text-brand-500" />
          <h3 className="text-sm font-semibold text-gray-700 dark:text-gray-200">
            {uiText("Archivos adjuntos del paciente")}
          </h3>
          <span className="rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-500 dark:bg-navy-700 dark:text-gray-400">
            {visibles.length}
          </span>
        </div>
        <div className="flex items-center gap-2">
          {/* Filtro de origen — solo útil si hay remoto */}
          {remoteEnabled ? (
            <div className="flex rounded-lg bg-gray-100 p-0.5 text-[11px] font-semibold dark:bg-navy-800">
              {(['todos', 'local', 'remoto'] as OrigenFiltro[]).map(o => (
                <button
                  key={o}
                  onClick={() => setOrigenFiltro(o)}
                  className={`rounded-md px-2.5 py-1 capitalize transition-colors ${origenFiltro === o ? 'bg-white text-brand-600 shadow-sm dark:bg-navy-600 dark:text-white' : 'text-gray-400'}`}
                >
                  {o}
                </button>
              ))}
            </div>
          ) : (
            <span className="rounded-full bg-gray-100 px-2 py-0.5 text-[10px] text-gray-400 dark:bg-navy-800">
              {uiText("Remoto no configurado — solo local")}
            </span>
          )}
          {loading && <span className="text-xs text-gray-400">{uiText("Cargando…")}</span>}
        </div>
      </div>

      {error && (
        <div className="rounded-lg bg-red-50 p-2 text-xs text-red-600 dark:bg-red-900/20">
          {uiText(error)}
          <button onClick={() => setError(null)} className="ml-2 underline">{uiText("cerrar")}</button>
        </div>
      )}

      {GRUPOS.map(g => (
        <div key={g.id} className="rounded-xl border border-gray-100 p-3 dark:border-navy-700">
          <p className="mb-2 text-xs font-bold uppercase tracking-wider text-brand-600 dark:text-brand-400">
            {uiText(g.label)}
          </p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {CATEGORIAS.map(c => (
              <CategoryBox
                key={`${g.id}:${c.id}`}
                grupo={g.id}
                categoria={c.id}
                archivos={archivosPorBucket.get(`${g.id}:${c.id}`) ?? []}
                remoteEnabled={remoteEnabled}
                onUpload={files => handleUpload(g.id, c.id, files)}
                onAddUrl={(url, nombre) => handleAddUrl(g.id, c.id, url, nombre)}
                onDelete={handleDelete}
                onDownload={handleDownload}
                onMigrate={handleMigrate}
                uploading={uploadingKeys.has(`${g.id}:${c.id}`)}
              />
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
