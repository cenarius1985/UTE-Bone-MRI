'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * AlignSpaceBanner
 * ================
 * Advertencia que informa en qué espacio se procesa la serie: CRUDA (sin
 * alinear) o ALINEADA. Se usa tanto en la ROI clásica como en el modo Mapa T2.
 *
 * - Crudo: el paciente no se movió / el usuario decidió no alinear → la imagen
 *   pasa tal cual (sin manipularla, menos sesgo en el ajuste de relajación).
 * - Alineado: muestra el detalle técnico real leído del backend (método ECC,
 *   desplazamiento promedio, nº de imágenes, fecha) + aviso de sesgo.
 *
 * `info` viene del backend (fuente de verdad del espacio EFECTIVO). Antes de
 * tener esa info se puede pasar sólo `usarAlineadas` (intención) para un aviso
 * preliminar.
 */

import { MdInfoOutline, MdWarningAmber } from 'react-icons/md';

import type { AlignSpaceInfo } from 'types/mapasT2.types';

interface Props {
  /** Intención del usuario (crudo/alineado) — usado si aún no hay `info`. */
  usarAlineadas?: boolean;
  /** Espacio EFECTIVO + detalle técnico reportado por el backend. */
  info?: AlignSpaceInfo | null;
  className?: string;
}

function fmtFecha(iso?: string | null): string | null {
  if (!iso) return null;
  try {
    return new Date(iso).toLocaleString(currentRegion());
  } catch {
    return iso;
  }
}

export default function AlignSpaceBanner({ usarAlineadas, info, className }: Props) {
  const uiText = useUiText();
  // El backend manda: si hay info, su `espacio` es la verdad. Si no, la intención.
  const alineada = info ? info.espacio === 'alineadas' : !!usarAlineadas;

  if (!alineada) {
    return (
      <div
        className={[
          'flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-800',
          'dark:border-amber-900/40 dark:bg-amber-900/20 dark:text-amber-300',
          className ?? '',
        ].join(' ')}
      >
        <MdInfoOutline className="mt-0.5 h-4 w-4 shrink-0" />
        <span>
          <b>{uiText("Imagen SIN alinear (cruda).")}</b> {uiText("Se procesa tal cual, sin manipular la imagen — adecuado cuando el paciente no se movió (menos sesgo en el ajuste de relajación).")}
        </span>
      </div>
    );
  }

  const desp = info?.desplazamiento_promedio_px;
  const n = info?.n_imagenes;
  const fecha = fmtFecha(info?.fecha);

  return (
    <div
      className={[
        'flex items-start gap-2 rounded-lg border border-teal-200 bg-teal-50 p-2.5 text-xs text-teal-800',
        'dark:border-teal-900/40 dark:bg-teal-900/20 dark:text-teal-300',
        className ?? '',
      ].join(' ')}
    >
      <MdWarningAmber className="mt-0.5 h-4 w-4 shrink-0" />
      <span>
        <b>{uiText("Imagen ALINEADA")}</b>
        {' · '}{uiText("método")} {info?.metodo ?? 'ECC'}
        {desp != null && <> · desp. prom. {desp.toFixed(2)} px</>}
        {n != null && <> · {n} {uiText("imágenes")}</>}
        {fecha && <> · {fecha}</>}
        <br />
        <span className="opacity-80">
          {uiText("Nota: la alineación manipula la imagen y puede afectar el ajuste de relajación. Alinea sólo si es estrictamente necesario.")}
        </span>
      </span>
    </div>
  );
}
