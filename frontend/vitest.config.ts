/**
 * Configuración de los tests del frontend.
 *
 * POR QUÉ EXISTE ESTE FICHERO
 * ---------------------------
 * Hasta la Etapa 9 del banco, el frontend **no tenía runner de tests**:
 * `package.json` traía `@testing-library/*` y `@types/jest` pero ningún ejecutor
 * ni script `test`. Ninguna lógica de frontend tenía red de seguridad, y la del
 * banco se había verificado con un arnés externo que no quedaba en ninguna
 * parte.
 *
 * DÓNDE VIVEN LOS TESTS, Y POR QUÉ NO EN `src`
 * --------------------------------------------
 * En `tests/`, fuera de `src`. Next.js compila `src` entero: un fichero de test
 * ahí acabaría en el análisis del build y en el bundle de producción sin ningún
 * motivo.
 *
 * Los alias replican `baseUrl: "src"` del tsconfig, para que los tests importen
 * exactamente igual que la aplicación. Si aquí se resolviera distinto, los tests
 * pasarían sobre módulos que no son los que se despliegan.
 */

import { defineConfig } from 'vitest/config';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const src = path.resolve(path.dirname(fileURLToPath(import.meta.url)), 'src');

export default defineConfig({
  resolve: {
    alias: [
      // `baseUrl: src` del tsconfig: 'services/x' → src/services/x
      { find: /^(components|services|types|hooks|utils|variables)\//,
        replacement: `${src}/$1/` },
      // Módulos sueltos en la raíz de `src`, que no llevan barra.
      { find: /^routes$/, replacement: `${src}/routes` },
    ],
  },
  test: {
    include: ['tests/**/*.test.ts'],
    // `node` y no `jsdom`: lo que se prueba aquí es lógica pura —parseo de
    // Excel y construcción de prompts—, no renderizado. Levantar un DOM que no
    // se usa sólo añadiría lentitud y una fuente de fallos ajena.
    environment: 'node',
    testTimeout: 20_000,
  },
});
