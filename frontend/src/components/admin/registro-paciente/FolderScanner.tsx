'use client';
import { useUiText } from 'components/Language';
import { useLabels } from 'components/Language';
import { useRef, useState } from 'react';
import { MdFolder, MdError, MdWarning, MdCheckCircle } from 'react-icons/md';
import type { ArchivoMeta, DatInfo, ScanResult } from 'types/patient';
import { RegistroPacienteService } from 'services/registro-paciente.service';

interface Props {
  onResult: (result: ScanResult, files: File[]) => void;
}

/** Recursively read all files from a directory handle (File System Access API) */
async function readAllFiles(dirHandle: FileSystemDirectoryHandle): Promise<File[]> {
  const files: File[] = [];
  for await (const entry of (dirHandle as any).values()) {
    if (entry.kind === 'file') {
      files.push(await entry.getFile());
    } else if (entry.kind === 'directory') {
      files.push(...await readAllFiles(entry));
    }
  }
  return files;
}

export default function FolderScanner({ onResult }: Props) {
  const uiText = useUiText();
  const tr = useLabels();
  const inputRef = useRef<HTMLInputElement>(null);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function processFiles(files: File[]) {
    if (!files.length) return;
    setError(null);
    setScanning(true);
    try {
      const meta: ArchivoMeta[] = files.map(f => ({
        nombre: f.name,
        tamano_bytes: f.size,
      }));
      const result = await RegistroPacienteService.scanArchivos(meta);
      onResult(result, files);
    } catch (err: any) {
      setError(err.message ?? 'Error al clasificar archivos');
    } finally {
      setScanning(false);
    }
  }

  async function handleClick() {
    // Use File System Access API if available (no browser confirmation dialog)
    if ('showDirectoryPicker' in window) {
      try {
        const dirHandle = await (window as any).showDirectoryPicker();
        const files = await readAllFiles(dirHandle);
        await processFiles(files);
      } catch (err: any) {
        // User cancelled the picker
        if (err.name === 'AbortError') return;
        setError(err.message ?? 'Error al leer la carpeta');
      }
    } else {
      // Fallback for browsers without File System Access API
      inputRef.current?.click();
    }
  }

  async function handleChange(e: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(e.target.files ?? []);
    await processFiles(files);
  }

  return (
    <div className="space-y-4">
      <div
        onClick={handleClick}
        className="flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed border-brand-300 bg-brand-50 p-8 transition-colors hover:border-brand-500 hover:bg-brand-100 dark:border-navy-600 dark:bg-navy-800 dark:hover:bg-navy-700"
      >
        <MdFolder className="mb-2 h-10 w-10 text-brand-400" />
        <p className="text-sm font-semibold text-brand-600 dark:text-brand-300">
          {scanning ? uiText("Clasificando archivos…") : uiText("Seleccionar carpeta del resonador")}
        </p>
        <p className="mt-1 text-xs text-gray-400">
          {tr('.dat (datos crudos) · .npz (trayectorias) · .dcm (DICOM)')}
        </p>
        <input
          ref={inputRef}
          type="file"
          className="hidden"
          // @ts-ignore
          webkitdirectory=""
          multiple
          onChange={handleChange}
        />
      </div>
      {error && (
        <div className="flex items-center gap-2 rounded-lg bg-red-50 p-3 text-sm text-red-600 dark:bg-red-900/20">
          <MdError className="h-4 w-4 flex-shrink-0" /> {uiText(error)}
        </div>
      )}
    </div>
  );
}

// ── Sub-component: tabla de resultados del escaneo ────────────────────────────

