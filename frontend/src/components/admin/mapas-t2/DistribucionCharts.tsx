'use client';

import { useUiText } from 'components/Language';
/**
 * DistribucionCharts
 * ==================
 * Las gráficas de distribución de una sesión de mapas T2* en la web: las
 * mismas cuatro familias que lleva el informe PDF, con sus mismos títulos —
 *
 *   · Distribución T2* (µs) — histogramas superpuestos
 *   · Escala logarítmica — fracción de píxeles
 *   · Distribución acumulada
 *   · Señal media por eco — Total / Water / Fat
 *
 * Los datos los calcula el servidor con las mismas funciones que el PDF
 * (`GET /t2-map/{id}/distribucion`): lo que se ve aquí es lo que se imprime.
 *
 * Se dibujan en SVG al ancho real de su sitio: el texto no se estira al
 * cambiar el tamaño de la ventana. Cada gráfica trae su lectura completa
 * (título, ejes, unidades, leyenda), como en el informe.
 */

import { useEffect, useRef, useState, type ReactNode } from 'react';

import type { DistribucionResponse, SerieDistribucion } from 'types/mapasT2.types';
import { MapasT2Service } from 'services/mapasT2.service';

import {
  decimalesDe, escalaLineal, escalaLog, formatoNumero, pasoEntre, rangoDe, rutaEscalera,
  rutaEscaleraCentrada, rutaPoligonal, techoRedondo, ticksDeEjeY, ticksLineales, ticksLog,
  type Escala,
} from './graficasDistribucion';
import { useAncho } from './useAncho';

// Igual que el informe (y que el resto del módulo).
const SERIE_COLOR: Record<string, string> = { total: '#2563eb', water: '#0d9488', fat: '#ea580c' };
const TEXTO = '#111827';
const GRIS = '#5B6475';
const BORDE = '#D5DBE6';
const EJE = '#94a3b8';

const CLS_TITULO = 'mb-1 text-sm font-semibold text-gray-700 dark:text-gray-200';

/** Ancho con que se dibuja antes de medir su sitio (px). */
const ANCHO_INICIAL = 720;

// Márgenes de la zona de dibujo dentro de cada gráfica.
const MARGEN = { izq: 66, der: 16, arriba: 10, abajo: 46 };

/** Lo que ya se pidió en esta visita, por mapa: volver a la pestaña es al
 *  instante. Un análisis calculado de nuevo tiene otro id, así que nada queda
 *  viejo. Las peticiones que fallan no se guardan. */
const pedidas = new Map<string, Promise<DistribucionResponse>>();

function distribucionDe(jobId: string): Promise<DistribucionResponse> {
  let p = pedidas.get(jobId);
  if (!p) {
    p = MapasT2Service.getDistribucion(jobId).catch((e) => {
      pedidas.delete(jobId);
      throw e;
    });
    pedidas.set(jobId, p);
  }
  return p;
}

const colorDe = (s: SerieDistribucion) => SERIE_COLOR[s.serie] ?? GRIS;


// ── Marco: ejes, marcas y rótulos de una gráfica ──────────────────────────────

interface Eje {
  min: number;
  max: number;
  /** Escala logarítmica en base 10. */
  log?: boolean;
  titulo: string;
  maxTicks?: number;
}

interface MarcoProps {
  titulo: string;
  alto: number;
  x: Eje;
  y: Eje;
  /** Marcas fijas del eje y (p. ej. 0 · 25 · 50 · 75 · 100). */
  ticksY?: number[];
  /** Texto en el centro cuando no hay nada que dibujar. */
  nota?: string;
  children?: (x: Escala, y: Escala) => ReactNode;
}

