'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * ReportLayout — Etapa 2
 * ======================
 * Cascarón de impresión del reporte T2*. Da:
 *   - Una "hoja" A4 centrada en pantalla (preview), con encabezado y pie.
 *   - Estilos @media print que ocultan TODO el chrome del admin (sidebar, navbar,
 *     footer, botones flotantes) y dejan sólo la hoja del reporte.
 *   - Botón "Imprimir" (window.print()) y enlace al informe PDF que arma el
 *     servidor (tamaño oficio, como el del módulo de mapas-t2); ninguno de los
 *     dos se imprime.
 *
 * La ruta vive bajo /admin, por lo que hereda el layout del admin. En vez de tocar
 * ese layout, usamos la técnica de `visibility` en print: ocultar `body *` y volver
 * a mostrar sólo `#report-root`. Así no dependemos del DOM del sidebar/navbar.
 *
 * Ver runbook: docs/runbooks/actualizacion-resultados-t2.md
 */

import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { MdArrowBack, MdLocalPrintshop, MdOpenInNew, MdPictureAsPdf } from 'react-icons/md';

interface ReportLayoutProps {
  analysisId: string | null;
  subjectId?: string | null;
  title?: string;
  children: React.ReactNode;
  /** URL del informe PDF que arma el servidor; sin ella no hay botón de PDF. */
  pdfUrl?: string | null;
  /** La misma URL con `inline=1`: abre el PDF en una pestaña, sin descargarlo. */
  pdfVerUrl?: string | null;
}

// CSS de impresión inyectado en la página. Objetivo: que el papel salga TAL
// CUAL la hoja que se ve en pantalla.
//   - `print-color-adjust: exact` fuerza al navegador a imprimir los fondos
//     (franjas de tablas, avisos, cabeceras) aunque el diálogo tenga
//     «gráficos de fondo» desactivado.
//   - El modo oscuro NO se neutraliza aquí (los dark:* de Tailwind no se pueden
//     apagar genéricamente con CSS): se quita la clase `dark` de <html> en
//     `beforeprint` y se repone en `afterprint`.
//   - Paginación: filas y figuras enteras, cabeceras de tabla repetidas en cada
//     página, `.report-page-break` para empezar sección en hoja nueva y
//     `.report-avoid-break-after` para que un título no se quede solo al pie.
const PRINT_CSS = `
@page { size: A4; margin: 14mm; }
@media print {
  html, body { background: #ffffff !important; }
  body * { visibility: hidden !important; }
  #report-root, #report-root * { visibility: visible !important; }
  #report-root {
    position: absolute !important;
    left: 0; top: 0;
    width: 100% !important;
    max-width: none !important;
    margin: 0 !important;
    padding: 0 !important;
    box-shadow: none !important;
  }
  #report-root, #report-root * {
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }
  .report-no-print { display: none !important; }
  .report-page-break { break-before: page; }
  .report-avoid-break { break-inside: avoid; }
  .report-avoid-break-after { break-after: avoid; }
  /* Filas, figuras, cada gráfico de Plotly y cada tarjeta de métricas: enteros. */
  #report-root tr, #report-root figure, #report-root .js-plotly-plot,
  #report-root .grid > div { break-inside: avoid; }
  #report-root thead { display: table-header-group; }
  #report-root img { max-width: 100% !important; height: auto; }
}
`;

