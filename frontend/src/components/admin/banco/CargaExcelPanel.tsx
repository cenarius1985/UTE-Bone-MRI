'use client';

import { useUiText } from 'components/Language';
/**
 * Carga de datos propios desde Excel.
 *
 * POR QUÉ LOS ERRORES VAN POR FILA Y COLUMNA
 * ------------------------------------------
 * «Fichero inválido» obliga a adivinar. Quien trae 12 ecos medidos necesita
 * saber que **la fila 7 de "Promedio" está vacía**, no que algo falló. Un error
 * que no se puede localizar es casi tan inútil como ninguno.
 *
 * LO QUE NO SE HACE, A PROPÓSITO
 * ------------------------------
 * No se recorta ni se rellena nada para «salvar» el fichero. Rellenar un hueco
 * por interpolación produciría un ajuste sobre datos que el usuario nunca midió
 * y que además parecerían suyos. Si una columna opcional viene a medias se
 * descarta entera y se dice — usarla incompleta desalinearía los ecos sin que se
 * notara.
 *
 * SIN VERDAD NO HAY VEREDICTO, Y ESO SE AVISA ANTES
 * -------------------------------------------------
 * Con datos propios no hay verdad conocida contra la que comparar, así que no
 * habrá ni tabla de errores ni veredicto. Sí habrá ajuste, topes y fiabilidad,
 * que es lo que dice si el resultado sirve. Decirlo *antes* de subir el fichero
 * evita que la ausencia se lea como un fallo de la página.
 */

import { useCallback, useRef, useState } from 'react';
import {
  MdDownload, MdInfoOutline, MdUploadFile, MdWarningAmber,
} from 'react-icons/md';

import { AVISO_COLUMNAS, BancoExcel, COLUMNAS } from 'services/bancoExcel.service';
import type { LecturaExcel, ProblemaCelda } from 'services/bancoExcel.service';
import type { SerieT2 } from 'types/banco.types';

interface Props {
  onSerie: (serie: SerieT2, nombreFichero: string) => void;
  cargando?: boolean;
}

