'use client';

import { useUiText } from 'components/Language';
/**
 * Selector de escenario del banco de pruebas.
 *
 * POR QUÉ SE SEPARAN LAS DOS FAMILIAS
 * -----------------------------------
 * Un banco que sólo genera casos fáciles **confirma**, no prueba. Los
 * escenarios patológicos —los que el modelo debe MARCAR— son la mitad que da
 * valor, así que se muestran igual de visibles que los sanos y no escondidos
 * detrás de un «avanzado».
 *
 * LA SEMILLA SIEMPRE A LA VISTA
 * -----------------------------
 * Sin ella, un caso interesante se pierde en cuanto se vuelve a pulsar el dado.
 * Por eso se enseña y se puede copiar.
 */

import { useMemo } from 'react';
import { MdCasino, MdContentCopy } from 'react-icons/md';

import type {
  EscenarioInfo,
  FamiliaEscenario,
} from 'types/banco.types';

interface Props {
  escenarios: EscenarioInfo[];
  seleccionado: string | null;
  onSeleccionar: (clave: string) => void;
  params: Record<string, number>;
  onParams: (p: Record<string, number>) => void;
  semilla: number | null;
  onSemilla: (s: number | null) => void;
  onAleatorio: (familia?: FamiliaEscenario) => void;
  cargando?: boolean;
}

const ESTILO_FAMILIA: Record<FamiliaEscenario, { etiqueta: string; clase: string }> = {
  sano: {
    etiqueta: 'debe acertar',
    clase: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/20 dark:text-emerald-300',
  },
  patologico: {
    etiqueta: 'debe marcarlo',
    clase: 'bg-amber-100 text-amber-800 dark:bg-amber-500/20 dark:text-amber-300',
  },
};

