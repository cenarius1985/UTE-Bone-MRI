'use client';

import { useUiText } from 'components/Language';
/**
 * RegistroPacienteGuide
 * =====================
 * Tarjeta colapsable con la documentación de uso del módulo
 * /admin/registro-paciente:
 *  - Registro de participantes (datos clínicos + identificación)
 *  - Carga masiva de archivos Siemens (.dat + .npz + .dcm)
 *  - Archivos adjuntos por categoría (MRI / US × 5 categorías)
 *  - Edición, eliminación y exportación a Excel
 *  - Integración con reconstrucción y análisis T2
 *
 * Mismo patrón visual que las guías de /admin/secuencias-ute, /admin/mapas-t2
 * y /admin/analisis-t2.
 */

import { useState } from 'react';
import { MdExpandLess, MdExpandMore, MdMenuBook, MdOpenInNew } from 'react-icons/md';

import Card from 'components/card';


interface GuideStep {
  paso: string;
  titulo: string;
  desc: string;
  code?: string;
  links?: { label: string; url: string }[];
}


const STEPS: GuideStep[] = [
  // ── 1. ¿Qué es este módulo? ───────────────────────────────────────────────
  {
    paso: '1',
    titulo: '¿Qué hace este módulo?',
    desc:
      'Es el punto de entrada del proyecto: aquí se registran los participantes del estudio y se ' +
      'cargan TODOS los archivos crudos producidos por el escáner Siemens. Sin este paso, los demás ' +
      'módulos (reconstrucción, análisis T2*, mapas T2 cortical) no tienen datos sobre los cuales operar.\n\n' +
      'Cubre dos funciones complementarias:\n' +
      '• Registro de participantes — datos clínicos, identificación, sitio anatómico.\n' +
      '• Carga masiva de archivos — datos crudos del escáner (.dat), trayectorias k-space (.npz) e ' +
      '  imágenes preliminares DICOM (.dcm) — chunked y resumible.\n\n' +
      'Cada paciente recibe un `codigo_estudio` único que identifica todas sus mediciones a lo largo del proyecto.',
  },

  // ── 2. Datos del participante ────────────────────────────────────────────
  {
    paso: '2',
    titulo: 'Datos del participante (Paso 1 del wizard)',
    desc:
      'Campos del formulario y reglas de validación:\n\n' +
      '• `codigo_estudio` — alfanumérico único; se usa como id estable para enlazar reconstrucciones, ' +
      'análisis y archivos. ⚠ no cambiar después de crear.\n' +
      '• `edad`, `sexo`, `peso_kg`, `talla_cm` — antropometría básica.\n' +
      '• `sitio_anatomico` — qué hueso se estudia (tibia, fémur, radio, etc.). Determina los rangos T2 ' +
      'esperados en el análisis posterior.\n' +
      '• `condicion_riesgo` — lista multi-select (diabetes, osteoporosis, fracturas previas, ...). ' +
      'Usado para estratificación.\n' +
      '• `fecha_adquisicion` — la del escaneo, NO la de registro.\n\n' +
      'Persistencia: colección Parse `Paciente` (visible en /mongo-admin/ con credenciales Mongo).',
    code:
      'Esquema mínimo guardado en Parse:\n' +
      '{\n' +
      '  codigo_estudio:   "P001",          // único, alfanumérico\n' +
      '  edad:             45,\n' +
      '  sexo:             "F" | "M" | "O",\n' +
      '  peso_kg:          68.5,\n' +
      '  talla_cm:         165,\n' +
      '  sitio_anatomico:  "tibia",\n' +
      '  condicion_riesgo: ["osteoporosis"],\n' +
      '  fecha_adquisicion: "2026-04-18",\n' +
      '}',
  },

  // ── 3. Archivos Siemens — qué carga el escáner ───────────────────────────
  {
    paso: '3',
    titulo: 'Archivos Siemens — qué se sube y por qué',
    desc:
      'El escáner Siemens (UTE radial) genera 3 tipos de archivos por adquisición — TODOS se necesitan ' +
      'para reconstrucción y análisis:\n\n' +
      '• `.dat` (datos crudos / raw k-space): contiene la señal compleja sin reconstruir, ~500 MB - 4 GB. ' +
      'Necesario para reconstrucción CS/RSS/SENSE con la API radial.\n\n' +
      '• `.npz` (ktraj_data, trayectoria k-space): coordenadas (kx, ky) de cada muestra ADC. Generada ' +
      'por la API de secuencias UTE (módulo /admin/secuencias-ute) cuando se diseña la secuencia. ' +
      'Acompaña al .dat — sin ella no se puede reconstruir.\n\n' +
      '• `.dcm` (DICOM): imágenes preliminares producidas por el reconstructor del escáner. Se usan como ' +
      'referencia visual y para extraer headers DICOM (TE, TR, FOV, geometría).',
    code:
      'Patrón de nombres esperado:\n' +
      '  meas_MID00023_FID00034_UTE2DCS.dat               ← raw k-space\n' +
      '  UTE2DCS_..._TE12200us_..._ktraj.npz              ← trayectoria\n' +
      '  meas_MID00023_FID00034_UTE2DCS.IMA / .dcm        ← DICOM preview',
  },

  // ── 4. Wizard de carga — 5 pasos ─────────────────────────────────────────
  {
    paso: '4',
    titulo: 'Wizard de carga (5 pasos del stepper)',
    desc:
      'Disparado al hacer click en "Cargar datos MRI" sobre un paciente existente. El stepper guía:',
    code:
      '1) Datos paciente            ← seleccionar paciente de la tabla\n' +
      '                                (los datos ya existen; no se pide reingresar)\n' +
      '\n' +
      '2) Seleccionar archivos      ← drag&drop o click sobre una CARPETA\n' +
      '                                el FolderScanner detecta automáticamente:\n' +
      '                                  • un .dat (raw)\n' +
      '                                  • un .npz (ktraj)\n' +
      '                                  • N .dcm (uno por TE adquirido)\n' +
      '                                Sin esos 3 grupos no se puede continuar.\n' +
      '\n' +
      '3) Confirmar                 ← OrganizerPreview muestra el árbol resultante\n' +
      '                                que se creará en disco. TE de cada DICOM\n' +
      '                                se extrae del header (modal TeInputModal\n' +
      '                                aparece si falla la extracción).\n' +
      '\n' +
      '4) Cargando                  ← upload chunked (5 MB/chunk) con UploadProgress\n' +
      '                                muestra MB/s, tiempo restante y % por archivo\n' +
      '\n' +
      '5) Completado                ← carpeta organizada lista para reconstrucción',
  },

  // ── 5. Upload chunked — resumible y robusto ──────────────────────────────
  {
    paso: '5',
    titulo: 'Upload chunked: archivos grandes con resume',
    desc:
      'Los archivos `.dat` pueden pesar > 1 GB. Si la conexión se corta, no se quiere reiniciar desde 0. ' +
      'El módulo usa carga por chunks (5 MB) con session-id persistido en sessionStorage del navegador:\n\n' +
      '• Cada archivo se parte en N chunks → POST individual de cada uno.\n' +
      '• El servidor (FastAPI `/carga/upload/chunk/`) almacena chunks en `UPLOAD_TEMP_DIR/{session}/{archivo}/`.\n' +
      '• Si el navegador cae, al recargar el wizard detecta la sesión y reanuda desde el último chunk OK.\n' +
      '• Al recibir el último chunk, el servidor concatena y mueve el archivo a su destino final.\n\n' +
      'El proxy nginx limita el cuerpo a 512 MB por chunk (`client_max_body_size 512M` en `frontend/default.conf`).',
    code:
      '──── Patrón del endpoint ──────────────────────────────────\n' +
      'POST /api/tricomponent/api/v1/carga/upload/chunk/\n' +
      '  body multipart:\n' +
      '    session_id        = "uuid-..."\n' +
      '    nombre_archivo    = "meas_MID00023.dat"\n' +
      '    chunk_index       = 0..N-1\n' +
      '    total_chunks      = N\n' +
      '    file              = <bytes del chunk>\n' +
      '\n' +
      '→ 200 { received: chunk_index, total: N, complete: bool }',
  },

  // ── 6. Extracción automática de TE ───────────────────────────────────────
  {
    paso: '6',
    titulo: 'Extracción automática de TE desde DICOM',
    desc:
      'El TE (echo time) es metadato crítico — sin él la reconstrucción no puede ordenar la serie y el ' +
      'análisis T2* no puede ajustar nada. El módulo intenta extraerlo automáticamente del header DICOM ' +
      '(tag (0018,0081) `EchoTime`, en ms — se convierte internamente a µs).\n\n' +
      'Si el header no está disponible o tiene un valor inconsistente, el sistema abre `TeInputModal` ' +
      'que solicita al usuario el TE de cada DICOM manualmente, con autocompletado basado en patrones ' +
      'del nombre de archivo (`_TE20us_`, `_50_US`, `TE100`, ...).\n\n' +
      'Cada DICOM queda almacenado con TE registrado, lo cual permite:\n' +
      '• Identificar el orden de adquisición de la serie multi-eco.\n' +
      '• Producir nombres consistentes en la reconstrucción posterior.\n' +
      '• Validar `te_count ≥ 4` en /admin/mapas-t2 antes de calcular T2.',
    code:
      '──── Prioridad de extracción ──────────────────────────────\n' +
      '1. DICOM tag (0018, 0081) EchoTime (ms → ×1000 = µs)\n' +
      '2. Regex sobre nombre de archivo:\n' +
      '     TE(\\d+)us         ← prioritario (formato real reconstructor)\n' +
      '     _(\\d+)_US\n' +
      '     _(\\d+)US[_\\.]\n' +
      '     TE_?(\\d+)\n' +
      '3. Modal manual (último recurso)',
  },

  // ── 7. Organización en disco ─────────────────────────────────────────────
  {
    paso: '7',
    titulo: 'Cómo quedan organizados los archivos en disco',
    desc:
      'Tras la carga, el sistema crea automáticamente la estructura que el reconstructor (radial-api) ' +
      'espera leer. Los archivos quedan en `reconstruccion_radial/data/<codigo_estudio>/` montado en el ' +
      'contenedor `reconstruction-api` como `/data:ro`.',
    code:
      'reconstruccion_radial/data/\n' +
      '  P001/                                 ← <codigo_estudio>\n' +
      '    meas_MID00023_FID00034_UTE2DCS.dat\n' +
      '    UTE2DCS_..._ktraj.npz\n' +
      '    dicom/\n' +
      '      meas_MID00023_TE00020.dcm        ← TE registrado en el nombre\n' +
      '      meas_MID00024_TE00050.dcm\n' +
      '      ...\n' +
      '    metadata.json                      ← codigo_estudio, fecha, paths\n' +
      '\n' +
      'Luego, al lanzar reconstrucción desde /admin/reconstruccion-radial:\n' +
      'reconstruccion_radial/resultados/<fecha>/<HHMMSS_jobid>/{cs,rss,sense}/\n' +
      '  png/magnitude/   ← N PNGs 16-bit (uno por TE)\n' +
      '  npy/             ← N .npy complejos (con fase)',
  },

  // ── 8. Tabla CRUD + archivos adjuntos ────────────────────────────────────
  {
    paso: '8',
    titulo: 'Tabla CRUD + archivos adjuntos por categoría',
    desc:
      'La tabla principal de pacientes ofrece 4 acciones por fila:\n\n' +
      '• 👁 Ver detalle — modal de sólo lectura con todos los campos.\n' +
      '• ✏ Editar — actualiza datos (NO cambia `codigo_estudio` — ese campo es inmutable).\n' +
      '• 📎 Archivos adjuntos — panel separado para subir documentación clínica/análisis.\n' +
      '• 🗑 Eliminar — confirmación SweetAlert; borra el paciente + sus archivos adjuntos (NO toca ' +
      '  reconstrucciones existentes).\n' +
      '• ➕ Cargar datos MRI — abre el wizard de carga de 5 pasos.\n\n' +
      'Archivos adjuntos: grid 2 grupos × 5 categorías = 10 cajas. Cada caja adjunta de DOS formas ' +
      '(toggle Archivo / URL):\n' +
      '• ARCHIVO — dropzone (drag&drop o click); sube el binario a disco.\n' +
      '• URL — registra un enlace externo (no descarga); ideal para archivos enormes (>GB) en otro servidor.\n\n' +
      'Doble salida (igual que el respaldo de pacientes): el adjunto se guarda SIEMPRE en local y, si el ' +
      'respaldo remoto Neon está activo, pregunta "¿guardar también en remoto?". El panel ofrece un filtro ' +
      'de origen Local/Remoto y un botón "Migrar a remoto" por adjunto local.',
    code:
      '──── Grupos × Categorías ─────────────────────────────────\n' +
      '             RESULTADOS  IMÁGENES  DATOS_CRUDOS  ANÁLISIS  OTROS\n' +
      'MRI          [box]       [box]     [box]         [box]     [box]\n' +
      'US           [box]       [box]     [box]         [box]     [box]\n' +
      '   cada box: [ Archivo | URL ]  + lista con badges Local/Remoto y URL\n' +
      '\n' +
      'Formatos aceptados: .dcm .jpg .jpeg .pdf .docx .xlsx .xls .png .dat\n' +
      'Local  — binario: ANALYSIS_DIR/patient_files/{codigo}/{grupo}/{categoria}/\n' +
      '         metadata: Parse `PacienteArchivo` (tipo=upload|url, external_url).\n' +
      'Remoto — binario: Neon Object Storage (storage_key); enlace: external_url.\n' +
      '         tabla Neon `paciente_archivos` vía remote-sync-api (segunda salida).\n' +
      'Descarga: upload → binario/URL temporal; url → redirige al enlace externo.',
  },

  // ── 9. Export a Excel + integraciones ────────────────────────────────────
  {
    paso: '9',
    titulo: 'Export Excel + integraciones',
    desc:
      'El botón "Exportar Excel" en la cabecera de la tabla descarga un `.xlsx` con TODOS los pacientes ' +
      'registrados y sus campos. Útil para auditoría, backup local del estudio o análisis estadístico ' +
      'en R / SPSS.\n\n' +
      'Integraciones con el resto del sistema:\n' +
      '• Los `codigo_estudio` aparecen automáticamente en los selectores de /admin/reconstruccion-radial ' +
      'para identificar el paciente al lanzar una reconstrucción.\n' +
      '• Las carpetas de resultados quedan etiquetadas con el codigo_estudio: ' +
      '`resultados/2026-04-18/202414_<uuid>` cuyo `metadata.json` referencia al paciente.\n' +
      '• /admin/analisis-t2 y /admin/mapas-t2 leen el paciente automáticamente desde la carpeta de la ' +
      'reconstrucción seleccionada.',
    code:
      '──── Flujo end-to-end ─────────────────────────────────────\n' +
      '/admin/registro-paciente:\n' +
      '  Crear paciente P001 → cargar .dat + .npz + N×.dcm\n' +
      '       ↓\n' +
      '/admin/reconstruccion-radial:\n' +
      '  Seleccionar P001 → reconstruir CS/RSS/SENSE → resultados/2026-04-18/...\n' +
      '       ↓\n' +
      '/admin/analisis-t2:\n' +
      '  Análisis ROI 3-componente sobre la reconstrucción → AnalisisT2Star\n' +
      '       ↓\n' +
      '/admin/mapas-t2:\n' +
      '  Mapas T2 cortical pixel-wise + hmrGC sobre la misma reconstrucción',
  },

  // ── 10. Recomendaciones operativas ───────────────────────────────────────
  {
    paso: '10',
    titulo: 'Recomendaciones operativas',
    desc:
      'Buenas prácticas para no perder datos ni tiempo:\n\n' +
      '• El `codigo_estudio` es INMUTABLE — pensar bien el nombre antes de crear. Convención recomendada: ' +
      '`<estudio>-<año>-<NNN>` (ej. `UTE-2026-001`).\n\n' +
      '• Cargar SIEMPRE los 3 archivos (.dat + .npz + .dcm). Sin `ktraj.npz` la reconstrucción radial ' +
      'no funcionará. Si el `.npz` se generó en /admin/secuencias-ute, descargarlo desde ahí y traerlo.\n\n' +
      '• Verificar `te_count ≥ 4` antes de subir — UTE requiere mínimo 4 TEs para ajuste T2 estable. ' +
      'El sistema acepta menos pero los módulos T2 rechazarán la serie.\n\n' +
      '• Para archivos > 1 GB, usar red cableada. La carga chunked es resumible pero el polling de ' +
      'progreso puede saturar la conexión WiFi.\n\n' +
      '• Si el paciente tiene múltiples sesiones de escaneo (test-retest, follow-up), crear UN ' +
      'paciente y cargar las sesiones en momentos distintos con `fecha_adquisicion` apropiada. NO crear ' +
      'pacientes duplicados.\n\n' +
      '• Antes de eliminar un paciente, verificar que no haya reconstrucciones/análisis activos. La ' +
      'eliminación es lógica en Parse pero los `resultados/` en disco NO se borran automáticamente.',
    code:
      '──── Stack del módulo ─────────────────────────────────────\n' +
      '• Frontend: Next.js + React Dropzone + SweetAlert2\n' +
      '• Backend:  FastAPI + python-multipart (chunked uploads)\n' +
      '• Almacén:  Parse Server / MongoDB (metadata) + sistema de archivos (binarios)\n' +
      '• Sesión:   sessionStorage (resume de uploads) + Parse session token (auth)\n' +
      '• Proxy:    nginx con client_max_body_size 512M para chunks',
    links: [
      {
        label: 'pydicom — Lectura de headers DICOM',
        url: 'https://pydicom.github.io/pydicom/',
      },
      {
        label: 'Parse Server — Backend BaaS',
        url: 'https://github.com/parse-community/parse-server',
      },
      {
        label: 'Siemens MR raw-data format (.dat / TWIX)',
        url: 'https://github.com/pehses/twixtools',
      },
      {
        label: 'SweetAlert2 — Diálogos modales',
        url: 'https://sweetalert2.github.io/',
      },
      {
        label: 'react-dropzone — Drag & drop de archivos',
        url: 'https://react-dropzone.js.org/',
      },
    ],
  },

  // ── 11. Respaldo remoto en Neon (doble salida) ─────────────────────────
  {
    paso: '11',
    titulo: 'Respaldo remoto opcional en Neon (doble salida)',
    desc:
      'Cada registro se guarda SIEMPRE en local (MongoDB). Si el respaldo remoto está ' +
      'configurado y activo, al guardar un paciente aparece el diálogo "¿Guardar también en remoto?":\n\n' +
      '• Sí, también remoto → se respalda además en Neon (nube). Origen: Local + Remoto.\n' +
      '• No, solo local → queda únicamente en MongoDB.\n\n' +
      'Permite acceder a los registros desde OTRO PC que tenga las mismas credenciales de Neon, ' +
      'SIN mezclar ni sobrescribir los datos locales (local y remoto se mantienen separados). La ' +
      'clave `codigo_estudio` garantiza idempotencia: reenviar el mismo registro ACTUALIZA, no duplica.\n\n' +
      'El guardado local NUNCA depende del remoto: si Neon falla, verás "Guardado local OK, remoto ' +
      'falló" y el registro local queda intacto.\n\n' +
      'Configuración (solo admin / super-admin): engranaje ⚙ junto al avatar → "Almacenamiento remoto" → ' +
      'ingresar connection string de Neon → "Probar conexión" → "Guardar" (el token se almacena CIFRADO en Mongo). ' +
      'Requisito previo: desplegar las funciones del repo (el DSN viene del dashboard de Neon / .env de MRI-US).',
    code:
      '──── Flujo de doble salida ────────────────────────────────\n' +
      'Guardar paciente\n' +
      '   ├─ local   (Mongo, vía tricomponent-api)          [SIEMPRE]\n' +
      '   └─ ¿también remoto? ── Sí ─► Neon Postgres (remote-sync-api)  [OPCIONAL]\n' +
      '\n' +
      '──── Endpoints (remote-sync-api · /api/remote/api/v1) ─────\n' +
      'GET  /remote/config       estado (sin exponer el token)\n' +
      'PUT  /remote/config       guardar connection string de Neon (cifrado)\n' +
      'POST /remote/test         probar conexión\n' +
      'POST /remote/pacientes    respaldo idempotente (por codigo_estudio)\n' +
      'GET  /remote/pacientes    listar remotos (cargar desde otro PC)\n' +
      '\n' +
      'Guía completa: docs/runbooks/context-almacenamiento-remoto-convex.md (histórico; hoy Neon Postgres)',
    links: [
      { label: 'Neon Postgres — Documentación oficial', url: 'https://neon.com/docs/postgresql/neon-projects' },
    ],
  },
];


