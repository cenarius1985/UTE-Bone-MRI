'use client';

import { useUiText } from 'components/Language';
/**
 * PerpendicularParamsPanel
 * ========================
 * Parámetros del método PERPENDICULAR de grosor cortical + tamaño de píxel.
 * Todos los parámetros a la vista, cada uno con sus límites y una ayuda que
 * dice QUÉ cambia al modificarlo (nada oculto). Los límites son los mismos que
 * valida el backend (PerpendicularParams).
 *
 * Tamaño de píxel (decisión D4): manda el que viene en el .dcm; para imágenes
 * sin PixelSpacing (p. ej. las UTE) se ingresa a mano, con la ayuda FOV ÷ matriz.
 * El origen (header o manual) queda registrado en la medición.
 *
 * Con la réplica exacta de test.m varios parámetros no intervienen en el
 * muestreo (SIN_USO_EN_REPLICA y «Dirección del perfil»): quedan deshabilitados
 * y con una nota que lo dice, en vez de aceptar cambios que no harían nada.
 */

import { useEffect, useState } from 'react';
import { MdRestore } from 'react-icons/md';
import {
  ESTADISTICAS, MUESTREOS, NORMALES, PARAM_POR_CLAVE, PERP_PARAMS_DEFAULT, PERP_PARAMETROS,
  SIN_USO_EN_REPLICA,
  espaciadoTexto, fovEntreMatriz, parametroValido, parseNumero, type ParametroNumerico,
} from 'components/admin/segmentacion/perpendicularData';
import type {
  PerpendicularParams, PerpendicularThresholdPreview, RoiHistogram,
} from 'types/segmentacion.types';

export type ModoSpacing = 'header' | 'manual';

interface Props {
  params: PerpendicularParams;
  onParams: (p: PerpendicularParams) => void;
  /** [fila, columna] mm/px del header del .dcm; null si la imagen no lo trae. */
  headerSpacing: [number, number] | null;
  spacingModo: ModoSpacing;
  onSpacingModo: (m: ModoSpacing) => void;
  spacingFila: string;
  spacingColumna: string;
  onSpacingFila: (v: string) => void;
  onSpacingColumna: (v: string) => void;
  /** Ayuda FOV ÷ matriz (mismo FOV/Nx que usan la cruz y el tramo). */
  fovMm: string;
  nx: string;
  onFovMm: (v: string) => void;
  onNx: (v: string) => void;
  onAplicarFov: () => void;
  /** Ayuda del umbral para el rectángulo dibujado (null = sin rectángulo aún). */
  thrAid: PerpendicularThresholdPreview | null;
}

const INPUT = 'mt-1 w-full rounded border border-gray-300 bg-white px-2 py-1 text-sm ' +
  'dark:border-navy-600 dark:bg-navy-800 dark:text-white disabled:opacity-50';
const AYUDA = 'mt-1 text-[11px] leading-snug text-gray-500 dark:text-gray-400';
const SELECT = 'mt-1 w-full rounded border border-gray-300 bg-white px-2 py-1 text-sm ' +
  'dark:border-navy-600 dark:bg-navy-800 dark:text-white disabled:opacity-50';

/** Campo numérico: escribe el valor en cuanto sirve al backend (mismos límites
 *  y enteros que allá); lo que aún no sirve (vacío, a medio tipear, fuera de
 *  límites o con decimales en un campo entero) se queda en el campo y, al salir
 *  de él, vuelve al último valor válido. */
function CampoNumero({ valor, alCambiar, spec, deshabilitado = false }: {
  valor: number;
  alCambiar: (n: number) => void;
  spec: ParametroNumerico;
  deshabilitado?: boolean;
}) {
  const uiText = useUiText();
  const { label, ayuda, min, max, step, unidad, entero } = spec;
  const [texto, setTexto] = useState(String(valor));
  useEffect(() => { setTexto(String(valor)); }, [valor]);

  const sirve = (n: number | null) => n !== null && parametroValido(spec.clave, n);
  const n = parseNumero(texto);

  return (
    <div>
      <label className="block text-sm">
        <span className="flex items-baseline justify-between gap-2">
          <span>{uiText(label)}</span>
          <span className="text-[11px] text-gray-400">
            {min} {uiText("a")} {max !== null ? max : uiText("sin tope")}{entero ? uiText(" · entero") : ''} {unidad}
          </span>
        </span>
        <input
          type="number" min={min} max={max ?? undefined} step={step} value={texto}
          disabled={deshabilitado}
          onChange={(e) => {
            setTexto(e.target.value);
            const v = parseNumero(e.target.value);
            if (sirve(v)) alCambiar(v as number);
          }}
          onBlur={() => { if (!sirve(n)) setTexto(String(valor)); }}
          className={INPUT}
        />
      </label>
      <p className={AYUDA}>{uiText(ayuda)}</p>
    </div>
  );
}

/** Histograma de intensidades crudas del rectángulo, con el umbral marcado.
 *  Escala logarítmica en altura: cuando un nivel domina, el otro sigue visible. */
