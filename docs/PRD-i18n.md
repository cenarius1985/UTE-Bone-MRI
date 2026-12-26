# PRD · English and Spanish / Inglés y español

[English README](../README.md) · [Guía en español](../README.es.md)

## Goal / Objetivo

Researchers must be able to install the application, navigate workflows and interpret exported results in either language. Changing language must preserve numerical inputs, saved ROI geometry, reconstruction identity and analysis history.

El idioma debe poder cambiarse sin modificar los datos, las unidades, las máscaras, el algoritmo ni los parámetros. El texto introducido por el usuario se conserva literalmente.

## Rollout / Etapas

| Phase | Scope / Alcance | Acceptance / Aceptación | Status / Estado |
| --- | --- | --- | --- |
| 1 | Installer, README, login, navigation and settings labels / Instalador, README, acceso y navegación | EN and ES are selectable. The browser remembers its choice independently of Windows. Both languages show a research warning. | Implemented / Implementado |
| 2 | Shared translations / Catálogos compartidos | Replace source-text keys with stable semantic identifiers. Check missing keys, placeholders, plurals and fallback behavior in CI. Provide separate catalogs for common controls and each module. | Shared catalogs, semantic IDs pending / Catálogos compartidos, faltan identificadores semánticos |
| 3 | Scientific views / Pantallas científicas | Translate reconstruction, registration, segmentation, maps, T2*, ROI selection, AI settings, validation messages and contextual help. Review technical terms with researchers. | Web pages integrated, scientific review pending / Web integrada, falta revisión científica |
| 4 | Reports and backend / Informes y API | Persist export locale and translate titles, figure legends, units and warnings. Return stable error codes with arguments. Preserve data keys, raw values, IDs, decimal precision and filenames used by services. | Web report only / Solo informe web |
| 5 | Full validation / Validación integral | Test clean Windows installation, CPU/GPU startup, keyboard navigation, mobile layouts, offline recovery, language switching and saved projects in both locales. | Browser fixtures and simulated launcher / Navegador con servicios simulados y lanzador simulado |

## Regression tests / Pruebas de regresión

- Confirm that EN → ES → EN updates the shell without losing selections. Confirm the saved locale survives reload. Check keyboard navigation and accessible labels.
- Verificar que la coma y el punto decimal se interpreten según el idioma sin convertir dos veces los tiempos de eco. Serializar siempre los parámetros como números en las API.
- Compare a synthetic batch across languages. Assert identical ROI pixel indices, echo order, complex phase, seed, B₀, T2* estimates and reliability flags within the existing solver tolerances.
- Conservar informes históricos en su idioma original. Mostrar la advertencia de uso experimental tanto en pantalla como en nuevos informes. Nunca enviar datos de pacientes a servicios de traducción.
- Block a stable multilingual release until both catalogs have complete coverage, all critical paths pass and a clean installation has been verified.

## Current validation / Validación actual

The launcher initializes the browser language on first use. Later launches respect the saved choice. Check [the test report](qa/i18n-review.md) for coverage and limitations. Do not treat the language smoke test as a scientific validation or a clean Windows installation.

El lanzador inicializa el idioma en el primer uso. En los siguientes respeta la elección guardada. El [informe de pruebas](qa/i18n-review.md) detalla la cobertura. Siguen pendientes la revisión experta de los textos científicos, los mensajes dinámicos del servidor, las exportaciones y la instalación en un Windows limpio.
