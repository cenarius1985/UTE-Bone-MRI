'use client';

import { useUiText } from 'components/Language';
/**
 * El veredicto del banco, y los indicadores que lo sostienen.
 *
 * ESTA ES LA PIEZA QUE CONVIERTE LA PÁGINA EN UNA PRUEBA
 * ------------------------------------------------------
 * Sin ella hay números bonitos y nadie sabe si están bien. La pregunta que
 * contesta es una sola: **¿hizo el modelo lo que este escenario exige?**
 *
 * Y esa pregunta NO es la misma para todos. En un escenario sano se le pide
 * recuperar la verdad; en uno patológico los datos están rotos a propósito, así
 * que recuperar la verdad es imposible y lo que se le exige es **marcarlo**.
 * Juzgar los dos con la misma regla pintaba en rojo los siete patológicos
 * cuando los siete estaban acertando.
 *
 * POR QUÉ HAY TRES RESULTADOS Y NO DOS
 * ------------------------------------
 * Entre «pasa» y «falla» hay un tercer caso que importa más que ninguno:
 * **degrada avisando**. Un modelo que no puede con unos datos ruidosos y lo
 * DICE es utilizable. Uno que se equivoca y se calla, no — y su número acaba en
 * un informe indistinguible de una medida. Fundir los dos en un «no pasa»
 * perdería justo esa distinción.
 *
 * POR QUÉ LOS INDICADORES VAN JUNTOS
 * ----------------------------------
 * Sueltos engañan. Un R² de 0,99 con dos parámetros en tope no es un buen
 * ajuste: es uno que chocó con los límites del espacio de búsqueda y describió
 * la curva con valores que no son medidas. Mirar el R² solo es exactamente cómo
 * T2_bw estuvo clavado en 1 ms durante meses sin que nadie lo notara.
 */

import type { JSX } from 'react';
import {
  MdCheckCircle, MdErrorOutline, MdHelpOutline, MdReportProblem,
} from 'react-icons/md';

import type {
  Evaluacion, IndicadoresGlobales, ResultadoEvaluacion,
} from 'types/banco.types';

interface Props {
  evaluacion: Evaluacion | null;
  indicadores: IndicadoresGlobales | null;
}

const ESTILO: Record<ResultadoEvaluacion, {
  marco: string; texto: string; icono: JSX.Element;
}> = {
  pasa: {
    marco: 'border-emerald-300 bg-emerald-50 dark:border-emerald-500/40 dark:bg-emerald-500/10',
    texto: 'text-emerald-800 dark:text-emerald-300',
    icono: <MdCheckCircle className="h-6 w-6 shrink-0" />,
  },
  degrada_avisando: {
    marco: 'border-amber-300 bg-amber-50 dark:border-amber-500/40 dark:bg-amber-500/10',
    texto: 'text-amber-800 dark:text-amber-300',
    icono: <MdReportProblem className="h-6 w-6 shrink-0" />,
  },
  falla: {
    marco: 'border-red-400 bg-red-50 dark:border-red-500/50 dark:bg-red-500/10',
    texto: 'text-red-800 dark:text-red-300',
    icono: <MdErrorOutline className="h-6 w-6 shrink-0" />,
  },
  sin_criterio: {
    marco: 'border-gray-200 bg-gray-50 dark:border-navy-600 dark:bg-navy-800',
    texto: 'text-gray-600 dark:text-gray-300',
    icono: <MdHelpOutline className="h-6 w-6 shrink-0" />,
  },
};

const JUZGA: Record<string, string> = {
  ajuste: 'Se juzga por el ajuste',
  aicc: 'Se juzga por el AICc',
  validacion: 'Se juzga en la validación',
};

const num = (v: number | null | undefined, dec = 3) =>
  v == null || !isFinite(v) ? '—' : v.toFixed(dec);

/** Una celda del panel. `alerta` la pinta en rojo sin necesitar leer el número. */
function Dato({ etiqueta, valor, alerta = false, nota }: {
  etiqueta: string; valor: string; alerta?: boolean; nota?: string;
}) {
  const uiText = useUiText();
  return (
    <div className="rounded-lg bg-gray-50 px-2.5 py-1.5 dark:bg-navy-800">
      <p className="text-[10px] uppercase tracking-wide text-gray-400">{uiText(etiqueta)}</p>
      <p className={`font-mono text-sm font-semibold ${
        alerta ? 'text-red-600 dark:text-red-400' : 'text-gray-800 dark:text-white'}`}>
        {valor}
      </p>
      {nota && <p className="mt-0.5 text-[10px] leading-tight text-gray-400">{uiText(nota)}</p>}
    </div>
  );
}