function HistogramaUmbral({ hist, thr }: { hist: RoiHistogram; thr: number }) {
  const uiText = useUiText();
  const n = hist.counts.length;
  const vmaxC = Math.max(...hist.counts, 1);
  const vmin = hist.edges[0];
  const vmax = hist.edges[n];
  const ancho = 100 / n;
  const xThr = vmax > vmin ? ((Math.min(Math.max(thr, vmin), vmax) - vmin) / (vmax - vmin)) * 100 : 50;
  return (
    <div>
      <svg viewBox="0 0 100 30" preserveAspectRatio="none" className="h-16 w-full rounded border border-gray-200 bg-white dark:border-navy-600 dark:bg-navy-800">
        {hist.counts.map((c, i) => {
          const alto = 30 * Math.log1p(c) / Math.log1p(vmaxC);
          const bajoUmbral = (hist.edges[i] + hist.edges[i + 1]) / 2 < thr;
          return (
            <rect key={i} x={i * ancho} y={30 - alto} width={ancho} height={alto}
              fill={bajoUmbral ? '#ef4444' : '#94a3b8'} opacity={bajoUmbral ? 0.8 : 0.6} />
          );
        })}
        <line x1={xThr} x2={xThr} y1={0} y2={30} stroke="#d946ef" strokeWidth={2} vectorEffect="non-scaling-stroke" />
      </svg>
      <div className="mt-0.5 flex justify-between text-[10px] text-gray-400">
        <span>{vmin}</span>
        <span>
          {(hist.dark_fraction * 100).toFixed(1)} {uiText("% del rectángulo bajo el umbral")}
        </span>
        <span>{vmax}</span>
      </div>
    </div>
  );
}

