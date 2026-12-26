'use client';
import { useUiText } from 'components/Language';
import { useState } from 'react';
import { MdClose, MdCheck } from 'react-icons/md';
import type { DatInfo, ScanResult, TeAsignacion } from 'types/patient';

interface Props {
  scanResult: ScanResult;
  onConfirm: (asignaciones: TeAsignacion[]) => Promise<void>;
  onCancel: () => void;
}

export default function TeInputModal({ scanResult, onConfirm, onCancel }: Props) {
  const uiText = useUiText();
  const faltantes = scanResult.archivos_dat.filter(d => d.te_faltante);
  const [values, setValues] = useState<Record<string, string>>(
    Object.fromEntries(faltantes.map(d => [d.nombre, '']))
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Preview del nombre destino
  function preview(nombre: string, teStr: string): string {
    const te = parseFloat(teStr);
    if (!te || te <= 0) return '—';
    const base = nombre.replace(/(?:_TE[0-9]{5,6})?\.dat$/i, '');
    const token = /(?<![a-z0-9])TE[-_]?\d+(?:\.\d+)?(?:us|ms)?(?=_|$)/gi;
    const label = `TE${Math.round(te)}us`;
    const stem = base.search(token) >= 0 ? base.replace(token, label) : `${base}_${label}`;
    return `${stem}_TE${Math.round(te).toString().padStart(5, '0')}.dat`;
  }

  async function handleConfirm() {
    const asignaciones: TeAsignacion[] = [];
    for (const d of faltantes) {
      const te = parseFloat(values[d.nombre] ?? '');
      if (!te || te <= 0 || te > 500_000) {
        setError(`TE inválido para '${d.nombre}'. Debe ser > 0 y ≤ 500 000 µs.`);
        return;
      }
      asignaciones.push({ nombre_original: d.nombre, te_us: te });
    }
    // Verificar duplicados
    const tes = asignaciones.map(a => Math.round(a.te_us));
    if (new Set(tes).size !== tes.length) {
      setError('Hay TEs duplicados entre los archivos. Cada archivo debe tener un TE único.');
      return;
    }
    setError(null);
    setLoading(true);
    try { await onConfirm(asignaciones); }
    catch (e: any) { setError(e.message); }
    finally { setLoading(false); }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="w-full max-w-lg rounded-2xl bg-white shadow-2xl dark:bg-navy-800">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-gray-100 p-4 dark:border-navy-700">
          <h2 className="text-sm font-bold text-gray-700 dark:text-white">{uiText("Asignar tiempo de eco (µs)")}</h2>
          <button onClick={onCancel} className="rounded-lg p-1 hover:bg-gray-100 dark:hover:bg-navy-700">
            <MdClose className="h-4 w-4" />
          </button>
        </div>

        <div className="p-4 space-y-3">
          <p className="text-xs text-gray-500 dark:text-gray-400">
            {uiText("Confirme el TE efectivo de cada archivo. En UTE2DCS, revise si 20 y 50 corresponden a 30 y 60 µs. Ingrese el valor en")} <strong>{uiText("microsegundos")}</strong> {uiText("(ej: 10000 = 10 ms).")}
          </p>

          {faltantes.map(d => (
            <div key={d.nombre} className="rounded-xl border border-gray-100 p-3 dark:border-navy-700 space-y-1">
              <p className="font-mono text-xs font-semibold text-gray-700 dark:text-gray-200">{d.nombre}</p>
              <div className="flex items-center gap-2">
                <input
                  type="number" min={1} max={500000} step={1}
                  className="flex-1 rounded-lg border border-gray-200 px-3 py-1.5 text-sm dark:border-navy-600 dark:bg-navy-700 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-400"
                  placeholder={uiText("ej: 10000")}
                  value={values[d.nombre]}
                  onChange={e => setValues(v => ({ ...v, [d.nombre]: e.target.value }))}
                />
                <span className="text-xs text-gray-400">µs</span>
              </div>
              <p className="text-xs text-gray-400">
                {uiText("Nombre destino:")} <span className="font-mono text-brand-500">{preview(d.nombre, values[d.nombre])}</span>
              </p>
            </div>
          ))}

          {error && <p className="rounded-lg bg-red-50 p-2 text-xs text-red-600 dark:bg-red-900/20">{uiText(error)}</p>}
        </div>

        <div className="flex justify-end gap-2 border-t border-gray-100 p-4 dark:border-navy-700">
          <button onClick={onCancel} className="rounded-xl px-4 py-2 text-sm text-gray-500 hover:bg-gray-100 dark:hover:bg-navy-700">
            {uiText("Cancelar")}
          </button>
          <button onClick={handleConfirm} disabled={loading}
            className="flex items-center gap-2 rounded-xl bg-brand-500 px-5 py-2 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-50">
            <MdCheck className="h-4 w-4" />
            {loading ? uiText("Aplicando…") : uiText("Confirmar TEs")}
          </button>
        </div>
      </div>
    </div>
  );
}
