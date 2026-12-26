'use client';

import { useUiText } from 'components/Language';
/**
 * DicomSubjectSelector — Etapa 8 (3ª actualización: fuente DICOM).
 *
 * Lista los pacientes registrados que tienen .dcm en la categoría «Imágenes»
 * (registro-paciente) y, al elegir uno, sus archivos DICOM. Al seleccionar un
 * archivo, consulta su info (2D vs 3D, ejes, spacing) y la entrega al padre vía
 * onPicked → el padre muestra el DicomSliceSelector (Etapa 9).
 */

import { useEffect, useState } from 'react';
import { MdImage, MdPerson } from 'react-icons/md';

import { SegmentacionService } from 'services/segmentacion.service';
import type { DicomFile, DicomFileInfo, DicomSubject } from 'types/segmentacion.types';

interface Props {
  onPicked: (file: DicomFile, info: DicomFileInfo) => void;
  selectedFileId?: string | null;
  onError?: (msg: string) => void;
}

export default function DicomSubjectSelector({ onPicked, selectedFileId, onError }: Props) {
  const uiText = useUiText();
  const [subjects, setSubjects] = useState<DicomSubject[]>([]);
  const [codigo, setCodigo] = useState<string | null>(null);
  const [files, setFiles] = useState<DicomFile[]>([]);
  const [loadingFiles, setLoadingFiles] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    SegmentacionService.listDicomSubjects()
      .then((r) => setSubjects(r.subjects))
      .catch((e) => onError?.(e instanceof Error ? e.message : String(e)));
  }, [onError]);

  const pickSubject = (c: string) => {
    setCodigo(c);
    setFiles([]);
    setLoadingFiles(true);
    SegmentacionService.listDicomFiles(c)
      .then((r) => setFiles(r.files))
      .catch((e) => onError?.(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoadingFiles(false));
  };

  const pickFile = (f: DicomFile) => {
    setBusyId(f.file_id);
    SegmentacionService.getDicomFileInfo(f.file_id)
      .then((info) => onPicked(f, info))
      .catch((e) => onError?.(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusyId(null));
  };

  return (
    <div className="space-y-3">
      <div className="text-sm font-medium text-navy-700 dark:text-white">{uiText("Sujeto (paciente registrado)")}</div>
      <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
        {subjects.map((s) => (
          <button
            key={s.codigo_estudio}
            onClick={() => pickSubject(s.codigo_estudio)}
            className={`rounded-md border p-2 text-left text-sm ${
              codigo === s.codigo_estudio ? 'border-brand-500 bg-brand-50' : 'border-gray-200 dark:border-navy-600'
            }`}
          >
            <div className="flex items-center gap-1 font-medium text-navy-700 dark:text-white">
              <MdPerson className="h-4 w-4" />
              {s.codigo_estudio}
            </div>
            <div className="text-xs text-gray-500">{s.sitio_anatomico ?? '—'} · {s.n_dicom} DICOM</div>
          </button>
        ))}
        {subjects.length === 0 && (
          <p className="text-sm text-gray-500">
            {uiText("No hay pacientes con imágenes DICOM cargadas (categoría «Imágenes» en registro-paciente).")}
          </p>
        )}
      </div>

      {codigo && (
        <div>
          <div className="mb-1 text-sm font-medium text-navy-700 dark:text-white">{uiText("Archivo DICOM")}</div>
          {loadingFiles && <p className="text-sm text-gray-500">{uiText("Cargando…")}</p>}
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {files.map((f) => (
              <button
                key={f.file_id}
                onClick={() => pickFile(f)}
                disabled={busyId === f.file_id}
                className={`flex items-center gap-2 rounded-md border p-2 text-left text-sm disabled:opacity-50 ${
                  selectedFileId === f.file_id ? 'border-brand-500 bg-brand-50' : 'border-gray-200 dark:border-navy-600'
                }`}
              >
                <MdImage className="h-4 w-4 shrink-0 text-brand-500" />
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium text-navy-700 dark:text-white">{f.nombre_original ?? f.file_id}</div>
                  <div className="text-xs text-gray-500">
                    {f.grupo ?? '—'}
                    {f.size_bytes ? ` · ${(f.size_bytes / 1e6).toFixed(1)} MB` : ''}
                  </div>
                </div>
                {busyId === f.file_id && <span className="text-xs text-gray-400">…</span>}
              </button>
            ))}
            {!loadingFiles && files.length === 0 && (
              <p className="text-sm text-gray-500">{uiText("Este sujeto no tiene .dcm en «Imágenes».")}</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
