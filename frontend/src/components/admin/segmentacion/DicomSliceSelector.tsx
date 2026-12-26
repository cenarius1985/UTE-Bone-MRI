'use client';

import { useUiText } from 'components/Language';
/**
 * DicomSliceSelector — Etapa 9 (3ª actualización: fuente DICOM).
 *
 * Para un volumen T1 3D (multiframe): pestañas de eje (axial/coronal/sagital) +
 * slider de corte con preview en vivo (servido por la API; el volumen se decodifica
 * y cachea una sola vez en el backend). Para un localizer 2D: muestra la imagen y
 * permite usarla directamente (sin selección de corte).
 *
 * «Usar este corte» materializa el corte como un job src_ (image.png 16-bit) y lo
 * entrega al padre vía onMaterialized → a partir de ahí el protocolo de segmentación
 * (metaheurístico o manual) es idéntico al de la reconstrucción UTE.
 */

import { useEffect, useState } from 'react';

import { SegmentacionService } from 'services/segmentacion.service';
import type { DicomFile, DicomFileInfo, MaterializeResponse, SliceAxis } from 'types/segmentacion.types';

const AXES: { key: SliceAxis; label: string }[] = [
  { key: 'axial', label: 'Axial' },
  { key: 'coronal', label: 'Coronal' },
  { key: 'sagital', label: 'Sagital' },
];

interface Props {
  file: DicomFile;
  info: DicomFileInfo;
  onMaterialized: (res: MaterializeResponse) => void;
  onError?: (msg: string) => void;
}

export default function DicomSliceSelector({ file, info, onMaterialized, onError }: Props) {
  const uiText = useUiText();
  const [eje, setEje] = useState<SliceAxis>('axial');
  const nCortes = info.es_3d ? info.ejes?.[eje]?.n_cortes ?? 1 : 1;
  const [indice, setIndice] = useState(0);
  const [busy, setBusy] = useState(false);

  // Al cambiar de eje, centrar el corte por defecto.
  useEffect(() => {
    setIndice(Math.floor(nCortes / 2));
  }, [eje, nCortes]);

  const previewUrl = info.es_3d
    ? SegmentacionService.dicomPreviewUrl(file.file_id, eje, indice)
    : SegmentacionService.dicomPreviewUrl(file.file_id, 'axial', 0);

  const spacing = info.es_3d ? info.ejes?.[eje]?.pixel_spacing : info.pixel_spacing;

  const materialize = () => {
    setBusy(true);
    SegmentacionService.materializeDicom(file.file_id, info.es_3d ? { eje, indice } : {})
      .then(onMaterialized)
      .catch((e) => onError?.(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };

  return (
    <div className="space-y-3 rounded-md border border-gray-200 p-3 dark:border-navy-600">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span
          className={`rounded px-2 py-0.5 font-medium ${
            info.es_3d ? 'bg-indigo-100 text-indigo-700' : 'bg-emerald-100 text-emerald-700'
          }`}
        >
          {info.es_3d
            ? uiText("Volumen 3D {{0}}", info.volumen_shape?.join('×') ?? '')
            : `Localizer 2D ${info.image_shape?.join('×') ?? ''}`}
        </span>
        {info.modality && <span className="text-gray-500">{info.modality}</span>}
        {spacing && (
          <span className="text-gray-500">spacing {spacing.map((v) => v.toFixed(3)).join(' × ')} mm</span>
        )}
      </div>

      {info.es_3d && (
        <>
          <div className="inline-flex rounded-md border border-gray-300 p-0.5 dark:border-navy-600">
            {AXES.map((a) => (
              <button
                key={a.key}
                onClick={() => setEje(a.key)}
                className={`rounded px-3 py-1 text-sm font-medium transition ${
                  eje === a.key ? 'bg-brand-500 text-white' : 'text-gray-600 hover:bg-gray-50 dark:text-gray-300'
                }`}
              >
                {uiText(a.label)} <span className="text-xs opacity-70">({info.ejes?.[a.key]?.n_cortes ?? 0})</span>
              </button>
            ))}
          </div>
          <label className="block text-sm">
            <span className="flex justify-between">
              {uiText("Corte")} <b>{indice} / {Math.max(0, nCortes - 1)}</b>
            </span>
            <input
              type="range"
              min={0}
              max={Math.max(0, nCortes - 1)}
              value={indice}
              onChange={(e) => setIndice(Number(e.target.value))}
              className="mt-1 w-full"
            />
          </label>
        </>
      )}

      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={previewUrl}
        alt={uiText("preview del corte DICOM")}
        className="max-w-[460px] rounded border border-gray-200 dark:border-navy-600"
      />

      <div>
        <button
          onClick={materialize}
          disabled={busy}
          className="rounded-md bg-brand-500 px-3 py-2 text-sm font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {busy ? uiText("Preparando…") : info.es_3d ? uiText("Usar este corte →") : uiText("Usar imagen →")}
        </button>
      </div>
    </div>
  );
}