export default function ReportLayout({
  analysisId,
  subjectId,
  title = 'Reporte de resultados T2*',
  children,
  pdfUrl,
  pdfVerUrl,
}: ReportLayoutProps) {
  const uiText = useUiText();
  const router = useRouter();

  // La fecha de emisión se calcula tras montar para evitar mismatch de hidratación.
  const [emitted, setEmitted] = useState('');
  useEffect(() => { setEmitted(new Date().toLocaleString(currentRegion())); }, []);

  // Imprimir = papel claro, siempre. Los `dark:*` de Tailwind no se pueden
  // apagar con CSS genérico (cada uno compila a su propia regla), así que se
  // quita la clase `dark` de <html> justo antes de imprimir y se repone al
  // cerrar el diálogo. Sin esto, en modo oscuro saldría texto blanco sobre
  // papel blanco.
  useEffect(() => {
    const root = document.documentElement;
    let wasDark = false;
    const before = () => {
      wasDark = root.classList.contains('dark');
      if (wasDark) root.classList.remove('dark');
    };
    const after = () => { if (wasDark) root.classList.add('dark'); };
    window.addEventListener('beforeprint', before);
    window.addEventListener('afterprint', after);
    return () => {
      window.removeEventListener('beforeprint', before);
      window.removeEventListener('afterprint', after);
    };
  }, []);

  // El reporte suele abrirse en pestaña nueva (sin historial): si no hay a dónde
  // volver, navega al historial de análisis (su origen).
  const handleVolver = () => {
    if (typeof window !== 'undefined' && window.history.length > 1) {
      router.back();
    } else {
      router.push('/admin/analisis-t2');
    }
  };

  return (
    <div className="min-h-screen bg-gray-100 py-6 dark:bg-navy-900 print:bg-white print:py-0">
      {/* eslint-disable-next-line react/no-danger */}
      <style dangerouslySetInnerHTML={{ __html: PRINT_CSS }} />

      {/* ── Barra de acciones (no se imprime) ── */}
      <div className="report-no-print mx-auto mb-4 flex max-w-[210mm] items-center justify-between px-4">
        <button
          onClick={handleVolver}
          className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium text-gray-600 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-300 dark:hover:bg-navy-800"
        >
          <MdArrowBack className="h-4 w-4" /> {uiText("Volver")}
        </button>
        <div className="flex items-center gap-2">
          <button
            onClick={() => window.print()}
            className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium text-gray-600 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-300 dark:hover:bg-navy-800"
          >
            <MdLocalPrintshop className="h-4 w-4" /> {uiText("Imprimir")}
          </button>
          {/* El PDF no se arma en el navegador: lo genera el servidor (tamaño
              oficio, como el informe de mapas-t2) a partir del análisis guardado,
              y por eso tarda unos segundos la primera vez. `download` deja el
              nombre que manda el servidor; el enlace «ver» lo abre sin bajarlo. */}
          {pdfUrl ? (
            <>
              <a
                href={pdfUrl}
                download
                title={uiText("Informe en PDF (tamaño oficio): identificación, imágenes, ajuste T2*, señal por eco, comparación de modelos y notas. Se descarga como <id_análisis>_<id_sujeto>.pdf")}
                className="flex items-center gap-1.5 rounded-lg bg-brand-500 px-4 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-brand-600"
              >
                <MdPictureAsPdf className="h-4 w-4" />
                {uiText("Descargar PDF")}
              </a>
              {pdfVerUrl && (
                <a
                  href={pdfVerUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={uiText("Abrir el informe en una pestaña nueva")}
                  className="flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs text-gray-600 hover:underline dark:text-gray-300"
                >
                  <MdOpenInNew className="h-3.5 w-3.5" /> {uiText("ver")}
                </a>
              )}
            </>
          ) : (
            <button
              disabled
              title={uiText("El informe en PDF necesita el identificador del análisis")}
              className="flex items-center gap-1.5 rounded-lg bg-brand-500 px-4 py-1.5 text-xs font-semibold text-white shadow-sm disabled:opacity-60"
            >
              <MdPictureAsPdf className="h-4 w-4" />
              {uiText("Descargar PDF")}
            </button>
          )}
        </div>
      </div>

      {/* ── Hoja del reporte ── */}
      <div
        id="report-root"
        className="mx-auto max-w-[210mm] bg-white px-[18mm] py-[16mm] text-gray-900 shadow-lg print:px-0 print:py-0 print:shadow-none"
      >
        {/* Encabezado */}
        <header className="report-avoid-break mb-6 flex items-start justify-between border-b border-gray-300 pb-4">
          <div>
            <h1 className="text-xl font-bold text-gray-900">{uiText(title)}</h1>
            <p className="mt-0.5 text-xs text-gray-500">
              {uiText("Modelo Rician Tricomponente · Pipeline ROI → T2*")}
            </p>
          </div>
          <div className="text-right text-xs leading-relaxed text-gray-600">
            <p>
              {uiText("Código análisis:")}{' '}
              <span className="font-mono text-gray-800">{analysisId ?? '—'}</span>
            </p>
            <p>
              {uiText("Id sujeto:")}{' '}
              <span className="font-mono text-gray-800">{subjectId ?? '—'}</span>
            </p>
            <p>{uiText("Emitido:")} {emitted || '—'}</p>
          </div>
        </header>

        {/* Contenido */}
        {children}

        {/* Encuadre: el mismo texto con que cierra el informe PDF del servidor. */}
        <p className="report-avoid-break mt-6 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-[11px] leading-relaxed text-gray-500">
          {uiText("Los datos corresponden a un sujeto de prueba de investigación. Es una aproximación de resultados de investigación — no reemplaza el criterio del investigador.")}
        </p>

        {/* Pie */}
        <footer className="report-avoid-break mt-8 flex items-center justify-between border-t border-gray-300 pt-3 text-[10px] text-gray-400">
          <span>{uiText("Reporte T2*")}{subjectId ? ` · ${subjectId}` : ''}</span>
          <span>{emitted ? uiText("Generado el {{0}}", emitted) : ''}</span>
        </footer>
      </div>
    </div>
  );
}
