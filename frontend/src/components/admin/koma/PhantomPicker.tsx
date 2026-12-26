'use client';

import { useUiText } from 'components/Language';
/**
 * PhantomPicker — Paso 2. Selección del fantoma.
 * Fantomas predefinidos (GET /phantoms) o subir uno JEMRIS .h5 (POST /phantoms/upload).
 * Incluye preview del mapa (T1/T2/ρ) vía POST /phantoms/preview (Fase E).
 */

import { useEffect, useRef, useState } from 'react';
import { MdPerson, MdImage, MdUploadFile } from 'react-icons/md';

import { KomaService } from 'services/koma.service';
import type { PhantomSpec, PhantomType } from 'types/koma.types';
import PlotlyView from 'components/admin/koma/PlotlyView';

interface Props {
  value: PhantomSpec;
  onChange: (p: PhantomSpec) => void;
}

const LABELS: Record<string, string> = {
  brain2D: 'Cerebro 2D — rápido, ideal para pruebas',
  brain3D: 'Cerebro 3D — más pesado (volumétrico)',
  pelvis2D: 'Pelvis 2D',
  brainUTE2D: 'Cerebro UTE 2D — adaptado para secuencias UTE (T2* corto)',
};

export default function PhantomPicker({ value, onChange }: Props) {
  const uiText = useUiText();
  const [phantoms, setPhantoms] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  // Preview (Fase E)
  const [mapName, setMapName] = useState('T1');
  const [fig, setFig] = useState<{ data: any[]; layout: any } | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);

  // Subida .h5 (Fase E)
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  useEffect(() => {
    KomaService.listPhantoms()
      .then((r) => setPhantoms(r.phantoms))
      .catch((e) => setError(e.message));
  }, []);

  // Reset del preview al cambiar de fantoma
  useEffect(() => {
    setFig(null);
    setPreviewError(null);
  }, [value.type, value.id]);

  const loadPreview = async (mapOverride?: string) => {
    const m = mapOverride ?? mapName;
    setPreviewLoading(true);
    setPreviewError(null);
    setFig(null);
    try {
      const r = await KomaService.phantomPreview(value, m);
      if (r.error) setPreviewError(r.error);
      else if (r.figure) setFig(r.figure);
    } catch (e: any) {
      setPreviewError(e.message);
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleUpload = async (file: File) => {
    setUploading(true);
    setUploadError(null);
    try {
      const r = await KomaService.uploadPhantom(file);
      onChange({ type: 'upload', id: r.id, name: r.name });
    } catch (e: any) {
      setUploadError(e.message);
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-gray-600 dark:text-gray-400">
        {uiText("Elige el modelo numérico a simular (mapas T1/T2/densidad de protones).")}
      </p>
      {error && <p className="text-sm text-red-600">Error: {uiText(error)}</p>}

      <div className="flex flex-col gap-2">
        {phantoms.map((p) => (
          <label
            key={p}
            className={`flex cursor-pointer items-center gap-3 rounded-xl border px-4 py-3 transition-colors ${
              value.type === p
                ? 'border-brand-500 bg-brand-50 dark:bg-navy-700'
                : 'border-gray-200 hover:border-brand-300 dark:border-navy-600'
            }`}
          >
            <input
              type="radio"
              name="phantom"
              checked={value.type === p}
              onChange={() => onChange({ type: p as PhantomType })}
              className="accent-brand-500"
            />
            <MdPerson className="h-5 w-5 text-brand-500" />
            <div>
              <p className="text-sm font-semibold text-navy-700 dark:text-white">{p}</p>
              <p className="text-xs text-gray-500">{uiText(LABELS[p]) ?? ''}</p>
            </div>
          </label>
        ))}
        {phantoms.length === 0 && !error && (
          <p className="text-sm text-gray-500">{uiText("Cargando fantomas…")}</p>
        )}

        {/* Subir fantoma JEMRIS .h5 */}
        <div
          className={`rounded-xl border px-4 py-3 ${
            value.type === 'upload'
              ? 'border-brand-500 bg-brand-50 dark:bg-navy-700'
              : 'border-gray-200 dark:border-navy-600'
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-2 text-sm font-semibold text-navy-700 dark:text-white">
              <MdUploadFile className="h-5 w-5 text-brand-500" /> {uiText("Subir fantoma JEMRIS (.h5)")}
            </span>
            <button
              onClick={() => fileRef.current?.click()}
              disabled={uploading}
              className="rounded-lg border border-gray-200 px-3 py-1.5 text-xs font-medium text-brand-500 hover:border-brand-500 disabled:opacity-40 dark:border-navy-600"
            >
              {uploading ? uiText("Subiendo…") : uiText("Elegir .h5")}
            </button>
            <input
              ref={fileRef}
              type="file"
              accept=".h5"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) handleUpload(f);
                e.target.value = '';
              }}
            />
          </div>
          {value.type === 'upload' && value.name && (
            <p className="mt-2 text-xs text-green-600">{uiText("Fantoma cargado:")} {value.name}</p>
          )}
          {uploadError && <p className="mt-2 text-xs text-red-600">Error: {uploadError}</p>}
        </div>
      </div>

      {/* Preview del mapa del fantoma */}
      <div className="border-t border-gray-100 pt-3 dark:border-navy-700">
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={mapName}
            onChange={(e) => {
              const m = e.target.value;
              setMapName(m);
              if (fig) loadPreview(m); // recarga automática si ya hay un mapa mostrado
            }}
            className="rounded-xl border border-gray-200 px-3 py-1.5 text-sm dark:border-navy-600 dark:bg-navy-800 dark:text-white"
          >
            <option value="T1">T1</option>
            <option value="T2">T2</option>
            <option value="ρ">{uiText("ρ (densidad)")}</option>
          </select>
          <button
            onClick={() => loadPreview()}
            disabled={previewLoading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-gray-200 px-3 py-1.5 text-sm font-medium text-navy-700 hover:border-brand-500 hover:text-brand-500 disabled:opacity-40 dark:border-navy-600 dark:text-white"
          >
            <MdImage /> {previewLoading ? uiText("Generando…") : uiText("Ver mapa del fantoma")}
          </button>
        </div>
        {previewError && <p className="mt-2 text-sm text-red-600">Error: {previewError}</p>}
        {fig && (
          <div className="mt-3">
            <PlotlyView
              key={`${value.type}-${value.id ?? ''}-${mapName}`}
              data={fig.data}
              layout={fig.layout}
              style={{ height: 360 }}
            />
          </div>
        )}
      </div>
    </div>
  );
}
