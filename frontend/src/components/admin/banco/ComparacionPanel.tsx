'use client';

import { useUiText } from 'components/Language';
/**
 * Verdad contra ajuste — la pieza que no existe en producción.
 *
 * Con un paciente no hay verdad contra la que comparar; con un fantasma sí, y es
 * justo lo que convierte esta página en una **prueba** en vez de un visualizador
 * bonito. El veredicto responde a una sola pregunta: ¿recuperó la verdad, sí o
 * no?
 *
 * QUÉ NO SE ENSEÑA, Y POR QUÉ
 * ---------------------------
 * - **Sin verdad no hay tabla.** Cuando la serie viene de un Excel del usuario
 *   no hay contra qué comparar, así que no se pinta una tabla de errores con
 *   guiones: sería sugerir una medida que no existe.
 * - **El T2\* de médula congelado no aparece.** En modo de prior fijo su valor es
 *   el ancla que se declaró, no algo que el modelo haya medido. Puntuarlo sería
 *   cobrarle al ajuste una decisión de quien lo lanzó.
 *
 * ESTA TABLA NO DA EL VEREDICTO
 * -----------------------------
 * Mide **cuánto se desvió**, que no es lo mismo que **si el modelo acertó**. En
 * un escenario patológico los datos están rotos a propósito: las desviaciones
 * enormes son lo ESPERADO, y el acierto consiste en haberlos marcado. Por eso el
 * veredicto vive en `IndicadoresPanel` y aquí sólo se explica de dónde sale el
 * rojo — dos banners compitiendo, uno rojo y otro verde, se leerían como una
 * contradicción.
 */

import type { JSX } from 'react';
import { MdCheckCircle, MdError, MdWarning } from 'react-icons/md';

import type {
  ComparacionParametro, FamiliaEscenario, VeredictoParametro,
} from 'types/banco.types';

interface Props {
  comparacion: ComparacionParametro[];
  veredictoGlobal: string | null;
  /** Modo del prior; sirve para explicar por qué falta T2_bm. */
  origenT2bm?: string;
  /** Cambia cómo se lee la tabla, no lo que mide. */
  familia?: FamiliaEscenario | null;
}

const ESTILO: Record<VeredictoParametro, { clase: string; icono: JSX.Element | null }> = {
  ok:         { clase: 'text-emerald-700 dark:text-emerald-300',
                icono: <MdCheckCircle className="h-4 w-4" /> },
  regular:    { clase: 'text-amber-700 dark:text-amber-300',
                icono: <MdWarning className="h-4 w-4" /> },
  malo:       { clase: 'text-red-700 dark:text-red-300',
                icono: <MdError className="h-4 w-4" /> },
  sin_verdad: { clase: 'text-gray-400', icono: null },
};

const fmtUs = (v: number | null) =>
  v == null || !isFinite(v) ? '—'
    : v >= 1000 ? `${(v / 1000).toFixed(3)} ms` : `${v.toFixed(1)} µs`;

export default function ComparacionPanel({
  comparacion, veredictoGlobal, origenT2bm, familia,
}: Props) {
  const uiText = useUiText();
  if (comparacion.length === 0) {
    return (
      <div className="rounded-2xl border border-dashed border-gray-200 p-4 text-sm
                      text-gray-400 dark:border-navy-600">
        {uiText("Sin verdad conocida no hay comparación. El ajuste, los topes y la fiabilidad se siguen viendo a la derecha — lo único que falta es contra qué contrastarlos.")}
      </div>
    );
  }

  const esPatologico = familia === 'patologico';

  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold uppercase tracking-wide text-gray-700 dark:text-gray-200">
        {uiText("Verdad vs recuperado")}
      </h3>

      {/*
        Sin esto, un patológico enseña una tabla en rojo junto a un veredicto en
        verde y parece que la página se contradice. No se contradice: la tabla
        mide desviación, el veredicto mide acierto, y aquí NO son lo mismo.
      */}
      {esPatologico && (
        <p className="mb-2 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5
                      text-[11px] leading-snug text-amber-800
                      dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-300">
          {uiText("Escenario")} <b>{uiText("patológico")}</b>{uiText(": los datos están rotos a propósito, así que las desviaciones grandes son")} <b>{uiText("lo esperado")}</b>{uiText(". Esta tabla mide cuánto se desvió;")} <b>{uiText("si el modelo acertó lo dice el veredicto")}</b>{uiText(", y aquí acertar significa haberlo marcado.")}
        </p>
      )}

      <div className="overflow-hidden rounded-xl border border-gray-200 dark:border-navy-700">
        <table className="w-full">
          <thead className="bg-gray-50 dark:bg-navy-800">
            <tr className="text-[11px] uppercase tracking-wide text-gray-500">
              <th className="px-3 py-1.5 text-left font-semibold">{uiText("Parámetro")}</th>
              <th className="px-3 py-1.5 text-right font-semibold">{uiText("Verdad")}</th>
              <th className="px-3 py-1.5 text-right font-semibold">{uiText("Ajuste")}</th>
              <th className="px-3 py-1.5 text-right font-semibold">Error</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100 dark:divide-navy-700">
            {comparacion.map((c) => {
              const est = ESTILO[c.veredicto];
              return (
                <tr key={c.parametro}>
                  <td className="px-3 py-1.5 font-mono text-xs text-gray-600 dark:text-gray-300">
                    {c.parametro}
                  </td>
                  <td className="px-3 py-1.5 text-right font-mono text-xs text-gray-500">
                    {fmtUs(c.verdadero)}
                  </td>
                  <td className="px-3 py-1.5 text-right font-mono text-xs text-gray-800 dark:text-white">
                    {fmtUs(c.ajustado)}
                  </td>
                  <td className={`px-3 py-1.5 text-right font-mono text-xs font-semibold ${est.clase}`}>
                    <span className="inline-flex items-center justify-end gap-1">
                      {est.icono}
                      {c.error_relativo == null ? '—'
                        : `${(c.error_relativo * 100).toFixed(1)} %`}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {origenT2bm === 'fijo' && (
        <p className="mt-1.5 text-[11px] leading-snug text-gray-400">
          <b>T2_bm</b> {uiText("no aparece porque está")} <b>{uiText("congelado")}</b> {uiText("en el ancla que elegiste: su valor es una decisión declarada, no una medida, así que puntuarlo contra la verdad sería cobrarle al modelo algo que no ajustó.")}
        </p>
      )}

      {/*
        Resumen de la DESVIACIÓN, deliberadamente sobrio: el veredicto lo da
        `IndicadoresPanel`. Dos banners de colores distintos sobre el mismo
        resultado se leen como un desacuerdo de la página consigo misma.
      */}
      {veredictoGlobal && (
        <p className="mt-3 rounded-lg bg-gray-50 px-2.5 py-2 text-[11px] leading-snug
                      text-gray-600 dark:bg-navy-800 dark:text-gray-300">
          {veredictoGlobal}
          <span className="mt-0.5 block text-gray-400">
            {uiText("Lo marca el")} <b>{uiText("peor")}</b> {uiText("parámetro: acertar dos de tres no es recuperar la verdad.")}
          </span>
        </p>
      )}
    </div>
  );
}