function TablaProblemas({ problemas, gravedad }: {
  problemas: ProblemaCelda[]; gravedad: 'error' | 'aviso';
}) {
  const uiText = useUiText();
  const filas = problemas.filter((p) => p.gravedad === gravedad);
  if (filas.length === 0) return null;

  const esError = gravedad === 'error';
  const marco = esError
    ? 'border-red-300 bg-red-50 dark:border-red-500/40 dark:bg-red-500/10'
    : 'border-amber-300 bg-amber-50 dark:border-amber-500/40 dark:bg-amber-500/10';
  const texto = esError
    ? 'text-red-800 dark:text-red-300'
    : 'text-amber-800 dark:text-amber-300';

  return (
    <div className={`mt-3 rounded-xl border p-3 ${marco}`}>
      <p className={`text-xs font-bold uppercase tracking-wide ${texto}`}>
        {esError
          ? uiText("{{0}} error{{1}} · impiden ajustar", filas.length, filas.length > 1 ? 'es' : '')
          : uiText("{{0}} aviso{{1}} · se puede ajustar igual", filas.length, filas.length > 1 ? 's' : '')}
      </p>
      <div className="mt-1.5 max-h-56 overflow-y-auto">
        <table className="w-full">
          <thead>
            <tr className={`text-[10px] uppercase tracking-wide ${texto} opacity-70`}>
              <th className="py-1 pr-2 text-left font-semibold">{uiText("Fila")}</th>
              <th className="py-1 pr-2 text-left font-semibold">{uiText("Columna")}</th>
              <th className="py-1 pr-2 text-left font-semibold">{uiText("Valor")}</th>
              <th className="py-1 text-left font-semibold">{uiText("Qué pasa")}</th>
            </tr>
          </thead>
          <tbody>
            {filas.map((p, i) => (
              <tr key={`${p.fila}-${p.columna}-${i}`}
                  className={`align-top text-[11px] ${texto}`}>
                <td className="py-0.5 pr-2 font-mono font-semibold">
                  {p.fila ?? '—'}
                </td>
                <td className="py-0.5 pr-2 font-mono">{p.columna ?? '—'}</td>
                <td className="py-0.5 pr-2 font-mono opacity-70">
                  {p.valor === '' ? uiText("(vacío)") : p.valor}
                </td>
                <td className="py-0.5 leading-snug">{uiText(p.motivo)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function CargaExcelPanel({ onSerie, cargando = false }: Props) {
  const uiText = useUiText();
  const [lectura, setLectura] = useState<LecturaExcel | null>(null);
  const [fichero, setFichero] = useState<string>('');
  const [fallo, setFallo] = useState<string | null>(null);
  const [bajando, setBajando] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const descargar = useCallback(async () => {
    setBajando(true); setFallo(null);
    try {
      await BancoExcel.descargarPlantilla();
    } catch (e: any) {
      setFallo(`No se pudo generar la plantilla: ${e.message}`);
    } finally {
      setBajando(false);
    }
  }, []);

  const elegir = useCallback(async (file: File) => {
    setFallo(null); setFichero(file.name);
    try {
      const res = await BancoExcel.leerExcel(file);
      setLectura(res);
      if (res.serie) onSerie(res.serie, file.name);
    } catch (e: any) {
      setLectura(null);
      setFallo(`No se pudo leer el fichero: ${e.message}`);
    }
  }, [onSerie]);

  const hayErrores = !!lectura?.problemas.some((p) => p.gravedad === 'error');

  return (
    <div className="rounded-2xl border border-gray-200 p-4 dark:border-navy-600">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="text-xs font-bold uppercase tracking-wide text-brand-600 dark:text-brand-400">
          {uiText("Tus propios datos")}
        </span>
        <button
          onClick={descargar}
          disabled={bajando}
          className="ml-auto flex items-center gap-1.5 rounded-lg border border-brand-500
                     px-3 py-1.5 text-xs font-semibold text-brand-600 disabled:opacity-40
                     dark:text-brand-400"
        >
          <MdDownload className="h-4 w-4" />
          {bajando ? uiText("Generando…") : uiText("Descargar plantilla")}
        </button>
      </div>

      <p className="text-xs leading-snug text-gray-500 dark:text-gray-400">
        {uiText("Una fila por eco. La plantilla trae los TE del protocolo ya puestos, una hoja de instrucciones y un")} <b>{uiText("ejemplo real")}</b> {uiText("generado por el propio simulador — no números escritos a mano, para que no pueda desviarse de la física del modelo.")}
      </p>

      {/* Se dice ANTES de subir nada, no después de que la tabla no aparezca. */}
      <p className="mt-2 flex items-start gap-1.5 rounded-lg bg-blue-50 px-2.5 py-1.5
                    text-[11px] leading-snug text-blue-800
                    dark:bg-blue-500/10 dark:text-blue-300">
        <MdInfoOutline className="mt-0.5 h-3.5 w-3.5 shrink-0" />
        <span>
          {uiText("Con tus datos")} <b>{uiText("no hay verdad conocida")}</b>{uiText(", así que no habrá veredicto ni tabla de errores: no existe contra qué compararlos. Sí verás el ajuste, los")} <b>{uiText("topes")}</b> {uiText("y la")} <b>{uiText("fiabilidad")}</b>{uiText(", que es lo que dice si el resultado sirve.")}
        </span>
      </p>

      <div className="mt-3">
        <input
          ref={inputRef}
          type="file"
          accept=".xlsx,.xls,.csv"
          className="hidden"
          onChange={(ev) => {
            const f = ev.target.files?.[0];
            if (f) elegir(f);
            ev.target.value = '';        // permite resubir el mismo fichero
          }}
        />
        <button
          onClick={() => inputRef.current?.click()}
          disabled={cargando}
          className="flex w-full items-center justify-center gap-2 rounded-xl border-2
                     border-dashed border-gray-300 px-4 py-5 text-sm font-semibold
                     text-gray-500 hover:border-brand-400 hover:text-brand-600
                     disabled:opacity-40 dark:border-navy-600 dark:text-gray-400"
        >
          <MdUploadFile className="h-5 w-5" />
          {fichero || 'Elegir un .xlsx'}
        </button>
      </div>

      {fallo && (
        <div className="mt-3 rounded-xl border border-red-300 bg-red-50 p-3 text-sm
                        text-red-700 dark:border-red-500/40 dark:bg-red-500/10 dark:text-red-300">
          {fallo}
        </div>
      )}

      {lectura && (
        <>
          <p className="mt-3 text-xs text-gray-600 dark:text-gray-300">
            {uiText("Hoja")} <b className="font-mono">{lectura.hoja}</b> ·{' '}
            <b>{lectura.n_filas}</b> {uiText("fila")}{lectura.n_filas === 1 ? '' : 's'} {uiText("leída")}
            {lectura.n_filas === 1 ? '' : 's'}
            {lectura.serie
              ? hayErrores
                ? uiText(" · hay filas descartadas, revisa los errores")
                : uiText(" · lista para ajustar")
              : uiText(" · no se pudo construir la serie")}
          </p>

          <TablaProblemas problemas={lectura.problemas} gravedad="error" />
          <TablaProblemas problemas={lectura.problemas} gravedad="aviso" />
        </>
      )}

      {/*
        El aviso que más cara ha costado: confundir estas dos columnas produce un
        ajuste plausible y equivocado, que es el peor resultado posible. Pasó
        durante el desarrollo del propio core y sólo se deshizo con un fantasma.
      */}
      <details className="mt-3">
        <summary className="cursor-pointer text-[11px] font-semibold text-amber-700 dark:text-amber-400">
          <MdWarningAmber className="mr-1 inline h-3.5 w-3.5" />
          {uiText("Las dos columnas que se confunden — léelo antes de rellenar")}
        </summary>
        <p className="mt-1.5 rounded-lg border border-amber-300 bg-amber-50 p-2.5
                      text-[11px] leading-snug text-amber-800
                      dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-300">
          {AVISO_COLUMNAS}
        </p>
      </details>

      <details className="mt-2">
        <summary className="cursor-pointer text-[11px] font-semibold text-gray-500 dark:text-gray-400">
          {uiText("Las columnas del contrato")}
        </summary>
        <div className="mt-1.5 overflow-x-auto">
          <table className="w-full text-[11px]">
            <thead>
              <tr className="text-[10px] uppercase tracking-wide text-gray-400">
                <th className="py-1 pr-2 text-left font-semibold">{uiText("Columna")}</th>
                <th className="py-1 pr-2 text-left font-semibold">{uiText("Unidad")}</th>
                <th className="py-1 pr-2 text-left font-semibold">Oblig.</th>
                <th className="py-1 text-left font-semibold">{uiText("Qué es")}</th>
              </tr>
            </thead>
            <tbody className="text-gray-600 dark:text-gray-300">
              {COLUMNAS.map((c) => (
                <tr key={c.nombre} className="align-top">
                  <td className="py-0.5 pr-2 font-mono">{c.nombre}</td>
                  <td className="py-0.5 pr-2 font-mono opacity-70">{c.unidad}</td>
                  <td className="py-0.5 pr-2">{c.obligatoria ? uiText("sí") : 'no'}</td>
                  <td className="py-0.5 leading-snug">{c.que_es}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
