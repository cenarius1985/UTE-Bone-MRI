'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * AreaPanel
 * =========
 * Panel de "Mediciones" compartido (Etapa 9): un único FOV (mm) + Nx para área y
 * grosor. Muestra un PREVIEW REACTIVO del área cortical y medular a partir de los
 * píxeles que aporta el backend, reutilizando la fórmula de
 * `mapas-t2/CorticalAreaCalculator`:
 *
 *     pixel_spacing [mm/px] = FOV / Nx
 *     área [mm²]            = nPixels × pixel_spacing²
 *
 * El botón "Calcular y guardar área" llama a `POST /mask/{id}/area` (persiste en
 * el backend). El FOV/Nx vive en el componente padre (estado único) para que el
 * grosor use exactamente los mismos valores.
 */

import { useMemo } from 'react';
import { MdStraighten, MdSave } from 'react-icons/md';

import type { AreaResponse } from 'types/segmentacion.types';

interface Props {
  fovMm: string;
  nx: string;
  onFovChange: (v: string) => void;
  onNxChange: (v: string) => void;
  corticalPx: number | null;     // px de la máscara cortical (del confirmResp/área)
  marrowPx: number | null;       // px de la médula (cavidad)
  onCompute: () => void;         // dispara POST /mask/{id}/area
  area: AreaResponse | null;     // resultado persistido (tras "Calcular")
  busy?: boolean;
  dicomSpacing?: number[] | null; // [row,col] del header (modo DICOM → oculta FOV/Nx)
}

function fmt(v: number | null | undefined, digits: number): string {
  if (v == null || !Number.isFinite(v)) return '—';
  return v.toLocaleString(currentRegion(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export default function AreaPanel({
  fovMm, nx, onFovChange, onNxChange, corticalPx, marrowPx, onCompute, area, busy = false,
  dicomSpacing = null,
}: Props) {
  const uiText = useUiText();
  const fov = parseFloat(fovMm);
  const nxVal = parseInt(nx, 10);
  const pixelSpacing = fov > 0 && nxVal > 0 ? fov / nxVal : null;
  const isDicom = !!(dicomSpacing && dicomSpacing.length === 2);
  // Área por píxel: DICOM = row×col (header, posiblemente anisótropo); UTE = (FOV/Nx)².
  const pxArea = isDicom
    ? (dicomSpacing as number[])[0] * (dicomSpacing as number[])[1]
    : (pixelSpacing != null ? pixelSpacing * pixelSpacing : null);
  const canCompute = corticalPx != null && (isDicom || pixelSpacing != null);

  // Preview reactivo en cliente (no persiste) a partir de los px del backend.
  const preview = useMemo(() => {
    if (pxArea == null) return null;
    const corMm2 = corticalPx != null ? corticalPx * pxArea : null;
    const marMm2 = marrowPx != null ? marrowPx * pxArea : null;
    return { corMm2, marMm2 };
  }, [pxArea, corticalPx, marrowPx]);

  const Row = ({ label, px, mm2, accent }: {
    label: string; px: number | null; mm2: number | null; accent?: boolean;
  }) => (
    <div className={`grid grid-cols-4 gap-2 rounded border px-2 py-1.5 text-center ${
      accent ? 'border-indigo-300 bg-indigo-100 dark:border-indigo-700 dark:bg-indigo-900/40'
        : 'border-gray-200 bg-white dark:border-navy-600 dark:bg-navy-800'}`}>
      <div className="text-left text-xs font-medium text-gray-700 dark:text-gray-200">{uiText(label)}</div>
      <div><p className="text-[9px] text-gray-400">px</p><p className="font-mono text-sm">{fmt(px, 0)}</p></div>
      <div><p className="text-[9px] text-gray-400">mm²</p><p className="font-mono text-sm font-semibold">{fmt(mm2, 2)}</p></div>
      <div><p className="text-[9px] text-gray-400">cm²</p><p className="font-mono text-sm">{fmt(mm2 != null ? mm2 / 100 : null, 4)}</p></div>
    </div>
  );

  // Si hay resultado persistido, mostrarlo; si no, el preview reactivo.
  const corMm2 = area ? area.area_cortical_mm2 : preview?.corMm2 ?? null;
  const marMm2 = area ? area.area_marrow_mm2 : preview?.marMm2 ?? null;
  const corPx = area ? area.area_cortical_px : corticalPx;
  const marPx = area ? area.area_marrow_px : marrowPx;

  return (
    <div className="rounded-md border border-indigo-200 bg-indigo-50/60 p-3 dark:border-indigo-800 dark:bg-indigo-900/20">
      <div className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-indigo-700 dark:text-indigo-300">
        <MdStraighten className="h-4 w-4" /> {uiText("Mediciones — área y grosor")}
      </div>

      {isDicom ? (
        <p className="text-xs text-gray-600 dark:text-gray-300">
          {uiText("Tamaño de píxel (DICOM, del header):")}{' '}
          <b>{(dicomSpacing as number[])[0].toFixed(4)} × {(dicomSpacing as number[])[1].toFixed(4)} mm</b>
          {' '}{uiText("· el mismo spacing se usa para el grosor (sin FOV/Nx manual).")}
        </p>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2">
            <label className="text-sm">FOV (mm)
              <input type="number" min={1} step="any" value={fovMm}
                onChange={(e) => onFovChange(e.target.value)}
                className="mt-1 w-full rounded border px-2 py-1 dark:bg-navy-800" />
            </label>
            <label className="text-sm">{uiText("Nx (puntos por rayo)")}
              <input type="number" min={1} value={nx} placeholder="500"
                onChange={(e) => onNxChange(e.target.value)}
                className="mt-1 w-full rounded border px-2 py-1 dark:bg-navy-800" />
            </label>
          </div>
          <p className="mt-1 text-xs text-gray-500">
            {uiText("Tamaño de píxel = FOV / Nx =")} {pixelSpacing ? `${pixelSpacing.toFixed(4)} mm/px` : '—'}
            {' '}{uiText("· el mismo valor se usa para el grosor.")}
          </p>
        </>
      )}

      <div className="mt-2 space-y-1.5">
        <Row label={uiText("Hueso cortical")} px={corPx} mm2={corMm2} accent />
        <Row label={uiText("Médula ósea")} px={marPx} mm2={marMm2} />
      </div>

      <div className="mt-2 flex items-center gap-2">
        <button type="button" onClick={onCompute} disabled={busy || !canCompute}
          className="inline-flex items-center gap-1 rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-40">
          <MdSave /> {busy ? uiText("Calculando…") : uiText("Calcular y guardar área")}
        </button>
        {area && (
          <span className="text-xs text-green-700 dark:text-green-400">
            {uiText("Guardada · cortical")} {fmt(area.area_cortical_mm2, 2)} {uiText("mm² · médula")} {fmt(area.area_marrow_mm2, 2)} mm²
          </span>
        )}
        {!area && (
          <span className="text-[11px] text-gray-400">{uiText("Preview reactivo; pulsa para persistir.")}</span>
        )}
      </div>
    </div>
  );
}
