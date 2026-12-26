/**
 * RegistroPacienteService
 * Calls tricomponent-api (/api/tricomponent/api/v1) for:
 *  - Patient CRUD
 *  - Folder scan and TE assignment
 *  - Chunked file upload with SSE progress
 *  - Study creation and dispatch
 */

import type {
  ArchivoMeta, CampoPaciente, CampoPacienteCreate, CampoPacienteUpdate,
  CategoriaArchivo, DatInfo, EstudioResponse, FinalizeResult,
  GrupoArchivo, OrganizerResult, PacienteArchivo, PacienteArchivoListResponse,
  PacienteCreate, PacienteResponse, PacienteUpdate, PacientesFiltros,
  ScanResult, TeAsignacion, UploadSessionCreate, UploadSessionResponse,
} from 'types/patient';

const BASE_API = '/api/tricomponent/api/v1';
const CHUNK_SIZE = 4 * 1024 * 1024; // 4 MB

// ── Helpers puros del export Excel (testeables sin browser) ─────────────────

/**
 * Columnas dinámicas para el export: defs con storage=campos_extra que estén
 * activas o (inactivas) tengan datos en el lote, ordenadas por `orden`.
 * Cabecera "label (unidad)". Claves con datos sin def → columna cruda al final.
 */
export function buildCamposExtraColumns(
  defs: CampoPaciente[],
  pacientes: Pick<PacienteResponse, 'campos_extra'>[],
): { header: string; fieldKey: string }[] {
  const usadas = new Set<string>();
  for (const p of pacientes) Object.keys(p.campos_extra ?? {}).forEach(k => usadas.add(k));
  const cols = defs
    .filter(d => d.storage === 'campos_extra' && (d.activo || usadas.has(d.field_key)))
    .sort((a, b) => a.orden - b.orden)
    .map(d => ({ header: d.unidad ? `${d.label} (${d.unidad})` : d.label, fieldKey: d.field_key }));
  const conDef = new Set(cols.map(c => c.fieldKey));
  for (const k of [...usadas].sort()) {
    if (!conDef.has(k)) cols.push({ header: k, fieldKey: k });
  }
  return cols;
}

