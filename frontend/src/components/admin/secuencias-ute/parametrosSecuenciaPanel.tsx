'use client';

import { useUiText } from 'components/Language';
/**
 * ParametrosSecuenciaPanel
 * ========================
 * Panel colapsable «Parámetros de secuencia» (Etapa S4 del runbook
 * actualizacion-secuencia.md).
 *
 * Se renderiza del CATÁLOGO que sirve GET /sequence/defaults (defectos +
 * rangos + notas, unidades de display): el backend es el único origen de
 * verdad — añadir o cambiar un parámetro no toca este archivo.
 *
 * Comportamiento:
 *  - Abre con el perfil guardado (o defectos); defaults siempre visibles y
 *    restaurables — patrón de los priors T2* y de la reconstrucción radial.
 *  - Grupo A (diseño físico) visible; B (modelo del escáner), C (pulso RF)
 *    y D (spoiling) colapsados CON ADVERTENCIA: editarlos simula otro
 *    hardware o cambia metodología de pulso.
 */

import { useMemo, useState } from 'react';
import { MdExpandMore, MdRestartAlt, MdTune, MdWarning } from 'react-icons/md';
import type { SeqParamCampo } from 'types/sequence.types';

type Valores = Record<string, number>;

const GRUPOS: { id: SeqParamCampo['grupo']; titulo: string; advertencia?: string }[] = [
  { id: 'A', titulo: 'Diseño físico de la secuencia' },
  {
    id: 'B', titulo: 'Modelo del escáner',
    advertencia: 'Estos valores MODELAN el hardware contra el que PyPulseq diseña y valida. '
      + 'Editarlos simula OTRO escáner — no cambiar el real.',
  },
  { id: 'C', titulo: 'Diseño del pulso RF' },
  { id: 'D', titulo: 'Spoiling' },
];

