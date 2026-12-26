'use client';

import { useUiText } from 'components/Language';
/**
 * ParametrosReconstruccionPanel
 * =============================
 * Panel colapsable «Parámetros de reconstrucción» (Etapa R4 del runbook
 * actualizacion-reconstruccion-radial.md).
 *
 * Se renderiza del CATÁLOGO que sirve GET /params/defaults (defectos +
 * rangos + notas): el backend es el único origen de verdad — añadir o
 * cambiar un parámetro no toca este archivo.
 *
 * Comportamiento:
 *  - Abre con el perfil guardado (o defectos): "siempre los defaults a la
 *    vista, restaurables" — patrón de los priors del tricomponente.
 *  - Grupo A (básico, afectan el resultado) visible; B (avanzado) y C
 *    (metadata DICOM) colapsados aparte.
 *  - Marca "N modificados" comparando contra el perfil base con el que
 *    arrancó, no contra los defectos canónicos.
 */

import { useMemo, useState } from 'react';
import { MdExpandMore, MdRestartAlt, MdTune } from 'react-icons/md';
import type { ParamCampo } from 'types/reconstruction.types';

type Valores = Record<string, number | string>;

const GRUPOS: { id: ParamCampo['grupo']; titulo: string }[] = [
  { id: 'A', titulo: 'Básicos — afectan la reconstrucción' },
  { id: 'B', titulo: 'Avanzados — normalización y evaluación' },
  { id: 'C', titulo: 'Metadata DICOM' },
];

export default function ParametrosReconstruccionPanel({
  campos,
  valores,
  defectos,
  base,
  onChange,
}: {
  /** Catálogo de GET /params/defaults (orden estable, mismo origen que la API). */
  campos: ParamCampo[];
  /** Valores actuales (perfil o ediciones). */
  valores: Valores;
  /** Defectos canónicos — para "Restaurar" y mostrar el default por campo. */
  defectos: Valores;
  /** Base de comparación de "modificado" (el perfil con que arrancó el panel). */
  base: Valores;
  onChange: (v: Valores) => void;
}) {
  const uiText = useUiText();
  const [abierto, setAbierto] = useState(false);
  const [gruposAbiertos, setGruposAbiertos] = useState<Record<string, boolean>>({ B: false, C: false });

  const porGrupo = useMemo(() => {
    const map: Record<string, ParamCampo[]> = {};
    for (const c of campos) (map[c.grupo] ??= []).push(c);
    return map;
  }, [campos]);

  const nModificados = campos.filter(c => valores[c.clave] !== base[c.clave]).length;
  const esCanonico = campos.every(c => valores[c.clave] === defectos[c.clave]);

  const set = (clave: string, v: number | string) => onChange({ ...valores, [clave]: v });

  const inputCls = (tocado: boolean) => [
    'w-28 rounded-lg border px-2 py-1 text-right text-sm font-mono',
    'dark:bg-navy-800 dark:text-white',
    tocado
      ? 'border-amber-400 bg-amber-50 dark:bg-amber-500/10'
      : 'border-gray-200 dark:border-navy-600',
  ].join(' ');

  const renderCampo = (c: ParamCampo) => {
    const valor = valores[c.clave];
    const tocado = valor !== base[c.clave];
    const porDefecto = base[c.clave];

    const control = c.opciones && c.opciones.length && typeof c.opciones[0] === 'string' ? (
      // score_profile: select de strings
      <select
        value={String(valor)}
        onChange={e => set(c.clave, e.target.value)}
        className={`${inputCls(Boolean(tocado))} text-left`}
      >
        {(c.opciones as string[]).map(o => <option key={o} value={o}>{o}</option>)}
      </select>
    ) : c.opciones ? (
      // discretos numéricos (im_size, hann): select
      <select
        value={String(valor)}
        onChange={e => set(c.clave, Number(e.target.value))}
        className={`${inputCls(Boolean(tocado))} text-right`}
      >
        {(c.opciones as number[]).map(o => <option key={o} value={o}>{o}</option>)}
      </select>
    ) : (
      <input
        type="number"
        value={Number(valor)}
        min={c.min ?? undefined}
        max={c.max ?? undefined}
        step={c.log_scale ? 'any' : (c.paso ?? 'any')}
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
          <span className="w-8 text-xs text-gray-400">{c.unidad}</span>
        </div>
        <p className="mt-0.5 text-[11px] leading-snug text-gray-400">
          {uiText("Por defecto")} {String(porDefecto)}{c.unidad ? ` ${c.unidad}` : ''}. {c.nota}
        </p>
      </div>
    );
  };

  return (
    <div className="rounded-2xl border border-gray-200 dark:border-navy-600">
      <button
        onClick={() => setAbierto(a => !a)}
        className="flex w-full items-center gap-2 px-4 py-2.5 text-left"
      >
        <MdTune className="h-4 w-4 text-brand-500" />
        <span className="text-xs font-bold uppercase tracking-wide text-brand-600 dark:text-brand-400">
          {uiText("Parámetros de reconstrucción")}
        </span>
        {nModificados > 0 && (
          <span className="rounded-md bg-amber-100 px-2 py-0.5 text-[11px] font-semibold
                           text-amber-800 dark:bg-amber-500/20 dark:text-amber-300">
            {nModificados} {uiText("modificado")}{nModificados > 1 ? 's' : ''}
          </span>
        )}
        <span className="ml-auto text-[11px] text-gray-400">
          {uiText("defectos = histórico · se guardan con cada reconstrucción")}
        </span>
        <MdExpandMore
          className={`h-5 w-5 text-gray-400 transition-transform ${abierto ? 'rotate-180' : ''}`}
        />
      </button>

      {abierto && (
        <div className="border-t border-gray-100 px-4 py-3 dark:border-navy-700">
          <p className="mb-3 text-xs leading-snug text-gray-500 dark:text-gray-400">
            {uiText("Cambiarlos cambia la reconstrucción, así que quedan")} <b>{uiText("registrados en el metadata.json")}</b> {uiText("de cada salida — dos reconstrucciones con parámetros distintos nunca se confunden. Los defectos son los valores históricos del pipeline.")}
          </p>

          <div className="flex flex-col gap-4">
            {GRUPOS.map(g => {
              const lista = porGrupo[g.id] ?? [];
              if (lista.length === 0) return null;
              const abiertoGrupo = g.id === 'A' ? true : gruposAbiertos[g.id];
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
                    <div className="flex flex-col gap-3">
                      {lista.map(renderCampo)}
                    </div>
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
