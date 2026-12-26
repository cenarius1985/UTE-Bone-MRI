'use client';

import { useUiText, currentText } from 'components/Language';
/**
 * T2StarPlotlyChart
 * =================
 * Reemplaza el PNG matplotlib por dos gráficos Plotly interactivos:
 *   1. T2* Decay (con barras de error, curvas de ajuste y marrow en eje Y derecho)
 *   2. SNR Quality (con bandas de calidad coloreadas)
 *
 * Todos los valores numéricos (T2*, ± std, R², RMSE, fracciones) viven en tarjetas
 * DEBAJO de los gráficos — NUNCA dentro del área de los plots — para que el usuario
 * pueda recortarlos con herramientas de edición sin afectar las curvas.
 */

import { useLabels } from 'components/Language';
import dynamic from 'next/dynamic';
import { useCallback, useMemo } from 'react';

import { fmtSenal } from 'components/admin/tricomponent/formatSenal';
import { curvasRecomendadas, esPoolPodado } from 'components/admin/tricomponent/curvaRecomendada';
import { fraccionesNormalizadas, POOL_VACIO_PCT } from 'components/admin/tricomponent/metricasExport';
import {
  altoDecayLayout,
  buildDecayLayout,
  hayMedula as calcHayMedula,
} from 'components/admin/tricomponent/t2StarLayout';
import type { T2StarPlotData } from 'types/tricomponent.types';

// Plotly SOLO en cliente (no SSR) — evita errores de `window is not defined` en Next.js.
// Usamos el factory de react-plotly.js inyectándole plotly.js-dist-min, así evitamos
// la dependencia de `plotly.js/dist/plotly` (que no existe — usamos el bundle min).
const Plot = dynamic(
  async () => {
    const [{ default: Plotly }, { default: createPlotlyComponent }] = await Promise.all([
      import('plotly.js-dist-min'),
      import('react-plotly.js/factory'),
    ]);
    return createPlotlyComponent(Plotly as any);
  },
  { ssr: false, loading: () => <div className="h-[520px] flex items-center justify-center text-sm text-gray-400">{currentText("Cargando gráfico…")}</div> },
);

// ── Helpers de formato ──────────────────────────────────────────────────────

const fmtMs = (us: number | null | undefined, decimals = 3): string => {
  if (us == null || !isFinite(us)) return '—';
  return `${(us / 1000).toFixed(decimals)} ms`;
};

const fmtMsStd = (us: number | null, std: number | null): string => {
  if (us == null || !isFinite(us)) return '—';
  const base = `${(us / 1000).toFixed(3)}`;
  if (std == null || !isFinite(std)) return `${base} ms`;
  return `${base} ± ${(std / 1000).toFixed(3)} ms`;
};

const fmtPct = (v: number | null | undefined): string =>
  v == null || !isFinite(v) ? '—' : `${v.toFixed(1)} %`;

const fmtNum = (v: number | null | undefined, dec = 4): string =>
  v == null || !isFinite(v) ? '—' : v.toFixed(dec);

// ── Props ───────────────────────────────────────────────────────────────────

interface Props {
  data: T2StarPlotData;
  /**
   * Para una hoja angosta (el reporte A4, de 210 mm): la leyenda va en filas
   * por debajo del eje X —la vertical se comía la cuarta parte del ancho— y
   * las tarjetas de métricas entran de a tres por fila.
   */
  hojaAngosta?: boolean;
  /**
   * La nota de la tarjeta BM cuando el pool está vacío y el T2* quedó congelado
   * (`notaBmCongelado` con los results del análisis): dice de dónde salió el
   * ancla. Sin ella —o vacía— vale el texto de siempre, que supone un ancla medida.
   */
  notaAncla?: string;
}

// ── Componente ────────────────────────────────────────────────────────────────

