/**
 * Cliente HTTP para la API LLM local (core/api_llm).
 *
 * Endpoint base configurable por env: NEXT_PUBLIC_LLM_API_URL.
 * Default: '/api/llm' — pasa por el reverse-proxy Nginx que ya tiene
 * `proxy_buffering off` configurado (crítico para SSE).
 *
 * Esta capa es agnóstica de dominio: NO arma prompts ni conoce de T2/tricomp.
 * Los consumidores (páginas /admin/mapas-t2, /admin/analisis-t2, etc.) arman
 * sus propios prompts y llaman a estas funciones.
 */

import Parse, { initParse } from 'utils/parseClient';

const BASE =
  (typeof process !== 'undefined' && process.env?.NEXT_PUBLIC_LLM_API_URL) ||
  '/api/llm';


// ── Tipos ────────────────────────────────────────────────────────────────────

export interface AnalyzeParams {
  temperature?: number;
  top_p?: number;
  max_tokens?: number;
  stop?: string[];
  model?: string;
  use_default_system?: boolean;
  extra_system?: string;
}

export interface AnalyzeContext {
  /** ID del job consumidor (ej. "t2_20260519_032835_316248") — facilita tracking. */
  consumer_ref?: string;
  /** Estadísticas u otra info estructurada — sólo se persiste, NO se concatena al prompt. */
  stats?: Record<string, unknown>;
  /** ID de paciente, opcional. */
  paciente_id?: string;
  [k: string]: unknown;
}

export interface AnalyzeRequestPayload {
  prompt: string;
  context?: AnalyzeContext;
  params?: AnalyzeParams;
  persist?: boolean;
}

export interface AnalyzeResponse {
  job_id: string;
  model: string;
  response: string;
  tokens_input: number | null;
  tokens_output: number | null;
  latency_ms: number;
  parse_object_id: string | null;
  persisted: boolean;
}

export interface JobStatus {
  job_id: string;
  status: 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED';
  poll_url: string;
  source: string;
  model: string;
  consumer_ref?: string | null;
  prompt_preview?: string | null;
  response?: string | null;
  tokens_input?: number | null;
  tokens_output?: number | null;
  latency_ms?: number | null;
  parse_object_id?: string | null;
  error?: string | null;
  created_at?: string | null;
  completed_at?: string | null;
  // Edición humana (PUT /analyze/{id}/response)
  edited?: boolean | null;
  edited_at?: string | null;
  edited_by?: string | null;
}

export interface UpdateResponseResult {
  job_id: string;
  response: string;
  edited: boolean;
  edited_at: string;
  edited_by: string;
  note?: string | null;
}

export interface HistoryEntry {
  job_id: string;
  source: string | null;
  consumer_ref: string | null;
  model: string | null;
  status: string | null;
  tokens_input: number | null;
  tokens_output: number | null;
  latency_ms: number | null;
  created_at: string | null;
  completed_at: string | null;
  parse_object_id: string | null;
  prompt_preview: string | null;
}

export interface HistoryPage {
  items: HistoryEntry[];
  total: number;
  limit: number;
  offset: number;
}

/** Eventos del stream SSE. */
export type StreamEvent =
  | { event: 'token'; data: { t: string; i: number } }
  | { event: 'done'; data: { job_id: string; tokens_input?: number; tokens_output?: number; latency_ms: number; parse_object_id?: string | null } }
  | { event: 'error'; data: { error: string; kind?: string } };


// ── Helpers internos ─────────────────────────────────────────────────────────

/**
 * Session token de Parse, si hay sesión.
 *
 * Las credenciales de los proveedores LLM son POR USUARIO, así que el backend
 * necesita saber quién llama para leer la API key correcta. Se manda la sesión
 * que el SDK de Parse ya mantiene — no se inventa un mecanismo nuevo.
 *
 * Devuelve null en SSR o sin sesión; el backend responderá 401 y el llamante
 * verá un mensaje claro, que es mejor que enviar la cabecera vacía.
 */
