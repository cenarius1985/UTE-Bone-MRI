// ── Cliente del banco de pruebas del modelo T2 ───────────────────────────────
//
// Mismo core que el análisis clínico (`/api/tricomponent`), otro router
// (`/test`). Que compartan backend es deliberado: el banco corre EL MISMO
// modelo que produccion, no una copia.

import type {
  EjecutarRequest,
  EjecutarResponse,
  EscenarioInfo,
  MonteCarloJobResponse,
  MonteCarloLaunchResponse,
  MonteCarloRequest,
  SerieT2,
  GuardarSinteticoRequest,
  GuardarSinteticoResponse,
  SimularRequest,
  SimularResponse,
  SinteticoListResponse,
  ValidacionSerie,
} from 'types/banco.types';

const BASE_API = '/api/tricomponent/api/v1/test';

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_API}${path}`, {
    headers: { 'Content-Type': 'application/json', ...options?.headers },
    ...options,
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body?.detail ?? detail;
    } catch {
      // body no es JSON
    }
    throw new Error(detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const BancoService = {
  sectorPreview: (id:string): Promise<{image:string;width:number;height:number;sectors:number[][][];marrow:number[][];warning:string}> =>
    apiFetch('/regional/mapas/'+encodeURIComponent(id)+'/preview'),
  mapasRegionales: (folder?:string): Promise<{id:string; date:string; folder:string; study:string; algorithm:string}[]> =>
    apiFetch('/regional/mapas'+(folder?'?folder='+encodeURIComponent(folder):'')),
  desdeMapa: (req: Record<string, unknown>): Promise<import('types/banco.types').RegionalResult> =>
    apiFetch('/regional/mapas', { method: 'POST', body: JSON.stringify(req) }),
  regional: (req: Record<string, unknown>): Promise<import('types/banco.types').RegionalResult> =>
    apiFetch('/regional', { method: 'POST', body: JSON.stringify(req) }),

  /** Catálogo de escenarios, con lo que cada uno debe demostrar. */
  listarEscenarios: (): Promise<EscenarioInfo[]> => apiFetch('/escenarios'),

  /**
   * Genera una serie. Sin `escenario` o sin `semilla`, el backend sortea — y
   * devuelve siempre la semilla usada, que es lo que permite volver al caso.
   */
  simular: (req: SimularRequest): Promise<SimularResponse> =>
    apiFetch('/simular', { method: 'POST', body: JSON.stringify(req) }),

  /** Comprueba una serie sin ajustarla. Separa errores de avisos. */
  validar: (serie: SerieT2): Promise<ValidacionSerie> =>
    apiFetch('/validar', { method: 'POST', body: JSON.stringify(serie) }),

  /** Ajusta por el mismo camino que producción y compara con la verdad. */
  ejecutar: (req: EjecutarRequest): Promise<EjecutarResponse> =>
    apiFetch('/ejecutar', { method: 'POST', body: JSON.stringify(req) }),

  /** Lanza el barrido. Devuelve 202 + job_id; el progreso se consulta aparte. */
  lanzarMonteCarlo: (req: MonteCarloRequest): Promise<MonteCarloLaunchResponse> =>
    apiFetch('/montecarlo', { method: 'POST', body: JSON.stringify(req) }),

  estadoMonteCarlo: (jobId: string): Promise<MonteCarloJobResponse> =>
    apiFetch(`/montecarlo/${jobId}`),

  /**
   * Guarda el caso en `AnalisisSintetico`. El backend **comprueba** las cuatro
   * garantías del aislamiento antes de escribir y devuelve 422 si alguna falla:
   * es preferible perder un resultado a meter un dato falso entre los reales.
   */
  guardarCaso: (req: GuardarSinteticoRequest): Promise<GuardarSinteticoResponse> =>
    apiFetch('/guardar', { method: 'POST', body: JSON.stringify(req) }),

  listarGuardados: (limit = 50): Promise<SinteticoListResponse> =>
    apiFetch(`/guardados?limit=${limit}`),

  borrarGuardado: (objectId: string): Promise<unknown> =>
    apiFetch(`/guardados/${objectId}`, { method: 'DELETE' }),
};
