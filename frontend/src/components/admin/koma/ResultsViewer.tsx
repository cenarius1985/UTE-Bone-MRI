'use client';

import { useUiText } from 'components/Language';
/**
 * ResultsViewer — Paso 5. Muestra el resultado de un job:
 * imagen reconstruida (PNG servido por nginx), metadata y descargas.
 */

import { MdDownload, MdCheckCircle, MdError, MdImage } from 'react-icons/md';

import { KomaService } from 'services/koma.service';
import type { JobResult } from 'types/koma.types';
import LiveLogTerminal from 'components/admin/koma/LiveLogTerminal';
import KomaImageViewer from 'components/admin/koma/KomaImageViewer';

interface Props {
  job: JobResult | null;
}

function MetaRow({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 border-b border-gray-100 py-1.5 text-sm dark:border-navy-700">
      <span className="text-gray-500">{k}</span>
      <span className="font-medium text-navy-700 dark:text-white">{v}</span>
    </div>
  );
}

export default function ResultsViewer({ job }: Props) {
  const uiText = useUiText();
  if (!job) {
    return (
      <p className="text-sm text-gray-500">
        {uiText("Aún no hay resultados. Lanza una simulación o selecciona un job del historial.")}
      </p>
    );
  }

  const failed = job.status === 'failed';
  const hasImage = job.recon?.done && job.files?.includes('image_magnitude.png');
  const imgUrl = hasImage ? KomaService.fileUrl(job.output_dir, 'image_magnitude.png') : null;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center gap-2">
        {failed ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-red-100 px-3 py-1 text-sm font-medium text-red-700">
            <MdError /> {uiText("Falló")}
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-green-100 px-3 py-1 text-sm font-medium text-green-700">
            <MdCheckCircle /> {uiText("Completado")}
          </span>
        )}
        <span className="text-sm text-gray-500">{job.name} · {job.elapsed_s}s</span>
      </div>

      {failed && job.error && (
        <pre className="rounded-xl bg-red-50 p-3 text-xs text-red-700 dark:bg-red-900/20">{uiText(job.error)}</pre>
      )}

      {/* Imagen reconstruida — visor con zoom/pan (ancho completo) */}
      <div>
        <p className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-navy-700 dark:text-white">
          <MdImage /> {uiText("Imagen reconstruida")}
        </p>
        {imgUrl ? (
          <KomaImageViewer imageUrl={imgUrl} />
        ) : (
          <p className="text-sm text-gray-500">{uiText("Sin imagen (reconstrucción no realizada).")}</p>
        )}
      </div>

      {/* Metadata */}
      <div>
        <p className="mb-2 text-sm font-semibold text-navy-700 dark:text-white">{uiText("Detalles")}</p>
        <MetaRow k="Job ID" v={job.job_id} />
        <MetaRow k="Secuencia" v={job.sequence ?? '—'} />
        <MetaRow k="Fantoma" v={job.phantom ?? '—'} />
        <MetaRow k="GPU" v={job.gpu_used ? 'Sí' : 'No (CPU)'} />
        <MetaRow k="Tiempo" v={`${job.elapsed_s} s`} />
        {job.recon?.reconSize && (
          <MetaRow k="Tamaño recon." v={`${job.recon.reconSize[0]}×${job.recon.reconSize[1]}`} />
        )}
        <MetaRow k="KomaMRI" v={job.koma_version} />
      </div>

      {/* Descargas */}
      {job.files?.length > 0 && (
        <div>
          <p className="mb-2 text-sm font-semibold text-navy-700 dark:text-white">{uiText("Descargas")}</p>
          <div className="flex flex-wrap gap-2">
            {[...job.files, 'console.log', 'metadata.json'].map((f) => (
              <a
                key={f}
                href={KomaService.fileUrl(job.output_dir, f)}
                target="_blank"
                rel="noopener noreferrer"
                download
                className="inline-flex items-center gap-1.5 rounded-lg border border-gray-200 px-3 py-1.5 text-xs font-medium text-navy-700 hover:border-brand-500 hover:text-brand-500 dark:border-navy-600 dark:text-white"
              >
                <MdDownload /> {f}
              </a>
            ))}
          </div>
        </div>
      )}

      <LiveLogTerminal job={job} />
    </div>
  );
}
