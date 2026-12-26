'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * Detalle de una medición de grosor cortical PERPENDICULAR
 * =======================================================
 * Página exclusiva por medición (`thk_`), enlazada desde el paso 5 y desde el
 * historial de /admin/segmentacion. Muestra lo guardado SIN recalcular nada:
 * la figura Ct.Th, el overlay, el valor con sus estadísticas, el valor
 * comparable con test.m, los gráficos por perfil, todos los parámetros con que
 * se midió y las descargas (Excel, figura, overlay).
 */

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { MdArrowBack, MdContentCopy, MdDownload, MdError } from 'react-icons/md';

import Card from 'components/card';
import { PerpendicularDetalle, PerpendicularTarjeta } from 'components/admin/segmentacion/PerpendicularResultado';
import {
  espaciadoTexto, filasParams, origenEspaciado,
} from 'components/admin/segmentacion/perpendicularData';
import { SegmentacionService } from 'services/segmentacion.service';
import type { PerpendicularResponse } from 'types/segmentacion.types';

const ENLACE = 'inline-flex items-center gap-1 rounded border border-gray-300 px-2 py-1 text-xs font-medium text-gray-700 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-300';
const ENLACE_EXCEL = 'inline-flex items-center gap-1 rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 dark:border-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300';
const TITULO = 'mb-2 text-sm font-semibold text-navy-700 dark:text-white';

function fmtFecha(iso?: string | null): string {
  if (!iso) return '—';
  try { return new Date(iso).toLocaleString(currentRegion(), { dateStyle: 'short', timeStyle: 'short' }); }
  catch { return iso; }
}

function Dato({ label, valor, mono = false }: { label: string; valor: string | null | undefined; mono?: boolean }) {
  const uiText = useUiText();
  return (
    <div className="min-w-0">
      <div className="text-[10px] uppercase tracking-wide text-gray-400">{uiText(label)}</div>
      <div className={`truncate text-xs text-gray-800 dark:text-gray-100 ${mono ? 'font-mono' : ''}`} title={valor ?? undefined}>
        {valor ?? '—'}
      </div>
    </div>
  );
}