export default function RegistroPacienteGuide() {
  const uiText = useUiText();
  const [open, setOpen] = useState(false);

  return (
    <Card extra="w-full overflow-hidden">
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between px-5 py-4 text-left hover:bg-gray-50 dark:hover:bg-navy-700 transition-colors"
      >
        <div className="flex items-center gap-2.5">
          <MdMenuBook className="h-5 w-5 text-brand-500 flex-shrink-0" />
          <span className="text-base font-bold text-navy-700 dark:text-white">
            {uiText("Documentación de uso")}
          </span>
          <span className="text-xs text-gray-400 font-normal hidden sm:inline">
            {uiText("— Registro de participantes + carga chunked de archivos Siemens + respaldo remoto Neon")}
          </span>
        </div>
        <div className="flex items-center gap-1.5 flex-shrink-0 text-brand-500">
          <span className="text-xs font-medium">{open ? uiText("Ocultar") : uiText("Ver guía")}</span>
          {open ? <MdExpandLess className="h-5 w-5" /> : <MdExpandMore className="h-5 w-5" />}
        </div>
      </button>

      {open && (
        <div className="px-5 pb-5 border-t border-gray-100 dark:border-navy-600">
          <ol className="flex flex-col gap-4 mt-4">
            {STEPS.map(({ paso, titulo, desc, code, links }) => (
              <li key={paso} className="flex gap-4">
                <div className="flex-shrink-0 flex h-8 w-8 items-center justify-center rounded-full bg-brand-500 text-white text-sm font-bold">
                  {paso}
                </div>
                <div className="flex flex-col gap-1.5 pt-0.5 min-w-0 flex-1">
                  <p className="font-semibold text-navy-700 dark:text-white text-sm">
                    {uiText(titulo)}
                  </p>
                  <p className="text-sm text-gray-500 leading-relaxed whitespace-pre-line">
                    {uiText(desc)}
                  </p>
                  {code && (
                    <pre className="bg-gray-50 dark:bg-navy-700 rounded-lg px-3 py-2 text-xs font-mono text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed overflow-x-auto">
                      {uiText(code)}
                    </pre>
                  )}
                  {links && links.length > 0 && (
                    <ul className="mt-1 flex flex-col gap-1">
                      {links.map((l) => (
                        <li key={l.url}>
                          <a
                            href={l.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-300"
                          >
                            <MdOpenInNew className="h-3.5 w-3.5" />
                            {uiText(l.label)}
                          </a>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}
    </Card>
  );
}
