import Parse from 'parse';

let initialized = false;

/** True si el error corresponde a un session token inválido (Parse.Error.INVALID_SESSION_TOKEN = 209). */
export function isInvalidSessionError(err: unknown): boolean {
  if (!err) return false;
  const code = (err as { code?: number }).code;
  if (code === Parse.Error.INVALID_SESSION_TOKEN) return true;
  const msg = (err as { message?: string }).message || '';
  return /invalid session token/i.test(msg);
}

/**
 * Limpia completamente el estado local de Parse (localStorage, cookies) y
 * redirige a /auth/sign-in. Usado cuando el server rechaza el token.
 *
 * No espera a Parse.User.logOut() porque si el token ya es inválido el
 * logOut contra el server también fallará — limpiamos local y salimos.
 */
export function forceLogoutInvalidSession(reason?: string): void {
  if (typeof window === 'undefined') return;
  const alreadyRedirecting = window.sessionStorage.getItem('__parse_invalid_session_redirect');
  if (alreadyRedirecting) return; // evita loops
  window.sessionStorage.setItem('__parse_invalid_session_redirect', '1');

  if (reason) {
    // eslint-disable-next-line no-console
    console.warn('[parseClient] Sesión inválida — cerrando:', reason);
  }

  // Best-effort: pedir al SDK que limpie su storage local. No esperamos a
  // la respuesta del server porque el token ya es inválido.
  try {
    void Parse.User.logOut().catch(() => undefined);
  } catch {
    // ignore
  }

  // Limpieza defensiva adicional de las keys de Parse en localStorage
  try {
    for (let i = window.localStorage.length - 1; i >= 0; i--) {
      const key = window.localStorage.key(i);
      if (key && key.startsWith('Parse/')) window.localStorage.removeItem(key);
    }
  } catch {
    // ignore
  }

  // Redirigir (no usamos router porque este helper puede llamarse fuera de React)
  const next = encodeURIComponent(window.location.pathname + window.location.search);
  window.location.replace(`/auth/sign-in?session_expired=1&next=${next}`);
}

/**
 * Wrapea el REST controller de Parse para detectar códigos 209 en cualquier
 * request — si la sesión es inválida, dispara forceLogoutInvalidSession().
 *
 * Se instala una sola vez tras Parse.initialize().
 */
function installInvalidSessionInterceptor(): void {
  try {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const CoreManager: any = (Parse as any).CoreManager;
    if (!CoreManager?.getRESTController) return;
    const ctrl = CoreManager.getRESTController();
    if (!ctrl || ctrl.__invalidSessionPatched) return;
    const originalRequest = ctrl.request.bind(ctrl);
    ctrl.request = async (...args: unknown[]) => {
      try {
        return await originalRequest(...args);
      } catch (err) {
        if (isInvalidSessionError(err)) {
          forceLogoutInvalidSession('REST 209 interceptado');
        }
        throw err;
      }
    };
    ctrl.__invalidSessionPatched = true;
  } catch (e) {
    // eslint-disable-next-line no-console
    console.warn('[parseClient] No se pudo instalar interceptor de sesión:', e);
  }
}

export function initParse(): void {
  if (initialized || typeof window === 'undefined') return;

  const appId = process.env.NEXT_PUBLIC_PARSE_APP_ID;
  const jsKey = process.env.NEXT_PUBLIC_PARSE_JS_KEY;
  const serverURL = process.env.NEXT_PUBLIC_PARSE_SERVER_URL || '/api/parse';

  if (!appId || !jsKey) {
    console.warn('Parse: NEXT_PUBLIC_PARSE_APP_ID o NEXT_PUBLIC_PARSE_JS_KEY no definidos');
    return;
  }

  Parse.initialize(appId, jsKey);
  Parse.serverURL = serverURL;
  installInvalidSessionInterceptor();
  initialized = true;
}

// Auto-inicializar al importar (lado cliente)
if (typeof window !== 'undefined') {
  initParse();
}

export default Parse;
