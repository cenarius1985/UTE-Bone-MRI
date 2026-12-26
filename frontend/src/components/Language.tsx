'use client';
import {useSyncExternalStore} from 'react';

const labels: Record<string,string> = {
  "Solo investigación · Sin uso diagnóstico": "Research only · Not for diagnosis",
  "Carpeta de proyectos": "Project storage",
  "Cambiar carpeta": "Change folder",
  "Termina todos los análisis antes de continuar. Elige una carpeta NTFS vacía en el equipo Windows del servidor.": "Finish all jobs before continuing. Choose an empty NTFS folder on the Windows server.",
  "El servidor se detendrá durante la copia. El origen se conservará y se verificarán los archivos antes del cambio.": "The server will pause while data is copied. The source is retained and files are verified before switching.",
  "Confirma el cambio en Windows. Sigue el progreso en la consola y vuelve a abrir el panel cuando termine.": "Confirm the move in Windows. Follow progress in the console and reopen the dashboard when finished.",
  "Abre el lanzador instalado en Windows con --settings. En instalaciones manuales configura los volúmenes de Compose.": "Run the installed Windows launcher with --settings. For manual installations configure the Compose volumes.",
  "No se pudo abrir el selector. Comprueba tu acceso de administrador.": "Could not open the picker. Check your administrator permissions.",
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
export function useLabels() {
  const lang = useSyncExternalStore(subscribe, snapshot, () => 'en');
  return (text: string) => lang === 'es' ? text : labels[text] ?? text;
}
export function Language() {
  const lang = useSyncExternalStore(subscribe, snapshot, () => 'en');
  return <select aria-label="Language / Idioma" value={lang}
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