export function ScanResultTable({ result }: { result: ScanResult }) {
  const uiText = useUiText();
  const stateColor = {
    listo: 'bg-green-100 text-green-700',
    requiere_intervencion: 'bg-yellow-100 text-yellow-700',
    error: 'bg-red-100 text-red-700',
  }[result.estado];

  const stateLabel = {
    listo: 'Listo para cargar',
    requiere_intervencion: 'Requiere intervención (TE faltante)',
    error: 'Error en clasificación',
  }[result.estado];

  return (
    <div className="space-y-3">
      <div className={`flex items-center gap-2 rounded-full px-3 py-1 text-xs font-semibold w-fit ${stateColor}`}>
        {result.estado === 'listo' ? <MdCheckCircle /> : result.estado === 'error' ? <MdError /> : <MdWarning />}
        {stateLabel}
      </div>

      {(result.errores ?? []).length > 0 && (
        <ul className="rounded-lg bg-red-50 p-3 text-xs text-red-600 dark:bg-red-900/20 space-y-1">
          {(result.errores ?? []).map((e, i) => <li key={i}>• {e}</li>)}
        </ul>
      )}
      {(result.advertencias ?? []).length > 0 && (
        <ul className="rounded-lg bg-yellow-50 p-3 text-xs text-yellow-700 dark:bg-yellow-900/20 space-y-1">
          {(result.advertencias ?? []).map((w, i) => <li key={i}>⚠ {w}</li>)}
        </ul>
      )}

      <div className="overflow-x-auto rounded-xl border border-gray-100 dark:border-navy-700">
        <table className="min-w-full text-xs">
          <thead className="bg-gray-50 dark:bg-navy-800">
            <tr>
              {['Archivo','Tipo','Tamaño','TE (µs)','Nombre destino'].map(h => (
                <th key={h} className="px-3 py-2 text-left font-semibold text-gray-500 dark:text-gray-400">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100 dark:divide-navy-700">
            {(result.archivos_dat ?? []).map(d => (
              <tr key={d.nombre} className="bg-white dark:bg-navy-900">
                <td className="px-3 py-2 font-mono text-gray-700 dark:text-gray-200">{d.nombre}</td>
                <td className="px-3 py-2"><span className="rounded-full bg-blue-100 px-2 py-0.5 text-blue-700 dark:bg-blue-900/30">.dat</span></td>
                <td className="px-3 py-2 text-gray-500">{d.tamano_mb.toFixed(1)} MB</td>
                <td className="px-3 py-2">
                  {d.te_faltante
                    ? <span className="rounded-full bg-yellow-100 px-2 py-0.5 text-yellow-700 font-semibold">{uiText("Sin TE")}</span>
                    : <span className="text-gray-700 dark:text-gray-200">{d.te_us?.toLocaleString()}</span>}
                </td>
                <td className="px-3 py-2 font-mono text-gray-500">{d.nombre_destino ?? '—'}</td>
              </tr>
            ))}
            {result.archivo_npz && (
              <tr className="bg-white dark:bg-navy-900">
                <td className="px-3 py-2 font-mono text-gray-700 dark:text-gray-200">{result.archivo_npz.nombre}</td>
                <td className="px-3 py-2"><span className="rounded-full bg-purple-100 px-2 py-0.5 text-purple-700 dark:bg-purple-900/30">.npz</span></td>
                <td className="px-3 py-2 text-gray-500">{result.archivo_npz.tamano_mb.toFixed(2)} MB</td>
                <td className="px-3 py-2 text-gray-400">—</td>
                <td className="px-3 py-2 font-mono text-gray-500">ktraj_data.npz</td>
              </tr>
            )}
            {(result.archivos_dcm ?? []).map(d => (
              <tr key={d.nombre} className="bg-gray-50 dark:bg-navy-800/50">
                <td className="px-3 py-2 font-mono text-gray-500">{d.nombre}</td>
                <td className="px-3 py-2"><span className="rounded-full bg-gray-100 px-2 py-0.5 text-gray-500">.dcm</span></td>
                <td className="px-3 py-2 text-gray-400">{d.tamano_mb.toFixed(2)} MB</td>
                <td className="px-3 py-2 text-gray-400">—</td>
                <td className="px-3 py-2 text-gray-400">otros/</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-gray-400">Total: {result.tamano_total_mb.toFixed(1)} MB</p>
    </div>
  );
}