function sessionToken(): string | null {
  if (typeof window === 'undefined') return null;
  try {
    initParse();
    return Parse.User.current()?.getSessionToken() ?? null;
  } catch {
    return null;
  }
}

/**
 * Cabeceras comunes. TODAS las llamadas deben pasar por aquí: es lo que evita
 * que una ruta nueva se olvide de identificarse y falle con un 401 confuso.
 */
function defaultHeaders(source: string): HeadersInit {
  const h: Record<string, string> = {
    'Content-Type': 'application/json',
    'X-Source': source,
  };
  const token = sessionToken();
  if (token) h['X-Parse-Session-Token'] = token;
  return h;
}


// ── API pública ──────────────────────────────────────────────────────────────

/**
 * Inferencia sincrónica. Devuelve la respuesta completa cuando el modelo
 * termina (típicamente 5–30 s).
 */
export async function analyze(
  payload: AnalyzeRequestPayload,
  source: string = 'frontend',
): Promise<AnalyzeResponse> {
  const r = await fetch(`${BASE}/api/v1/analyze`, {
    method: 'POST',
    headers: defaultHeaders(source),
    body: JSON.stringify(payload),
  });
  if (!r.ok) throw new Error(`LLM analyze ${r.status}: ${await r.text()}`);
  return r.json();
}


/**
 * Inferencia con streaming SSE. Async generator que va yieldeando eventos
 * `token` token-a-token y termina con `done` (o `error`).
 *
 * Uso:
 *   for await (const ev of analyzeStream({prompt: "..."})) {
 *     if (ev.event === 'token') setText(prev => prev + ev.data.t);
 *     else if (ev.event === 'done') setJobId(ev.data.job_id);
 *     else if (ev.event === 'error') showError(ev.data.error);
 *   }
 */
export async function* analyzeStream(
  payload: AnalyzeRequestPayload,
  source: string = 'frontend',
): AsyncGenerator<StreamEvent, void, void> {
  const r = await fetch(`${BASE}/api/v1/analyze/stream`, {
    method: 'POST',
    headers: defaultHeaders(source),
    body: JSON.stringify(payload),
  });
  if (!r.ok || !r.body) {
    throw new Error(`LLM stream ${r.status}: ${await r.text()}`);
  }
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buf = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    // SSE: bloques separados por blank line "\n\n"
    let idx: number;
    while ((idx = buf.indexOf('\n\n')) !== -1) {
      const block = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      const parsed = parseSSEBlock(block);
      if (parsed) yield parsed;
    }
  }
  if (buf.trim()) {
    const parsed = parseSSEBlock(buf);
    if (parsed) yield parsed;
  }
}

function parseSSEBlock(block: string): StreamEvent | null {
  let event = '';
  let dataRaw = '';
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim();
    else if (line.startsWith('data:')) dataRaw += line.slice(5).trim();
  }
  if (!event || !dataRaw) return null;
  try {
    const data = JSON.parse(dataRaw);
    return { event, data } as StreamEvent;
  } catch {
    return null;
  }
}


/**
 * Lanza un job asincrónico. El servidor devuelve 202 + job_id; usar
 * `getJob(job_id)` para hacer polling.
 */
export async function analyzeAsync(
  payload: AnalyzeRequestPayload,
  source: string = 'frontend',
): Promise<{ job_id: string; poll_url: string; message: string }> {
  const r = await fetch(`${BASE}/api/v1/analyze/async`, {
    method: 'POST',
    headers: defaultHeaders(source),
    body: JSON.stringify(payload),
  });
  if (!r.ok) throw new Error(`LLM async ${r.status}: ${await r.text()}`);
  return r.json();
}


export async function getJob(jobId: string): Promise<JobStatus> {
  const r = await fetch(`${BASE}/api/v1/analyze/${jobId}`);
  if (!r.ok) throw new Error(`LLM getJob ${r.status}`);
  return r.json();
}


