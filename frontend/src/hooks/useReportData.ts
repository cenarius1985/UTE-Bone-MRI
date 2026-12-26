/**
 * useReportData
 * =============
 * Hidratación de datos para el reporte imprimible de un análisis T2*.
 *
 * Cruza tres fuentes ya existentes (sin endpoints nuevos):
 *   1. getAnalysisJob(analysisId)  → results, plot_data, preview_roi_url
 *   2. listHistory()               → metadata del análisis (paciente_id, algoritmo,
 *                                     tipo_tejido, fechas, carpeta, modelo…)
 *   3. listPacientes()             → datos del sujeto, cruzados por
 *                                     codigo_estudio === paciente_id
 *   4. listROIData({ analysis_id })→ filas por TE (para la sección de resultados)
 *
 * Clave del cruce (ver runbook actualizacion-resultados-t2.md):
 *   AnalysisHistoryItem.paciente_id === PacienteResponse.codigo_estudio
 *   (folder "155005_TIBIA-20000611141707" → paciente_id = "TIBIA-20000611141707")
 */

'use client';

import { useCallback, useEffect, useState } from 'react';

import { RegistroPacienteService } from 'services/registro-paciente.service';
import { TricomponentService } from 'services/tricomponent.service';
import type {
  AnalysisHistoryItem,
  AnalysisJobResponse,
  DatosROIItem,
} from 'types/tricomponent.types';
import type { PacienteResponse } from 'types/patient';

// Límites = tope del backend (Query(..., le=200)). Pedir más provoca un 422.
const ROI_DATA_LIMIT = 200;
const PACIENTES_LIMIT = 200;

// Extrae un mensaje legible de cualquier error (Error, string u objeto).
function errMsg(e: unknown): string {
  if (e instanceof Error) return e.message;
  if (typeof e === 'string') return e;
  try { return JSON.stringify(e); } catch { return String(e); }
}

/**
 * El `paciente_id` del historial es el nombre de carpeta "HHMMSS_<codigo>"
 * (p.ej. "155005_TIBIA-20000611141707"), mientras que el registro de pacientes
 * usa sólo el código (p.ej. "TIBIA-20000611141707"). Esta función quita el
 * prefijo de hora para obtener el código de estudio real.
 */
function deriveCodigoEstudio(pacienteId: string): string {
  return pacienteId.replace(/^\d{6}_/, '');
}

export interface ReportData {
  /** Resultados + plot_data + preview del análisis (desde Parse vía getAnalysisJob). */
  job: AnalysisJobResponse | null;
  /** Metadata del análisis tomada del historial (paciente_id, algoritmo, fechas…). */
  meta: AnalysisHistoryItem | null;
  /** Datos del sujeto cruzados por codigo_estudio === paciente_id. */
  paciente: PacienteResponse | null;
  /** Filas ROI por TE del análisis (señal, ruido, SNR, médula). */
  roiData: DatosROIItem[];
  /** Id del sujeto de prueba (== codigo_estudio). */
  pacienteId: string | null;
  /** true si el análisis existe pero su sujeto no está en el registro. */
  pacienteNotFound: boolean;
}

export interface UseReportDataResult extends ReportData {
  loading: boolean;
  error: string | null;
  /** Fuerza una recarga inmediata. */
  refresh: () => void;
}

const EMPTY: ReportData = {
  job: null,
  meta: null,
  paciente: null,
  roiData: [],
  pacienteId: null,
  pacienteNotFound: false,
};

export function useReportData(analysisId: string | null): UseReportDataResult {
  const [data, setData] = useState<ReportData>(EMPTY);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!analysisId) {
      setData(EMPTY);
      setError(null);
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);

    try {
      // Fetch en paralelo y tolerante: el JOB es el núcleo del reporte; el resto
      // (historial, pacientes, filas ROI) degrada con gracia si alguno falla, en
      // vez de tumbar todo el reporte.
      const [jobR, histR, pacR, roiR] = await Promise.allSettled([
        TricomponentService.getAnalysisJob(analysisId),
        TricomponentService.listHistory({ limit: 200 }),
        RegistroPacienteService.listPacientes(PACIENTES_LIMIT, 0),
        TricomponentService.listROIData({ analysis_id: analysisId, limit: ROI_DATA_LIMIT }),
      ]);

      // Sin el análisis no hay reporte → error duro.
      if (jobR.status === 'rejected') throw jobR.reason;
      const job = jobR.value;

      const historyItems = histR.status === 'fulfilled' ? histR.value.items : [];
      const pacientes = pacR.status === 'fulfilled' ? pacR.value.pacientes : [];
      const roiItems = roiR.status === 'fulfilled' ? (roiR.value.items ?? []) : [];

      let meta = historyItems.find(it => it.analysis_id === analysisId) ?? null;

      // Fallback para análisis más viejos que el tope (200) del listado: el
      // job expone parse_objectId → documento completo por objectId. Sin esto
      // el reporte de un análisis antiguo pierde tabla de sujeto y collage UTE.
      if (!meta && job.parse_object_id) {
        try {
          meta = await TricomponentService.getHistoryItem(job.parse_object_id);
        } catch {
          meta = null;
        }
      }

      // El paciente_id del historial puede venir como "HHMMSS_<codigo>"; el
      // registro guarda sólo "<codigo>". Cruzamos por: exacto → derivado → sufijo.
      const rawPacienteId = meta?.paciente_id ?? null;
      const derived = rawPacienteId ? deriveCodigoEstudio(rawPacienteId) : null;
      const paciente = rawPacienteId
        ? (pacientes.find(p => p.codigo_estudio === rawPacienteId)
            ?? pacientes.find(p => p.codigo_estudio === derived)
            ?? pacientes.find(p => p.codigo_estudio && rawPacienteId.endsWith(p.codigo_estudio))
            ?? null)
        : null;

      // Id del sujeto a mostrar: el código del registro si se encontró; si no, el derivado.
      const pacienteId = paciente?.codigo_estudio ?? derived;

      setData({
        job,
        meta,
        paciente,
        roiData: roiItems,
        pacienteId,
        pacienteNotFound: Boolean(derived) && paciente === null,
      });
    } catch (e: unknown) {
      setError(errMsg(e));
      setData(EMPTY);
    } finally {
      setLoading(false);
    }
  }, [analysisId]);

  useEffect(() => { load(); }, [load]);

  return { ...data, loading, error, refresh: load };
}