function Marco({ titulo, alto, x, y, ticksY, nota, children }: MarcoProps) {
  const uiText = useUiText();
  const ref = useRef<HTMLDivElement>(null);
  const ancho = useAncho(ref) || ANCHO_INICIAL;
  const x0 = MARGEN.izq;
  const x1 = ancho - MARGEN.der;
  const y0 = MARGEN.arriba;
  const y1 = alto - MARGEN.abajo;

  const ex = x.log ? escalaLog(x.min, x.max, x0, x1) : escalaLineal(x.min, x.max, x0, x1);
  const ey = y.log ? escalaLog(y.min, y.max, y1, y0) : escalaLineal(y.min, y.max, y1, y0);
  const mx = x.log ? ticksLog(x.min, x.max, x.maxTicks ?? 8) : ticksLineales(x.min, x.max, x.maxTicks ?? 7);
  const my = ticksY ?? (y.log ? ticksLog(y.min, y.max, y.maxTicks ?? 6) : ticksDeEjeY(y.max, 5));
  const dx = decimalesDe(pasoEntre(mx));
  const dy = decimalesDe(pasoEntre(my));

  return (
    <div ref={ref} className="w-full">
      <p className={CLS_TITULO}>{uiText(titulo)}</p>
      {/* Fondo blanco siempre: es una figura, igual impresa o en pantalla. */}
      <svg
        width={ancho}
        height={alto}
        className="block max-w-full rounded bg-white"
        role="img"
        aria-label={uiText(titulo)}
      >
        {/* Rejilla horizontal */}
        {my.filter((v) => v > y.min).map((v) => (
          <line key={`g${v}`} x1={x0} x2={x1} y1={ey(v)} y2={ey(v)} stroke={BORDE} strokeWidth={0.8} />
        ))}
        {/* Ejes */}
        <line x1={x0} y1={y0} x2={x0} y2={y1} stroke={EJE} />
        <line x1={x0} y1={y1} x2={x1} y2={y1} stroke={EJE} />
        {/* Marcas del eje x */}
        {mx.map((v) => (
          <g key={`x${v}`}>
            <line x1={ex(v)} x2={ex(v)} y1={y1} y2={y1 + 4} stroke={EJE} />
            <text x={ex(v)} y={y1 + 17} fontSize={11} textAnchor="middle" fill={GRIS}>
              {formatoNumero(v, dx)}
            </text>
          </g>
        ))}
        {/* Marcas del eje y */}
        {my.map((v) => (
          <g key={`y${v}`}>
            <line x1={x0 - 4} x2={x0} y1={ey(v)} y2={ey(v)} stroke={EJE} />
            <text x={x0 - 7} y={ey(v) + 4} fontSize={11} textAnchor="end" fill={GRIS}>
              {formatoNumero(v, dy)}
            </text>
          </g>
        ))}
        {/* Rótulos de los ejes */}
        <text x={(x0 + x1) / 2} y={alto - 7} fontSize={11} textAnchor="middle" fill={TEXTO}>
          {uiText(x.titulo)}
        </text>
        <text
          transform={`rotate(-90 12 ${(y0 + y1) / 2})`}
          x={12}
          y={(y0 + y1) / 2}
          fontSize={11}
          textAnchor="middle"
          fill={TEXTO}
        >
          {uiText(y.titulo)}
        </text>
        {nota ? (
          <text x={(x0 + x1) / 2} y={(y0 + y1) / 2} fontSize={12} textAnchor="middle" fill={GRIS}>
            {uiText(nota)}
          </text>
        ) : (
          children?.(ex, ey)
        )}
      </svg>
    </div>
  );
}

/** Qué serie es cada color (y con cuántos píxeles), debajo de las gráficas superpuestas. */
function LeyendaSeries({ series }: { series: SerieDistribucion[] }) {
  const uiText = useUiText();
  return (
    <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-600 dark:text-gray-300">
      {series.map((s) => (
        <span key={s.t2_map_id} className="inline-flex items-center gap-1.5">
          <span className="inline-block h-[3px] w-5 rounded" style={{ background: colorDe(s) }} />
          {uiText(s.label)}
          <span className="text-gray-500 dark:text-gray-400">(n = {formatoNumero(s.n_pixels)})</span>
        </span>
      ))}
    </div>
  );
}


// ── 1. Histograma propio de cada serie sobre un eje lineal común ──────────────