export default function T2StarPlotlyChart({ data, hojaAngosta = false, notaAncla }: Props) {
  const uiText = useUiText();
  const tr = useLabels();
  /**
   * Divisor de normalización: la señal del PRIMER eco (S₀).
   *
   * La intensidad MR no tiene unidad física. La reconstrucción normaliza el
   * k-space y lo devuelve a su escala original, que hereda la amplitud cruda
   * del escáner (ganancia del receptor, bobina, escalado de secuencia). Que el
   * valor caiga en ~1e-6 en vez de ~1e4 no dice nada del hueso: sólo dice dónde
   * quedó ese escalado. Peor aún, Plotly le ponía el prefijo SI a 1e-6 y el eje
   * marcaba "100µ", que se lee como micras cuando no hay ninguna longitud ahí.
   *
   * Sólo las RAZONES llevan información — por eso el T2* es interpretable y la
   * intensidad absoluta no. Se dibuja S/S₀.
   *
   * CLAVE: un único divisor para TODAS las series (tejido, médula, ajustes,
   * noise floor y σ). Dividir cada una por lo suyo destruiría las razones entre
   * ellas, que es justo lo que hacía el echo_scale_factor. Con un escalar
   * común, el decaimiento y el T2* quedan exactamente iguales.
   *
   * Si el primer eco no sirve como referencia se cae al máximo, y si tampoco,
   * no se normaliza (mejor el dato crudo que uno dividido por algo absurdo).
   */
  const s0 = useMemo(() => {
    const primero = data.signal_tejido?.[0];
    if (primero != null && isFinite(primero) && primero > 0) return primero;
    const finitos = (data.signal_tejido ?? []).filter((v) => isFinite(v) && v > 0);
    return finitos.length ? Math.max(...finitos) : 1;
  }, [data.signal_tejido]);

  const norm = useCallback((v: number | null | undefined) =>
    (v == null || !isFinite(v) ? v : v / s0), [s0]);
  const normArr = useCallback((a: number[] | null | undefined) =>
    (a ? a.map((v) => (isFinite(v) ? v / s0 : v)) : a), [s0]);

  /**
   * ¿Hay serie de médula que dibujar?
   *
   * En modo de prior fijo no se dibuja ROI de médula, así que `marrow_signal`
   * llega `null` y el eje Y derecho no debe existir. Se comprueba también la
   * LONGITUD, no sólo que el array esté: `[]` es truthy en JS, y con la guarda
   * anterior un array vacío reservaba el eje derecho, ensanchaba el margen y
   * metía una leyenda "Marrow Data" sin un solo punto detrás.
   */
  const hayMedula = calcHayMedula(data);

  /**
   * Fracciones renormalizadas al TOTAL de la señal (Short+Long+BM = 100 %).
   *
   * El backend reporta Short/Long sobre la señal de agua (suman 100 entre sí) y
   * BM sobre el total — por eso las cards crudas daban 28.6+71.4+14.1 = 114.1.
   * La conversión exacta vive en metricasExport.ts (única fuente de verdad,
   * compartida con la tabla, el reporte y el copy/Excel). Indexado por nombre
   * de métrica para que funcione igual con nombres viejos y nuevos.
   */
  const fracNorm = useMemo(() => fraccionesNormalizadas(data.metrics), [data.metrics]);

  /**
   * Curva(s) que el AICc respalda (★ + mayor grosor). Hasta ahora el modelo
   * recomendado no existía en el gráfico: el veredicto era sólo texto en una
   * cajita. Análisis previos sin `modelo_recomendado`: conjunto vacío, cero
   * cambio visual.
   */
  const recomendadas = useMemo(
    () => curvasRecomendadas(data.fits, data.modelo_recomendado),
    [data.fits, data.modelo_recomendado],
  );

  // Traces del gráfico T2* (decaimiento)
  const decayTraces = useMemo(() => {
    const traces: any[] = [];

    // 1. Puntos experimentales con barras de error (STD intra-ROI)
    traces.push({
      x: data.te_us,
      y: normArr(data.signal_tejido),
      error_y: {
        type: 'data',
        array: normArr(data.signal_std),
        visible: true,
        color: '#2f3640',
        thickness: 1.4,
        width: 6,
      },
      mode: 'markers',
      type: 'scatter',
      name: 'Experimental',
      marker: { color: '#34495e', size: 10, line: { color: 'black', width: 1.2 } },
      hovertemplate:
        'TE = %{x:.0f} µs<br>S/S₀ = %{y:.4f}<br>±STD = %{error_y.array:.4f}<extra>Experimental</extra>',
    });

    // 2. Curvas de ajuste en eje Y principal. La recomendada por AICc lleva
    //    ★ en la leyenda y un paso más de grosor: con varias curvas montadas,
    //    cuál respaldan los datos deja de ser lectura de la cajita de texto.
    data.fits
      .filter((f) => f.axis === 'main')
      .forEach((f) => {
        const marcada = recomendadas.has(f.name);
        traces.push({
          x: data.te_fit_us,
          y: normArr(f.y),
          mode: 'lines',
          type: 'scatter',
          name: marcada ? `★ ${f.name}` : f.name,
          line: { color: f.color, dash: f.dash, width: marcada ? 3.6 : 2.8 },
          hovertemplate: `TE = %{x:.0f} µs<br>${f.name} = %{y:.4f}<extra></extra>`,
        });
      });

    // 3. Línea de noise floor
    if (data.noise_floor != null && data.te_us.length > 0) {
      const xmin = Math.min(...data.te_us) * 0.9;
      const xmax = Math.max(...data.te_us) * 1.05;
      traces.push({
        x: [xmin, xmax],
        y: [norm(data.noise_floor), norm(data.noise_floor)],
        mode: 'lines',
        type: 'scatter',
        name: tr('Nivel de ruido'),
        line: { color: '#e74c3c', dash: 'dash', width: 1.5 },
        hovertemplate: `${tr('Nivel de ruido')} = ${fmtSenal(norm(data.noise_floor), 4)} · S/S₀<extra></extra>`,
      });
    }

    // 4. Datos experimentales de marrow (eje Y derecho)
    if (hayMedula) {
      traces.push({
        x: data.te_us,
        y: normArr(data.marrow_signal),
        mode: 'markers',
        type: 'scatter',
        name: tr('Datos de médula'),
        yaxis: 'y2',
        marker: {
          color: 'gold',
          size: 9,
          symbol: 'square',
          line: { color: 'orange', width: 1.2 },
        },
        hovertemplate: `TE = %{x:.0f} µs<br>${tr('Médula')} = %{y:.4f}<extra>${tr('Datos de médula')}</extra>`,
      });
    }

    // 5. Curvas de ajuste en eje Y derecho (marrow)
    // Se filtran también por `hayMedula`: sin él, un ajuste 'twin' que llegara
    // sin datos de médula pintaría trazas contra un `yaxis2` que el layout no
    // define, y Plotly las colapsa sobre el eje izquierdo con otra escala — un
    // gráfico que se ve bien y miente.
    (hayMedula ? data.fits : [])
      .filter((f) => f.axis === 'twin')
      .forEach((f) => {
        traces.push({
          x: data.te_fit_us,
          y: normArr(f.y),
          mode: 'lines',
          type: 'scatter',
          name: f.name,
          yaxis: 'y2',
          line: { color: f.color, dash: f.dash, width: 2.2 },
          hovertemplate: `TE = %{x:.0f} µs<br>${f.name} = %{y:.4f}<extra></extra>`,
        });
      });

    return traces;
  }, [data, norm, normArr, recomendadas, tr]);

  // Layout del decay. La construcción vive en `t2StarLayout` para poder probar
  // que nunca emite una clave `undefined` — ver el comentario de ese módulo.
  //
  // `s0` va SIEMPRE: `noise_floor` viaja en unidades del escáner y el eje va
  // en S/S₀. Sin el divisor, la banda del piso de ruido se dibujaba en unidades
  // crudas sobre el eje normalizado —con señales de ~1e-4, delgada como un pelo
  // pegada al cero: la zona que dice «aquí ya no hay señal» era invisible.
  const decayLayout = useMemo<any>(
    () => buildDecayLayout(data, hayMedula, { s0, leyendaAbajo: hojaAngosta }),
    [data, hayMedula, s0, hojaAngosta],
  );

  // Traces del SNR
  const snrTraces = useMemo<any[]>(
    () => [
      {
        x: data.te_us,
        y: data.snr_db,
        mode: 'lines+markers',
        type: 'scatter',
        name: 'SNR',
        marker: {
          color: data.snr_db.map((s) =>
            s >= 25 ? 'darkgreen' : s >= 20 ? 'green' : s >= 15 ? 'orange' : 'red',
          ),
          size: 11,
          line: { color: 'black', width: 1.2 },
        },
        line: { color: '#34495e', width: 2.2 },
        hovertemplate: 'TE = %{x:.0f} µs<br>SNR = %{y:.1f} dB<extra></extra>',
      },
    ],
    [data.te_us, data.snr_db],
  );

  const snrLayout = useMemo<any>(() => {
    const snrMax = Math.max(30, data.snr_db.length ? Math.max(...data.snr_db) * 1.1 : 30);
    return {
      title: { text: `<b>${tr('Calidad de la SNR')}</b>`, font: { size: 15 } },
      xaxis: { title: 'TE (µs)', rangemode: 'tozero' },
      yaxis: { title: 'SNR (dB)', range: [0, snrMax] },
      legend: { orientation: 'h', x: 0, y: -0.2 },
      margin: { l: 70, r: 40, t: 50, b: 70 },
      plot_bgcolor: '#fafafa',
      paper_bgcolor: 'white',
      hovermode: 'closest',
      shapes: [
        { type: 'rect', xref: 'paper', yref: 'y', x0: 0, x1: 1, y0: 0, y1: 15, fillcolor: 'rgba(231,76,60,0.18)', line: { width: 0 } },
        { type: 'rect', xref: 'paper', yref: 'y', x0: 0, x1: 1, y0: 15, y1: 20, fillcolor: 'rgba(243,156,18,0.18)', line: { width: 0 } },
        { type: 'rect', xref: 'paper', yref: 'y', x0: 0, x1: 1, y0: 20, y1: 25, fillcolor: 'rgba(46,204,113,0.12)', line: { width: 0 } },
        { type: 'rect', xref: 'paper', yref: 'y', x0: 0, x1: 1, y0: 25, y1: snrMax, fillcolor: 'rgba(39,174,96,0.18)', line: { width: 0 } },
      ],
      annotations: [
        { xref: 'paper', yref: 'y', x: 0.98, y: 7.5,  text: tr('BAJA'), showarrow: false, font: { color: '#c0392b', size: 10 } },
        { xref: 'paper', yref: 'y', x: 0.98, y: 17.5, text: tr('BUENA'), showarrow: false, font: { color: '#d35400', size: 10 } },
        { xref: 'paper', yref: 'y', x: 0.98, y: 22.5, text: tr('MUY BUENA'), showarrow: false, font: { color: '#27ae60', size: 10 } },
        ...(snrMax > 27
          ? [{ xref: 'paper', yref: 'y', x: 0.98, y: 27, text: tr('EXCELENTE'), showarrow: false, font: { color: '#1e8449', size: 10 } }]
          : []),
      ],
    };
  }, [data.te_us, data.snr_db, tr]);

  const plotlyConfig = {
    responsive: true,
    displaylogo: false,
    toImageButtonOptions: { format: 'png' as const, filename: 't2star_plotly', scale: 2 },
    modeBarButtonsToRemove: ['lasso2d', 'select2d'] as any,
  };

  return (
    <div className="flex flex-col gap-6">
      {/* ── Panel superior: info de ruido (fuera del gráfico) ── */}
      {(data.sigma_ruido != null || data.noise_floor != null) && (
        <div className="flex flex-wrap gap-3 rounded-xl bg-orange-50 dark:bg-orange-900/10 border border-orange-200 dark:border-orange-900/30 px-4 py-2 text-xs font-mono text-gray-700 dark:text-gray-300">
          {/* En S/S₀, igual que el gráfico: en unidades crudas no significan nada.
              σ es la GAUSSIANA estimada del fondo (la misma que usa el ajuste),
              no el STD crudo de la ROI — que salía ×1.5-2 más bajo (runbook §E). */}
          {data.sigma_ruido != null && <span>{uiText("σ ruido =")} <b>{fmtSenal(norm(data.sigma_ruido), 4)}</b> · S/S₀</span>}
          {data.noise_floor != null && <span>{uiText("Noise Floor =")} <b>{fmtSenal(norm(data.noise_floor), 4)}</b> · S/S₀</span>}
          {data.n_coils_efectivo != null && (
            <span className="text-gray-500">
              N ef = <b>{data.n_coils_efectivo.toFixed(2)}</b> ·{' '}
              {data.n_coils_efectivo < 1.5 ? 'Rician' : `chi (${Math.round(2 * data.n_coils_efectivo)} gdl)`}
            </span>
          )}
          <span className="text-gray-400">(E|X+iY| = σ·√2·g(N))</span>
        </div>
      )}

      {/* ── T2* Decay Plot ── */}
      <div className="rounded-xl border border-gray-200 dark:border-navy-700 bg-white">
        <Plot
          data={decayTraces}
          layout={decayLayout}
          config={plotlyConfig}
          useResizeHandler
          style={{ width: '100%', height: altoDecayLayout(hojaAngosta) }}
        />
      </div>

      {/* ── SNR Plot ── */}
      <div className="rounded-xl border border-gray-200 dark:border-navy-700 bg-white">
        <Plot
          data={snrTraces}
          layout={snrLayout}
          config={plotlyConfig}
          useResizeHandler
          style={{ width: '100%', height: 360 }}
        />
      </div>

      {/* ── Cuadrícula de métricas (DEBAJO de los gráficos) ── */}
      {data.metrics.length > 0 && (
        <div
          className={
            hojaAngosta
              ? 'grid grid-cols-1 gap-3 md:grid-cols-3'
              : 'grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3'
          }
        >
          {data.metrics.map((m, i) => {
            // Fracción al total de la señal; métricas sin entrada en el mapa
            // (Marrow, mono) muestran su valor tal cual o nada.
            const fracTotal = fracNorm.get(m.name) ?? m.fraccion_pct;
            // Pool VACÍO (fracción ≈ 0): su T2* es un parámetro muerto que
            // descansa donde el ajuste lo dejó — no una medida. Mostrarlo
            // como número (el «Short 14.6 ms» al 0,0 %) invita a leer
            // basura con formato de dato.
            // EXCEPCIÓN 1: el slot BM congelado en el ancla — su T2* es el
            // ancla (medida en la ROI de médula o declarada antes de ajustar;
            // conocida por construcción), así que se muestra con su nota.
            // EXCEPCIÓN 2: pool PODADO por AICc (modo libre) — la fracción
            // fue FIJADA en 0 por parsimonia; la causa es una decisión
            // estadística, no un ajuste que "salió" vacío.
            const vacio = fracTotal != null && fracTotal < POOL_VACIO_PCT;
            const congelado = vacio && m.t2_congelado === true;
            const podado = vacio && esPoolPodado(m.name, data.pool_podado);
            return (
            <div
              key={`${m.name}-${i}`}
              className="rounded-xl border-l-4 p-3 bg-gray-50 dark:bg-navy-800 border border-gray-200 dark:border-navy-700"
              style={{ borderLeftColor: m.color ?? '#6b7280' }}
            >
              <p className="font-semibold text-xs uppercase tracking-wide text-gray-500 dark:text-gray-400">
                {m.name}
              </p>
              <p className="text-sm font-mono font-bold text-gray-800 dark:text-white mt-1">
                T2* = {vacio && !congelado ? 'n/d' : fmtMsStd(m.t2_us, m.t2_std_us)}
              </p>
              {vacio && congelado && (
                <p className="text-[11px] leading-snug text-gray-400">
                  {notaAncla?.trim()
                    || uiText("Congelado en el ancla (bi-comp de la ROI de médula) — sin señal en esta ROI (fracción < 0,5 %).")}
                </p>
              )}
              {/*
                La nota de poda va INDEPENDIENTE de la de congelado: en el
                híbrido ambas cosas son ciertas a la vez (T2_bm congelado en
                el ancla Y fracción eliminada por parsimonia), y cada nota
                explica un número distinto — el T2* y la fracción.
              */}
              {vacio && podado && (
                <p className="text-[11px] leading-snug text-amber-600 dark:text-amber-400">
                  {uiText("Podado por AICc (parsimonia): la fracción fue fijada en 0 porque el pool no paga sus grados de libertad.")}
                </p>
              )}
              {vacio && !congelado && !podado && (
                <p className="text-[11px] leading-snug text-gray-400">
                  {uiText("Pool vacío (fracción < 0,5 %): su T2* no es una medida.")}
                </p>
              )}
              {fracTotal != null && (
                <p className="text-xs font-mono text-gray-600 dark:text-gray-400">
                  {uiText("Fracción (total):")} {fmtPct(fracTotal)}
                </p>
              )}
              {m.r2 != null && (
                <p className="text-xs font-mono text-gray-600 dark:text-gray-400">
                  R² = {fmtNum(m.r2, 4)}
                </p>
              )}
              {m.rmse != null && (
                <p className="text-xs font-mono text-gray-600 dark:text-gray-400">
                  {/* En S/S₀ como el resto: el RMSE absoluto está en unidades
                      arbitrarias, no dice nada y salía como "0.00". */}
                  RMSE = {fmtSenal(norm(m.rmse), 4)} · S/S₀
                </p>
              )}
              {Object.entries(m.extra).map(([k, v]) => (
                <p key={k} className="text-xs font-mono text-gray-500">
                  {k} = {fmtNum(v, 2)}
                </p>
              ))}
            </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
