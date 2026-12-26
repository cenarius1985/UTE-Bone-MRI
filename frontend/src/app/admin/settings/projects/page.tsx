'use client';
import { useState } from 'react';
import Parse from 'utils/parseClient';
import { useLabels } from 'components/Language';

export default function Projects() {
  const tr = useLabels();
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  async function choose() {
    setBusy(true);
    try {
      const result = await Parse.Cloud.run('openProjectStorage');
      setMessage(result.available
        ? 'Confirma el cambio en Windows. Sigue el progreso en la consola y vuelve a abrir el panel cuando termine.'
        : 'Abre el lanzador instalado en Windows con --settings. En instalaciones manuales configura los volúmenes de Compose.');
    } catch {
      setMessage('No se pudo abrir el selector. Comprueba tu acceso de administrador.');
    } finally { setBusy(false); }
  }
  return <section className="mt-6 max-w-2xl space-y-4 rounded-2xl bg-white p-6 text-navy-800 shadow-sm dark:bg-navy-800 dark:text-white">
    <h1 className="text-xl font-bold">{tr('Carpeta de proyectos')}</h1>
    <p>{tr('Termina todos los análisis antes de continuar. Elige una carpeta NTFS vacía en el equipo Windows del servidor.')}</p>
    <p>{tr('El servidor se detendrá durante la copia. El origen se conservará y se verificarán los archivos antes del cambio.')}</p>
    <button onClick={choose} disabled={busy} className="rounded-xl bg-brand-500 px-5 py-3 font-semibold text-white disabled:opacity-50">
      {tr('Cambiar carpeta')}
    </button>
    <p role="status">{tr(message)}</p>
  </section>;
}