export default function EscenarioPanel({
  escenarios, seleccionado, onSeleccionar, params, onParams,
  semilla, onSemilla, onAleatorio, cargando = false,
}: Props) {
  const uiText = useUiText();
  const actual = useMemo(
    () => escenarios.find((e) => e.clave === seleccionado) ?? null,
    [escenarios, seleccionado],
  );

  const porFamilia = useMemo(() => ({
    sano: escenarios.filter((e) => e.familia === 'sano'),
    patologico: escenarios.filter((e) => e.familia === 'patologico'),
  }), [escenarios]);

  return (
    <div className="rounded-2xl border border-gray-200 p-4 dark:border-navy-600">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="text-xs font-bold uppercase tracking-wide text-brand-600 dark:text-brand-400">
          {uiText("Escenario")}
        </span>
        <div className="ml-auto flex gap-1.5">
          <button
            onClick={() => onAleatorio()}
            disabled={cargando}
            className="flex items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-1.5 text-xs
                       font-semibold text-white disabled:opacity-40"
          >
            <MdCasino className="h-4 w-4" /> {uiText("Aleatorio")}
          </button>
          <button
            onClick={() => onAleatorio('patologico')}
            disabled={cargando}
            className="rounded-lg border border-amber-300 px-2.5 py-1.5 text-xs font-semibold
                       text-amber-700 disabled:opacity-40 dark:border-amber-500/40 dark:text-amber-300"
            title={uiText("Sortea sólo entre los casos que el modelo debe marcar")}
          >
            {uiText("Sólo patológicos")}
          </button>
        </div>
      </div>

      {(['sano', 'patologico'] as FamiliaEscenario[]).map((fam) => (
        <div key={fam} className="mb-3">
          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-gray-400">
            {fam === 'sano' ? uiText("Sanos · el modelo debe acertar")
                            : uiText("Patológicos · el modelo debe marcarlo")}
          </p>
          <div className="flex flex-wrap gap-1.5">
            {porFamilia[fam].map((e) => {
              const activo = e.clave === seleccionado;
              return (
                <button
                  key={e.clave}
                  onClick={() => onSeleccionar(e.clave)}
                  title={uiText(e.descripcion)}
                  className={[
                    'rounded-lg border px-2.5 py-1 text-xs transition-colors',
                    activo
                      ? 'border-brand-500 bg-brand-50 font-semibold text-brand-700 dark:bg-brand-900/25 dark:text-brand-300'
                      : 'border-gray-200 text-gray-600 hover:border-brand-300 dark:border-navy-600 dark:text-gray-300',
                  ].join(' ')}
                >
                  {uiText(e.titulo)}
                </button>
              );
            })}
          </div>
        </div>
      ))}

      {actual && (
        <div className="mt-3 rounded-xl bg-gray-50 p-3 dark:bg-navy-800">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-gray-700 dark:text-gray-200">
              {uiText(actual.titulo)}
            </span>
            <span className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ${ESTILO_FAMILIA[actual.familia].clase}`}>
              {ESTILO_FAMILIA[actual.familia].etiqueta}
            </span>
          </div>
          <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">{uiText(actual.descripcion)}</p>
          <p className="mt-1.5 text-xs text-gray-600 dark:text-gray-300">
            <b>{uiText("Qué debe pasar:")}</b> {actual.espera}
          </p>

          {/*
            Dos escenarios no se juzgan por el ajuste tricomponente, y decirlo
            evita leer como fallo lo que es comportamiento correcto.
          */}
          {actual.se_juzga_en && (
            <p className="mt-1.5 rounded-md bg-blue-50 px-2 py-1 text-[11px] text-blue-700
                          dark:bg-blue-500/10 dark:text-blue-300">
              {actual.se_juzga_en === 'aicc'
                ? uiText("Se juzga por el AICc, no por si el tricomponente sale limpio: no hay tres pools que separar, así que las amplitudes sobrantes caen a cero y eso es correcto.")
                : uiText("Se juzga en la VALIDACIÓN, no en el ajuste: el modelo no puede detectar un TE fuera de sitio, y por eso hace falta validar antes.")}
            </p>
          )}

          {actual.parametros.length > 0 && (
            <div className="mt-3 flex flex-col gap-2">
              {actual.parametros.map((p) => {
                const valor = params[p.nombre] ?? p.valor_defecto;
                const tieneRango = p.minimo != null && p.maximo != null;
                return (
                  <div key={p.nombre} className="flex items-center gap-3">
                    <label className="w-40 shrink-0 font-mono text-[11px] text-gray-500 dark:text-gray-400">
                      {p.nombre}
                    </label>
                    {tieneRango && (
                      <input
                        type="range"
                        min={p.minimo!} max={p.maximo!}
                        step={p.entero ? 1 : (p.maximo! - p.minimo!) / 100}
                        value={valor}
                        onChange={(ev) =>
                          onParams({ ...params, [p.nombre]: parseFloat(ev.target.value) })}
                        className="flex-1 accent-brand-500"
                      />
                    )}
                    <input
                      type="number"
                      value={valor}
                      step={p.entero ? 1 : 'any'}
                      onChange={(ev) => {
                        const v = parseFloat(ev.target.value);
                        if (!isNaN(v)) onParams({ ...params, [p.nombre]: v });
                      }}
                      className="w-24 rounded-lg border border-gray-200 px-2 py-1 text-right
                                 font-mono text-xs dark:border-navy-600 dark:bg-navy-800 dark:text-white"
                    />
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* La semilla: sin ella un hallazgo no se puede reproducir. */}
      <div className="mt-3 flex items-center gap-2">
        <label className="text-xs text-gray-500 dark:text-gray-400">{uiText("Semilla")}</label>
        <input
          type="number"
          value={semilla ?? ''}
          placeholder={uiText("(al azar)")}
          onChange={(ev) => {
            const v = parseInt(ev.target.value, 10);
            onSemilla(isNaN(v) ? null : v);
          }}
          className="w-36 rounded-lg border border-gray-200 px-2 py-1 font-mono text-xs
                     dark:border-navy-600 dark:bg-navy-800 dark:text-white"
        />
        {semilla != null && (
          <button
            onClick={() => navigator.clipboard?.writeText(String(semilla))}
            className="flex items-center gap-1 rounded-lg border border-gray-200 px-2 py-1
                       text-[11px] text-gray-500 dark:border-navy-600"
            title={uiText("Copiar la semilla para poder reproducir este caso")}
          >
            <MdContentCopy className="h-3.5 w-3.5" /> {uiText("copiar")}
          </button>
        )}
        <span className="text-[11px] text-gray-400">
          {uiText("misma semilla → mismos datos, bit a bit")}
        </span>
      </div>
    </div>
  );
}