function GraficaHistograma({ series }: { series: SerieDistribucion[] }) {
  const uiText = useUiText();
  const conDatos = series.filter((s) => (s.histograma?.counts.length ?? 0) > 0);
  const rango = rangoDe(conDatos.map((s) => s.histograma?.bins_us ?? []));
  const maxConteo = Math.max(0, ...conDatos.map((s) => Math.max(...(s.histograma?.counts ?? [0]))));
  const alto = 320;

  // Tramos del eje en los que cambia alguna serie: al pasar el puntero por uno
  // se lee cuántos píxeles tiene ahí cada serie (cada una con sus propios bins).
  const bordes = Array.from(new Set(
    conDatos.flatMap((s) => s.histograma!.bins_us.map((v) => Math.round(v * 1000))),
  )).sort((a, b) => a - b);
  const zonas = bordes.slice(1).map((b, i) => {
    const desde = bordes[i] / 1000;
    const hasta = b / 1000;
    const centro = (desde + hasta) / 2;
    const porSerie = conDatos.map((s) => {
      const h = s.histograma!;
      const j = h.bins_us.findIndex((v, k) => k < h.counts.length && centro >= v && centro < h.bins_us[k + 1]);
      return `${s.label}: ${formatoNumero(j >= 0 ? h.counts[j] : 0)}`;
    });
    return {
      desde, hasta,
      texto: `${formatoNumero(desde)} – ${formatoNumero(hasta)} µs · ${porSerie.join(' · ')}`,
    };
  });
  return (
    <Marco
      titulo={uiText("Distribución T2* (µs) — histogramas superpuestos")}
      alto={alto}
      x={{ min: rango?.[0] ?? 0, max: rango?.[1] ?? 1, titulo: 'T2* (µs)' }}
      y={{ min: 0, max: techoRedondo(maxConteo * 1.08), titulo: 'Píxeles' }}
      nota={conDatos.length ? undefined : 'Sin píxeles ajustados'}
    >
      {(x, y) => (
        <g>
          {conDatos.map((s) => {
            const h = s.histograma!;
            const c = colorDe(s);
            // La escalera se mantiene hasta el último borde, como el `step` del informe.
            const valores = [...h.counts, h.counts[h.counts.length - 1]];
            const linea = rutaEscalera(h.bins_us, valores, x, y);
            return (
              <g key={s.t2_map_id}>
                <path
                  d={`${linea}V${y(0).toFixed(2)}H${x(h.bins_us[0]).toFixed(2)}Z`}
                  fill={c}
                  fillOpacity={0.28}
                />
                <path d={linea} fill="none" stroke={c} strokeWidth={1.6} />
              </g>
            );
          })}
          {/* Al pasar el puntero por un tramo del eje: cuántos píxeles hay en
              él en cada serie (el tramo es invisible; sólo lleva el texto). */}
          {zonas.map((z, i) => (
            <rect
              key={`z${i}`}
              x={x(z.desde)}
              y={MARGEN.arriba}
              width={Math.max(1, x(z.hasta) - x(z.desde))}
              height={alto - MARGEN.abajo - MARGEN.arriba}
              fill="transparent"
            >
              <title>{uiText(z.texto)}</title>
            </rect>
          ))}
        </g>
      )}
    </Marco>
  );
}


// ── 2. Escala logarítmica: fracción de píxeles en bins comunes ────────────────

function GraficaLog({ series, noDisponible }: { series: SerieDistribucion[]; noDisponible: string | null }) {
  const uiText = useUiText();
  const vivos = series.filter((s) => (s.log?.centros_us.length ?? 0) > 0);
  const centros = vivos[0]?.log?.centros_us ?? [];        // comunes a todas las series
  const lo = centros[0] ?? 1;
  const hi = centros[centros.length - 1] ?? 10;
  const maxFraccion = Math.max(0, ...vivos.map((s) => Math.max(...(s.log?.fraccion ?? [0]))));
  return (
    <Marco
      titulo={uiText("Escala logarítmica — fracción de píxeles")}
      alto={260}
      x={{ min: lo / 1.15, max: hi * 1.15, log: true, titulo: 'T2* (µs)', maxTicks: 9 }}
      y={{ min: 0, max: vivos.length ? techoRedondo(maxFraccion * 1.08) : 1, titulo: 'Fracción de píxeles' }}
      nota={vivos.length ? undefined : (noDisponible ?? 'Sin píxeles ajustados')}
    >
      {(x, y) => vivos.map((s) => (
        <g key={s.t2_map_id}>
          <path
            d={rutaEscaleraCentrada(s.log!.centros_us, s.log!.fraccion, x, y)}
            fill="none"
            stroke={colorDe(s)}
            strokeWidth={1.6}
          />
          {s.log!.centros_us.map((c, i) => (
            <circle key={i} cx={x(c)} cy={y(s.log!.fraccion[i])} r={2.2} fill={colorDe(s)}>
              <title>
                {uiText("{{0}} · {{1}} µs: {{2}} de los píxeles", s.label, formatoNumero(c), formatoNumero(s.log!.fraccion[i], 3))}
              </title>
            </circle>
          ))}
        </g>
      ))}
    </Marco>
  );
}


