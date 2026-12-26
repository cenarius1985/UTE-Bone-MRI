'use client';

import { currentRegion, useUiText, currentText } from 'components/Language';
/**
 * TricomponentLLMAnalysisCard
 * ===========================
 * Panel que invoca al core api_llm para producir un pre-análisis textual
 * de los resultados del modelo tricomponente (cortical) o mono (otros tejidos).
 *
 * Implementación según `documentacion/context-llm-analisis-t2.md` §§ 7-8.
 * - Botón único que cambia label según haya cache o no.
 * - Streaming SSE para UX en vivo.
 * - Persistencia transparente vía `consumer_ref = "tri:<analysis_id>"`.
 *
 * Estados:
 *   loading_history → idle | cached
 *   idle            → generating → cached
 *   cached          → generating (al apretar Actualizar) → cached
 *   error           → idle (al apretar Reintentar)
 */

import { useEffect, useMemo, useState } from 'react';
import {
  MdAutoAwesome, MdCancel, MdCheck, MdEdit, MdPerson, MdRefresh, MdWarning,
} from 'react-icons/md';

import {
  analyzeStream,
  getHistory,
  getJob,
  updateJobResponse,
} from 'services/llmAnalysis.service';
import type {
  T2StarPlotData,
  T2StarResults,
  TipoTejido,
} from 'types/tricomponent.types';

import {
  buildTricompContext,
  buildTricompPrompt,
  computeSignalSummary,
  detectAnomalies,
  tricompCacheKey,
} from './tricompPromptBuilder';


// ── Props ─────────────────────────────────────────────────────────────────────

interface Props {
  analysisId: string;
  results: T2StarResults;
  plotData: T2StarPlotData | null;
  tipoTejido: TipoTejido;
  pacienteId?: string;
  fecha?: string;
  hora?: string;
  algoritmo?: string;
  // Modo de definición del TEJIDO + espacio (feature Mapa T2 decaimiento rápido)
  modoTejido?: string;
  seleccionPercentil?: number | null;
  seleccionNPixeles?: number | null;
  seleccionUmbralT2Us?: number | null;
  usarAlineadas?: boolean;

  /**
   * Prompt y contexto alternativos. Sin ellos la tarjeta se comporta
   * **exactamente** igual que siempre: es una extensión aditiva.
   *
   * Existe para el banco de pruebas, donde la pregunta no es la misma. Con un
   * paciente se pregunta «¿qué significa este T2*?»; con un fantasma de verdad
   * conocida la pregunta es **«¿acertó el modelo, y si no, por qué?»**.
   *
   * Se inyecta el prompt en vez de duplicar la tarjeta a propósito: un fork
   * haría que el análisis del banco dejara de ser el de producción, que es
   * justo lo que el banco existe para evitar. Lo que cambia es el texto, no el
   * streaming, ni la caché, ni el renderizado.
   */
  promptOverride?: string;
  contextOverride?: Record<string, unknown>;
}


// ── Estado interno ────────────────────────────────────────────────────────────

type CachedState = {
  phase: 'cached';
  response: string;
  createdAt: string;
  jobId: string;
  tokensOut: number;
  latencyMs: number;
  /** Qué modelo respondió DE VERDAD, y si hubo que caer al local (D4). */
  provider?: string;
  fallback?: boolean;
  fallbackDesde?: string;
  fallbackMotivo?: string;
  edited?: boolean;
  editedAt?: string;
  editedBy?: string;
};

type State =
  | { phase: 'loading_history' }
  | { phase: 'idle' }
  | { phase: 'generating'; text: string }
  | CachedState
  | { phase: 'editing'; source: CachedState; draft: string; saving: boolean; error?: string }
  | { phase: 'error'; message: string };


// ── Helpers ──────────────────────────────────────────────────────────────────

function fmtAgo(iso: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const diffMs = Date.now() - d.getTime();
  const diffMin = Math.round(diffMs / 60000);
  if (diffMin < 1) return 'hace menos de 1 min';
  if (diffMin < 60) return `hace ${diffMin} min`;
  const diffH = Math.round(diffMin / 60);
  if (diffH < 24) return `hace ${diffH} h`;
  return d.toLocaleString(currentRegion());
}


