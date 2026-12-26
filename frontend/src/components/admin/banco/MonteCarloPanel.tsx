'use client';

import { useUiText } from 'components/Language';
/**
 * Monte Carlo: N repeticiones del mismo escenario con semillas distintas.
 *
 * POR QUÉ ESTO NO ES UN EXTRA
 * ---------------------------
 * Un ajuste aislado puede acertar **por suerte**. Un caso suelto no distingue
 * «el modelo funciona» de «esta semilla salió bien», y un sesgo pequeño y
 * sistemático —justo el que no se ve mirando un caso— sólo aparece al promediar.
 *
 * SESGO Y DISPERSIÓN SON DEFECTOS DISTINTOS
 * -----------------------------------------
 * - **Sesgo**: el estimador está corrido. Se mide con la MEDIANA, que no la
 *   arrastra una cola.
 * - **Dispersión**: está centrado, pero unas repeticiones se disparan.
 *
 * Corregir uno no arregla el otro, así que confundirlos manda a buscar el
 * problema donde no está. Medido sobre S1: `T2_pw` daba una media a +34,5 % de
 * la verdad y una mediana a +2,4 % — no había desplazamiento que corregir, había
 * una cola que explicar. Por eso se enseñan la media y la mediana juntas: la
 * diferencia entre ambas ES el diagnóstico.
 *
 * VA COMO JOB CON BARRA
 * ---------------------
 * Con N alto tarda minutos, y un barrido sin progreso es indistinguible de uno
 * colgado.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { MdBarChart, MdPlayArrow, MdStop } from 'react-icons/md';

import { BancoService } from 'services/banco.service';
import type {
  EstadisticoParametro, MonteCarloRequest, MonteCarloResultado, TestJobStatus,
} from 'types/banco.types';

const POLL_MS = 1500;

interface Props {
  /** Escenario y priors actuales de la página: el barrido usa los mismos. */
  peticion: Omit<MonteCarloRequest, 'n' | 'semilla_inicial'> | null;
}

const pct = (v: number | null, dec = 1) =>
  v == null || !isFinite(v) ? '—' : `${(v * 100).toFixed(dec)} %`;

const val = (v: number | null) =>
  v == null || !isFinite(v) ? '—'
    : v >= 1000 ? `${(v / 1000).toFixed(2)} ms` : `${v.toFixed(1)} µs`;

/**
 * Histograma en SVG puro. No se trae una librería de gráficos para esto: son
 * unos rectángulos, y la dependencia costaría más que el código.
 */
function Histograma({ e }: { e: EstadisticoParametro }) {
  const uiText = useUiText();
  const vals = e.valores ?? [];
  if (vals.length < 2) return null;

  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = max - min || 1;
  const N_CAJAS = 18;
  const cajas = new Array(N_CAJAS).fill(0);
  vals.forEach((v) => {
    const i = Math.min(N_CAJAS - 1, Math.floor(((v - min) / span) * N_CAJAS));
    cajas[i]++;
  });
  const alto = Math.max(...cajas) || 1;

  // Dónde cae la verdad dentro del eje: es la referencia que da sentido al resto.
  const xVerdad = e.verdadero != null && e.verdadero >= min && e.verdadero <= max
    ? ((e.verdadero - min) / span) * 100
    : null;

  return (
    <div className="mt-1.5">
      <svg viewBox="0 0 100 30" preserveAspectRatio="none" className="h-16 w-full">
        {cajas.map((c, i) => (
          <rect
            key={i}
            x={(i / N_CAJAS) * 100 + 0.3}
            y={30 - (c / alto) * 29}
            width={100 / N_CAJAS - 0.6}
            height={(c / alto) * 29}
            className="fill-brand-400/70"
          />
        ))}
        {xVerdad != null && (
          <line x1={xVerdad} y1={0} x2={xVerdad} y2={30}
                className="stroke-emerald-500" strokeWidth={0.6} />
        )}
      </svg>
      <div className="flex justify-between text-[9px] text-gray-400">
        <span>{val(min)}</span>
        {xVerdad != null && <span className="text-emerald-600">{uiText("▲ verdad")}</span>}
        <span>{val(max)}</span>
      </div>
    </div>
  );
}

