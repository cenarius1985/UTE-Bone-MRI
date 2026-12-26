'use client';
import { useEffect, useState } from 'react';
import { useRouter, usePathname } from 'next/navigation';
import Parse, { forceLogoutInvalidSession, isInvalidSessionError } from 'utils/parseClient';

const publicRoutes = ['/auth/sign-in', '/auth/sign-up/default'];

/**
 * Guardia de autenticación para el árbol de rutas privadas.
 *
 * Valida en dos pasos:
 *  1. Check local inmediato: ¿hay `Parse.User.current()` en localStorage?
 *     Si no, redirige a /auth/sign-in.
 *  2. Check activo contra el server: al montar, hace `user.fetch()` para
 *     verificar que el session token siga siendo válido. Si Parse devuelve
 *     209 (INVALID_SESSION_TOKEN) — porque expiró, fue revocado o MongoDB
 *     se reinició — `forceLogoutInvalidSession()` limpia localStorage y
 *     redirige. El interceptor global de parseClient además detecta 209
 *     en cualquier request posterior.
 *
 * Sin el paso 2, un token huérfano en localStorage dejaba al usuario
 * atrapado en la UI recibiendo 500 en cada request a Parse.
 */
export default function AuthGuard({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [sessionChecked, setSessionChecked] = useState(false);

  useEffect(() => {
    const currentUser = Parse.User.current();
    const isPublicRoute = publicRoutes.some(route => pathname?.startsWith(route));

    if (!currentUser && !isPublicRoute) {
      router.push('/auth/sign-in');
      return;
    }
    if (currentUser && isPublicRoute) {
      router.push('/admin/default');
      return;
    }

    // Validación activa sólo cuando hay usuario local y estamos en ruta privada.
    if (!currentUser || isPublicRoute) {
      setSessionChecked(true);
      return;
    }

    let cancelled = false;
    (async () => {
      try {
        await currentUser.fetch({ sessionToken: currentUser.getSessionToken() });
        if (!cancelled) setSessionChecked(true);
      } catch (err) {
        if (isInvalidSessionError(err)) {
          // Limpia y redirige — no marcamos sessionChecked porque el redirect
          // hace el resto.
          forceLogoutInvalidSession('AuthGuard detectó token inválido');
          return;
        }
        // Errores de red u otros: dejamos pasar al usuario; el interceptor
        // global atrapará 209 si surge después.
        if (!cancelled) setSessionChecked(true);
      }
    })();

    return () => { cancelled = true; };
  }, [pathname, router]);

  return <>{children}</>;
}
