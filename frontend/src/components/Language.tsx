'use client';
import en from '../i18n/en.json';
import es from '../i18n/es.json';
import {settingsLabels} from './settingsLabels';
import {useCallback, useSyncExternalStore} from 'react';

const labels: Record<string,string> = {
  ...en,
  "Solo investigación · Sin uso diagnóstico": "Research only · Not for diagnosis",
  "Carpeta de proyectos": "Project storage",
  "Cambiar carpeta": "Change folder",
  "Termina todos los análisis antes de continuar. Elige una carpeta NTFS vacía en el equipo Windows del servidor.": "Finish all jobs before continuing. Choose an empty NTFS folder on the Windows server.",
  "El servidor se detendrá durante la copia. El origen se conservará y se verificarán los archivos antes del cambio.": "The server will pause while data is copied. The source is retained and files are verified before switching.",
  "Confirma el cambio en Windows. Sigue el progreso en la consola y vuelve a abrir el panel cuando termine.": "Confirm the move in Windows. Follow progress in the console and reopen the dashboard when finished.",
  "Abre el lanzador instalado en Windows con --settings. En instalaciones manuales configura los volúmenes de Compose.": "Run the installed Windows launcher with --settings. For manual installations configure the Compose volumes.",
  "No se pudo abrir el selector. Comprueba tu acceso de administrador.": "Could not open the picker. Check your administrator permissions.",
  ...settingsLabels,
  "Panel MRI-UTE": "Dashboard MRI-UTE",
  "Estado:": "Status:",
  "Restablecer a 0°": "Reset 0°",
  "Alejar": "Zoom out",
  "Acercar": "Zoom in",
  "Restablecer vista": "Reset view",
  "Restablecer": "Reset",
  "CORREO": "EMAIL",
  "ROL": "ROLE",
  "ESTADO": "STATUS",
  "ACCIONES": "ACTIONS",
  "ASIGNADO POR": "ASSIGNED BY",
  ".dat (datos crudos) · .npz (trayectorias) · .dcm (DICOM)": ".dat (raw data) · .npz (trajectories) · .dcm (DICOM)",
  "Perfil de intensidad. Selecciona un punto del primer gráfico para ver su perfil.": "Intensity profile: click a point in the first chart to show that profile.",
  "Cargando gráfico…": "Loading chart…",
  "Avatar de usuario": "User Avatar",
  "Nivel de ruido": "Noise Floor",
  "Datos de médula": "Marrow Data",
  "Médula": "Marrow",
  "Calidad de la SNR": "SNR Quality",
  "BAJA": "POOR",
  "MUY BUENA": "VERY GOOD",
  "BUENA": "GOOD",
  "EXCELENTE": "EXCELLENT",
  "Perfil": "Profile",
  "Main Dashboard": "Dashboard",
  "Registro y Carga MRI": "MRI registration and upload",
  "Reconstrucción MRI": "MRI reconstruction",
  "Otras Reconstrucciones": "Other reconstructions",
  "Secuencias UTE": "UTE sequences",
  "Análisis T2*": "T2* analysis",
  "Reporte T2*": "T2* report",
  "Mapas T2 (Cortical)": "Cortical T2 maps",
  "Segmentación Ósea": "Bone segmentation",
  "Banco de pruebas T2": "T2 test bench",
  "Simulador KomaMRI": "KomaMRI simulator",
  "Adquisición": "Acquisition",
  "Análisis": "Analysis",
  "Administración": "Administration",
  "Análisis de Hueso Cortical": "Cortical bone analysis",
  "Mostrar menú": "Show menu",
  "Ocultar menú": "Hide menu",
  "Notificaciones": "Notifications",
  "Marcar todas como leídas": "Mark all as read",
  "Módulo de almacenamiento remoto no configurado": "Remote storage is not configured",
  "El respaldo remoto (Neon) no está activo. Configúralo en": "Remote backups are disabled. Go to",
  "⚙ → Almacenamiento remoto para habilitar el guardado en la nube.": "⚙ → Remote storage to configure cloud backups.",
  "No hay notificaciones nuevas": "No new notifications",
  "Gestión de usuarios": "User management",
  "Almacenamiento remoto": "Remote storage",
  "Modelo de IA": "AI model",
  "Configuración de Perfil": "Profile settings",
  "Cerrar Sesión": "Sign out",
  "Hola,": "Hello,",
  "Mantener sesión iniciada": "Keep me signed in",
  "¿Olvidaste tu contraseña?": "Forgot your password?",
  "Enviar enlace de recuperación": "Send recovery link",
  "Volver al inicio de sesión": "Back to sign in",
  "Iniciar Sesión": "Sign in",
  "¿Aún no tienes cuenta?": "New here?",
  "Crear una cuenta": "Create an account",
  "Usuario": "User",
  "Buscar...": "Search…",
  "No configurado": "Not configured",
  "Correo Electrónico o Usuario*": "Email or username*",
  "Contraseña*": "Password*",
  "Mín. 8 caracteres": "At least 8 characters",
  "Recuperar Contraseña": "Reset password",
  "Ingresa tu correo para restablecer tu contraseña.": "Enter your email to reset your password.",
  "¡Ingresa tu correo y contraseña para iniciar sesión!": "Enter your email or username and password.",
  "Sesión expirada": "Session expired",
  "Tu sesión ya no es válida. Por favor inicia sesión nuevamente.": "Please sign in again.",
  "Por favor ingrese correo y contraseña": "Enter your username and password.",
  "Inicio de sesión exitoso": "Signed in",
  "Error de inicio de sesión": "Sign-in failed",
  "Credenciales inválidas o error en el servidor": "Invalid credentials or server error",
  "Correo requerido": "Email required",
  "Por favor ingresa tu correo electrónico para restablecer la contraseña.": "Enter your email to reset your password.",
  "Correo enviado": "Email sent",
  "Se ha enviado un enlace de recuperación a tu correo.": "Check your inbox for the recovery link.",
  "Error al enviar el correo de recuperación. Verifica que el correo sea correcto.": "Could not send the recovery email. Check your address."
};
const key = 'ute-bone-locale';
export function initializeLocale() {
  if (typeof window === 'undefined') return;
  const requested = new URLSearchParams(window.location.search).get('lang');
  if (requested !== 'es' && requested !== 'en') return;
  try {
    if (localStorage.getItem(key) === null) localStorage.setItem(key, requested);
  } catch { document.documentElement.lang = requested; }
}
export function currentRegion() {
  return typeof window !== 'undefined' && snapshot() === 'es' ? 'es-CL' : 'en-US';
}
function snapshot() {
  try { return localStorage.getItem(key) === 'es' ? 'es' : 'en'; }
  catch { return document.documentElement.lang === 'es' ? 'es' : 'en'; }
}
function subscribe(fn: () => void) {
  const update = () => { document.documentElement.lang = snapshot(); fn(); };
  update();
  window.addEventListener('storage', update);
  window.addEventListener(key, update);
  return () => {
    window.removeEventListener('storage', update);
    window.removeEventListener(key, update);
  };
}
export function useLocale() {
  return useSyncExternalStore(subscribe, snapshot, () => 'en' as const);
}