/** Valor de celda para el Excel — SIN redondear (precisión completa). */
export function formatCampoExtraCell(v: unknown): string | number {
  if (v == null) return '';
  if (typeof v === 'boolean') return v ? 'Si' : 'No';
  if (Array.isArray(v)) return v.join(', ');
  return v as string | number;
}

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_API}${path}`, {
    headers: { 'Content-Type': 'application/json', ...options?.headers },
    ...options,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      const d = body?.detail;
      if (typeof d === 'string') {
        detail = d;
      } else if (Array.isArray(d)) {
        // FastAPI 422: detalle = lista de errores de validación. Sin esto, el
        // Error() serializa el array como "[object Object]" (visto en pantalla
        // 21-09 al migrar un paciente de la web) y no se ve QUÉ falló.
        detail = d.map((e: any) => {
          const campo = Array.isArray(e?.loc) ? e.loc.slice(1).join('.') : '';
          return campo ? `${campo}: ${e?.msg ?? ''}` : (e?.msg ?? JSON.stringify(e));
        }).join(' · ');
      } else if (d != null) {
        detail = JSON.stringify(d);
      }
    } catch {
      // body no es JSON
    }
    throw new Error(detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const RegistroPacienteService = {

  // ── Paciente ──────────────────────────────────────────────────────────────

  createPaciente: (data: PacienteCreate): Promise<PacienteResponse> =>
    apiFetch('/registro/pacientes', { method: 'POST', body: JSON.stringify(data) }),

  listPacientes: (
    limit = 50,
    skip = 0,
    filtros?: PacientesFiltros,
  ): Promise<{ total: number; pacientes: PacienteResponse[] }> => {
    const p = new URLSearchParams({ limit: String(limit), skip: String(skip) });
    if (filtros) {
      if (filtros.q.trim()) p.set('q', filtros.q.trim());
      if (filtros.sexo) p.set('sexo', filtros.sexo);
      if (filtros.sitio) p.set('sitio', filtros.sitio);
      if (filtros.edadMin != null) p.set('edad_min', String(filtros.edadMin));
      if (filtros.edadMax != null) p.set('edad_max', String(filtros.edadMax));
    }
    return apiFetch(`/registro/pacientes?${p.toString()}`);
  },

  /** Búsqueda EXACTA por código de estudio (null si no existe en local). */
  buscarPorCodigo: (codigo: string): Promise<PacienteResponse | null> =>
    apiFetch<{ total: number; pacientes: PacienteResponse[] }>(
      `/registro/pacientes?limit=1&skip=0&codigo=${encodeURIComponent(codigo)}`,
    ).then(r => r.pacientes[0] ?? null),

  getPaciente: (objectId: string): Promise<PacienteResponse> =>
    apiFetch(`/registro/pacientes/${objectId}`),

  updatePaciente: (objectId: string, data: PacienteUpdate): Promise<PacienteResponse> =>
    apiFetch(`/registro/pacientes/${objectId}`, { method: 'PUT', body: JSON.stringify(data) }),

  deletePaciente: (objectId: string): Promise<void> =>
    apiFetch(`/registro/pacientes/${objectId}`, { method: 'DELETE' }),

  // ── Campos dinámicos del estudio (definiciones) ───────────────────────────

  listCampos: (soloActivos = false): Promise<{ total: number; campos: CampoPaciente[] }> =>
    apiFetch(`/registro/campos?solo_activos=${soloActivos}`),

  createCampo: (data: CampoPacienteCreate): Promise<CampoPaciente> =>
    apiFetch('/registro/campos', { method: 'POST', body: JSON.stringify(data) }),

  updateCampo: (fieldKey: string, data: CampoPacienteUpdate): Promise<CampoPaciente> =>
    apiFetch(`/registro/campos/${fieldKey}`, { method: 'PUT', body: JSON.stringify(data) }),

  toggleCampo: (fieldKey: string): Promise<CampoPaciente> =>
    apiFetch(`/registro/campos/${fieldKey}/toggle`, { method: 'PUT' }),

  deleteCampo: (fieldKey: string): Promise<void> =>
    apiFetch(`/registro/campos/${fieldKey}`, { method: 'DELETE' }),

  reorderCampos: (fieldKeys: string[]): Promise<{ total: number; campos: CampoPaciente[] }> =>
    apiFetch('/registro/campos/reorder', {
      method: 'PUT', body: JSON.stringify({ field_keys: fieldKeys }),
    }),

  /** Pull: importa defs traídas del remoto (upsert local con last-write-wins). */
  importCampos: (campos: Record<string, unknown>[]): Promise<{
    creados: string[]; actualizados: string[]; omitidos: string[]; conflictos: string[];
  }> =>
    apiFetch('/registro/campos/import', {
      method: 'POST', body: JSON.stringify({ campos }),
    }),

  // ── Scan ─────────────────────────────────────────────────────────────────

  scanArchivos: (archivos: ArchivoMeta[]): Promise<ScanResult> =>
    apiFetch('/carga/scan', { method: 'POST', body: JSON.stringify({ archivos }) }),

  updateTe: (scanResult: ScanResult, asignaciones: TeAsignacion[]): Promise<ScanResult> =>
    apiFetch('/carga/scan/te-update', {
      method: 'POST',
      body: JSON.stringify({ scan_result: scanResult, te_body: { asignaciones } }),
    }),

  // ── Upload ────────────────────────────────────────────────────────────────

  createSession: (body: UploadSessionCreate): Promise<UploadSessionResponse> =>
    apiFetch('/carga/upload/sesion', { method: 'POST', body: JSON.stringify(body) }),

  async uploadFile(
    sessionId: string,
    file: File,
    nombreOriginal: string,
    onChunk?: (bytes: number) => void,
  ): Promise<void> {
    let offset = 0;
    while (offset < file.size) {
      const chunk = file.slice(offset, offset + CHUNK_SIZE);
      const fd = new FormData();
      fd.append('nombre_original', nombreOriginal);
      fd.append('archivo', chunk, nombreOriginal);
      const res = await fetch(`${BASE_API}/carga/upload/chunk/${sessionId}`, {
        method: 'POST', body: fd,
      });
      if (!res.ok) throw new Error(`Chunk upload failed: HTTP ${res.status}`);
      offset += CHUNK_SIZE;
      onChunk?.(Math.min(offset, file.size));
    }
  },

  openProgressSSE(sessionId: string): EventSource {
    return new EventSource(`${BASE_API}/carga/upload/progreso/${sessionId}`);
  },

  finalizeUpload: (sessionId: string): Promise<FinalizeResult> =>
    apiFetch(`/carga/upload/finalizar/${sessionId}`, { method: 'POST' }),

  // ── Estudios ──────────────────────────────────────────────────────────────

  createEstudio: (data: {
    paciente_id: string; codigo_estudio: string; archivos_dat: string[];
    archivo_npz: string; ruta_relativa: string;
  }): Promise<EstudioResponse> =>
    apiFetch('/estudios', { method: 'POST', body: JSON.stringify(data) }),

  listEstudios: (pacienteId?: string): Promise<{ total: number; estudios: EstudioResponse[] }> =>
    apiFetch(`/estudios${pacienteId ? `?paciente_id=${pacienteId}` : ''}`),

  exportExcel(): void {
    const url = `${BASE_API}/registro/pacientes/export/excel`;
    const a = document.createElement('a');
    a.href = url;
    a.download = `pacientes_${new Date().toISOString().slice(0, 10)}.xlsx`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  },

  /**
   * Genera y descarga un .xlsx en el cliente a partir de una lista de pacientes
   * ya cargada (p. ej. el respaldo remoto Neon, que no expone el endpoint de
   * exportación del backend local). Replica las columnas del export local; las
   * columnas derivadas del análisis MRI quedan vacías si el origen no las tiene.
   */
  async exportExcelFromPacientes(
    pacientes: PacienteResponse[],
    filenamePrefix = 'pacientes_remoto',
  ): Promise<void> {
    const XLSX = await import('xlsx');
    // Defs de campos dinámicos (si la API local no responde, se exportan las
    // claves crudas presentes en los datos — nunca se pierden columnas).
    let defs: CampoPaciente[] = [];
    try { defs = (await RegistroPacienteService.listCampos()).campos; } catch {}
    const extraCols = buildCamposExtraColumns(defs, pacientes);
    const rows = pacientes.map(p => ({
      'Codigo Estudio':        p.codigo_estudio,
      'Sitio Anatomico':       p.sitio_anatomico,
      'Sexo':                  p.sexo,
      'Edad (anos)':           p.edad,
      'Peso (kg)':             p.peso_kg,
      'Talla (cm)':            p.talla_cm,
      'IMC (kg/m2)':           p.imc,
      'Nivel Deporte':         p.nivel_deporte,
      'Dias Ejercicio/semana': p.dias_ejercicio_semana,
      'Horas Ejercicio/dia':   p.horas_ejercicio_dia,
      'Condicion Riesgo':      (p.condicion_riesgo ?? []).join(', '),
      'Toma Farmaco':          p.toma_farmaco ? 'Si' : 'No',
      'FRAX Score (%)':        p.frax_score ?? '',
      'PI (US) (adim)':        p.pi_us ?? '',
      'PI (MRI) (adim)':       p.pi_mri ?? '',
      'Ct.Th (US) (mm)':       p.ct_th_us ?? '',
      'Ct.Th (MRI) (mm)':      p.ct_th_mri ?? '',
      'T2 Corto* (ms)':        p.t2_corto ?? '',
      '% Senal Corto':         p.pct_senal_corto ?? '',
      '% Senal Largo':         p.pct_senal_largo ?? '',
      'T2 Largo* (ms)':        p.t2_largo ?? '',
      'Fecha Adquisicion':     p.fecha_adquisicion,
      'Enlace':                p.enlace ?? '',
      'Notas':                 p.notas ?? '',
      'Fecha Registro':        p.created_at ?? '',
      ...Object.fromEntries(extraCols.map(c =>
        [c.header, formatCampoExtraCell((p.campos_extra ?? {})[c.fieldKey])])),
    }));
    const ws = XLSX.utils.json_to_sheet(rows);
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, 'Pacientes');
    const stamp = new Date().toISOString().slice(0, 10);
    XLSX.writeFile(wb, `${filenamePrefix}_${stamp}.xlsx`);
  },

  // ── Archivos adjuntos del paciente ────────────────────────────────────────

  async uploadPatientFile(
    pacienteId: string,
    file: File,
    grupo: GrupoArchivo,
    categoria: CategoriaArchivo,
  ): Promise<PacienteArchivo> {
    const fd = new FormData();
    fd.append('grupo', grupo);
    fd.append('categoria', categoria);
    fd.append('archivo', file, file.name);

    const res = await fetch(
      `${BASE_API}/registro/pacientes/${encodeURIComponent(pacienteId)}/archivos`,
      { method: 'POST', body: fd },
    );
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try { const b = await res.json(); detail = b?.detail ?? detail; } catch {}
      throw new Error(detail);
    }
    return res.json();
  },

  /** Adjunta un archivo por enlace externo (tipo='url') — no sube binario. */
  addPatientFileUrl(
    pacienteId: string,
    grupo: GrupoArchivo,
    categoria: CategoriaArchivo,
    url: string,
    nombre?: string,
  ): Promise<PacienteArchivo> {
    return apiFetch(
      `/registro/pacientes/${encodeURIComponent(pacienteId)}/archivos/url`,
      { method: 'POST', body: JSON.stringify({ grupo, categoria, url, nombre: nombre || undefined }) },
    );
  },

  listPatientFiles(
    pacienteId: string,
    filters?: { grupo?: GrupoArchivo; categoria?: CategoriaArchivo },
  ): Promise<PacienteArchivoListResponse> {
    const qs = new URLSearchParams();
    if (filters?.grupo)     qs.set('grupo', filters.grupo);
    if (filters?.categoria) qs.set('categoria', filters.categoria);
    const query = qs.toString() ? `?${qs}` : '';
    return apiFetch(`/registro/pacientes/${encodeURIComponent(pacienteId)}/archivos${query}`);
  },

  deletePatientFile(fileId: string): Promise<void> {
    return apiFetch(`/registro/pacientes/archivos/${encodeURIComponent(fileId)}`, { method: 'DELETE' });
  },

  getPatientFileDownloadUrl(fileId: string): string {
    return `${BASE_API}/registro/pacientes/archivos/${encodeURIComponent(fileId)}/download`;
  },
};
