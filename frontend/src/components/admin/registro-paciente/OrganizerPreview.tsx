'use client';
import { useUiText } from 'components/Language';
import { MdFolder, MdFolderOpen, MdInsertDriveFile } from 'react-icons/md';
import type { OrganizerResult } from 'types/patient';

interface Props { result: OrganizerResult; }

export default function OrganizerPreview({ result }: Props) {
  const uiText = useUiText();
  return (
    <div className="rounded-xl border border-gray-100 p-4 dark:border-navy-700 space-y-3">
      <div className="flex items-center gap-2">
        <MdFolderOpen className="h-5 w-5 text-brand-500" />
        <span className="text-sm font-semibold text-gray-700 dark:text-white">
          reconstruccion_radial/data/<span className="text-brand-500">{result.codigo_estudio}/</span>
        </span>
      </div>

      <div className="ml-5 space-y-1 text-xs font-mono text-gray-600 dark:text-gray-300">
        {(result.archivos_dat_copiados ?? []).map(f => (
          <div key={f} className="flex items-center gap-1.5">
            <MdInsertDriveFile className="h-3.5 w-3.5 text-blue-400" /> {f}
          </div>
        ))}
        <div className="flex items-center gap-1.5">
          <MdInsertDriveFile className="h-3.5 w-3.5 text-purple-400" />
          {result.archivo_npz_ktraj}
          <span className="text-gray-400">{uiText("(trayectorias)")}</span>
        </div>
        {(result.archivos_otros ?? []).length > 0 && (
          <>
            <div className="flex items-center gap-1.5 pt-1">
              <MdFolder className="h-3.5 w-3.5 text-gray-400" /> otros/
            </div>
            <div className="ml-4 space-y-1">
              {(result.archivos_otros ?? []).map(f => (
                <div key={f} className="flex items-center gap-1.5">
                  <MdInsertDriveFile className="h-3 w-3 text-gray-300" /> {f}
                </div>
              ))}
            </div>
          </>
        )}
      </div>

      <div className="rounded-lg bg-green-50 p-2 text-xs text-green-700 dark:bg-green-900/20 dark:text-green-300">
        <strong>{uiText("input_path para reconstrucción:")}</strong> <span className="font-mono">{result.ruta_relativa}</span>
      </div>

      {(result.errores ?? []).length > 0 && (
        <ul className="rounded-lg bg-red-50 p-2 text-xs text-red-600 dark:bg-red-900/20 space-y-0.5">
          {(result.errores ?? []).map((e, i) => <li key={i}>• {e}</li>)}
        </ul>
      )}
    </div>
  );
}
