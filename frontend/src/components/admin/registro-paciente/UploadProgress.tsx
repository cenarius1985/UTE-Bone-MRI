'use client';
import { useUiText } from 'components/Language';
import { useEffect, useRef, useState } from 'react';
import { MdCheckCircle, MdError } from 'react-icons/md';
import type { EstadoSesion } from 'types/patient';

interface SsePayload { progreso_pct: number; estado: EstadoSesion; mensaje: string; }

interface Props {
  sessionId: string;
  onComplete: () => void;
  onError: (msg: string) => void;
}

export default function UploadProgress({ sessionId, onComplete, onError }: Props) {
  const uiText = useUiText();
  const [progress, setProgress] = useState(0);
  const [mensaje, setMensaje] = useState('Iniciando carga…');
  const [estado, setEstado] = useState<EstadoSesion>('activa');
  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    const es = new EventSource(`/api/tricomponent/api/v1/carga/upload/progreso/${sessionId}`);
    esRef.current = es;

    es.onmessage = (e) => {
      try {
        const data: SsePayload = JSON.parse(e.data);
        setProgress(data.progreso_pct);
        setMensaje(data.mensaje);
        setEstado(data.estado);
        if (data.estado === 'completada') { es.close(); onComplete(); }
        else if (data.estado === 'error') { es.close(); onError(data.mensaje); }
      } catch {}
    };
    es.onerror = () => { es.close(); onError('Conexión SSE perdida'); };

    return () => es.close();
  }, [sessionId]);

  const isDone  = estado === 'completada';
  const isError = estado === 'error';

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between text-sm">
        <span className="text-gray-600 dark:text-gray-300">{uiText(mensaje)}</span>
        <span className={`font-bold ${isDone ? 'text-green-600' : isError ? 'text-red-500' : 'text-brand-600'}`}>
          {Math.round(progress)}%
        </span>
      </div>

      <div className="h-3 w-full overflow-hidden rounded-full bg-gray-100 dark:bg-navy-700">
        <div
          className={`h-3 rounded-full transition-all duration-500 ${isDone ? 'bg-green-500' : isError ? 'bg-red-400' : 'bg-brand-500'}`}
          style={{ width: `${progress}%` }}
        />
      </div>

      {isDone && (
        <div className="flex items-center gap-2 text-sm text-green-600">
          <MdCheckCircle className="h-4 w-4" /> {uiText("Carga completada")}
        </div>
      )}
      {isError && (
        <div className="flex items-center gap-2 text-sm text-red-500">
          <MdError className="h-4 w-4" /> {uiText(mensaje)}
        </div>
      )}
    </div>
  );
}
