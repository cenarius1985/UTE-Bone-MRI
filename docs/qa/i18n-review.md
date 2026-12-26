# EN and ES interface review / Revisión de interfaz EN y ES

[English](../../README.md) · [Español](../../README.es.md)

## English

The public edition ships with local catalogs in `frontend/src/i18n` and the settings and navigation labels in `frontend/src/components`. Text keys are translated at presentation time. Numeric arguments and ROI identifiers are interpolated after lookup. The browser stores the preference in `ute-bone-locale`. Windows passes `?lang=en` or `?lang=es` on launch, which only initializes a missing preference.

The browser test renders all 20 page components, excluding the two redirects. It checks EN → ES → EN, document language, storage, visible text changes, first-line restoration and the stability of numeric, range, radio and checkbox controls. It opens available guides. Routes include sign-in and registration, dashboard, patients, radial and other reconstructions, sequences, T2 analysis and report, test bench, KomaMRI, maps and detail, segmentation and thickness, profile, user management and three settings pages.

The fixture intercepts all requests. It substitutes authentication, routing and chart libraries. It exercises initial, empty and error states. It does not validate every conditional panel, real chart rendering, backend exports, AI responses or numerical equivalence with a patient. The English catalog includes machine-assisted translations. Specialist review is pending. Original publication titles and technical identifiers are preserved.

## Español

La edición pública incluye catálogos locales en `frontend/src/i18n` y etiquetas de ajustes y navegación en `frontend/src/components`. La interfaz traduce las claves al presentarlas e inserta después los argumentos numéricos y los identificadores ROI. El navegador guarda la elección en `ute-bone-locale`. El parámetro `?lang=en` o `?lang=es` solo establece el idioma inicial.

La prueba de navegador carga los 20 componentes de página, excluidas dos redirecciones. Comprueba EN → ES → EN, el atributo de idioma, el almacenamiento, el cambio visible, la vuelta del encabezado y la estabilidad de números, deslizadores, radios y casillas. Abre las guías disponibles. Incluye acceso y registro, panel, pacientes, reconstrucción radial y otras, secuencias, análisis e informe T2, banco de pruebas, KomaMRI, mapas y detalle, segmentación y grosor, perfil, usuarios y tres pantallas de ajustes.

La prueba intercepta todas las solicitudes y simula autenticación, navegación y bibliotecas de gráficos. Revisa estados iniciales, vacíos y de error. Quedan fuera algunos paneles condicionales, el renderizado real de gráficos, exportaciones del servidor, respuestas de IA y equivalencia numérica con pacientes. Hay traducciones asistidas por máquina pendientes de revisión científica. Se conservan los títulos bibliográficos originales y los identificadores técnicos.

## Reproduce / Reproducir

Run from `frontend` after installing dependencies. For the browser test, make Playwright and esbuild available locally and use Edge or set BROWSER_CHANNEL. / Ejecuta desde `frontend` con las dependencias instaladas. La prueba de navegador requiere Playwright, esbuild y Edge o el canal indicado por BROWSER_CHANNEL.

```sh
npm test
npm run build
node scripts/audit-i18n.cjs --csv
node scripts/test-locales.cjs
```

The generated CSV is local to `docs/qa`. A catalog hit means an exact key exists, which alone cannot prove the render path uses it. The static scan found 287 Spanish and 24 English indirect candidates. Only the two English publication titles lack a matching key. No direct JSX or attribute candidates remained under the scanner rules.

El CSV se genera en `docs/qa`. Una coincidencia de catálogo acredita que existe la clave y requiere comprobar su uso al renderizar. El análisis detectó 287 candidatos indirectos en español y 24 en inglés. Solo dos títulos de publicaciones en inglés carecen de clave. Las reglas del análisis no detectaron literales directos pendientes en JSX ni en atributos.
