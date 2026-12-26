'use client';

import { useUiText } from 'components/Language';
/**
 * PerpendicularResultado
 * ======================
 * Resultado del método PERPENDICULAR de grosor cortical, en dos piezas que la
 * página combina a su medida:
 *
 *   PerpendicularTarjeta  valor principal, perfiles por estado y avisos — lo
 *                         que hay que ver mientras se ajusta un parámetro.
 *   PerpendicularDetalle  las tres estadísticas, valor comparable con test.m,
 *                         geometría del tramo y los tres gráficos enlazados.
 *
 * El paso 5 las usa por separado (la tarjeta junto al lienzo, el detalle más
 * abajo); la página de la medición guardada pone las dos.
 *
 * Tarjetas en español; textos de los gráficos en inglés.
 */

import { useState } from 'react';
import PerpendicularCharts from 'components/admin/segmentacion/PerpendicularCharts';
import {
  STATUS_META, espaciadoTexto, etiquetaEstadistica, fmtMm, grosoresValidos, origenEspaciado,
} from 'components/admin/segmentacion/perpendicularData';
import type {
  PerpendicularResponse, PerpendicularStatistic, PerpendicularStats,
} from 'types/segmentacion.types';

/** Elección del perfil de intensidad del tercer gráfico. */
export interface PerfilElegido {
  resultado: PerpendicularResponse;
  /** Perfil mostrado en el tercer gráfico (null = el representativo). */
  perfilElegido?: number | null;
  /** Si no se pasa, la elección se guarda dentro del componente (el resultado
   *  ya trae todas las intensidades). */
  onElegirPerfil?: (indice: number | null) => void;
}

const TITULO = 'mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500 dark:text-gray-400';
const CAJA = 'rounded-md border border-gray-200 p-3 dark:border-navy-600';

/** Cuenta de perfiles por estado (los mismos colores del lienzo y del overlay). */
function CuentaEstados({ resultado, nota }: { resultado: PerpendicularResponse; nota: boolean }) {
  const uiText = useUiText();
  const total = resultado.profiles.length;
  const validos = grosoresValidos(resultado).todos.length;
  return (
    <div>
      <ul className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
        {(Object.keys(STATUS_META) as (keyof typeof STATUS_META)[]).map((k) => {
          const n = resultado.profiles.filter((p) => p.status === k).length;
          return (
            <li key={k} className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full" style={{ background: STATUS_META[k].color }} />
              <span className="text-gray-700 dark:text-gray-200">{uiText(STATUS_META[k].label)}</span>
              <span className="font-mono font-semibold">{n}</span>
            </li>
          );
        })}
      </ul>
      {nota && (
        <p className="mt-1 text-[11px] leading-snug text-gray-500 dark:text-gray-400">
          {uiText("Sólo los válidos entran en las estadísticas:")} {validos} {uiText("de")} {total}
          {resultado.stats.mean_all?.n ? uiText(" · esos perfiles miden {{0}} px de media", resultado.stats.mean_all.mean_px) : ''}.
        </p>
      )}
    </div>
  );
}

/** Avisos del cálculo: nada se descarta en silencio. */
function Avisos({ resultado }: { resultado: PerpendicularResponse }) {
  if (!resultado.warnings.length) return null;
  return (
    <ul className="space-y-0.5 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-700 dark:bg-amber-900/20 dark:text-amber-300">
      {resultado.warnings.map((w, i) => <li key={i}>• {w}</li>)}
    </ul>
  );
}

/** Valor principal + perfiles por estado + avisos. */
export function PerpendicularTarjeta({ resultado }: { resultado: PerpendicularResponse }) {
  const uiText = useUiText();
  const { headline, params } = resultado;
  return (
    <div className="space-y-2">
      <div className="flex items-baseline gap-2">
        <span className="text-4xl font-bold leading-none text-brand-600 dark:text-brand-300">
          {fmtMm(headline.value_mm)}
        </span>
        <span className="text-sm text-gray-500 dark:text-gray-400">
          mm{headline.n > 1 && headline.std_mm != null ? ` ± ${fmtMm(headline.std_mm)} (σ)` : ''}
        </span>
      </div>
      <div className="text-xs text-gray-500 dark:text-gray-400">
        {etiquetaEstadistica(headline.statistic)}
        {headline.statistic === 'n_smallest' && ` (N = ${params.n_smallest})`}
        {' '}· {headline.n} {headline.n === 1 ? uiText("perfil") : uiText("perfiles")}
      </div>
      <CuentaEstados resultado={resultado} nota={false} />
      <Avisos resultado={resultado} />
    </div>
  );
}

const ORDEN: PerpendicularStatistic[] = ['mean_all', 'n_smallest', 'median'];
const CELDA = 'px-2 py-1 text-right font-mono text-xs';

function FilaStats({ stat, s, nMenores, principal }: {
  stat: PerpendicularStatistic; s: PerpendicularStats | undefined; nMenores: number; principal: boolean;
}) {
  const n = s?.n ?? 0;
  return (
    <tr className={principal ? 'bg-brand-50 dark:bg-brand-900/20' : ''}>
      <td className={`px-2 py-1 text-xs ${principal ? 'font-semibold text-brand-700 dark:text-brand-300' : ''}`}>
        {etiquetaEstadistica(stat)}
        {stat === 'n_smallest' && ` (N = ${nMenores})`}
        {principal && ' ★'}
      </td>
      <td className={`${CELDA} ${principal ? 'font-bold' : ''}`}>{n > 0 ? fmtMm(s?.value_mm) : '—'}</td>
      <td className={CELDA}>{n > 1 && s?.std_mm != null ? fmtMm(s.std_mm) : '—'}</td>
      <td className={CELDA}>{n}</td>
      <td className={CELDA}>{n > 0 ? `${fmtMm(s?.min_mm)} – ${fmtMm(s?.max_mm)}` : '—'}</td>
    </tr>
  );
}

