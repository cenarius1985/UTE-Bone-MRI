'use client';

import { useUiText } from 'components/Language';
/**
 * SequencePicker — Paso 3. Selección de la secuencia.
 * Opción A: secuencia EPI de ejemplo de KomaMRI (source: 'default').
 * Opción B: una .seq Pulseq del volumen ./resultados/secuencias (GET /sequences),
 *           las que genera el módulo de Secuencias UTE.
 */

import { useEffect, useRef, useState } from 'react';
import { MdBolt, MdRefresh, MdShowChart, MdUploadFile } from 'react-icons/md';

import { KomaService } from 'services/koma.service';
import type { SequencePlotsResponse, SequenceSpec } from 'types/koma.types';
import PlotlyView from 'components/admin/koma/PlotlyView';

import EpiControls, { smallEpi } from './EpiControls';

interface Props {
  epiReady: boolean;
  onReady: (ready: boolean) => void;
  value: SequenceSpec;
  onChange: (s: SequenceSpec) => void;
}

export default function SequencePicker({ value, onChange, epiReady, onReady }: Props) {
  const uiText = useUiText();
  const [sequences, setSequences] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = () => {
    setLoading(true);
    KomaService.listSequences()
      .then((r) => setSequences(r.sequences))
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  };

  useEffect(load, []);

  // Subida de .seq (Fase E)
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadedName, setUploadedName] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const handleUpload = async (file: File) => {
    setUploading(true);
    setUploadError(null);
    try {
      const r = await KomaService.uploadSequence(file);
      setUploadedName(r.name);
      onChange({ source: 'upload', path: r.path });
    } catch (e: any) {
      setUploadError(e.message);
    } finally {
      setUploading(false);
    }
  };

  const mode = value.source;

  // ── Plots (Fase C) ──
  const [plots, setPlots] = useState<SequencePlotsResponse | null>(null);
  const [plotsLoading, setPlotsLoading] = useState(false);
  const [plotsError, setPlotsError] = useState<string | null>(null);

  const loadPlots = async () => {
    setPlotsLoading(true);
    setPlotsError(null);
    setPlots(null);
    try {
      const r = await KomaService.sequencePlots(value);
      if (r.error) setPlotsError(r.error);
      else setPlots(r);
    } catch (e: any) {
      setPlotsError(e.message);
    } finally {
      setPlotsLoading(false);
    }
  };

  // Reset de plots al cambiar de secuencia
  useEffect(() => {
    setPlots(null);
    setPlotsError(null);
  }, [value.source, value.path, value.params]);

  const canPlot = mode === 'default' || (mode === 'epi_blipped' && epiReady) || !!value.path;
  const [epi, setEpi] = useState<Awaited<ReturnType<typeof KomaService.exportEpi>>>();
  const [exporting, setExporting] = useState(false);
  const [exportFailed, setExportFailed] = useState(false);
  const params = value.params ?? smallEpi;
  const exportEpi = async () => {
    setExporting(true);
    setExportFailed(false);
    try {
      setEpi(await KomaService.exportEpi(params));
    } catch {
      setExportFailed(true);
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-gray-600 dark:text-gray-400">
        {uiText("Elige la secuencia a simular.")}
      </p>

      {/* Opción EPI de ejemplo */}
      <label
        className={`flex cursor-pointer items-center gap-3 rounded-xl border px-4 py-3 ${
          mode === 'default'
            ? 'border-brand-500 bg-brand-50 dark:bg-navy-700'
            : 'border-gray-200 dark:border-navy-600'
        }`}
      >
        <input
          type="radio"
          name="seqmode"
          checked={mode === 'default'}
          onChange={() => onChange({ source: 'default' })}
          className="accent-brand-500"
        />
        <MdBolt className="h-5 w-5 text-brand-500" />
        <div>
          <p className="text-sm font-semibold text-navy-700 dark:text-white">{uiText("EPI de ejemplo")}</p>
          <p className="text-xs text-gray-500">{uiText("PulseDesigner.EPI_example() — rápido, sin archivos")}</p>
        </div>
      </label>

      <div className={`rounded-xl border px-4 py-3 ${mode === 'epi_blipped'
        ? 'border-brand-500 bg-brand-50 dark:bg-navy-700'
        : 'border-gray-200 dark:border-navy-600'}`}>
        <label className="flex cursor-pointer items-center gap-3">
          <input type="radio" name="seqmode" checked={mode === 'epi_blipped'}
            disabled={exporting}
            onChange={() => { onReady(false); setEpi(undefined); onChange({ source: 'epi_blipped', params: smallEpi }); }}
            className="accent-brand-500" />
          <MdBolt className="h-5 w-5 text-brand-500" />
          <span className="text-sm font-semibold text-navy-700 dark:text-white">
            EPI Blipped · Julia/KomaMRI
            <span className="block text-xs font-normal text-gray-500">{uiText("Parámetros de adquisición y límites de gradiente")}</span>
          </span>
        </label>
        {mode === 'epi_blipped' && (
          <div className="mt-3 flex flex-wrap gap-3 text-sm text-brand-500">
            <EpiControls value={params} disabled={exporting || plotsLoading} onReady={onReady}
              onChange={(next) => {
                onReady(false);
                setEpi(undefined);
                setExportFailed(false);
                onChange({ source: 'epi_blipped', params: next });
              }} />
            {epi ? (
              <>
                <a download href={epi.seq_url}>EPI Blipped (.seq)</a>
                <a download href={epi.trajectory_url}>k-space (.npz)</a>
                <a download href={epi.metadata_url}>JSON</a>
              </>
            ) : (
              <button type="button" disabled={exporting || !epiReady} onClick={exportEpi}>
                {exporting ? uiText("Generando EPI…") : uiText("Exportar protocolo EPI")}
              </button>
            )}
            {exportFailed && <span role="alert" className="text-red-500">{uiText("No se pudo generar la secuencia EPI.")}</span>}
          </div>
        )}
      </div>

      {/* Opción .seq del volumen */}
      <div
        className={`rounded-xl border px-4 py-3 ${
          mode === 'secuencias'
            ? 'border-brand-500 bg-brand-50 dark:bg-navy-700'
            : 'border-gray-200 dark:border-navy-600'
        }`}
      >
        <div className="flex items-center justify-between">
          <label className="flex cursor-pointer items-center gap-3">
            <input
              type="radio"
              name="seqmode"
              checked={mode === 'secuencias'}
              onChange={() =>
                onChange({ source: 'secuencias', path: sequences[0] ?? '' })
              }
              className="accent-brand-500"
            />
            <span className="text-sm font-semibold text-navy-700 dark:text-white">
              {uiText("Secuencia .seq generada (UTE)")}
            </span>
          </label>
          <button
            onClick={load}
            className="flex items-center gap-1 text-xs text-brand-500 hover:underline"
            title={uiText("Recargar lista")}
          >
            <MdRefresh /> {loading ? uiText("Cargando…") : uiText("Actualizar")}
          </button>
        </div>

        {mode === 'secuencias' && (
          <div className="mt-3">
            {error && <p className="text-sm text-red-600">Error: {uiText(error)}</p>}
            {sequences.length === 0 && !error ? (
              <p className="text-sm text-gray-500">
                {uiText("No hay secuencias en ./resultados/secuencias. Genera una en el módulo \"Secuencias UTE\".")}
              </p>
            ) : (
              <select
                value={value.path ?? ''}
                onChange={(e) => onChange({ source: 'secuencias', path: e.target.value })}
                className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-navy-600 dark:bg-navy-800 dark:text-white"
              >
                {sequences.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            )}
          </div>
        )}
      </div>

      {/* Opción subir .seq (Fase E) */}
      <div
        className={`rounded-xl border px-4 py-3 ${
          mode === 'upload'
            ? 'border-brand-500 bg-brand-50 dark:bg-navy-700'
            : 'border-gray-200 dark:border-navy-600'
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="flex items-center gap-2 text-sm font-semibold text-navy-700 dark:text-white">
            <MdUploadFile className="h-5 w-5 text-brand-500" /> {uiText("Subir un archivo .seq")}
          </span>
          <button
            onClick={() => fileRef.current?.click()}
            disabled={uploading}
            className="rounded-lg border border-gray-200 px-3 py-1.5 text-xs font-medium text-brand-500 hover:border-brand-500 disabled:opacity-40 dark:border-navy-600"
          >
            {uploading ? uiText("Subiendo…") : uiText("Elegir archivo")}
          </button>
          <input
            ref={fileRef}
            type="file"
            accept=".seq"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) handleUpload(f);
              e.target.value = '';
            }}
          />
        </div>
        {uploadedName && mode === 'upload' && (
          <p className="mt-2 text-xs text-green-600">Subido: {uploadedName}</p>
        )}
        {uploadError && <p className="mt-2 text-xs text-red-600">Error: {uploadError}</p>}
      </div>

      {/* ── Gráficos de la secuencia (Fase C) ── */}
      <div className="border-t border-gray-100 pt-3 dark:border-navy-700">
        <button
          onClick={loadPlots}
          disabled={!canPlot || plotsLoading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-gray-200 px-3 py-1.5 text-sm font-medium text-navy-700 hover:border-brand-500 hover:text-brand-500 disabled:opacity-40 dark:border-navy-600 dark:text-white"
        >
          <MdShowChart /> {plotsLoading ? uiText("Generando gráficos…") : uiText("Ver gráficos (secuencia y k-space)")}
        </button>

        {plotsError && <p className="mt-2 text-sm text-red-600">Error: {plotsError}</p>}

        {plots && (
          <div className="mt-4 flex flex-col gap-5">
            {plots.seq ? (
              <div>
                <p className="mb-1 text-xs font-semibold text-gray-500">{uiText("Diagrama de secuencia")}</p>
                <PlotlyView key={`seq-${plots.sequence ?? ''}`} data={plots.seq.data} layout={plots.seq.layout} style={{ height: 380 }} />
              </div>
            ) : (
              plots.seq_error && <p className="text-xs text-red-500">{uiText("Secuencia:")} {plots.seq_error}</p>
            )}
            {plots.kspace ? (
              <div>
                <p className="mb-1 text-xs font-semibold text-gray-500">{uiText("Trayectoria k-space")}</p>
                <PlotlyView key={`ksp-${plots.sequence ?? ''}`} data={plots.kspace.data} layout={plots.kspace.layout} style={{ height: 420 }} />
              </div>
            ) : (
              plots.kspace_error && <p className="text-xs text-red-500">k-space: {plots.kspace_error}</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
