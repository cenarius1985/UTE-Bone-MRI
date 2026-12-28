/**
 * OtrasReconstruccionesService
 * ============================
 * Cliente del módulo LIBRE (k-space inyectable + asistente LLM, PRD 09).
 *
 * Rutas: mismas del reconstruction-api (/api/reconstruct/api/v1/libre/...)
 * más la llm-api para el asistente (éste la llama el BACKEND; el front
 * sólo recibe la propuesta ya validada).
 */

const BASE = '/api/reconstruct/api/v1';

async function _json<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      const body = await r.json();
      detail = typeof body.detail === 'string'
        ? body.detail
        : Array.isArray(body.detail)
          ? body.detail.map((d: { msg?: string; loc?: unknown[] }) => `${(d.loc ?? []).join('.')}: ${d.msg}`).join(' · ')
          : JSON.stringify(body);
    } catch { /* sin body */ }
    throw new Error(detail);
  }
  return r.json() as Promise<T>;
}

export interface ArchivoSubido {
  upload_id: string;
  name: string;
  size_mb: number;
  ruta: string;
}

export interface Propuesta {
  dims: Record<string, number | null>;
  orden: 'C' | 'F';
  dtype_interpretacion: 'complex' | 'real' | 'real_imag_2up' | 'real_imag_interleaved';
  trayectoria: {
    tipo: 'cartesiana' | 'radial' | 'espiral' | 'archivo' | 'auto';
    params: Record<string, unknown>;
  };
  motor: {
    engine?: 'cuda' | 'mrireco';
    algoritmo: 'fft' | 'sense' | 'cs' | 'rss' | 'epi_full' | 'epi_pocs';
    epi_nx?: number;
    epi_ny?: number;
    im_size: number;
    density: 'pipe' | 'none';
    max_iter: number;
  };
  confianza: number;
  razonamiento: string;
  inciertos: string[];
}

export interface Receta {
  id: string;
  nombre: string;
  fuente?: string;
  veredicto?: string | null;
  config: Propuesta;
  usos?: number;
  creado?: string;
}

export interface JobLibre {
  job_id: string;
  job_name: string;
  status: string;
  created_at?: string;
  algorithms_completed: string[];
  n_slices?: number;
  receta?: { nombre: string } | null;
  date: string;
  reconstruction_id: string;
}

export const OtrasReconstruccionesService = {
  /** Sube k-space y/o trayectoria (multipart). */
  async upload(files: File[]): Promise<{ archivos: ArchivoSubido[] }> {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    const r = await fetch(`${BASE}/libre/upload`, { method: 'POST', body: fd });
    return _json(r);
  },

  /** Huella determinista del dato (hechos medidos). */
  async analyze(uploadId: string, kspace: string, trayectoria?: string): Promise<Record<string, unknown>> {
    const r = await fetch(`${BASE}/libre/analyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ upload_id: uploadId, kspace, trayectoria: trayectoria || null }),
    });
    return _json(r);
  },

  /** Propuesta del asistente LLM (200 con ok:false si el LLM falla → manual). */
  async suggest(huella: Record<string, unknown>, prompt: string): Promise<{ ok: boolean; propuesta?: Propuesta; error?: string }> {
    const r = await fetch(`${BASE}/libre/suggest`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ huella, prompt }),
    });
    return _json(r);
  },

  /** Lanza el job (202). */
  async launch(payload: {
    job_name: string;
    upload_id: string;
    kspace: string;
    trayectoria?: string | null;
    config: Propuesta;
    receta_id?: string | null;
    prompt?: string | null;
  }): Promise<{ job_id: string; status: string; output_path: string }> {
    const r = await fetch(`${BASE}/libre/reconstruct`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return _json(r);
  },

  async getJob(jobId: string) {
    const r = await fetch(`${BASE}/jobs/${jobId}`);
    return _json<{
      job_id: string; job_name: string; status: string; progress: number;
      error_msg: string | null; algorithms_completed: string[]; output_path: string;
    }>(r);
  },

  async recetas(): Promise<{ recetas: Receta[] }> {
    const r = await fetch(`${BASE}/libre/recipes`);
    return _json(r);
  },

  async guardarReceta(nombre: string, config: Propuesta, fuente = 'manual', veredicto?: string): Promise<{ receta: Receta }> {
    const r = await fetch(`${BASE}/libre/recipes`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ nombre, config, fuente, veredicto: veredicto || null }),
    });
    return _json(r);
  },

  async borrarReceta(id: string): Promise<void> {
    const r = await fetch(`${BASE}/libre/recipes/${id}`, { method: 'DELETE' });
    await _json(r);
  },

  async historial(): Promise<{ jobs: JobLibre[] }> {
    const r = await fetch(`${BASE}/libre/jobs`);
    return _json(r);
  },
};