const spanish: Record<string, string> = {
  ...es,
  'Main Dashboard': 'Panel principal',
  'Connection string (postgresql://…)': 'Cadena de conexión (postgresql://…)',
  'Connection string guardado': 'Cadena de conexión guardada',
  'Connection string copiado': 'Cadena de conexión copiada',
  'Sin connection string': 'Sin cadena de conexión',
  'Connection string inválido': 'Cadena de conexión inválida',
  'Revelar connection string': 'Mostrar cadena de conexión',
  'Copiar solo el connection string': 'Copiar solo la cadena de conexión',
  'Pegá tu API key': 'Pega tu clave de API',
  'API key — opcional en servidores locales': 'Clave de API opcional en servidores locales',
  'Ahora mismo:': 'Modelo actual',
};
export function translate(text: string, locale: 'en'|'es') {
  const dict = locale === 'es' ? spanish : labels;
  return Object.prototype.hasOwnProperty.call(dict, text) ? dict[text] : text;
}
export function useLabels() {
  const lang = useLocale();
  return useCallback((text: string) => translate(text, lang), [lang]);
}
export function Language() {
  const lang = useLocale();
  return <select aria-label={lang === 'en' ? 'Language' : 'Idioma'} value={lang}
    className="rounded-lg border bg-white px-1 py-1 text-xs font-semibold dark:bg-navy-800 dark:text-white"
    onChange={event => {
      const value = event.target.value;
      document.documentElement.lang = value;
      try { localStorage.setItem(key, value); } catch { /* session only */ }
      window.dispatchEvent(new Event(key));
    }}>
    <option value="en">EN</option><option value="es">ES</option>
  </select>;
}

// Translate presentation strings only. Template arguments are inserted after lookup
// so that identifiers, parameters and names are never translated as message keys.
type Locale = 'en' | 'es';
function display<T>(locale: Locale, value: T, ...args: unknown[]): T {
  if (typeof value !== 'string') return value;
  if (!args.length && value.includes('\n')) {
    return value.split('\n').map(line => display(locale, line)).join('\n') as T;
  }
  const key = value.trim().replace(/\s+/g, ' ');
  const text = translate(key, locale);
  const translated = text === key ? value : value.replace(value.trim(), () => text);
  return (args.length ? translated.replace(/\{\{(\d+)\}\}/g,
    (token, i) => Number(i) < args.length ? String(args[i]) : token) : translated) as T;
}

export function currentText<T>(value: T, ...args: unknown[]): T {
  return display(typeof window === 'undefined' ? 'en' : snapshot(), value, ...args);
}

export function useUiText() {
  const locale = useLocale();
  return useCallback(<T,>(value: T, ...args: unknown[]) => display(locale, value, ...args), [locale]);
}
