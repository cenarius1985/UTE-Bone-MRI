'use client';

import { useUiText } from 'components/Language';
/**
 * Guardar un caso del banco, y ver los guardados.
 *
 * DÓNDE VA, Y POR QUÉ IMPORTA TANTO
 * ---------------------------------
 * A `AnalisisSintetico`, **nunca** a `AnalisisT2Star`. En esa segunda colección
 * viven análisis de pacientes reales, y un fantasma guardado ahí sin marcar es
 * un dato inventado **indistinguible de una medida**. A diferencia de casi
 * cualquier otro fallo, ése no se puede deshacer: una vez mezclado, nadie sabe
 * cuál era.
 *
 * El aislamiento es **estructural** —son colecciones distintas— y no un filtro.
 * Un filtro se puede quitar, se puede olvidar en el próximo endpoint y falla en
 * documentos que no tengan el campo. Una colección aparte no se olvida.
 *
 * Se dice en pantalla a propósito: quien guarda debe saber dónde acaba esto, y
 * que no va a aparecer en el historial clínico.
 */

import { useCallback, useEffect, useState } from 'react';
import { MdDelete, MdSave, MdShield } from 'react-icons/md';

import { BancoService } from 'services/banco.service';
import type {
  EjecutarResponse, SimularResponse, SinteticoItem,
} from 'types/banco.types';

interface Props {
  analysisId: string;
  salida: EjecutarResponse;
  simulacion: SimularResponse | null;
}

const COLOR_VEREDICTO: Record<string, string> = {
  pasa: 'text-emerald-700 dark:text-emerald-300',
  degrada_avisando: 'text-amber-700 dark:text-amber-300',
  falla: 'text-red-700 dark:text-red-300',
  sin_criterio: 'text-gray-400',
};

export default function GuardarCasoPanel({ analysisId, salida, simulacion }: Props) {
  const uiText = useUiText();
  const [nota, setNota] = useState('');
  const [guardando, setGuardando] = useState(false);
  const [aviso, setAviso] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [guardados, setGuardados] = useState<SinteticoItem[]>([]);

  const recargar = useCallback(async () => {
    try {
      const r = await BancoService.listarGuardados(20);
      setGuardados(r.items);
    } catch {
      // Que falle el listado no debe romper la página: es informativo.
    }
  }, []);

  useEffect(() => { recargar(); }, [recargar]);

  const guardar = useCallback(async () => {
    setGuardando(true); setError(null); setAviso(null);
    try {
      const r = await BancoService.guardarCaso({
        analysis_id: analysisId,
        escenario: simulacion?.escenario ?? null,
        familia: simulacion?.familia ?? null,
        semilla: simulacion?.semilla ?? null,
        verdad: simulacion?.verdad ?? {},
        serie: simulacion?.serie ?? null,
        resultados: salida.results as unknown as Record<string, unknown>,
        comparacion: salida.comparacion as unknown as Record<string, unknown>[],
        evaluacion: salida.evaluacion as unknown as Record<string, unknown>,
        indicadores: salida.indicadores as unknown as Record<string, unknown>,
        priors_usados: salida.priors_usados,
        nota: nota.trim() || null,
      });
      setAviso(
        r.persistido
          ? `Guardado en ${r.coleccion} como ${r.paciente_id}.`
          : r.message,
      );
      setNota('');
      await recargar();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setGuardando(false);
    }
  }, [analysisId, salida, simulacion, nota, recargar]);

  const borrar = useCallback(async (id: string) => {
    try {
      await BancoService.borrarGuardado(id);
      await recargar();
    } catch (e: any) {
      setError(e.message);
    }
  }, [recargar]);

  return (
    <div>
      <div className="flex items-start gap-2.5">
        <MdShield className="mt-0.5 h-6 w-6 shrink-0 text-brand-500" />
        <div>
          <h3 className="text-sm font-bold text-gray-800 dark:text-white">
            {uiText("Guardar este caso")}
          </h3>
          <p className="mt-0.5 text-xs leading-snug text-gray-500 dark:text-gray-400">
            {uiText("Va a la colección")} <b className="font-mono">AnalisisSintetico</b>{uiText(", marcado como sintético y con su verdad conocida al lado.")}{' '}
            <b>{uiText("No aparece en el historial clínico")}</b> {uiText("— son colecciones distintas, no un filtro que se pueda quitar.")}
          </p>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <input
          type="text"
          value={nota}
          onChange={(e) => setNota(e.target.value)}
          placeholder={uiText("Nota (opcional): por qué guardas este caso")}
          className="min-w-[220px] flex-1 rounded-lg border border-gray-200 px-3 py-2
                     text-xs dark:border-navy-600 dark:bg-navy-800 dark:text-white"
        />
        <button
          onClick={guardar}
          disabled={guardando}
          className="flex items-center gap-1.5 rounded-xl bg-brand-500 px-4 py-2
                     text-xs font-semibold text-white disabled:opacity-40"
        >
          <MdSave className="h-4 w-4" />
          {guardando ? uiText("Guardando…") : uiText("Guardar")}
        </button>
      </div>

      {aviso && (
        <p className="mt-2 rounded-lg bg-emerald-50 px-2.5 py-1.5 text-[11px]
                      text-emerald-800 dark:bg-emerald-500/10 dark:text-emerald-300">
          {aviso}
        </p>
      )}
      {error && (
        <p className="mt-2 rounded-lg bg-red-50 px-2.5 py-1.5 text-[11px]
                      text-red-700 dark:bg-red-500/10 dark:text-red-300">
          {uiText(error)}
        </p>
      )}

      {guardados.length > 0 && (
        <div className="mt-4">
          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-gray-400">
            {uiText("Casos guardados (")}{guardados.length})
          </p>
          <div className="max-h-56 overflow-y-auto rounded-xl border border-gray-200
                          dark:border-navy-700">
            <table className="w-full">
              <tbody className="divide-y divide-gray-100 dark:divide-navy-700">
                {guardados.map((g) => (
                  <tr key={g.object_id} className="text-[11px]">
                    <td className="px-2.5 py-1.5 font-mono text-gray-600 dark:text-gray-300">
                      {g.escenario ?? '—'}
                      {g.semilla != null && (
                        <span className="text-gray-400"> · {g.semilla}</span>
                      )}
                    </td>
                    <td className={`px-2.5 py-1.5 font-semibold ${
                      COLOR_VEREDICTO[g.veredicto ?? 'sin_criterio']}`}>
                      {g.veredicto ?? '—'}
                    </td>
                    <td className="px-2.5 py-1.5 text-gray-500 dark:text-gray-400">
                      {g.nota ?? ''}
                    </td>
                    <td className="px-2.5 py-1.5 text-right">
                      <button
                        onClick={() => borrar(g.object_id)}
                        className="text-gray-400 hover:text-red-600"
                        title={uiText("Borrar este caso guardado")}
                      >
                        <MdDelete className="h-4 w-4" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
