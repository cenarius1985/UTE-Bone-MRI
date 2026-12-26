/**
 * RemoteSyncService
 * Cliente del microservicio remote-sync-api (/api/remote/api/v1):
 *  - Configuración del respaldo remoto Neon Postgres (estado / guardar / probar)
 *  - Respaldo (segunda salida) y lectura de pacientes en Neon
 *
 * Diseño: el guardado local (Mongo, vía tricomponent-api) es independiente.
 * El respaldo remoto es OPCIONAL y nunca sobrescribe el local.
 */

import type { PacienteResponse } from 'types/patient';

const BASE_API = '/api/remote/api/v1';

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_API}${path}`, {
    headers: { 'Content-Type': 'application/json', ...options?.headers },
    ...options,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try { const b = await res.json(); detail = b?.detail ?? detail; } catch {}
    throw new Error(detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// ── Tipos ──────────────────────────────────────────────────────────────────────

export interface RemoteConfigStatus {
  configured: boolean;
  enabled: boolean;
  neon_host: string | null;
  has_credentials: boolean;
  updated_at: string | null;
}

export interface RemoteConfigInput {
  neon_dsn: string;
  enabled?: boolean;
  updated_by?: string;
}

export interface RemoteConfigSecret {
  neon_host: string | null;
  neon_dsn: string | null;
  has_credentials: boolean;
}

export interface UpsertResult {
  success: boolean;
  action?: 'created' | 'updated' | null;
  id?: string | null;
  message: string;
}

export interface TestResult {
  success: boolean;
  message: string;
}

export interface RemotePacienteList {
  count: number;
  pacientes: Record<string, any>[];
}

/** Doc de adjunto remoto tal como lo devuelve Neon (`paciente_archivos`).
 *  `_id`/`storage_id` son aliases de compatibilidad que agrega remote-sync-api. */
export interface RemoteArchivo {
  id: string;
  _id: string;
  codigo_estudio: string;
  grupo: string;
  categoria: string;
  tipo: 'upload' | 'url' | 'drive';
  nombre_original: string;
  external_url?: string | null;
  storage_key?: string | null;
  storage_id?: string | null;
  extension?: string | null;
  mime_type?: string | null;
  size_bytes?: number | null;
}

export interface RemoteArchivoIn {
  grupo: string;
  categoria: string;
  tipo: 'upload' | 'url';
  nombre_original: string;
  external_url?: string;
  storage_key?: string;
  extension?: string;
  mime_type?: string;
  size_bytes?: number;
}

export interface RemoteArchivoRegistrarResult {
  success: boolean;
  action?: 'created' | 'updated' | null;
  id?: string | null;
  message: string;
}

export interface RemoteArchivoDownload {
  tipo: 'upload' | 'url' | 'drive';
  url: string | null;
}

/** Mapea un PacienteResponse local al payload del upsert en Neon (pacientes). */
function toRemotePayload(p: PacienteResponse): Record<string, any> {
  return {
    codigo_estudio: p.codigo_estudio,
    sitio_anatomico: p.sitio_anatomico,
    sexo: p.sexo,
    edad: p.edad,
    peso_kg: p.peso_kg,
    talla_cm: p.talla_cm,
    imc: p.imc,
    nivel_deporte: p.nivel_deporte,
    dias_ejercicio_semana: p.dias_ejercicio_semana,
    horas_ejercicio_dia: p.horas_ejercicio_dia,
    condicion_riesgo: p.condicion_riesgo,
    toma_farmaco: p.toma_farmaco,
    fecha_adquisicion: p.fecha_adquisicion,
    frax_score: p.frax_score,
    notas: p.notas,
    enlace: p.enlace,
    // Parámetros de análisis (espejan el esquema local; opcionales)
    pi_us: p.pi_us,
    pi_mri: p.pi_mri,
    ct_th_us: p.ct_th_us,
    ct_th_mri: p.ct_th_mri,
    t2_corto: p.t2_corto,
    pct_senal_corto: p.pct_senal_corto,
    pct_senal_largo: p.pct_senal_largo,
    t2_largo: p.t2_largo,
    // Variables de estudio dinámicas: viajan con el paciente al respaldar y al
    // migrar (si falta esta línea, el remoto pierde los campos nuevos).
    campos_extra: p.campos_extra ?? {},
  };
}

export const RemoteSyncService = {
  // ── Configuración ─────────────────────────────────────────────────────────
  getConfig: (): Promise<RemoteConfigStatus> => apiFetch('/remote/config'),

  // ── Definiciones de campos dinámicos (Etapa 10 campos-dinamicos) ──────────

  /** Replica una definición en Neon (idempotente; LWW por updated_at). */
  upsertCampo: (campo: Record<string, unknown>): Promise<{
    success: boolean;
    action?: 'created' | 'updated' | 'skipped_older' | null;
    id?: string | null;
    message: string;
  }> =>
    apiFetch('/remote/campos', { method: 'POST', body: JSON.stringify(campo) }),

  /** Lista las definiciones remotas (para el pull "Sincronizar campos"). */
  listCamposRemotos: (): Promise<{ count: number; campos: Record<string, unknown>[] }> =>
    apiFetch('/remote/campos'),

  saveConfig: (body: RemoteConfigInput): Promise<RemoteConfigStatus> =>
    apiFetch('/remote/config', { method: 'PUT', body: JSON.stringify(body) }),

  /** Revela las credenciales en claro (DSN incluido) para que el admin las copie. */
  revealSecret: (): Promise<RemoteConfigSecret> => apiFetch('/remote/config/secret'),

  testConnection: (body?: { neon_dsn?: string }): Promise<TestResult> =>
    apiFetch('/remote/test', { method: 'POST', body: JSON.stringify(body ?? {}) }),

  // ── Pacientes (segunda salida) ──────────────────────────────────────────────
  upsertPaciente: (p: PacienteResponse): Promise<UpsertResult> =>
    apiFetch('/remote/pacientes', { method: 'POST', body: JSON.stringify(toRemotePayload(p)) }),

  listPacientes: (): Promise<RemotePacienteList> => apiFetch('/remote/pacientes'),

  getPaciente: (codigoEstudio: string): Promise<Record<string, any>> =>
    apiFetch(`/remote/pacientes/${encodeURIComponent(codigoEstudio)}`),

  deletePaciente: (codigoEstudio: string): Promise<{ success: boolean; message: string }> =>
    apiFetch(`/remote/pacientes/${encodeURIComponent(codigoEstudio)}`, { method: 'DELETE' }),

  // ── Archivos remotos (Neon Object Storage / enlaces) ───────────────────────
  listArchivos: (
    codigo: string,
    filters?: { grupo?: string; categoria?: string },
  ): Promise<{ count: number; archivos: RemoteArchivo[] }> => {
    const qs = new URLSearchParams();
    if (filters?.grupo) qs.set('grupo', filters.grupo);
    if (filters?.categoria) qs.set('categoria', filters.categoria);
    const q = qs.toString() ? `?${qs.toString()}` : '';
    return apiFetch(`/remote/pacientes/${encodeURIComponent(codigo)}/archivos${q}`);
  },

  registrarArchivo: (codigo: string, body: RemoteArchivoIn): Promise<RemoteArchivoRegistrarResult> =>
    apiFetch(`/remote/pacientes/${encodeURIComponent(codigo)}/archivos`, {
      method: 'POST', body: JSON.stringify(body),
    }),

  getArchivoDownload: (archivoId: string): Promise<RemoteArchivoDownload> =>
    apiFetch(`/remote/pacientes/archivos/${encodeURIComponent(archivoId)}/download`),

  deleteArchivo: (archivoId: string): Promise<{ success: boolean; deleted: boolean }> =>
    apiFetch(`/remote/pacientes/archivos/${encodeURIComponent(archivoId)}`, { method: 'DELETE' }),

  /**
   * Sube un binario a Neon Object Storage (segunda salida): pide la URL
   * pre-firmada + storage_key, hace PUT directo del archivo a S3 y registra
   * el doc. No pasa el binario por el microservicio.
   */
  async uploadArchivoToRemote(
    codigo: string,
    file: File | Blob,
    meta: { grupo: string; categoria: string; nombre_original: string; extension?: string },
  ): Promise<RemoteArchivoRegistrarResult> {
    const { upload_url, storage_key } = await apiFetch<{ upload_url: string; storage_key: string }>(
      `/remote/pacientes/${encodeURIComponent(codigo)}/archivos/upload-url`,
      {
        method: 'POST',
        body: JSON.stringify({
          extension: meta.extension || (meta.nombre_original.includes('.') ? meta.nombre_original.split('.').pop() : undefined),
          content_type: (file as File).type || 'application/octet-stream',
        }),
      },
    );
    // PUT directo al bucket S3 de Neon (respuesta sin body; 2xx = subido).
    const up = await fetch(upload_url, {
      method: 'PUT',
      headers: { 'Content-Type': (file as File).type || 'application/octet-stream' },
      body: file,
    });
    if (!up.ok) throw new Error(`Subida a Neon Object Storage falló: HTTP ${up.status}`);
    return this.registrarArchivo(codigo, {
      grupo: meta.grupo,
      categoria: meta.categoria,
      tipo: 'upload',
      nombre_original: meta.nombre_original,
      storage_key,
      extension: meta.extension,
      mime_type: (file as File).type || undefined,
      size_bytes: (file as File).size,
    });
  },

  /** Registra un adjunto por URL en remoto (no sube binario). */
  addArchivoUrlToRemote: (
    codigo: string,
    meta: { grupo: string; categoria: string; nombre_original: string; external_url: string; extension?: string },
  ): Promise<RemoteArchivoRegistrarResult> =>
    RemoteSyncService.registrarArchivo(codigo, {
      grupo: meta.grupo,
      categoria: meta.categoria,
      tipo: 'url',
      nombre_original: meta.nombre_original,
      external_url: meta.external_url,
      extension: meta.extension,
    }),
};