export async function deleteJob(jobId: string): Promise<void> {
  const r = await fetch(`${BASE}/api/v1/analyze/${jobId}`, { method: 'DELETE' });
  if (!r.ok && r.status !== 404) {
    throw new Error(`LLM deleteJob ${r.status}`);
  }
}


/**
 * Sobrescribe `response.txt` de un job con un texto editado por humano.
 * NO llama al modelo. Marca `edited: true` en metadata.json y devuelve el
 * timestamp. Idempotente — se puede llamar varias veces.
 */
export async function updateJobResponse(
  jobId: string,
  body: { response: string; edited_by?: string; note?: string },
): Promise<UpdateResponseResult> {
  const r = await fetch(`${BASE}/api/v1/analyze/${jobId}/response`, {
    method: 'PUT',
    headers: defaultHeaders('frontend'),
    body: JSON.stringify({
      response: body.response,
      edited_by: body.edited_by ?? 'frontend',
      note: body.note,
    }),
  });
  if (!r.ok) throw new Error(`LLM updateJobResponse ${r.status}: ${await r.text()}`);
  return r.json();
}


export async function getHistory(opts: {
  source?: string;
  consumer_ref?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<HistoryPage> {
  const qs = new URLSearchParams();
  if (opts.source) qs.set('source', opts.source);
  if (opts.consumer_ref) qs.set('consumer_ref', opts.consumer_ref);
  if (opts.limit != null) qs.set('limit', String(opts.limit));
  if (opts.offset != null) qs.set('offset', String(opts.offset));
  const url = `${BASE}/api/v1/history${qs.toString() ? `?${qs.toString()}` : ''}`;
  const r = await fetch(url);
  if (!r.ok) throw new Error(`LLM history ${r.status}`);
  return r.json();
}


export async function getHealth(): Promise<{
  ok: boolean;
  service: string;
  version: string;
  ollama_up: boolean;
  model_loaded: string | null;
}> {
  const r = await fetch(`${BASE}/health`);
  if (!r.ok) throw new Error(`LLM health ${r.status}`);
  return r.json();
}


export async function getModels(): Promise<{
  active: string;
  available: Array<{ name: string; size_gb: number | null; loaded: boolean }>;
}> {
  const r = await fetch(`${BASE}/api/v1/models`);
  if (!r.ok) throw new Error(`LLM models ${r.status}`);
  return r.json();
}


// ── Proveedores y configuración (Etapas 2, 5, 7) ─────────────────────────────

export interface ProviderEstado {
  provider: string;
  configurado: boolean;
  /** Nunca llega la clave: sólo si existe y una pista de sus últimos caracteres. */
  has_key: boolean;
  key_hint: string | null;
  enabled: boolean;
  base_url: string | null;
  updated_at: string | null;
}

export interface ActivoConfig {
  provider_activo: string;
  modelo_activo: string | null;
  /** 'local' | 'remoto' — derivado del proveedor, no independiente. */
  modo: string;
  configurado: boolean;
}

export interface CatalogoProveedor {
  provider: string;
  disponible: boolean;
  modelos: string[];
  modelo_alto: string | null;
  /** Por qué no está disponible. Se muestra: es lo que el usuario debe arreglar. */
  razon: string | null;
}

export interface VerifyCheck {
  check: string;
  estado: 'ok' | 'degradado' | 'roto';
  detalle: string;
}

export interface VerifyResult {
  provider: string;
  modelo_probado: string | null;
  estado: 'ok' | 'degradado' | 'roto';
  checks: VerifyCheck[];
  elapsed_s: number;
}

export interface ConsumoTotal {
  tokens_input: number;
  tokens_output: number;
  costo_estimado_usd: number;
  llamadas: number;
  /** Llamadas que no se pudieron valorar por falta de precio declarado. */
  sin_precio: number;
}

export interface Consumo {
  periodo: string;
  total: ConsumoTotal;
  por_proveedor: Record<string, ConsumoTotal>;
  hay_tabla_de_precios: boolean;
  precios_actualizados: string | null;
}

export async function getProviders(): Promise<{
  providers: ProviderEstado[];
  activo: ActivoConfig;
}> {
  const r = await fetch(`${BASE}/api/v1/providers`, { headers: defaultHeaders('frontend') });
  if (!r.ok) throw new Error(`providers ${r.status}: ${await r.text()}`);
  return r.json();
}

export async function saveProviderKey(
  provider: string,
  body: { api_key?: string; enabled?: boolean; base_url?: string },
): Promise<ProviderEstado> {
  const r = await fetch(`${BASE}/api/v1/providers/${provider}`, {
    method: 'PUT', headers: defaultHeaders('frontend'), body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error((await r.json()).detail ?? `HTTP ${r.status}`);
  return r.json();
}

export async function deleteProviderKey(provider: string): Promise<ProviderEstado> {
  const r = await fetch(`${BASE}/api/v1/providers/${provider}`, {
    method: 'DELETE', headers: defaultHeaders('frontend'),
  });
  if (!r.ok) throw new Error((await r.json()).detail ?? `HTTP ${r.status}`);
  return r.json();
}

export async function setActiveProvider(
  provider_activo: string, modelo_activo: string | null,
): Promise<ActivoConfig> {
  const r = await fetch(`${BASE}/api/v1/providers/active`, {
    method: 'PUT', headers: defaultHeaders('frontend'),
    body: JSON.stringify({ provider_activo, modelo_activo }),
  });
  if (!r.ok) throw new Error((await r.json()).detail ?? `HTTP ${r.status}`);
  return r.json();
}

/** Verificación de deriva (D9). Devuelve el detalle, no un simple ✓/✗. */
export async function verifyProvider(provider: string): Promise<VerifyResult> {
  const r = await fetch(`${BASE}/api/v1/providers/${provider}/verify`, {
    method: 'POST', headers: defaultHeaders('frontend'),
  });
  if (!r.ok) throw new Error((await r.json()).detail ?? `HTTP ${r.status}`);
  return r.json();
}

export async function getCatalogo(): Promise<{
  activo: ActivoConfig;
  proveedores: CatalogoProveedor[];
}> {
  const r = await fetch(`${BASE}/api/v1/models`, { headers: defaultHeaders('frontend') });
  if (!r.ok) throw new Error(`models ${r.status}`);
  return r.json();
}

export async function getConsumo(periodo?: string): Promise<Consumo> {
  const q = periodo ? `?periodo=${periodo}` : '';
  const r = await fetch(`${BASE}/api/v1/usage${q}`, { headers: defaultHeaders('frontend') });
  if (!r.ok) throw new Error(`usage ${r.status}`);
  return r.json();
}

export async function getConsumoHistorico(): Promise<{
  meses: Array<{ periodo: string; total: ConsumoTotal; por_proveedor: Record<string, ConsumoTotal> }>;
  hay_tabla_de_precios: boolean;
}> {
  const r = await fetch(`${BASE}/api/v1/usage/history`, { headers: defaultHeaders('frontend') });
  if (!r.ok) throw new Error(`usage/history ${r.status}`);
  return r.json();
}


export interface Identity {
  user_id: string | null;
  username: string | null;
  es_sistema: boolean;
  /** Con qué `user` se buscan las credenciales. null = fila de sistema. */
  clave_config: string | null;
}

/**
 * Con qué identidad me está viendo la API LLM.
 *
 * Útil para diagnosticar ("¿me reconoce?") y para que Settings sepa si puede
 * ofrecer guardar una API key antes de que el usuario la escriba y la pierda.
 * Lanza si no hay sesión válida (401), que es información, no un fallo a tapar.
 */
export async function getIdentity(): Promise<Identity> {
  const r = await fetch(`${BASE}/api/v1/identity`, {
    headers: defaultHeaders('frontend'),
  });
  if (!r.ok) throw new Error(`LLM identity ${r.status}: ${await r.text()}`);
  return r.json();
}
