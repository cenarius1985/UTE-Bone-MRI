'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * ReportPatientTable — Etapa 3
 * ============================
 * Tabla "Datos del sujeto" del reporte T2*. Refleja 1:1 el registro del paciente
 * (/admin/registro-paciente), cruzado por codigo_estudio === paciente_id.
 *
 * Orden exacto de campos (ver runbook §4.1):
 *   Id del sujeto · Código estudio · Sitio · Sexo · Edad · IMC · Cond. riesgo ·
 *   Talla · Notas · Fecha registro · Enlace
 *
 * Si el sujeto no existe en el registro (análisis huérfano), muestra el Id del
 * sujeto y el resto de celdas como "—" más un aviso.
 */

import type { PacienteResponse } from 'types/patient';

interface Props {
  paciente: PacienteResponse | null;
  pacienteId: string | null;
  pacienteNotFound: boolean;
}

const DASH = '—';

function fmtFecha(v?: string | null): string {
  if (!v) return DASH;
  const d = new Date(v);
  if (isNaN(d.getTime())) return v; // formato no parseable → mostrar tal cual
  return d.toLocaleString(currentRegion());
}

function fmtSexo(s?: PacienteResponse['sexo']): string {
  if (s === 'M') return 'Masculino';
  if (s === 'F') return 'Femenino';
  return DASH;
}

export default function ReportPatientTable({ paciente, pacienteId, pacienteNotFound }: Props) {
  const uiText = useUiText();
  // Filas [etiqueta, valor] en el orden solicitado. Si no hay paciente, todo "—"
  // salvo el Id del sujeto (que viene del análisis).
  const rows: [string, string][] = [
    ['Id del sujeto', pacienteId || DASH],
    ['Sitio', paciente?.sitio_anatomico || DASH],
    ['Sexo', paciente ? fmtSexo(paciente.sexo) : DASH],
    ['Edad', paciente ? `${paciente.edad} años` : DASH],
    ['IMC', paciente?.imc != null ? `${Number(paciente.imc).toFixed(2)} kg/m²` : DASH],
    ['Cond. riesgo', paciente?.condicion_riesgo?.length ? paciente.condicion_riesgo.join(', ') : DASH],
    ['Talla', paciente ? `${paciente.talla_cm} cm` : DASH],
    ['Notas', paciente?.notas || DASH],
    ['Fecha registro', fmtFecha(paciente?.created_at)],
    ['Enlace', paciente?.enlace || DASH],
    // Variables de estudio dinamicas (campos_extra)
    ...Object.entries(paciente?.campos_extra ?? {}).map(([k, v]) => [
      `⚙ ${k.replace(/_/g, ' ')}`,
      Array.isArray(v) ? v.join(', ') : typeof v === 'boolean' ? (v ? 'Si' : 'No') : String(v ?? DASH),
    ] as [string, string]),
  ];

  return (
    <section className="report-avoid-break">
      <h2 className="mb-2 text-sm font-bold uppercase tracking-wide text-gray-700">
        {uiText("Datos del sujeto")}
      </h2>

      {pacienteNotFound && (
        <p className="mb-2 rounded-lg bg-yellow-50 p-2 text-xs text-yellow-700">
          {uiText("⚠ Sujeto no encontrado en el registro de pacientes (análisis huérfano). Se muestra únicamente el identificador del análisis.")}
        </p>
      )}

      <table className="w-full border-collapse text-xs">
        <tbody>
          {rows.map(([label, value], i) => (
            <tr key={label} className={i % 2 === 0 ? 'bg-gray-50' : ''}>
              <th
                scope="row"
                className="w-[34%] border border-gray-300 px-3 py-1.5 text-left align-top font-semibold text-gray-600"
              >
                {uiText(label)}
              </th>
              <td className="border border-gray-300 px-3 py-1.5 align-top text-gray-800 break-words">
                {value}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
