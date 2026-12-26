'use client';

import { useUiText } from 'components/Language';
/**
 * Reporte de resultados T2*: hoja imprimible en pantalla e informe en PDF.
 *
 * Ruta: /admin/reporte-t2/<analysisId>
 *
 *   Etapa 1 — andamiaje + hidratación de datos (useReportData).
 *   Etapa 2 — layout (ReportLayout): hoja A4, @media print, enlace al PDF.
 *   Etapa 3 — tabla del sujeto (ReportPatientTable).
 *   Etapa 4 — sección de resultados (ReportResults): metadatos + métricas + gráfico
 *             + preview ROIs + tabla por TE.
 *
 * El PDF no se arma en el navegador: «Descargar PDF» trae el informe que genera
 * el servidor (tamaño oficio, como el del módulo de mapas-t2) a partir del
 * análisis guardado. «Imprimir» sigue sacando esta hoja.
 *
 * Ver runbook: docs/runbooks/actualizacion-resultados-t2.md
 */

import { useState } from 'react';
import { useParams } from 'next/navigation';

import CollageUteCard from 'components/admin/reporte-t2/CollageUteCard';
import ReportLayout from 'components/admin/reporte-t2/ReportLayout';
import ReportPatientTable from 'components/admin/reporte-t2/ReportPatientTable';
import ReportResults from 'components/admin/reporte-t2/ReportResults';
import { useReportData } from 'hooks/useReportData';
import { TricomponentService } from 'services/tricomponent.service';

function paramToString(v: string | string[] | undefined): string | null {
  if (!v) return null;
  return Array.isArray(v) ? v[0] ?? null : v;
}

type CollageUte = { collage: string | null; primerCorte: string | null };

export default function ReporteT2Page() {
  const uiText = useUiText();
  const params = useParams();
  const analysisId = paramToString(params?.analysisId as string | string[] | undefined);

  const data = useReportData(analysisId);
  const {
    loading, error, job, meta, paciente, roiData, pacienteId, pacienteNotFound,
  } = data;

  // Collage UTE (skill): primer corte y collage EN HOJAS SEPARADAS, si existen
  // (o se generan) aquí abajo. El informe PDF sólo lleva el collage de la serie
  // si ya está en disco, así que la página avisa cuando falta.
  // null = todavía sin comprobar.
  const [collageUte, setCollageUte] = useState<CollageUte | null>(null);
  const puedeTenerCollage = Boolean(meta?.fecha_reconstruccion && meta?.carpeta_reconstruccion);
  const faltaCollage = puedeTenerCollage && collageUte !== null && !collageUte.collage;

  return (
    <ReportLayout
      analysisId={analysisId}
      subjectId={pacienteId}
      pdfUrl={analysisId ? TricomponentService.reportPdfUrl(analysisId) : null}
      pdfVerUrl={analysisId ? TricomponentService.reportPdfUrl(analysisId, true) : null}
    >
      {loading && (
        <div className="h-40 animate-pulse rounded-xl bg-gray-100" />
      )}

      {!loading && error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-600">
          {uiText("Error al cargar el reporte:")} {uiText(error)}
        </div>
      )}

      {!loading && !error && faltaCollage && (
        <p className="report-no-print mb-4 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
          {uiText("El PDF va a salir sin el collage de la serie porque todavía no está generado: pulsá «Generar collage UTE» (más abajo) antes de descargarlo.")}
        </p>
      )}

      {!loading && !error && (
        <div className="flex flex-col gap-8 text-sm text-gray-800">

          {/* ── Datos del sujeto (cruce por codigo_estudio === paciente_id) ── */}
          <ReportPatientTable
            paciente={paciente}
            pacienteId={pacienteId}
            pacienteNotFound={pacienteNotFound}
          />

          {/* ── Resultados T2* ── */}
          <ReportResults job={job} meta={meta} roiData={roiData} />

          {/* ── Collage UTE (skill collage-ute: hoja única, primer eco grande) ── */}
          <CollageUteCard meta={meta} onListo={setCollageUte} />

        </div>
      )}
    </ReportLayout>
  );
}