// ── Componente ────────────────────────────────────────────────────────────────

export default function TricomponentLLMAnalysisCard({
  analysisId,
  results,
  plotData,
  tipoTejido,
  pacienteId,
  fecha,
  hora,
  algoritmo,
  modoTejido,
  seleccionPercentil,
  seleccionNPixeles,
  seleccionUmbralT2Us,
  usarAlineadas,
  promptOverride,
  contextOverride,
}: Props) {
  const uiText = useUiText();
  const [state, setState] = useState<State>({ phase: 'loading_history' });

  const cacheKey = useMemo(() => tricompCacheKey(analysisId), [analysisId]);

  // Detección preventiva de anomalías (banderita opcional sobre el botón)
  const anomalies = useMemo(() => {
    const signal = computeSignalSummary(results, plotData);
    return detectAnomalies(results, signal);
  }, [results, plotData]);

  // Lookup al mount o cuando cambia el analysisId
  useEffect(() => {
    let cancelled = false;
    if (!analysisId) return;

    setState({ phase: 'loading_history' });
    (async () => {
      try {
        const page = await getHistory({
          source: 'frontend',
          consumer_ref: cacheKey,
          limit: 1,
        });
        if (cancelled) return;

        if (page.items.length === 0) {
          setState({ phase: 'idle' });
          return;
        }
        const latest = page.items[0];
        const full = await getJob(latest.job_id);
        if (cancelled) return;
        setState({
          phase: 'cached',
          response: full.response ?? '',
          createdAt: full.created_at ?? latest.created_at ?? '',
          jobId: full.job_id,
          tokensOut: full.tokens_output ?? 0,
          latencyMs: full.latency_ms ?? 0,
          edited: !!full.edited,
          editedAt: full.edited_at ?? undefined,
          editedBy: full.edited_by ?? undefined,
        });
      } catch (e) {
        if (cancelled) return;
        setState({
          phase: 'error',
          message: e instanceof Error ? e.message : String(e),
        });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [cacheKey, analysisId]);

  // Acciones de edición humana
  function startEditing() {
    if (state.phase !== 'cached') return;
    setState({ phase: 'editing', source: state, draft: state.response, saving: false });
  }

  function cancelEditing() {
    if (state.phase !== 'editing') return;
    setState(state.source);
  }

  function updateDraft(text: string) {
    if (state.phase !== 'editing') return;
    setState({ ...state, draft: text });
  }

  async function saveEdit() {
    if (state.phase !== 'editing') return;
    const { source, draft } = state;
    const trimmed = draft.trim();
    if (!trimmed) {
      setState({ ...state, error: 'El texto no puede quedar vacío.' });
      return;
    }
    if (trimmed === source.response.trim()) {
      // Sin cambios — sólo volver a cached
      setState(source);
      return;
    }
    setState({ ...state, saving: true, error: undefined });
    try {
      const result = await updateJobResponse(source.jobId, {
        response: trimmed,
        edited_by: 'frontend',
      });
      setState({
        ...source,
        response: result.response,
        edited: true,
        editedAt: result.edited_at,
        editedBy: result.edited_by,
      });
    } catch (e) {
      setState({
        ...state,
        saving: false,
        error: e instanceof Error ? e.message : String(e),
      });
    }
  }

  // Acción: generar / actualizar
  async function generate() {
    const meta = {
      analysisId, pacienteId, fecha, hora, algoritmo, tipoTejido,
      modoTejido, seleccionPercentil, seleccionNPixeles, seleccionUmbralT2Us, usarAlineadas,
    };
    const prompt = promptOverride ?? buildTricompPrompt(results, plotData, meta);
    const context = contextOverride ?? buildTricompContext(results, plotData, meta);

    setState({ phase: 'generating', text: '' });
    let acc = '';
    try {
      for await (const ev of analyzeStream(
        {
          prompt,
          context,
          // max_tokens es un TECHO, no un objetivo. 800 dejaba sin responder a los
          // modelos de razonamiento (kimi-k3 gasta ~3000 tokens pensando antes de
          // escribir); 4000 les da margen. Los modelos que responden corto —el
          // local incluido— siguen parando cuando terminan, asi que no cuesta mas.
          params: { temperature: 0.2, max_tokens: 4000 },
        },
        'frontend',
      )) {
        if (ev.event === 'token') {
          acc += ev.data.t;
          setState({ phase: 'generating', text: acc });
        } else if (ev.event === 'done') {
          setState({
            phase: 'cached',
            response: acc,
            createdAt: new Date().toISOString(),
            jobId: ev.data.job_id,
            tokensOut: ev.data.tokens_output ?? 0,
            latencyMs: ev.data.latency_ms ?? 0,
            provider: (ev.data as any).provider,
            fallback: (ev.data as any).fallback,
            fallbackDesde: (ev.data as any).fallback_desde,
            fallbackMotivo: (ev.data as any).fallback_motivo,
          });
        } else if (ev.event === 'error') {
          setState({ phase: 'error', message: ev.data.error });
          return;
        }
      }
    } catch (e) {
      setState({
        phase: 'error',
        message: e instanceof Error ? e.message : String(e),
      });
    }
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  return (
    <div className="rounded-xl border border-purple-200 dark:border-purple-700/50 bg-purple-50/40 dark:bg-purple-900/10 p-5">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-bold uppercase tracking-wide text-purple-700 dark:text-purple-300">
            <MdAutoAwesome className="h-5 w-5" />
            {uiText("Pre-análisis con IA")}
          </h3>
          <p className="mt-0.5 text-xs text-gray-500 dark:text-gray-400">
            {uiText("Genera una interpretación textual automatizada de los resultados. Podés editarla manualmente para complementar o corregir alucinaciones. Es una aproximación de resultados de investigación — no reemplaza el criterio del investigador.")}
          </p>
        </div>
        <div className="flex gap-2 shrink-0">
          {renderButton(state, generate, startEditing)}
        </div>
      </div>

      {/* Banderita de anomalías detectadas (sólo en idle o cached) */}
      {(state.phase === 'idle' || state.phase === 'cached') &&
        anomalies.count > 0 && (
          <div className="mb-3 flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 dark:bg-amber-900/20 dark:border-amber-700/50 p-2.5 text-xs text-amber-800 dark:text-amber-200">
            <MdWarning className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="font-semibold">
                {uiText("Se detectaron")} {anomalies.count} {uiText("valor(es) fuera de rango físico — el pre-análisis los marcará como artefactos:")}
              </p>
              <ul className="mt-1 list-disc list-inside text-amber-700 dark:text-amber-300">
                {anomalies.reasons.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
            </div>
          </div>
        )}

      {/* Área de resultado */}
      {renderContent(state, anomalies.count > 0, {
        onDraftChange: updateDraft,
        onSave: saveEdit,
        onCancel: cancelEditing,
      })}
    </div>
  );
}


// ── Sub-renders ───────────────────────────────────────────────────────────────

function renderButton(state: State, onGenerate: () => void, onEdit: () => void) {
  switch (state.phase) {
    case 'loading_history':
      return (
        <button
          disabled
          className="rounded-lg bg-gray-200 dark:bg-navy-700 px-4 py-2 text-sm text-gray-400"
        >
          {currentText("Cargando…")}
        </button>
      );
    case 'idle':
      return (
        <button
          onClick={onGenerate}
          className="flex items-center gap-1.5 rounded-lg bg-purple-500 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-purple-600"
        >
          <MdAutoAwesome className="h-4 w-4" />
          {currentText("Analizar con IA")}
        </button>
      );
    case 'generating':
      return (
        <button
          disabled
          className="flex items-center gap-1.5 rounded-lg bg-purple-400 px-4 py-2 text-sm font-semibold text-white opacity-80"
        >
          <MdAutoAwesome className="h-4 w-4 animate-pulse" />
          {currentText("Analizando…")}
        </button>
      );
    case 'cached':
      return (
        <>
          <button
            onClick={onEdit}
            title={currentText("Editar el texto manualmente para complementar o corregir alucinaciones")}
            className="flex items-center gap-1.5 rounded-lg border border-purple-300 dark:border-purple-700/50 bg-white dark:bg-navy-800 px-3 py-2 text-sm font-semibold text-purple-700 dark:text-purple-300 hover:bg-purple-50 dark:hover:bg-navy-700"
          >
            <MdEdit className="h-4 w-4" />
            {currentText("Editar")}
          </button>
          <button
            onClick={onGenerate}
            title={currentText("Generado {{0}} · {{1}} tokens · {{2}}s", fmtAgo(state.createdAt), state.tokensOut, (state.latencyMs / 1000).toFixed(1))}
            className="flex items-center gap-1.5 rounded-lg border border-purple-300 dark:border-purple-700/50 bg-white dark:bg-navy-800 px-4 py-2 text-sm font-semibold text-purple-700 dark:text-purple-300 hover:bg-purple-50 dark:hover:bg-navy-700"
          >
            <MdRefresh className="h-4 w-4" />
            {currentText("Actualizar análisis")}
          </button>
        </>
      );
    case 'editing':
      return (
        <span className="text-xs text-purple-700 dark:text-purple-300 italic px-2">
          {currentText("Editando — usá los botones del editor.")}
        </span>
      );
    case 'error':
      return (
        <button
          onClick={onGenerate}
          className="flex items-center gap-1.5 rounded-lg bg-red-500 px-4 py-2 text-sm font-semibold text-white hover:bg-red-600"
        >
          <MdRefresh className="h-4 w-4" />
          {currentText("Reintentar")}
        </button>
      );
  }
}


interface EditorActions {
  onDraftChange: (text: string) => void;
  onSave: () => void;
  onCancel: () => void;
}


function renderContent(state: State, _hasAnomalies: boolean, edit: EditorActions) {
  switch (state.phase) {
    case 'loading_history':
      return (
        <div className="h-24 animate-pulse rounded-lg bg-purple-100/40 dark:bg-purple-900/10" />
      );
    case 'idle':
      return (
        <p className="rounded-lg border border-dashed border-purple-200 dark:border-purple-700/40 bg-white/50 dark:bg-navy-900/30 p-4 text-sm text-gray-500 dark:text-gray-400">
          {currentText("Aún no hay un pre-análisis para esta ROI. Apretá")} <b>{currentText("Analizar con IA")}</b>
          {' '}{currentText("para generar uno. Se guarda automáticamente y aparecerá al volver a este análisis.")}
        </p>
      );
    case 'generating':
      return (
        <div className="rounded-lg border border-purple-200 dark:border-purple-700/40 bg-white dark:bg-navy-900/30 p-4">
          <div className="mb-2 flex items-center gap-2 text-xs text-purple-600 dark:text-purple-300">
            <span className="inline-block h-2 w-2 animate-ping rounded-full bg-purple-500" />
            {/* Mientras genera NO se sabe aun que proveedor respondera (lo decide
                el backend y llega en el evento 'done'). Antes ponia "modelo
                local" a fuego, lo que hacia creer que el modelo remoto no se
                usaba aunque si respondiera. El proveedor real se muestra al
                terminar. */}
            {currentText("Generando el análisis…")}
          </div>
          <p className="whitespace-pre-line text-sm leading-relaxed text-gray-700 dark:text-gray-200">
            {currentText(state.text) || <span className="text-gray-400 italic">{currentText("Esperando primer token…")}</span>}
          </p>
        </div>
      );
    case 'cached':
      return (
        <div className="rounded-lg border border-purple-200 dark:border-purple-700/40 bg-white dark:bg-navy-900/30 p-4">
          {state.edited && (
            <div className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-emerald-300 dark:border-emerald-700/50 bg-emerald-50 dark:bg-emerald-900/20 px-2 py-0.5 text-[10px] text-emerald-700 dark:text-emerald-300">
              <MdPerson className="h-3 w-3" />
              {currentText("Editado por humano")}
              {state.editedAt && <span className="text-emerald-500"> · {fmtAgo(state.editedAt)}</span>}
              {state.editedBy && state.editedBy !== 'frontend' && (
                <span className="text-emerald-500"> · {state.editedBy}</span>
              )}
            </div>
          )}
          {/*
            Aviso de fallback (D4). Va ANTES del texto y bien visible: el
            informe lo genero un modelo DISTINTO del que el usuario eligio, y
            eso cambia como hay que leerlo. Un icono discreto no bastaria.
          */}
          {state.fallback && (
            <div className="mb-3 rounded-xl border border-amber-300 bg-amber-50 p-3
                            dark:border-amber-500/40 dark:bg-amber-500/10">
              <p className="text-sm font-semibold text-amber-800 dark:text-amber-300">
                {currentText("Respondio el modelo local, no el que elegiste")}
              </p>
              <p className="mt-1 text-xs text-amber-700 dark:text-amber-200/80">
                {state.fallbackDesde ? <><b>{state.fallbackDesde}</b> {currentText("no pudo atender el analisis")}</> : currentText("El proveedor remoto no pudo atender el analisis")}
                {state.fallbackMotivo ? <>: {state.fallbackMotivo}</> : '.'}
                {' '}{currentText("El texto de abajo lo genero")} <b>{state.provider ?? currentText("el modelo local")}</b>{currentText(", que es mas pequeno: conviene revisarlo con mas cuidado y, si hace falta, arreglar la credencial en Ajustes y volver a lanzarlo.")}
              </p>
            </div>
          )}
          <p className="whitespace-pre-line text-sm leading-relaxed text-gray-700 dark:text-gray-200">
            {state.response}
          </p>
          <p className="mt-3 border-t border-gray-100 dark:border-navy-700 pt-2 text-[10px] text-gray-400 font-mono">
            {currentText("Generado")} {fmtAgo(state.createdAt)} · {state.tokensOut} tokens ·{' '}
            {(state.latencyMs / 1000).toFixed(1)}s ·{' '}
            <span title={state.jobId}>{state.jobId.slice(0, 24)}…</span>
          </p>
        </div>
      );
    case 'editing':
      return (
        <div className="rounded-lg border border-purple-400 dark:border-purple-600 bg-white dark:bg-navy-900/30 p-4">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-purple-700 dark:text-purple-300">
              {currentText("Editando texto · los cambios se guardan en el mismo análisis")}
            </span>
            <span className="text-[10px] text-gray-400 font-mono">{state.draft.length} chars</span>
          </div>
          <textarea
            value={state.draft}
            onChange={(e) => edit.onDraftChange(e.target.value)}
            disabled={state.saving}
            rows={Math.max(8, Math.min(24, state.draft.split('\n').length + 2))}
            className="w-full rounded border border-purple-200 dark:border-purple-700/40 bg-white dark:bg-navy-800 p-3 text-sm leading-relaxed text-gray-800 dark:text-gray-100 focus:outline-none focus:border-purple-500 disabled:opacity-60 font-mono"
            placeholder={currentText("Editá el texto del análisis…")}
          />
          {state.error && (
            <p className="mt-2 text-xs text-red-600 dark:text-red-400">{currentText(state.error)}</p>
          )}
          <div className="mt-3 flex items-center justify-end gap-2">
            <button
              onClick={edit.onCancel}
              disabled={state.saving}
              className="flex items-center gap-1.5 rounded-lg border border-gray-300 dark:border-navy-600 bg-white dark:bg-navy-800 px-3 py-1.5 text-sm font-medium text-gray-600 dark:text-gray-300 hover:bg-gray-50 dark:hover:bg-navy-700 disabled:opacity-50"
            >
              <MdCancel className="h-4 w-4" />
              {currentText("Cancelar")}
            </button>
            <button
              onClick={edit.onSave}
              disabled={state.saving}
              className="flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-sm font-semibold text-white hover:bg-emerald-600 disabled:opacity-60"
            >
              <MdCheck className="h-4 w-4" />
              {state.saving ? currentText("Guardando…") : currentText("Guardar")}
            </button>
          </div>
        </div>
      );
    case 'error':
      return (
        <div className="rounded-lg border border-red-300 bg-red-50 dark:bg-red-900/20 p-3 text-sm text-red-700 dark:text-red-300">
          <p className="font-semibold">{currentText("Error generando el pre-análisis:")}</p>
          <p className="mt-1 font-mono text-xs break-all">{currentText(state.message)}</p>
          <p className="mt-2 text-xs text-red-600 dark:text-red-400">
            {currentText("Revisa la conexión y el modelo en")} <a className="underline" href="/admin/settings/llm">{currentText("Modelo de IA")}</a>.
          </p>
        </div>
      );
  }
}