export default function GrosorPerpendicularDetallePage() {
  const uiText = useUiText();
  const params = useParams<{ thkId: string }>();
  const thkId = params?.thkId ?? '';
  const [medicion, setMedicion] = useState<PerpendicularResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(true);

  useEffect(() => {
    let vivo = true;
    setCargando(true); setError(null); setMedicion(null);
    SegmentacionService.getPerpendicularView(thkId)
      .then((m) => { if (vivo) setMedicion(m); })
      .catch((e) => { if (vivo) setError(e instanceof Error ? e.message : String(e)); })
      .finally(() => { if (vivo) setCargando(false); });
    return () => { vivo = false; };
  }, [thkId]);

  const copiarId = async (id: string) => { try { await navigator.clipboard.writeText(id); } catch { /* */ } };

  const m = medicion;
  const espaciado = m ? `${espaciadoTexto(m.pixel_spacing_mm[0])} × ${espaciadoTexto(m.pixel_spacing_mm[1])} mm/px` : '—';

  return (
    <div className="mt-3">
      <Link href="/admin/segmentacion"
        className="inline-flex items-center gap-1 text-sm text-brand-600 hover:underline dark:text-brand-300">
        <MdArrowBack className="h-4 w-4" /> {uiText("Volver a Segmentación")}
      </Link>
      <div className="mb-3 mt-1 flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-bold text-navy-700 dark:text-white">
          {uiText("Grosor cortical · perfiles perpendiculares al borde")}
        </h1>
        {m && (
          <button onClick={() => copiarId(m.thk_id)} title={uiText("Copiar el id de la medición")}
            className="inline-flex items-center gap-1 rounded border border-gray-200 px-2 py-1 font-mono text-xs text-gray-600 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-300">
            <MdContentCopy className="h-3.5 w-3.5" /> {m.thk_id}
          </button>
        )}
      </div>

      {cargando && <p className="text-sm text-gray-500">{uiText("Cargando medición…")}</p>}

      {error && (
        <Card extra="p-4">
          <div className="flex items-start gap-2 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
            <MdError className="mt-0.5" />
            <span>
              {uiText(error)}
              <br />
              {uiText("Si el id corresponde a una medición con la cruz o de tramo, su resultado se ve en el historial de Segmentación (paso 6), no en esta página.")}
            </span>
          </div>
        </Card>
      )}

      {m && (
        <div className="space-y-4">
          {/* ── Ficha + descargas ── */}
          <Card extra="p-4">
            <div className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3 xl:grid-cols-6">
              <Dato label={uiText("Sujeto")} valor={m.sujeto_id} />
              <Dato label={uiText("Fecha")} valor={fmtFecha(m.created_at)} />
              <Dato label={uiText("Tamaño de píxel")} valor={espaciado} />
              <Dato label={uiText("Origen del píxel")} valor={origenEspaciado(m.pixel_spacing_source)} />
              <Dato label={uiText("Perfiles medidos")} valor={String(m.profiles.length)} />
              <Dato label={uiText("Máscara")} valor={m.mask_ref} mono />
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <a href={SegmentacionService.exportExcelUrl(m.thk_id)} target="_blank" rel="noopener noreferrer" className={ENLACE_EXCEL}>
                <MdDownload className="h-3.5 w-3.5" /> Excel
              </a>
              {m.figure_url && (
                <a href={`${m.figure_url}?t=${m.thk_id}`} target="_blank" rel="noopener noreferrer" className={ENLACE}>
                  <MdDownload className="h-3.5 w-3.5" /> Figura (PNG)
                </a>
              )}
              {m.overlay_url && (
                <a href={`${m.overlay_url}?t=${m.thk_id}`} target="_blank" rel="noopener noreferrer" className={ENLACE}>
                  <MdDownload className="h-3.5 w-3.5" /> Overlay (PNG)
                </a>
              )}
            </div>
          </Card>

          {/* ── Figura guardada: se muestra sola, sin abrirla ── */}
          {m.figure_url && (
            <Card extra="p-4">
              <div className={TITULO}>{uiText("Figura (Ct.Th)")}</div>
              <a href={`${m.figure_url}?t=${m.thk_id}`} target="_blank" rel="noopener noreferrer" title={uiText("Abrir a tamaño completo")}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={`${m.figure_url}?t=${m.thk_id}`}
                  alt={uiText("Figura del grosor cortical: imagen con los perfiles, gráfico de grosores y perfil de ejemplo")}
                  className="w-full rounded-md border border-gray-200 dark:border-navy-600"
                />
              </a>
            </Card>
          )}

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            {/* ── Overlay sobre la imagen original ── */}
            <Card extra="p-4">
              <div className={TITULO}>{uiText("Perfiles sobre la imagen")}</div>
              {m.overlay_url ? (
                <a href={`${m.overlay_url}?t=${m.thk_id}`} target="_blank" rel="noopener noreferrer"
                  title={uiText("Abrir a tamaño completo")}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={`${m.overlay_url}?t=${m.thk_id}`}
                    alt={uiText("Overlay de la medición: borde rastreado, recta ajustada y perfiles coloreados por estado")}
                    className="w-full rounded-md border border-gray-200 bg-black object-contain dark:border-navy-600"
                    style={{ imageRendering: 'pixelated' }}
                  />
                </a>
              ) : (
                <p className="text-xs text-gray-500">{uiText("Sin overlay guardado.")}</p>
              )}
              <p className="mt-1 text-[11px] text-gray-500 dark:text-gray-400">
                {uiText("Verde: válido · ámbar: fuera de rango · naranja: borde atípico · rojo: sin medida. Punto blanco: cruce de entrada; punto de color: cruce de salida.")}
              </p>
            </Card>

            {/* ── Valor + parámetros con que se midió ── */}
            <Card extra="p-4">
              <div className={TITULO}>{uiText("Valor")}</div>
              <PerpendicularTarjeta resultado={m} />

              <div className={`${TITULO} mt-4`}>{uiText("Parámetros con que se midió")}</div>
              <dl className="grid grid-cols-1 gap-x-4 text-xs sm:grid-cols-2">
                {filasParams(m.params).map((f) => (
                  // el valor puede ser una etiqueta larga (el muestreo): se parte en
                  // varias líneas en vez de cortarse o empujar la etiqueta
                  <div key={f.label} className="flex items-baseline justify-between gap-3 border-b border-gray-100 py-1 dark:border-navy-700">
                    <dt className="shrink-0 text-gray-600 dark:text-gray-300">{uiText(f.label)}</dt>
                    <dd className="text-right font-mono text-gray-800 dark:text-gray-100">{f.valor}</dd>
                  </div>
                ))}
                <div className="flex items-baseline justify-between gap-3 border-b border-gray-100 py-1 dark:border-navy-700">
                  <dt className="text-gray-600 dark:text-gray-300">{uiText("Rectángulo")}</dt>
                  <dd className="font-mono text-gray-800 dark:text-gray-100">
                    x {m.roi.x0}–{m.roi.x1} · y {m.roi.y0}–{m.roi.y1} px
                  </dd>
                </div>
                <div className="flex items-baseline justify-between gap-3 border-b border-gray-100 py-1 dark:border-navy-700">
                  <dt className="text-gray-600 dark:text-gray-300">{uiText("Punto de partida")}</dt>
                  <dd className="font-mono text-gray-800 dark:text-gray-100">({m.seed.x}, {m.seed.y}) px</dd>
                </div>
              </dl>
            </Card>
          </div>

          {/* ── Estadísticas, comparable con test.m y gráficos ── */}
          <Card extra="p-4">
            <PerpendicularDetalle resultado={m} />
          </Card>
        </div>
      )}
    </div>
  );
}