// ── 3. Distribución acumulada en el mismo eje lineal ──────────────────────────

function GraficaAcumulada({ series }: { series: SerieDistribucion[] }) {
  const uiText = useUiText();
  const vivos = series.filter((s) => (s.acumulada?.t2_us.length ?? 0) > 0);
  const rango = rangoDe(vivos.map((s) => s.acumulada?.t2_us ?? []));
  let min = rango?.[0] ?? 0;
  let max = rango?.[1] ?? 1;
  if (rango && max <= min) {
    // Un único T2* en toda la serie: el eje necesita algo de ancho.
    const margen = Math.max(Math.abs(min) * 0.1, 1);
    min -= margen;
    max += margen;
  }
  return (
    <Marco
      titulo={uiText("Distribución acumulada")}
      alto={260}
      x={{ min, max, titulo: 'T2* (µs)', maxTicks: 6 }}
      y={{ min: 0, max: 100, titulo: 'Píxeles acumulados (%)' }}
      ticksY={[0, 25, 50, 75, 100]}
      nota={vivos.length ? undefined : 'Sin píxeles ajustados'}
    >
      {(x, y) => vivos.map((s) => (
        <path
          key={s.t2_map_id}
          d={rutaEscalera(s.acumulada!.t2_us, s.acumulada!.porcentaje, x, y)}
          fill="none"
          stroke={colorDe(s)}
          strokeWidth={1.6}
        />
      ))}
    </Marco>
  );
}


// ── 4. Señal media por eco de una serie, con su curva guía ────────────────────

function GraficaSenal({ serie }: { serie: SerieDistribucion }) {
  const uiText = useUiText();
  const s = serie.senal_por_eco!;
  const c = colorDe(serie);
  const teMs = s.te_us.map((v) => v / 1000);          // el informe grafica el TE en ms
  const n = teMs.length;
  const teMax = teMs[n - 1] ?? 1;
  const sup = s.media.map((m, i) => m + s.std[i]);
  const inf = s.media.map((m, i) => m - s.std[i]);
  // Log sólo si todo el intervalo media ± desviación es positivo y hay décadas que ver.
  const logy = n > 0 && inf.every((v) => v > 0) && Math.max(...s.media) / Math.min(...s.media) > 20;
  const yMin = logy ? Math.pow(10, Math.floor(Math.log10(Math.min(...inf)))) : 0;
  const yMax = logy
    ? Math.pow(10, Math.ceil(Math.log10(Math.max(...sup))))
    : techoRedondo(Math.max(...sup) * 1.06);
  const t2 = serie.t2_median_us;

  /** La curva guía decae con la T2* mediana; se corta donde sale del eje. */
  function curvaGuia(x: Escala, y: Escala): string | null {
    if (t2 == null || !(t2 > 0) || n === 0 || !(s.media[0] > 0)) return null;
    const tt: number[] = [];
    const vv: number[] = [];
    for (let i = 0; i <= 240; i++) {
      const t = teMs[0] + (teMax - teMs[0]) * i / 240;
      const v = s.media[0] * Math.exp(-(t - teMs[0]) * 1000 / t2);
      if (!(v > 0) || v < yMin) break;
      tt.push(t);
      vv.push(v);
    }
    return tt.length > 1 ? rutaPoligonal(tt, vv, x, y) : null;
  }

  return (
    <div>
      <Marco
        titulo={uiText("Señal media por eco — {{0}}", serie.label)}
        alto={250}
        x={{ min: 0, max: teMax * 1.04, titulo: 'TE (ms)', maxTicks: 10 }}
        y={{
          min: yMin, max: yMax, log: logy,
          titulo: logy ? 'Señal (cuentas) — escala log' : 'Señal (cuentas)',
        }}
        nota={n === 0 ? 'Sin ecos' : undefined}
      >
        {(x, y) => (
          <g>
            {teMs.map((t, i) => {
              const px = x(t);
              const arriba = y(Math.max(yMin, sup[i]));
              const abajo = y(Math.max(yMin, inf[i]));
              return (
                <g key={i}>
                  <line x1={px} x2={px} y1={arriba} y2={abajo} stroke={c} strokeWidth={1} />
                  <line x1={px - 3} x2={px + 3} y1={arriba} y2={arriba} stroke={c} strokeWidth={1} />
                  <line x1={px - 3} x2={px + 3} y1={abajo} y2={abajo} stroke={c} strokeWidth={1} />
                  <circle cx={px} cy={y(s.media[i])} r={4} fill={c}>
                    <title>
                      {`TE ${formatoNumero(t, t < 10 ? 2 : 1)} ms · `
                        + `${formatoNumero(s.media[i], 1)} ± ${formatoNumero(s.std[i], 1)} cuentas`}
                    </title>
                  </circle>
                </g>
              );
            })}
            {curvaGuia(x, y) && (
              <path
                d={curvaGuia(x, y)!}
                fill="none"
                stroke={TEXTO}
                strokeWidth={1.2}
                strokeDasharray="5 4"
              />
            )}
          </g>
        )}
      </Marco>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-gray-600 dark:text-gray-300">
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-full" style={{ background: c }} />
          {uiText("Media de los {{0}} píxeles ajustados ± 1 desviación estándar", formatoNumero(serie.n_pixels))}
        </span>
        {t2 != null && t2 > 0 && (
          <span className="inline-flex items-center gap-1.5">
            <span
              className="inline-block w-5 border-t-2 border-dashed"
              style={{ borderColor: TEXTO }}
            />
            {uiText("Curva guía: decae con la T2* mediana ({{0}} µs)", formatoNumero(t2, 1))}
          </span>
        )}
      </div>
    </div>
  );
}


