'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * CorticalAreaCalculator
 * ======================
 * Calculadora REACTIVA de área cortical en unidades físicas (mm² / cm²).
 *
 * El backend sólo aporta el número de píxeles seleccionados (`nPixels`); el
 * usuario introduce el FOV (mm) y los puntos por rayo (= tamaño de matriz de la
 * reconstrucción radial). El cálculo es 100 % en cliente y NO se persiste — sólo
 * se muestra. Al cerrar/recargar el panel los valores vuelven a sus defaults.
 *
 * Fórmula:
 *     pixel_spacing [mm/px] = FOV [mm] / puntos_por_rayo
 *     área [mm²]            = nPixels × pixel_spacing²
 *
 * Nota física: `pixel_spacing` se define por el tamaño de la matriz reconstruida
 * (en UTE radial, el nº de puntos de readout por spoke). Coincide con
 * `pixel_spacing = fov / max(height, width)` que la reconstrucción graba en el
 * DICOM (ver core/api_reconstruccion_radial/.../guardar.py).
 */

import { useMemo, useState } from 'react';
import { MdStraighten } from 'react-icons/md';

interface Props {
  /** Número de píxeles seleccionados que aporta el backend (cortical o ajustados). */
  nPixels: number;
  /** Etiqueta de la fuente del recuento (p. ej. "cortical" o "ajustados"). */
  pixelLabel?: string;
  /** Valor inicial de FOV en mm (default 256). */
  defaultFovMm?: number;
  /** Valor inicial de puntos por rayo / matriz (default 256). */
  defaultPointsPerRay?: number;
}

function fmt(v: number, digits: number): string {
  if (!Number.isFinite(v)) return '—';
  return v.toLocaleString(currentRegion(), {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export default function CorticalAreaCalculator({
  nPixels,
  pixelLabel = 'seleccionados',
  defaultFovMm = 256,
  defaultPointsPerRay = 256,
}: Props) {
  const uiText = useUiText();
  // Se guardan como string para permitir el campo vacío mientras se edita.
  const [fovMm, setFovMm] = useState<string>(String(defaultFovMm));
  const [pointsPerRay, setPointsPerRay] = useState<string>(String(defaultPointsPerRay));

  const result = useMemo(() => {
    const fov = parseFloat(fovMm);
    const pts = parseFloat(pointsPerRay);
    if (!Number.isFinite(fov) || fov <= 0 || !Number.isFinite(pts) || pts <= 0) {
      return null;
    }
    const pixelSpacing = fov / pts; // mm/px
    const areaMm2 = nPixels * pixelSpacing * pixelSpacing;
    return {
      pixelSpacing,
      areaMm2,
      areaCm2: areaMm2 / 100,
    };
  }, [fovMm, pointsPerRay, nPixels]);

  return (
    <div className="mt-3 rounded-md border border-indigo-200 bg-indigo-50/60 p-3 dark:border-indigo-800 dark:bg-indigo-900/20">
      <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-indigo-700 dark:text-indigo-300">
        <MdStraighten className="h-4 w-4" />
        {uiText("Calculadora de área cortical (reactiva, no se guarda)")}
      </div>

      <p className="mb-2 text-[11px] text-gray-600 dark:text-gray-400">
        {uiText("Píxeles")} {pixelLabel}:{' '}
        <strong className="font-mono text-gray-800 dark:text-gray-200">
          {nPixels.toLocaleString(currentRegion())}
        </strong>
      </p>

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-0.5 text-[11px] text-gray-600 dark:text-gray-300">
          FOV (mm)
          <input
            type="number"
            min={0}
            step="any"
            value={fovMm}
            onChange={(e) => setFovMm(e.target.value)}
            className="w-24 rounded border border-gray-300 bg-white px-2 py-1 text-sm dark:border-navy-600 dark:bg-navy-700 dark:text-white"
          />
        </label>
        <label className="flex flex-col gap-0.5 text-[11px] text-gray-600 dark:text-gray-300">
          {uiText("Puntos por rayo")}
          <input
            type="number"
            min={0}
            step="any"
            value={pointsPerRay}
            onChange={(e) => setPointsPerRay(e.target.value)}
            className="w-28 rounded border border-gray-300 bg-white px-2 py-1 text-sm dark:border-navy-600 dark:bg-navy-700 dark:text-white"
          />
        </label>
      </div>

      {result ? (
        <div className="mt-3 grid grid-cols-3 gap-2 text-center">
          <div className="rounded border border-gray-200 bg-white px-2 py-1.5 dark:border-navy-600 dark:bg-navy-800">
            <p className="text-[10px] text-gray-500 dark:text-gray-400">{uiText("Resolución")}</p>
            <p className="font-mono text-sm font-semibold text-gray-800 dark:text-gray-100">
              {fmt(result.pixelSpacing, 4)}
            </p>
            <p className="text-[9px] text-gray-400">mm/px</p>
          </div>
          <div className="rounded border border-indigo-300 bg-indigo-100 px-2 py-1.5 dark:border-indigo-700 dark:bg-indigo-900/40">
            <p className="text-[10px] text-indigo-600 dark:text-indigo-300">{uiText("Área")}</p>
            <p className="font-mono text-sm font-bold text-indigo-800 dark:text-indigo-200">
              {fmt(result.areaMm2, 2)}
            </p>
            <p className="text-[9px] text-indigo-500 dark:text-indigo-300/70">mm²</p>
          </div>
          <div className="rounded border border-gray-200 bg-white px-2 py-1.5 dark:border-navy-600 dark:bg-navy-800">
            <p className="text-[10px] text-gray-500 dark:text-gray-400">{uiText("Área")}</p>
            <p className="font-mono text-sm font-semibold text-gray-800 dark:text-gray-100">
              {fmt(result.areaCm2, 4)}
            </p>
            <p className="text-[9px] text-gray-400">cm²</p>
          </div>
        </div>
      ) : (
        <p className="mt-3 text-[11px] text-amber-600 dark:text-amber-400">
          {uiText("Introduce un FOV y unos puntos por rayo positivos para ver el área.")}
        </p>
      )}
    </div>
  );
}
