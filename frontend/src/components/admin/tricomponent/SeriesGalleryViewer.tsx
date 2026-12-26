'use client';

import { useUiText } from 'components/Language';
/**
 * SeriesGalleryViewer
 * ===================
 * Carrusel para recorrer la serie de imágenes (los distintos TEs) con flechas /
 * teclado ← →, ver el TE de cada una y una tira de miniaturas. Sirve para
 * inspeccionar visualmente si el paciente se movió entre ecos y decidir si
 * activar la alineación ECC.
 */

import { useEffect, useMemo, useState } from 'react';
import { MdChevronLeft, MdChevronRight } from 'react-icons/md';

interface GalleryImage {
  filename: string;
  te_us: number | null;
}

interface Props {
  images: GalleryImage[];
  urlFor: (filename: string) => string;
  /** Ancho de la imagen grande en px (por defecto 420 ≈ 3-4× la miniatura vieja). */
  widthPx?: number;
}

export default function SeriesGalleryViewer({ images, urlFor, widthPx = 420 }: Props) {
  const uiText = useUiText();
  // Orden temporal por TE ascendente (secuencia de ecos).
  const ordered = useMemo(
    () => [...images].sort((a, b) => (a.te_us ?? 0) - (b.te_us ?? 0)),
    [images],
  );
  const n = ordered.length;
  const [i, setI] = useState(0);

  useEffect(() => { if (i >= n && n > 0) setI(0); }, [n, i]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowLeft') { e.preventDefault(); setI(x => (x - 1 + n) % n); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); setI(x => (x + 1) % n); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [n]);

  if (n === 0) return null;
  const img = ordered[Math.min(i, n - 1)];

  const arrowBtn =
    'shrink-0 rounded-full border border-gray-200 p-1 text-gray-600 hover:bg-gray-100 ' +
    'dark:border-navy-600 dark:text-gray-300 dark:hover:bg-navy-700';

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <button onClick={() => setI(x => (x - 1 + n) % n)} title={uiText("Anterior (←)")} className={arrowBtn}>
          <MdChevronLeft className="h-6 w-6" />
        </button>
        <div className="overflow-auto rounded-lg bg-black">
          <img
            src={urlFor(img.filename)}
            alt={img.te_us != null ? `TE ${img.te_us} µs` : img.filename}
            style={{ width: widthPx, height: 'auto', display: 'block', imageRendering: 'pixelated' }}
            className="mx-auto"
          />
        </div>
        <button onClick={() => setI(x => (x + 1) % n)} title={uiText("Siguiente (→)")} className={arrowBtn}>
          <MdChevronRight className="h-6 w-6" />
        </button>
      </div>

      <div className="flex items-center justify-between text-xs text-gray-500">
        <span className="font-medium">{img.te_us != null ? `TE ${img.te_us} µs` : img.filename}</span>
        <span>{i + 1} / {n}</span>
      </div>

      {/* Tira de miniaturas para saltar directo */}
      <div className="flex gap-1 overflow-x-auto pb-1">
        {ordered.map((im, idx) => (
          <button
            key={im.filename}
            onClick={() => setI(idx)}
            title={im.te_us != null ? `TE ${im.te_us} µs` : im.filename}
            className={`shrink-0 rounded border-2 ${idx === i ? 'border-brand-500' : 'border-transparent'}`}
          >
            <img
              src={urlFor(im.filename)}
              alt=""
              style={{ width: 40, height: 40, imageRendering: 'pixelated' }}
              className="rounded bg-black object-contain"
            />
          </button>
        ))}
      </div>

      <p className="text-[11px] text-gray-400">
        {uiText("Pasa las imágenes con ← → (o las miniaturas) para ver si el paciente se movió entre ecos y decidir si activar la alineación ECC.")}
      </p>
    </div>
  );
}