function FilaParametro({ e }: { e: EstadisticoParametro }) {
  const uiText = useUiText();
  const sesgo = e.sesgo_mediana_relativo;
  const disp = e.dispersion_relativa;
  const haySesgo = sesgo != null && Math.abs(sesgo) > 0.10;
  const hayCola = disp != null && disp > 0.25;

  return (
    <div className="rounded-xl border border-gray-200 p-3 dark:border-navy-700">
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="font-mono text-sm font-semibold text-gray-800 dark:text-white">
          {e.parametro}
        </span>
        <span className="text-[11px] text-gray-400">
          {uiText("verdad")} {val(e.verdadero)} · {e.n_validos} {uiText("repeticiones")}
        </span>
        {haySesgo && (
          <span className="rounded-md bg-red-100 px-1.5 py-0.5 text-[10px] font-semibold
                           text-red-700 dark:bg-red-500/20 dark:text-red-300">
            {uiText("sesgo")}
          </span>
        )}
        {!haySesgo && hayCola && (
          <span className="rounded-md bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold
                           text-amber-800 dark:bg-amber-500/20 dark:text-amber-300">
            {uiText("muy disperso")}
          </span>
        )}
      </div>

      <div className="mt-1.5 grid grid-cols-2 gap-x-3 gap-y-1 sm:grid-cols-4">
        <div>
          <p className="text-[10px] uppercase text-gray-400">{uiText("Mediana")}</p>
          <p className="font-mono text-xs text-gray-800 dark:text-white">{val(e.mediana)}</p>
          <p className={`text-[10px] ${haySesgo ? 'font-semibold text-red-600' : 'text-gray-400'}`}>
            {pct(sesgo)} {uiText("de sesgo")}
          </p>
        </div>
        <div>
          <p className="text-[10px] uppercase text-gray-400">{uiText("Media")}</p>
          <p className="font-mono text-xs text-gray-600 dark:text-gray-300">{val(e.media)}</p>
          <p className="text-[10px] text-gray-400">{pct(e.sesgo_relativo)}</p>
        </div>
        <div>
          <p className="text-[10px] uppercase text-gray-400">{uiText("σ (dispersión)")}</p>
          <p className="font-mono text-xs text-gray-800 dark:text-white">{val(e.desviacion)}</p>
          <p className={`text-[10px] ${hayCola ? 'font-semibold text-amber-700' : 'text-gray-400'}`}>
            {pct(disp, 0)} {uiText("de la verdad")}
          </p>
        </div>
        <div>
          <p className="text-[10px] uppercase text-gray-400">{uiText("Distribución")}</p>
          <Histograma e={e} />
        </div>
      </div>

      {/*
        Cuando media y mediana discrepan mucho, la diferencia ES el diagnóstico:
        no hay un desplazamiento que corregir, hay una cola que explicar.
      */}
      {e.sesgo_relativo != null && sesgo != null &&
       Math.abs(e.sesgo_relativo - sesgo) > 0.15 && (
        <p className="mt-1.5 text-[10px] leading-snug text-gray-500 dark:text-gray-400">
          La <b>{uiText("media")}</b> ({pct(e.sesgo_relativo)}{uiText(") y la")} <b>{uiText("mediana")}</b> ({pct(sesgo)}{uiText(") discrepan: unas pocas repeticiones se disparan y arrastran la media. El estimador está")} <b>{uiText("centrado")}</b>{uiText("; el problema es la")} <b>{uiText("cola")}</b>{uiText(", no un desplazamiento.")}
        </p>
      )}
    </div>
  );
}

export default function MonteCarloPanel({ peticion }: Props) {
  const uiText = useUiText();
  const [n, setN] = useState(30);
  const [semillaInicial, setSemillaInicial] = useState(1000);
  const [jobId, setJobId] = useState<string | null>(null);
  const [estado, setEstado] = useState<TestJobStatus | null>(null);
  const [progreso, setProgreso] = useState(0);
  const [resultado, setResultado] = useState<MonteCarloResultado | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const parar = useCallback(() => {
    if (timer.current) { clearInterval(timer.current); timer.current = null; }
  }, []);

  // El intervalo se limpia SIEMPRE al desmontar: un poll vivo sobre un
  // componente que ya no existe seguiría pidiendo al backend para nadie.
  useEffect(() => parar, [parar]);

  useEffect(() => {
    if (!jobId) return;
    parar();
    timer.current = setInterval(async () => {
      try {
        const j = await BancoService.estadoMonteCarlo(jobId);
        setEstado(j.status);
        setProgreso(j.progreso);
        if (j.status === 'COMPLETED' || j.status === 'FAILED') {
          parar();
          setResultado(j.resultado ?? null);
          if (j.status === 'FAILED') setError(j.error ?? 'El barrido falló.');
        }
      } catch (e: any) {
        parar();
        setError(e.message);
      }
    }, POLL_MS);
    return parar;
  }, [jobId, parar]);

  const lanzar = useCallback(async () => {
    if (!peticion) return;
    setError(null); setResultado(null); setProgreso(0);
    try {
      const r = await BancoService.lanzarMonteCarlo({
        ...peticion, n, semilla_inicial: semillaInicial,
      });
      setJobId(r.job_id);
      setEstado('PENDING');
    } catch (e: any) {
      setError(e.message);
    }
  }, [peticion, n, semillaInicial]);

  const corriendo = estado === 'PENDING' || estado === 'RUNNING';

  if (!peticion) {
    return (
      <p className="text-sm text-gray-400">
        {uiText("El barrido repite un")} <b>{uiText("escenario simulado")}</b>{uiText(". Con datos propios de Excel no aplica: no hay de dónde sacar repeticiones distintas.")}
      </p>
    );
  }

  return (
    <div>
      <div className="flex items-start gap-2.5">
        <MdBarChart className="mt-0.5 h-6 w-6 shrink-0 text-brand-500" />
        <div>
          <h3 className="text-sm font-bold text-gray-800 dark:text-white">
            {uiText("Monte Carlo — ¿funciona el modelo, o salió bien esta semilla?")}
          </h3>
          <p className="mt-0.5 text-xs leading-snug text-gray-500 dark:text-gray-400">
            {uiText("Repite")} <b>{peticion.escenario}</b> {uiText("con semillas distintas. Es lo único que distingue un modelo que funciona de una tirada afortunada, y lo único que detecta un sesgo pequeño y sistemático.")}
          </p>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-end gap-3">
        <label className="text-xs text-gray-500 dark:text-gray-400">
          {uiText("Repeticiones")}
          <input
            type="number" min={2} max={500} value={n}
            onChange={(e) => setN(Math.max(2, Math.min(500, +e.target.value || 2)))}
            disabled={corriendo}
            className="ml-2 w-20 rounded-lg border border-gray-200 px-2 py-1 text-right
                       font-mono text-xs disabled:opacity-40 dark:border-navy-600
                       dark:bg-navy-800 dark:text-white"
          />
        </label>
        <label className="text-xs text-gray-500 dark:text-gray-400">
          {uiText("Semilla inicial")}
          <input
            type="number" value={semillaInicial}
            onChange={(e) => setSemillaInicial(+e.target.value || 0)}
            disabled={corriendo}
            className="ml-2 w-24 rounded-lg border border-gray-200 px-2 py-1 text-right
                       font-mono text-xs disabled:opacity-40 dark:border-navy-600
                       dark:bg-navy-800 dark:text-white"
          />
        </label>
        <button
          onClick={lanzar}
          disabled={corriendo}
          className="flex items-center gap-1.5 rounded-xl bg-brand-500 px-4 py-2 text-xs
                     font-semibold text-white disabled:opacity-40"
        >
          {corriendo ? <MdStop className="h-4 w-4" /> : <MdPlayArrow className="h-4 w-4" />}
          {corriendo ? uiText("Corriendo…") : uiText("Lanzar barrido")}
        </button>
        <span className="text-[11px] text-gray-400">
          {uiText("semillas")} {semillaInicial}…{semillaInicial + n - 1} · reproducible
        </span>
      </div>

      {corriendo && (
        <div className="mt-3">
          <div className="h-2 overflow-hidden rounded-full bg-gray-200 dark:bg-navy-700">
            <div className="h-full rounded-full bg-brand-500 transition-all duration-300"
                 style={{ width: `${Math.round(progreso * 100)}%` }} />
          </div>
          <p className="mt-1 text-[11px] text-gray-500">
            {Math.round(progreso * 100)} % · {Math.round(progreso * n)} {uiText("de")} {n} {uiText("repeticiones")}
          </p>
        </div>
      )}

      {error && (
        <div className="mt-3 rounded-xl border border-red-300 bg-red-50 p-3 text-sm
                        text-red-700 dark:border-red-500/40 dark:bg-red-500/10 dark:text-red-300">
          {uiText(error)}
        </div>
      )}

      {resultado && (
        <div className="mt-4">
          {resultado.veredicto && (
            <p className="rounded-xl border border-gray-200 bg-gray-50 p-3 text-sm
                          font-semibold text-gray-800 dark:border-navy-700
                          dark:bg-navy-800 dark:text-gray-100">
              {resultado.veredicto}
            </p>
          )}

          <p className="mt-2 text-[11px] text-gray-500 dark:text-gray-400">
            {resultado.n_completadas} {uiText("de")} {resultado.n_pedidas} {uiText("completadas")}
            {resultado.n_fallidas > 0 && uiText(" · {{0}} fallaron", resultado.n_fallidas)}
            {' · '}
            <b>{resultado.n_con_topes}</b> {uiText("con algún parámetro en tope")}
            {resultado.n_con_topes > 0 &&
              ` (${Math.round(100 * resultado.n_con_topes / Math.max(1, resultado.n_completadas))} %)`}
          </p>

          <div className="mt-3 flex flex-col gap-2">
            {resultado.estadisticos.map((e) => (
              <FilaParametro key={e.parametro} e={e} />
            ))}
          </div>

          {/*
            El ancla congelada no aparece a propósito. Sin decirlo, su ausencia
            parece un olvido; y si apareciera, mostraría un sesgo constante con
            dispersión cero que no dice nada del modelo.
          */}
          {peticion.origen_t2_bm === 'fijo' && (
            <p className="mt-2 text-[10px] leading-snug text-gray-400">
              <b>T2_bm</b> {uiText("no se puntúa: en modo de prior fijo es el ancla que se declaró, no una medida. Incluirlo daría un sesgo constante con dispersión cero — la firma de estar midiendo una constante.")}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