// ── La pestaña: las cuatro familias con los títulos del informe ──────────────

export default function DistribucionCharts({ jobId }: { jobId: string }) {
  const uiText = useUiText();
  const [datos, setDatos] = useState<DistribucionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let vivo = true;
    setError(null);
    distribucionDe(jobId)
      .then((d) => { if (vivo) setDatos(d); })
      .catch((e) => { if (vivo) setError(String(e)); });
    return () => { vivo = false; };
  }, [jobId]);

  // Mientras llega la de este mapa no se enseñan las del anterior.
  const cargando = error === null && datos?.t2_map_id !== jobId;
  if (cargando) {
    return <p className="py-12 text-center text-xs text-gray-400">{uiText("Calculando las gráficas…")}</p>;
  }
  if (error || !datos) {
    return (
      <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800 dark:bg-amber-900/20 dark:text-amber-200 dark:border-amber-700">
        {uiText("No se pudieron cargar las gráficas:")} {uiText(error)}
      </div>
    );
  }

  const series = datos.series;
  const conSenal = series.filter((s) => s.senal_por_eco);
  const sinSenal = series.filter((s) => !s.senal_por_eco);

  return (
    <div className="space-y-4">
      {/* A todo el ancho disponible, pero sin pasar de este ancho: más ancha
          que alta deja el histograma irrisorio. */}
      <div className="mx-auto w-full max-w-[960px]">
        <GraficaHistograma series={series} />
        <LeyendaSeries series={series} />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <GraficaLog series={series} noDisponible={datos.log_no_disponible} />
        <GraficaAcumulada series={series} />
      </div>
      <LeyendaSeries series={series} />

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {conSenal.map((s) => <GraficaSenal key={s.t2_map_id} serie={s} />)}
      </div>
      {sinSenal.length > 0 && (
        <p className="text-xs text-amber-700 dark:text-amber-300">
          {uiText("Sin señal por eco para")} {sinSenal.map((s) => s.label).join(', ')}{uiText(": la serie con la que se calculó ese mapa ya no está en disco.")}
        </p>
      )}
      <p className="text-[11px] text-gray-500 dark:text-gray-400">{datos.nota_senal}</p>
    </div>
  );
}