export default function ParametrosSecuenciaPanel({
  campos,
  valores,
  defectos,
  base,
  onChange,
}: {
  /** Catálogo de GET /sequence/defaults (unidades de display). */
  campos: SeqParamCampo[];
  valores: Valores;
  defectos: Valores;
  /** Base de comparación de "modificado" (el perfil con que arrancó). */
  base: Valores;
  onChange: (v: Valores) => void;
}) {
  const uiText = useUiText();
  const [abierto, setAbierto] = useState(false);
  const [gruposAbiertos, setGruposAbiertos] = useState<Record<string, boolean>>({});

  const porGrupo = useMemo(() => {
    const map: Record<string, SeqParamCampo[]> = {};
    for (const c of campos) (map[c.grupo] ??= []).push(c);
    return map;
  }, [campos]);

  const nModificados = campos.filter(c => valores[c.clave] !== base[c.clave]).length;
  const esCanonico = campos.every(c => valores[c.clave] === defectos[c.clave]);

  const set = (clave: string, v: number) => onChange({ ...valores, [clave]: v });

  const inputCls = (tocado: boolean) => [
    'w-24 rounded-lg border px-2 py-1 text-right text-sm font-mono',
    'dark:bg-navy-800 dark:text-white',
    tocado
      ? 'border-amber-400 bg-amber-50 dark:bg-amber-500/10'
      : 'border-gray-200 dark:border-navy-600',
  ].join(' ');

  return (
    <div className="rounded-2xl border border-gray-200 dark:border-navy-600">
      <button
        onClick={() => setAbierto(a => !a)}
        className="flex w-full items-center gap-2 px-4 py-2.5 text-left"
      >
        <MdTune className="h-4 w-4 text-brand-500" />
        <span className="text-xs font-bold uppercase tracking-wide text-brand-600 dark:text-brand-400">
          {uiText("Parámetros de secuencia")}
        </span>
        {nModificados > 0 && (
          <span className="rounded-md bg-amber-100 px-2 py-0.5 text-[11px] font-semibold
                           text-amber-800 dark:bg-amber-500/20 dark:text-amber-300">
            {nModificados} {uiText("modificado")}{nModificados > 1 ? 's' : ''}
          </span>
        )}
        <span className="ml-auto text-[11px] text-gray-400">
          {uiText("defectos = histórico · se registran en cada .seq")}
        </span>
        <MdExpandMore
          className={`h-5 w-5 text-gray-400 transition-transform ${abierto ? 'rotate-180' : ''}`}
        />
      </button>

      {abierto && (
        <div className="border-t border-gray-100 px-4 py-3 dark:border-navy-700">
          <p className="mb-3 text-xs leading-snug text-gray-500 dark:text-gray-400">
            {uiText("Cambiarlos cambia la secuencia generada, así que quedan")} <b>{uiText("registrados en el metadata.json")}</b> {uiText("de cada .seq — dos secuencias con parámetros distintos nunca se confunden. Los defectos son los valores históricos del pipeline.")}
          </p>

          <div className="flex flex-col gap-4">
            {GRUPOS.map(g => {
              const lista = porGrupo[g.id] ?? [];
              if (lista.length === 0) return null;
              const abiertoGrupo = g.id === 'A' ? true : (gruposAbiertos[g.id] ?? false);
              return (
                <div key={g.id}>
                  {g.id !== 'A' && (
                    <button
                      onClick={() => setGruposAbiertos(s => ({ ...s, [g.id]: !s[g.id] }))}
                      className="mb-2 flex w-full items-center gap-1.5 text-[11px] font-semibold
                                 uppercase tracking-wide text-gray-400 hover:text-gray-600"
                    >
                      <MdExpandMore
                        className={`h-4 w-4 transition-transform ${abiertoGrupo ? 'rotate-180' : ''}`}
                      />
                      {uiText(g.titulo)}
                    </button>
                  )}
                  {abiertoGrupo && (
                    <>
                      {g.advertencia && abiertoGrupo && (
                        <div className="mb-2 flex items-start gap-1.5 rounded-lg bg-amber-50
                                        px-2.5 py-1.5 text-[11px] leading-snug text-amber-700
                                        dark:bg-amber-500/10 dark:text-amber-300">
                          <MdWarning className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                          {g.advertencia}
                        </div>
                      )}
                      <div className="flex flex-col gap-3">
                        {lista.map(c => {
                          const valor = valores[c.clave];
                          const tocado = valor !== base[c.clave];
                          const porDefecto = base[c.clave];
                          const control = c.opciones ? (
                            <select
                              value={String(valor)}
                              onChange={e => set(c.clave, Number(e.target.value))}
                              className={`${inputCls(Boolean(tocado))} text-right`}
                            >
                              {c.opciones.map(o => <option key={o} value={o}>{o}</option>)}
                            </select>
                          ) : (
                            <input
                              type="number"
                              value={Number(valor)}
                              min={c.min}
                              max={c.max}
                              step={c.paso}
                              onChange={e => {
                                const v = parseFloat(e.target.value);
                                if (!isNaN(v)) set(c.clave, v);
                              }}
                              className={inputCls(Boolean(tocado))}
                            />
                          );
                          return (
                            <div key={c.clave}>
                              <div className="flex items-center gap-3">
                                <label className="flex-1 text-xs font-medium text-gray-600 dark:text-gray-300">
                                  {c.etiqueta}
                                </label>
                                {control}
                                <span className="w-10 text-xs text-gray-400">{c.unidad}</span>
                              </div>
                              <p className="mt-0.5 text-[11px] leading-snug text-gray-400">
                                {uiText("Por defecto")} {porDefecto}{c.unidad ? ` ${c.unidad}` : ''}. {c.nota}
                              </p>
                            </div>
                          );
                        })}
                      </div>
                    </>
                  )}
                </div>
              );
            })}
          </div>

          <button
            onClick={() => onChange({ ...defectos })}
            disabled={esCanonico}
            className="mt-3 flex items-center gap-1.5 rounded-lg border border-gray-200 px-3 py-1.5
                       text-xs text-gray-500 disabled:opacity-40 dark:border-navy-600"
          >
            <MdRestartAlt className="h-4 w-4" /> {uiText("Restaurar valores por defecto")}
          </button>
        </div>
      )}
    </div>
  );
}
