'use client';

import { useUiText } from 'components/Language';
/**
 * HealthBadge — pill de estado de la API koma-api.
 * Muestra si el servicio responde y si hay GPU disponible (RTX 4060) o corre en CPU.
 */

import { useEffect, useState } from 'react';
import { MdCheckCircle, MdError, MdAccessTime, MdMemory } from 'react-icons/md';

import { KomaService } from 'services/koma.service';
import type { KomaHealth } from 'types/koma.types';

type State = 'loading' | 'ok' | 'error';

export default function HealthBadge() {
  const uiText = useUiText();
  const [state, setState] = useState<State>('loading');
  const [health, setHealth] = useState<KomaHealth | null>(null);

  useEffect(() => {
    let active = true;
    const check = async () => {
      try {
        const h = await KomaService.health();
        if (!active) return;
        setHealth(h);
        setState('ok');
      } catch {
        if (!active) return;
        setState('error');
      }
    };
    check();
    const id = setInterval(check, 30000); // refresco cada 30 s
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  if (state === 'loading') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-gray-100 px-3 py-1 text-sm font-medium text-gray-500">
        <MdAccessTime /> {uiText("Verificando…")}
      </span>
    );
  }

  if (state === 'error') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-red-100 px-3 py-1 text-sm font-medium text-red-700">
        <MdError /> {uiText("API sin respuesta")}
      </span>
    );
  }

  const gpu = health?.gpu_available;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-medium ${
        gpu ? 'bg-green-100 text-green-700' : 'bg-blue-100 text-blue-700'
      }`}
      title={`KomaMRI ${health?.koma_version ?? ''}`}
    >
      {gpu ? <MdMemory /> : <MdCheckCircle />}
      {gpu ? uiText("GPU disponible") : 'CPU'}
    </span>
  );
}