export default function PerpendicularParamsPanel({
  params, onParams, headerSpacing, spacingModo, onSpacingModo, spacingFila, spacingColumna,
  onSpacingFila, onSpacingColumna, fovMm, nx, onFovMm, onNx, onAplicarFov, thrAid,
}: Props) {
  const uiText = useUiText();
  const cambiar = (clave: keyof PerpendicularParams) => (v: unknown) => onParams({ ...params, [clave]: v });
  const enReplica = params.sampling === 'replica';
  const fovOk = fovEntreMatriz(fovMm, parseNumero(nx) ?? 0, parseNumero(nx) ?? 0) !== null;
  const fila = parseNumero(spacingFila);
  const col = parseNumero(spacingColumna);
  const espaciadoListo = fila !== null && col !== null && fila > 0 && col > 0;
  const hist = thrAid?.roi_hist ?? null;
  const sMin = hist ? Math.floor(hist.edges[0]) : 0;
  const sMax = hist ? Math.ceil(hist.edges[hist.counts.length]) : 1;

  return (
    <div className="space-y-4">
      {/* ── Tamaño de píxel ── */}
      <div className="rounded-md border border-indigo-200 bg-indigo-50/60 p-3 dark:border-indigo-800 dark:bg-indigo-900/20">
        <div className="text-sm font-semibold text-indigo-700 dark:text-indigo-300">{uiText("Tamaño de píxel")}</div>

        {headerSpacing && (
          <label className="mt-1.5 flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1"
              checked={spacingModo === 'manual'}
              onChange={(e) => onSpacingModo(e.target.checked ? 'manual' : 'header')} />
            <span>
              {uiText("Header del .dcm:")}{' '}
              <b>{espaciadoTexto(headerSpacing[0])} × {espaciadoTexto(headerSpacing[1])} mm/px</b>
              {spacingModo === 'header'
                ? uiText(" (fila × columna) — es el que se usa.")
                : uiText(" — marcado: se usa el valor ingresado a mano.")}
            </span>
          </label>
        )}

        {spacingModo === 'manual' && (
          <>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <label className="text-sm">{uiText("Fila (mm/px)")}
                <input type="number" min={0} step="any" value={spacingFila}
                  onChange={(e) => onSpacingFila(e.target.value)} className={INPUT} />
              </label>
              <label className="text-sm">{uiText("Columna (mm/px)")}
                <input type="number" min={0} step="any" value={spacingColumna}
                  onChange={(e) => onSpacingColumna(e.target.value)} className={INPUT} />
              </label>
            </div>
            <p className={AYUDA}>
              {uiText("Ingresado a mano (queda registrado como «manual»). Para una matriz cuadrada ambos valores son iguales: FOV ÷ N.")}
            </p>
            <div className="mt-2 flex flex-wrap items-end gap-2">
              <label className="text-xs">FOV (mm)
                <input type="number" min={0} step="any" value={fovMm}
                  onChange={(e) => onFovMm(e.target.value)} className={`${INPUT} w-24`} />
              </label>
              <span className="pb-2 text-xs text-gray-500">{uiText("÷ matriz N")}</span>
              <label className="text-xs">N
                <input type="number" min={1} step={1} value={nx}
                  onChange={(e) => onNx(e.target.value)} className={`${INPUT} w-20`} />
              </label>
              <button type="button" onClick={onAplicarFov} disabled={!fovOk}
                className="rounded-md border border-gray-300 px-2 py-1 text-xs font-medium hover:bg-gray-50 disabled:opacity-40 dark:border-navy-600 dark:text-white">
                {uiText("Calcular")}
              </button>
            </div>
            {!espaciadoListo && (
              <p className={`${AYUDA} text-amber-700 dark:text-amber-400`}>
                {headerSpacing
                  ? uiText("Ingresa los dos valores (mayores que cero) o vuelve al valor del header.")
                  : uiText("Esta imagen no trae el tamaño de píxel: ingrésalo para medir en milímetros.")}
              </p>
            )}
          </>
        )}
      </div>

      {/* ── Umbral + histograma del rectángulo ── */}
      <div className="rounded-md border border-gray-200 p-3 dark:border-navy-600">
        <CampoNumero valor={params.thr} alCambiar={cambiar('thr')} spec={PARAM_POR_CLAVE.thr} />
        {hist && sMax > sMin && (
          <>
            <input type="range" min={sMin} max={sMax} step={Math.max(1, (sMax - sMin) / 400)}
              value={Math.min(Math.max(params.thr, sMin), sMax)}
              aria-label={uiText("Umbral de intensidad")}
              onChange={(e) => onParams({ ...params, thr: Number(e.target.value) })}
              className="mt-2 w-full" />
            <HistogramaUmbral hist={hist} thr={params.thr} />
            <p className={AYUDA}>
              {uiText("Histograma de intensidades del rectángulo (rojo = bajo el umbral). El control deslizante abarca ese rango (")}{sMin}–{sMax}{uiText("); en rojo sobre la imagen se ven los píxeles que quedan por debajo.")}
            </p>
          </>
        )}
        {!hist && <p className={AYUDA}>{uiText("Dibuja el rectángulo para ver el histograma de intensidades y el control deslizante del umbral.")}</p>}
      </div>

      {/* ── Resto de los parámetros numéricos (los que la réplica no usa, deshabilitados) ── */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {PERP_PARAMETROS.filter((p) => p.clave !== 'thr').map((p) => (
          <CampoNumero
            key={p.clave} valor={params[p.clave]} alCambiar={cambiar(p.clave)} spec={p}
            deshabilitado={enReplica && SIN_USO_EN_REPLICA.includes(p.clave)}
          />
        ))}
      </div>

      {/* Rango de grosor: la única regla que cruza dos campos */}
      {params.max_mm <= params.min_mm && (
        <p className="text-xs text-amber-700 dark:text-amber-400">
          {uiText("El grosor máximo (")}{params.max_mm} {uiText("mm) debe ser mayor que el mínimo (")}{params.min_mm} mm).
        </p>
      )}

      {/* ── Opciones (dos por fila: con tres, las etiquetas largas se cortaban) ── */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label className="block text-sm">{uiText("Estadística principal")}
            <select value={params.statistic} onChange={(e) => cambiar('statistic')(e.target.value)} className={SELECT}>
              {ESTADISTICAS.map((e) => <option key={e.valor} value={e.valor}>{uiText(e.label)}</option>)}
            </select>
          </label>
          <p className={AYUDA}>{ESTADISTICAS.find((e) => e.valor === params.statistic)?.ayuda}</p>
        </div>
        <div>
          <label className="block text-sm">{uiText("Muestreo")}
            <select value={params.sampling} onChange={(e) => cambiar('sampling')(e.target.value)} className={SELECT}>
              {MUESTREOS.map((m) => <option key={m.valor} value={m.valor}>{uiText(m.label)}</option>)}
            </select>
          </label>
          <p className={AYUDA}>{MUESTREOS.find((m) => m.valor === params.sampling)?.ayuda}</p>
          {enReplica && (
            <p className={`${AYUDA} text-amber-700 dark:text-amber-400`}>
              {uiText("Con la réplica exacta los perfiles salen del borde, avanzan una línea entera del eje de rastreo por muestra y son perpendiculares a la recta ajustada del tramo. Por eso aquí no se usan «Dirección del perfil», «Ventana de la normal local», «Paso de muestreo» e «Inicio antes del borde»: quedan deshabilitados.")}
            </p>
          )}
        </div>
        <div className={enReplica ? 'opacity-50' : ''}>
          <label className="block text-sm">{uiText("Dirección del perfil")}
            <select value={params.normals} onChange={(e) => cambiar('normals')(e.target.value)}
              disabled={enReplica} className={SELECT}>
              {NORMALES.map((n) => <option key={n.valor} value={n.valor}>{uiText(n.label)}</option>)}
            </select>
          </label>
          <p className={AYUDA}>{NORMALES.find((n) => n.valor === params.normals)?.ayuda}</p>
        </div>
      </div>

      <button type="button" onClick={() => onParams({ ...PERP_PARAMS_DEFAULT })}
        className="inline-flex items-center gap-1 rounded-md border border-gray-300 px-2 py-1 text-xs text-gray-700 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-300">
        <MdRestore className="h-3.5 w-3.5" /> {uiText("Restablecer valores por defecto")}
      </button>
    </div>
  );
}