/** Estadísticas, comparable con test.m, geometría del tramo y gráficos. */
export function PerpendicularDetalle({ resultado, perfilElegido = null, onElegirPerfil }: PerfilElegido) {
  const uiText = useUiText();
  // Sin handler externo la elección vive acá, guardada junto al resultado al
  // que pertenece: cuando cambia el resultado, deja de aplicar.
  const [propio, setPropio] = useState<{ resultado: PerpendicularResponse; indice: number | null } | null>(null);
  const activo = onElegirPerfil
    ? perfilElegido
    : propio?.resultado === resultado ? propio.indice : null;
  const elegir = onElegirPerfil ?? ((indice: number | null) => setPropio({ resultado, indice }));

  const { headline, stats, replica, params, pixel_spacing_mm: spacing } = resultado;
  const rep = replica.stats;
  const hayReplica = replica.available && !!rep && rep.n > 0;
  // píxel medio en el plano: para decir cuántos píxeles avanza cada muestra del script
  const pxMedio = spacing[0] > 0 && spacing[1] > 0 ? (spacing[0] + spacing[1]) / 2 : 0;

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {/* ── Las tres estadísticas ── */}
        <div className={CAJA}>
          <div className={TITULO}>{uiText("Estadísticas del tramo (mm)")}</div>
          <table className="w-full">
            <thead>
              <tr className="text-[11px] text-gray-400">
                <th className="px-2 py-1 text-left font-medium">{uiText("Estadística")}</th>
                <th className="px-2 py-1 text-right font-medium">{uiText("Grosor")}</th>
                <th className="px-2 py-1 text-right font-medium">σ</th>
                <th className="px-2 py-1 text-right font-medium">n</th>
                <th className="px-2 py-1 text-right font-medium">{uiText("mín – máx")}</th>
              </tr>
            </thead>
            <tbody>
              {ORDEN.map((k) => (
                <FilaStats
                  key={k} stat={k} s={stats[k]} nMenores={params.n_smallest}
                  principal={k === headline.statistic}
                />
              ))}
            </tbody>
          </table>
          <p className="mt-1 text-[11px] leading-snug text-gray-500 dark:text-gray-400">
            {uiText("★ estadística principal (el valor grande). σ: desviación estándar de la muestra (— con un solo perfil).")}
          </p>
        </div>

        {/* ── Comparable con test.m ── */}
        <div className={CAJA}>
          <div className={TITULO}>{uiText("Comparable con test.m")}</div>
          {hayReplica && rep ? (
            <>
              <div className="flex items-baseline gap-2">
                <span className="text-xl font-bold text-gray-800 dark:text-white">{fmtMm(rep.value_mm)}</span>
                <span className="text-xs text-gray-500 dark:text-gray-400">
                  mm{rep.n > 1 && rep.std_mm != null ? ` ± ${fmtMm(rep.std_mm)}` : ''} {uiText("· media de los")}{' '}
                  {params.n_smallest} {uiText("menores")}
                </span>
              </div>
              <div className="mt-0.5 text-[11px] text-gray-500 dark:text-gray-400">
                {replica.n_valid} {uiText("de")} {replica.n_total} {uiText("perfiles con medida · mín")} {fmtMm(rep.min_mm)} {uiText("· máx")} {fmtMm(rep.max_mm)}
              </div>
            </>
          ) : (
            <p className="text-xs text-amber-700 dark:text-amber-400">
              {uiText("No disponible en este borde:")} {rep?.n === 0
                ? uiText("ningún perfil dio una medida dentro del rango válido con el muestreo del script.")
                : uiText(replica.reason)}
            </p>
          )}
          {replica.available && replica.step_mm != null && (
            // con qué paso muestrea el script en este tramo: crece cuando el borde
            // es casi paralelo al eje de rastreo (el aviso correspondiente sale arriba)
            <p className="mt-1 text-[11px] text-gray-500 dark:text-gray-400">
              {uiText("Muestreo del script: paso")} {replica.step_mm.toFixed(2)} {uiText("mm por muestra")}
              {pxMedio > 0 ? ` (${(replica.step_mm / pxMedio).toFixed(1)} px)` : ''}
            </p>
          )}
          <CuentaEstados resultado={resultado} nota />
        </div>
      </div>

      {/* ── Geometría del tramo ── */}
      <div className="rounded-md bg-gray-50 px-3 py-2 text-xs text-gray-600 dark:bg-navy-800 dark:text-gray-300">
        <span className="font-semibold">{uiText("Tramo:")}</span>{' '}
        {uiText("borde rastreado en")} {resultado.frame === 'rows' ? uiText("filas") : uiText("columnas")} {resultado.traced_from}–{resultado.traced_to}
        {' '}{uiText("· medido")} {resultado.limit_a}–{resultado.limit_b}
        {' '}{uiText("· inclinación")} {resultado.angle_deg}°
        {' '}{uiText("· píxel")} {espaciadoTexto(spacing[0])} × {espaciadoTexto(spacing[1])} mm/px
        {' '}({origenEspaciado(resultado.pixel_spacing_source)})
      </div>

      {/* ── Gráficos enlazados ── */}
      <PerpendicularCharts resultado={resultado} perfilElegido={activo} onElegirPerfil={elegir} />
    </div>
  );
}