export default function IndicadoresPanel({ evaluacion, indicadores }: Props) {
  const uiText = useUiText();
  if (!evaluacion && !indicadores) return null;

  const est = ESTILO[evaluacion?.resultado ?? 'sin_criterio'];

  return (
    <div>
      {/* ── El veredicto ── */}
      {evaluacion && (
        <div className={`rounded-xl border p-3.5 ${est.marco}`}>
          <div className={`flex items-start gap-2.5 ${est.texto}`}>
            {est.icono}
            <div className="min-w-0">
              <p className="text-sm font-bold">{uiText(evaluacion.titulo)}</p>
              <p className="mt-1 text-xs leading-snug opacity-90">{uiText(evaluacion.motivo)}</p>
            </div>
          </div>

          {/*
            Las marcas son la PRUEBA en un escenario patológico: son las señales
            que el modelo emitió por su cuenta, sin saber que los datos estaban
            rotos. Por eso se listan, y no se resumen en un contador.
          */}
          {evaluacion.marcas.length > 0 && (
            <div className="mt-2.5 border-t border-current/15 pt-2">
              <p className={`text-[10px] font-bold uppercase tracking-wide ${est.texto} opacity-70`}>
                {uiText("Lo que el modelo dijo por su cuenta")}
              </p>
              <ul className={`mt-1 list-inside list-disc text-[11px] leading-snug ${est.texto} opacity-90`}>
                {evaluacion.marcas.map((m) => <li key={m}>{m}</li>)}
              </ul>
            </div>
          )}

          {evaluacion.se_juzga_en !== 'ajuste' && (
            <p className={`mt-2 text-[10px] font-semibold uppercase tracking-wide ${est.texto} opacity-60`}>
              {JUZGA[evaluacion.se_juzga_en] ?? evaluacion.se_juzga_en}
            </p>
          )}
        </div>
      )}

      {/* ── Los indicadores que lo sostienen ── */}
      {indicadores && (
        <>
          <h3 className="mb-2 mt-4 text-sm font-semibold uppercase tracking-wide text-gray-700 dark:text-gray-200">
            {uiText("Indicadores del ajuste")}
          </h3>

          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            <Dato etiqueta="R² tricomponente" valor={num(indicadores.r2_tricomp, 4)}
                  alerta={(indicadores.r2_tricomp ?? 1) < 0}
                  nota={(indicadores.r2_tricomp ?? 1) < 0
                    ? 'negativo: peor que una recta' : undefined} />
            <Dato etiqueta="R² mono" valor={num(indicadores.r2_mono, 4)} />
            <Dato etiqueta="R² 2-comp" valor={num(indicadores.r2_bicomp, 4)} />

            <Dato etiqueta="Fiable"
                  valor={indicadores.fiable == null ? '—' : indicadores.fiable ? 'sí' : 'NO'}
                  alerta={indicadores.fiable === false} />
            <Dato etiqueta="Parámetros en tope" valor={String(indicadores.n_topes)}
                  alerta={indicadores.n_topes > 0}
                  nota={indicadores.params_en_tope.join(', ') || undefined} />
            <Dato etiqueta="La serie decae"
                  valor={indicadores.serie_monotona == null ? '—'
                        : indicadores.serie_monotona ? 'sí' : 'NO'}
                  alerta={indicadores.serie_monotona === false} />

                <Dato etiqueta="AICc recomienda"
                      valor={indicadores.modelo_recomendado ?? '—'} />
                <Dato etiqueta="Δ AICc" valor={num(indicadores.delta_aicc, 1)}
                      nota="AICc(3comp) − AICc(2comp)" />
                <Dato etiqueta="SNR medio"
                      valor={indicadores.snr_medio_db == null ? '—'
                            : `${indicadores.snr_medio_db.toFixed(1)} dB`} />

                {/*
                  El modo que corrió DE VERDAD. Es la pieza que faltó el 26-09:
                  un degrada_avisando se leyó como «el modelo falla con ruido»
                  cuando el banco corría libre puro (6 libres) sin decirlo —
                  pedían roi+cong+libre y viajaba sólo la mitad.
                */}
                <Dato etiqueta="Modo T2_bm que corrió"
                      valor={indicadores.modo_ajuste ?? '—'}
                      nota={indicadores.modo_ajuste?.includes('NO aplicó')
                        ? 'el congelado pedido no se aplicó: ver ROI de médula'
                        : undefined} />
              </div>

          {/*
            El aviso que evita la lectura ingenua. El R² alto con topes es
            exactamente el patrón que escondió T2_bw clavado en 1 ms durante
            meses: la curva encaja, pero el número no es una medida.
          */}
          {indicadores.n_topes > 0 && (indicadores.r2_tricomp ?? 0) > 0.95 && (
            <p className="mt-2 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5
                          text-[11px] leading-snug text-amber-800
                          dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-300">
              <b>{uiText("R² alto con parámetros en tope.")}</b> {uiText("La curva encaja, pero los parámetros pegados al límite")} <b>{uiText("no son medidas")}</b>{uiText(": son los bordes del espacio de búsqueda. Un R² bueno no rescata a un ajuste que chocó con ellos.")}
            </p>
          )}
        </>
      )}
    </div>
  );
}
