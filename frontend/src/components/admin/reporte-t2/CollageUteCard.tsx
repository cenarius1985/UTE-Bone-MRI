'use client';

import { useUiText, currentText } from 'components/Language';
/**
 * CollageUteCard — skill collage-ute en el reporte T2* (hojas SEPARADAS).
 *
 * Dos imágenes independientes, cada una en su hoja:
 *   1. PRIMER CORTE: primer eco ×4 (1024 px, sin distorsión, TE al pie).
 *   2. COLLAGE de N ecos (grilla auto-adaptativa; 12 → 3×4 canónico).
 * Fuente: .npy complejos de la recon (ventana global p99.5 del primer
 * eco), generadas por el backend en <algo>/png/collage/ (carpeta PROPIA:
 * png/magnitude/ lo lista el análisis T2* y un collage ahí lo contamina).
 *
 * El informe PDF lo arma el servidor y lleva el collage de la serie sólo si ya
 * está en disco: `onListo` le avisa al padre cuáles existen (o se acaban de
 * generar), para que avise cuando al PDF le va a faltar el collage.
 */

import { useCallback, useEffect, useState } from 'react';
import { MdCollections, MdCropOriginal, MdDownload, MdOpenInNew, MdRefresh } from 'react-icons/md';
import { ReconstruccionRadialService } from 'services/reconstruccion-radial.service';
import type { AnalysisHistoryItem } from 'types/tricomponent.types';

interface Props {
  meta: AnalysisHistoryItem | null;
  onListo?: (urls: { collage: string | null; primerCorte: string | null }) => void;
}

/**
 * «Tamaño real»: la hoja muestra la imagen al ancho del papel; el enlace la
 * abre a sus píxeles, para leer lo que al reducir se pierde. No se imprime.
 */
function enlaceTamanoReal(url: string) {
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      title={currentText("Abrir la imagen a su tamaño real en una pestaña nueva")}
      className="report-no-print ml-auto flex items-center gap-1 text-[11px] text-gray-400 hover:text-brand-500"
    >
      {currentText("tamaño real")} <MdOpenInNew className="h-3.5 w-3.5" />
    </a>
  );
}

export default function CollageUteCard({ meta, onListo }: Props) {
  const uiText = useUiText();
  const fecha = meta?.fecha_reconstruccion;
  const carpeta = meta?.carpeta_reconstruccion;
  const algoritmo = meta?.algoritmo || 'cs';

  const [urls, setUrls] = useState<{ collage: string | null; primerCorte: string | null }>(
    { collage: null, primerCorte: null });
  const [generando, setGenerando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const notificar = useCallback((u: { collage: string | null; primerCorte: string | null }) => {
    setUrls(u);
    onListo?.(u);
  }, [onListo]);

  // ¿Ya existen? (HEAD por nginx, sin bajar los PNG)
  const verificar = useCallback(async () => {
    if (!fecha || !carpeta) return;
    const head = async (tipo: 'collage' | 'primer_corte') => {
      try {
        const r = await fetch(
          ReconstruccionRadialService.urlCollageUte(fecha, carpeta, algoritmo, tipo),
          { method: 'HEAD' });
        return r.ok
          ? ReconstruccionRadialService.urlCollageUte(fecha, carpeta, algoritmo, tipo)
          : null;
      } catch { return null; }
    };
    const [collage, primerCorte] = await Promise.all([head('collage'), head('primer_corte')]);
    notificar({ collage, primerCorte });
  }, [fecha, carpeta, algoritmo, notificar]);

  useEffect(() => { verificar(); }, [verificar]);

  const generar = async () => {
    if (!carpeta || generando) return;
    setGenerando(true); setError(null);
    try {
      const res = await ReconstruccionRadialService.generarCollageUte(
        carpeta, algoritmo, fecha);
      notificar({ collage: res.urls.collage, primerCorte: res.urls.primer_corte });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally { setGenerando(false); }
  };

  if (!fecha || !carpeta) return null;

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <MdCollections className="h-5 w-5 text-brand-500" />
        <h3 className="text-base font-bold text-navy-700 dark:text-white">
          {uiText("Collage UTE — serie completa")}
        </h3>
        <span className="text-xs text-gray-400">
          {uiText("primer corte + collage de N ecos en hojas separadas (fuente: npy complejos, ventana global)")}
        </span>
        <div className="ml-auto flex items-center gap-2">
          {urls.collage && (
            <a href={urls.collage} download
               className="flex items-center gap-1 rounded-lg border border-gray-300 px-3 py-1.5 text-xs text-gray-600 hover:border-brand-400 dark:border-navy-700 dark:text-gray-300">
              <MdDownload className="h-4 w-4" /> PNGs
            </a>
          )}
          <button onClick={generar} disabled={generando}
                  className="flex items-center gap-1 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40 hover:opacity-90">
            <MdRefresh className={`h-4 w-4 ${generando ? 'animate-spin' : ''}`} />
            {generando ? uiText("Generando…") : urls.collage ? uiText("Regenerar") : uiText("Generar collage UTE")}
          </button>
        </div>
      </div>

      {error && (
        <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-600">{uiText(error)}</p>
      )}

      {/* ── Hoja 1: primer corte en grande (hoja propia también al imprimir) ── */}
      {urls.primerCorte ? (
        <figure className="report-page-break report-avoid-break flex flex-col gap-1">
          <figcaption className="flex items-center gap-1 text-xs font-medium text-gray-500">
            <MdCropOriginal className="h-3.5 w-3.5" /> {uiText("Hoja 1 — Primer corte (TE = 0.03 ms)")}
            {enlaceTamanoReal(urls.primerCorte)}
          </figcaption>
          <img src={urls.primerCorte} alt={uiText("Primer corte: eco TE 0.03 ms")}
               className="mx-auto h-auto w-auto max-w-full rounded-xl border border-gray-200 bg-white max-h-[80vh] print:max-h-none dark:border-navy-600" />
        </figure>
      ) : !error && (
        <p className="rounded-xl border border-dashed border-gray-300 dark:border-navy-600 px-4 py-5 text-center text-xs text-gray-400">
          {uiText("Aún no generado — pulsá «Generar collage UTE» (usa los .npy complejos del")} {algoritmo.toUpperCase()}{uiText(", calidad máxima, ~5 s; NO afecta la lista de imágenes del análisis).")}
        </p>
      )}

      {/* ── Hoja 2: collage de N ecos (hoja propia también al imprimir) ── */}
      {urls.collage && (
        <figure className="report-page-break report-avoid-break flex flex-col gap-1">
          <figcaption className="flex items-center gap-1 text-xs font-medium text-gray-500">
            <MdCollections className="h-3.5 w-3.5" /> {uiText("Hoja 2 — Collage serie completa (grilla auto-adaptativa)")}
            {enlaceTamanoReal(urls.collage)}
          </figcaption>
          <img src={urls.collage} alt={uiText("Collage UTE: serie de ecos")}
               className="mx-auto h-auto w-auto max-w-full rounded-xl border border-gray-200 bg-white max-h-[80vh] print:max-h-none dark:border-navy-600" />
        </figure>
      )}
    </section>
  );
}
