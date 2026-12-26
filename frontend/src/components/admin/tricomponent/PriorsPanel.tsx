'use client';

import { useUiText } from 'components/Language';
/**
 * Bloque «Priors del modelo» — los supuestos que deciden el resultado, a la vista.
 *
 * POR QUÉ EXISTE
 * --------------
 * Estos números decidían el resultado desde la línea 561 de una función de 300
 * líneas. Tres motivos para sacarlos:
 *
 *  1. **Reproducibilidad.** El prior de médula cambiaba entre sujetos sin dejar
 *     rastro, y no había forma de saber con qué se ajustó un análisis viejo.
 *  2. **Es un supuesto, no una medida.** Un supuesto que manda sobre el
 *     resultado tiene que estar donde se vea.
 *  3. **Permite explorar.** Ver cómo se mueven T2_bw y T2_pw al cambiar el
 *     ancla es la forma directa de saber cuánto depende el resultado de ella.
 *     Medido sobre sujetos reales: alrededor de un 10 %.
 *
 * QUÉ ENTRA AQUÍ Y QUÉ NO
 * -----------------------
 * Se expone un campo si **cambiarlo cambia el resultado**. Ese es el criterio
 * entero. Un control que no hace nada, puesto entre otros que sí lo hacen,
 * erosiona la confianza en todos.
 *
 * Desde 2026-08-15 (Etapa P1/P3 del runbook) el panel trae TODOS los priors
 * del modelo: los 3 históricos más los 7 que vivían hardcodeados en los
 * bounds del ajuste. Cada campo lleva un texto de QUÉ HACE editarlo — un
 * prior que no se entiende no se puede decidir con criterio.
 */

import { useState } from 'react';
import { MdExpandMore, MdRestartAlt } from 'react-icons/md';

import type { OrigenT2BM } from 'types/tricomponent.types';

export type ModoBandasT2 = 'contiguas' | 'libre';

import { EngineControls } from './UnifiedPanel';

export interface PriorsValores {
  engine?: import('types/t2Engine').Engine;
  t2_bm_fijo_us: number;
  t2_bw_pw_split_us: number;
  delta_f_hz: number;
  // ── Extendidos (ex-bounds hardcodeados) ──
  t2_bw_suelo_us: number;
  t2_pw_techo_factor: number;
  sigma_prior_bm_relativa: number;
  ventana_prior_relativa: number;
  t2_bm_rango_fisiologico_us: [number, number];
  t2_mono_factor_techo: number;
  t2_mono_factor_suelo: number;
  t2_mono_techo_absoluto_us: number;
  // ── P6: tope explícito del pool largo + rango de edición de la frontera ──
  t2_pw_techo_us: number;
  t2_bw_pw_split_rango_edicion_us: [number, number];
  // ── P7: modo de bandas libres + rango único ──
  modo_bandas_t2: ModoBandasT2;
  t2_libre_suelo_us: number;
  t2_libre_techo_us: number;
  // ── Congelar el ancla medido por el bi-comp de la ROI (sólo roi_medula) ──
  congelar_ancla_medida: boolean;
}

export const PRIORS_DEFECTO: PriorsValores = {
  t2_bm_fijo_us: 50_000,
  t2_bw_pw_split_us: 1_500,
  delta_f_hz: 82,
  t2_bw_suelo_us: 20,
  t2_pw_techo_factor: 2,
  sigma_prior_bm_relativa: 0,
  ventana_prior_relativa: 0.5,
  t2_bm_rango_fisiologico_us: [30_000, 120_000],
  t2_mono_factor_techo: 8,
  t2_mono_factor_suelo: 0.5,
  t2_mono_techo_absoluto_us: 300_000,
  t2_pw_techo_us: 0,
  t2_bw_pw_split_rango_edicion_us: [300, 5_000],
  modo_bandas_t2: 'libre',
  t2_libre_suelo_us: 0,
  t2_libre_techo_us: 200_000,
  congelar_ancla_medida: false,
};

interface CampoDef {
  clave: keyof PriorsValores;
  etiqueta: string;
  unidad: string;
  /** Factor entre lo que se teclea y lo que viaja a la API. */
  factor: number;
  min: number;
  max: number;
  paso: number;
  /** QUÉ HACE editar este valor — texto accionable, no una definición suelta. */
  nota: string;
}

const CAMPOS: CampoDef[] = [
  {
    clave: 't2_bm_fijo_us',
    etiqueta: 'T2* de médula (ancla)',
    unidad: 'ms', factor: 1000, min: 10, max: 150, paso: 1,
    nota: 'Editarlo: congela el componente de médula en este T2* (5 parámetros libres en vez de 6). ' +
      'Subirlo/bajarlo cambia cuánta señal tardía se atribuye a grasa — medido, mueve T2* corto ~10 %.',
  },
  {
    clave: 't2_bw_pw_split_us',
    etiqueta: 'Frontera agua ligada / poro',
    unidad: 'ms', factor: 1000, min: 0.3, max: 5, paso: 0.1,
    nota: 'Editarlo: es a la vez el TECHO del pool ultracorto y el SUELO del pool largo. ' +
      'El prior más influyente del modelo: si el T2* corto real queda por encima, el ajuste lo clava aquí ' +
      '(lo verás marcado «en el máximo»). Abrirlo deja explorar componentes más lentos como cortos. ' +
      'Hasta dónde puedes moverlo lo decide su rango de edición (más abajo).',
  },
  {
    clave: 'delta_f_hz',
    etiqueta: 'Desplazamiento agua-grasa',
    unidad: 'Hz', factor: 1, min: 60, max: 110, paso: 0.5,
    nota: 'Editarlo: cambia la velocidad de oscilación del término de médula (agua vs grasa). ' +
      'NO es un parámetro de ajuste: sale de la física a 0,55 T (3,5 ppm × 23,4 MHz). ' +
      'Moverlo sólo si el campo real del escáner difiere del nominal.',
  },
  {
    clave: 't2_bw_suelo_us',
    etiqueta: 'Suelo del pool ultracorto',
    unidad: 'µs', factor: 1, min: 5, max: 500, paso: 1,
    nota: 'Editarlo: límite INFERIOR permitido para el agua ligada. Por debajo de este valor el componente ' +
      'decae antes del primer eco y no es medible. Bajarlo permite ajustar componentes más rápidos; ' +
      'subirlo fuerza el T2* corto hacia arriba.',
  },
  {
    clave: 't2_pw_techo_factor',
    etiqueta: 'Factor del techo del pool largo',
    unidad: '×', factor: 1, min: 1, max: 10, paso: 0.1,
    nota: 'Editarlo: el TECHO del agua de poro es la frontera × este factor (o el suelo de BM si es mayor). ' +
      'Puedes moverlo entre 1× y 10×: por debajo de 1 se invertirían las bandas; por encima de 10 el techo ' +
      'entra en territorio de médula. Subirlo deja explorar T2* largos mayores.',
  },
  {
    clave: 't2_pw_techo_us',
    etiqueta: 'Tope explícito del pool largo',
    unidad: 'ms', factor: 1000, min: 0, max: 200, paso: 1,
    nota: 'Editarlo: fija un techo DIRECTO para Long. El techo real es max(suelo de médula, frontera × factor, este valor) — ' +
      'sólo puede levantarlo, nunca abre huecos. Con 0 queda desactivado. Úsalo cuando Long salga clavado en un límite ' +
      'que nadie configuró (caso real: 15.000 ms que salían del suelo de médula con ventana ±50 %).',
  },
  {
    clave: 'sigma_prior_bm_relativa',
    etiqueta: 'Desviación del prior medular (MAP)',
    unidad: '%', factor: 0.01, min: 0, max: 100, paso: 1,
    nota: '0 mantiene MLE. El 10 % activa un prior gaussiano con σ del 10 % de la medida. Valores positivos menores dan más peso a la ROI y pueden sesgar el resultado si su T2* difiere del cortical. Solo se aplica con bi-componente válido, sin recorte, congelación ni poda.',
  },
  {
    clave: 'ventana_prior_relativa',
    etiqueta: 'Ventana del prior de médula',
    unidad: '%', factor: 0.01, min: 10, max: 90, paso: 5,
    nota: 'Editarlo (sólo modo «desde ROI»): cuánta libertad tiene T2_bm alrededor del valor medido en la ' +
      'ROI. Más ventana = más libertad (riesgo de que se escape); menos = más rígido y más fácil que quede ' +
      'pegado a un borde.',
  },
  {
    clave: 't2_mono_factor_techo',
    etiqueta: 'Mono: factor del techo',
    unidad: '×', factor: 1, min: 4, max: 20, paso: 0.5,
    nota: 'Editarlo: el techo del ajuste mono-exponencial (médula y tejidos NO corticales) es este factor ' +
      '× el último eco. Un T2* mayor que la ventana observada no se puede medir — la señal no decae. ' +
      'Bajarlo demasiado marca tejidos lentos legítimos (grasa ~120 ms) como «en el tope».',
  },
  {
    clave: 't2_mono_factor_suelo',
    etiqueta: 'Mono: factor del suelo',
    unidad: '×', factor: 1, min: 0.2, max: 1, paso: 0.05,
    nota: 'Editarlo: el suelo del mono es este factor × el primer eco. Un T2* menor ya decaió antes de ' +
      'medir nada. Bajarlo permite ajustar componentes más rápidos en el mono.',
  },
  {
    clave: 't2_mono_techo_absoluto_us',
    etiqueta: 'Mono: tope absoluto',
    unidad: 'ms', factor: 1000, min: 100, max: 1000, paso: 10,
    nota: 'Editarlo: cinturón de cordura que acota el techo del mono aunque el último eco sea disparatado ' +
      '(un TE mal leído inflaría el techo sin este límite).',
  },
  // ── P7: rango único en modo libre. Sólo se consultan con el switch
  // encendido; en contiguo se muestran deshabilitados.
  {
    clave: 't2_libre_suelo_us',
    etiqueta: 'Libre: suelo del rango T2*',
    unidad: 'µs', factor: 1, min: 0, max: 5000, paso: 1,
    nota: 'Editarlo (sólo bandas libres): límite INFERIOR compartido por los tres T2*. ' +
      'Cero representa un extremo abierto. ' +
      'Los tiempos inferiores al primer eco pueden ser indeterminados.',
  },
  {
    clave: 't2_libre_techo_us',
    etiqueta: 'Libre: techo del rango T2*',
    unidad: 'ms', factor: 1000, min: 10, max: 300, paso: 1,
    nota: 'Editarlo (sólo bandas libres): límite SUPERIOR compartido por los tres T2*. ' +
      'Sin perfil guardado el valor inicial es 200 ms. El perfil activo puede definir otro techo. Un tiempo muy superior al último eco puede ser ' +
      'difícil de identificar. Un T2* pegado aquí (marcado «en el máximo») ' +
      'es el borde del espacio buscado, no una medida.',
  },
];

// Los RANGOS son PARES [lo, hi] — no entran en el input simple. Dos: el
// fisiológico de médula y el rango de EDICIÓN de la frontera (mismo
// tratamiento: el usuario decide entre qué valores se puede mover un prior,
// con un cinturón externo que acota la cordura). El factor del techo NO
// tiene meta-rango: admitió uno un día (P6) y se retiró el mismo día — sólo
// produjo estados inválidos (rango que no contenía al valor). Su rango es
// fijo y visible en la nota: 1–10×.
type ClavePar =
  | 't2_bm_rango_fisiologico_us'
  | 't2_bw_pw_split_rango_edicion_us';

interface RangoDef {
  clave: ClavePar;
  etiqueta: string;
  unidad: string;
  factor: number;
  min: number;
  max: number;
  paso: number;
  nota: string;
}

const RANGOS: RangoDef[] = [
  {
    clave: 't2_bm_rango_fisiologico_us',
    etiqueta: 'Rango fisiológico de médula',
    unidad: 'ms', factor: 1000, min: 10, max: 200, paso: 1,
    nota: 'Editarlo: banda donde un T2* se considera médula. El prior medido fuera de esta banda se recorta ' +
      '(con aviso) y es el fallback de los bounds cuando no hay referencia. OJO: su suelo también alimenta ' +
      'el techo del pool largo vía max(suelo BM, frontera × factor).',
  },
  {
    clave: 't2_bw_pw_split_rango_edicion_us',
    etiqueta: 'Rango de edición — frontera BW/PW',
    unidad: 'ms', factor: 1000, min: 0.05, max: 50, paso: 0.1,
    nota: 'Editarlo: banda dentro de la cual se puede mover la frontera (el campo de arriba). El defecto ' +
      '[0.3, 5] ms era un tope FIJO; ábrelo si necesitas fronteras mayores — hasta 50 ms, con criterio: ' +
      'muy por encima de ~5 ms el «agua ligada» ya no es agua ligada.',
  },
];

// ── P7: qué campos manda cada modo ──────────────────────────────────────────
// En bandas LIBRES el ajuste no consulta estos priors: se deshabilitan para
// que no quede la impresión de que moverlos cambia algo (el criterio de este
// panel: un control que no hace nada erosiona la confianza en todos).
const ANULADOS_EN_LIBRE: ReadonlySet<keyof PriorsValores> = new Set([
  't2_bm_fijo_us',
  't2_bw_pw_split_us',
  't2_bw_suelo_us',
  't2_pw_techo_factor',
  't2_pw_techo_us',
  'sigma_prior_bm_relativa',
  'ventana_prior_relativa',
]);
// Los del rango libre son lo contrario: sólo viven con el switch encendido.
const SOLO_EN_LIBRE: ReadonlySet<keyof PriorsValores> = new Set([
  't2_libre_suelo_us',
  't2_libre_techo_us',
]);

interface Props {
  valores: PriorsValores;
  onChange: (v: PriorsValores) => void;
  /** Con `roi_medula`, el ancla sale de la ROI y su campo se deshabilita. */
  origenT2bm: OrigenT2BM;
  /**
   * Base de comparación para la marca de "modificado" (P3): el PERFIL
   * GUARDADO con el que arrancó el panel, no los defectos canónicos. Sin
   * perfil guardado (null) se compara contra los defectos — comportamiento
   * original. "Restaurar" SIEMPRE vuelve a los defectos canónicos.
   */
  base?: PriorsValores | null;
}

export default function PriorsPanel({ valores, onChange, origenT2bm, base = null }: Props) {
  const uiText = useUiText();
  const [abierto, setAbierto] = useState(false);

  const bandasLibres = valores.modo_bandas_t2 === 'libre';
  const refBase = base ?? PRIORS_DEFECTO;
  const tocados = CAMPOS.filter(c => valores[c.clave] !== refBase[c.clave]);
  const rangosTocados = RANGOS.filter(r =>
    valores[r.clave][0] !== refBase[r.clave][0]
    || valores[r.clave][1] !== refBase[r.clave][1]);
  const congelarTocado = valores.congelar_ancla_medida !== refBase.congelar_ancla_medida;
  const engineChanged = JSON.stringify(valores.engine)!==JSON.stringify(refBase.engine);
  const nTocados = Number(engineChanged) + tocados.length + rangosTocados.length + (congelarTocado ? 1 : 0);
  // ¿Está en los defectos canónicos? "Restaurar" se habilita mientras NO lo
  // esté — aunque no haya nada modificado CONTRA EL PERFIL, volver a los
  // defectos siempre tiene que ser posible.
  const esCanonico = !valores.engine && CAMPOS.every(c => valores[c.clave] === PRIORS_DEFECTO[c.clave])
    && RANGOS.every(r =>
      valores[r.clave][0] === PRIORS_DEFECTO[r.clave][0]
      && valores[r.clave][1] === PRIORS_DEFECTO[r.clave][1])
    && valores.modo_bandas_t2 === PRIORS_DEFECTO.modo_bandas_t2
    && valores.congelar_ancla_medida === PRIORS_DEFECTO.congelar_ancla_medida;

  const set = (clave: keyof PriorsValores, mostrado: number, factor: number) =>
    onChange({ ...valores, [clave]: mostrado * factor });

  const setRangoPar = (clave: ClavePar, idx: 0 | 1, mostrado: number, factor: number) => {
    const par = [...valores[clave]] as [number, number];
    par[idx] = mostrado * factor;
    onChange({ ...valores, [clave]: par });
  };

  const inputCls = (tocado: boolean) => [
    'w-24 rounded-lg border px-2 py-1 text-right text-sm font-mono',
    'dark:bg-navy-800 dark:text-white',
    tocado
      ? 'border-amber-400 bg-amber-50 dark:bg-amber-500/10'
      : 'border-gray-200 dark:border-navy-600',
  ].join(' ');

  return (
    <div className="mb-5 rounded-2xl border border-gray-200 dark:border-navy-600">
      <button
        onClick={() => setAbierto(a => !a)}
        className="flex w-full items-center gap-2 px-4 py-2.5 text-left"
      >
        <span className="text-xs font-bold uppercase tracking-wide text-brand-600 dark:text-brand-400">
          {uiText("Priors del modelo")}
        </span>
        {/* Que se note cuándo se ha tocado algo: un análisis con priors
            cambiados no es comparable con los demás sin saberlo. */}
        {nTocados > 0 && (
          <span className="rounded-md bg-amber-100 px-2 py-0.5 text-[11px] font-semibold
                           text-amber-800 dark:bg-amber-500/20 dark:text-amber-300">
            {nTocados} {uiText("modificado")}{nTocados > 1 ? 's' : ''}
          </span>
        )}
        <MdExpandMore
          className={`ml-auto h-5 w-5 text-gray-400 transition-transform ${abierto ? 'rotate-180' : ''}`}
        />
      </button>

          <EngineControls value={valores.engine} change={engine=>onChange({...valores,engine,...(engine ? {modo_bandas_t2:'libre' as const} : {})})} />
      {abierto && (
        <div className="border-t border-gray-100 px-4 py-3 dark:border-navy-700">

          <p className="mb-3 text-xs leading-snug text-gray-500 dark:text-gray-400">
            {uiText("Supuestos del ajuste, no medidas. Cambiarlos cambia el resultado, así que se")} <b>{uiText("guardan con el análisis")}</b> {uiText("— sin eso no sería reproducible. Los defectos son los valores históricos del modelo: análisis con defectos = mismos números que siempre.")}
          </p>

          {/* ── P7: switch de bandas libres ────────────────────────────── */}
          <div className={[
            'mb-3 rounded-xl border px-3 py-2',
            bandasLibres
              ? 'border-brand-400 bg-brand-50 dark:border-brand-500 dark:bg-brand-500/10'
              : 'border-gray-200 dark:border-navy-600',
          ].join(' ')}>
            <div className="flex items-center gap-3">
              <label className="flex-1 text-xs font-semibold text-gray-700 dark:text-gray-200">
                {uiText("Bandas libres (los tres T2* en un rango único)")}
              </label>
              <button
                type="button"
                role="switch"
                disabled={!!valores.engine}
                aria-checked={bandasLibres}
                onClick={() => onChange({
                  ...valores,
                  modo_bandas_t2: bandasLibres ? 'contiguas' : 'libre',
                })}
                className={[
                  'relative h-5 w-9 shrink-0 rounded-full transition-colors',
                  bandasLibres ? 'bg-brand-500' : 'bg-gray-300 dark:bg-navy-600',
                ].join(' ')}
              >
                <span className={[
                  'absolute top-0.5 h-4 w-4 rounded-full bg-white transition-all',
                  bandasLibres ? 'left-[1.15rem]' : 'left-0.5',
                ].join(' ')} />
              </button>
            </div>
            <p className="mt-0.5 text-[11px] leading-snug text-gray-500 dark:text-gray-400">
              {uiText("Encendido: quedan anulados la frontera, el suelo BW, el factor y el tope del pool largo, y TODO el prior de médula (ancla, ventana, fisiológico) — los tres T2* buscan libremente en el rango de abajo y el optimizador ordena las aguas por rapidez. Es la referencia diagnóstica: si libre y contiguo coinciden, los priors no están decidiendo. Apagado: bandas contiguas, el comportamiento histórico.")}
            </p>
            {bandasLibres && (
              <p className="mt-1 text-[11px] font-medium leading-snug text-amber-700 dark:text-amber-300">
                {uiText("⚠️ Un análisis en bandas libres NO es comparable con uno en bandas contiguas — mismo aviso que entre recons. Δf sigue fijo (es física, no banda) y los límites del mono no cambian.")}
              </p>
            )}
          </div>

          {/* ── Congelar el ancla MEDIDO (roi_medula; contiguas o libre) ──── */}
          <div className={[
            'mb-3 rounded-xl border px-3 py-2',
            valores.congelar_ancla_medida && origenT2bm === 'roi_medula'
              ? 'border-brand-400 bg-brand-50 dark:border-brand-500 dark:bg-brand-500/10'
              : 'border-gray-200 dark:border-navy-600',
          ].join(' ')}>
            <div className="flex items-center gap-3">
              <label className="flex-1 text-xs font-semibold text-gray-700 dark:text-gray-200">
                {uiText("Congelar T2* BM en el ancla medido (bi-comp de la ROI)")}
              </label>
              <input
                type="checkbox"
                checked={valores.congelar_ancla_medida}
                disabled={origenT2bm !== 'roi_medula'}
                onChange={e => onChange({
                  ...valores, congelar_ancla_medida: e.target.checked,
                })}
                className="h-4 w-4 shrink-0 accent-brand-500"
              />
            </div>
            <p className="mt-0.5 text-[11px] leading-snug text-gray-500 dark:text-gray-400">
              {origenT2bm !== 'roi_medula'
                ? uiText("Deshabilitado: aplica sólo con origen «ROI de médula».")
                : bandasLibres
                  ? uiText("Con bandas LIBRES: la «opción 3 sin límites» — T2* BM queda CONGELADO al valor medido por el bi-comp y los DOS pools de agua buscan libremente en el rango único (5 libres). Si el bi-comp no califica, T2* BM queda libre y el aviso lo registra.")
                  : uiText("Encendido: T2* BM queda CONGELADO en lo que el bi-componente midió en la ROI de médula del propio sujeto — 5 libres, sin ventana ±50 %. Si el bi-comp no califica (R²/topes), NADA se congela: el ajuste corre con la ventana ±50 % y el aviso lo registra en el resultado.")}
            </p>
          </div>

          <div className="flex flex-col gap-3">
            {CAMPOS.map(c => {
              const anuladoPorLibre = bandasLibres && ANULADOS_EN_LIBRE.has(c.clave);
              const soloEnLibre = !bandasLibres && SOLO_EN_LIBRE.has(c.clave);
              const deshabilitado = anuladoPorLibre || soloEnLibre
                || (c.clave === 'sigma_prior_bm_relativa' && (origenT2bm !== 'roi_medula' || valores.congelar_ancla_medida))
                || (c.clave === 't2_bm_fijo_us' && origenT2bm === 'roi_medula');
              const mostrado = (valores[c.clave] as number) / c.factor;
              const porDefecto = (refBase[c.clave] as number) / c.factor;
              const tocado = valores[c.clave] !== refBase[c.clave];
              // El input de la frontera se acota por su RANGO DE EDICIÓN (P6):
              // el usuario lo controla, no un atributo fijo.
              const limites =
                c.clave === 't2_bw_pw_split_us'
                  ? { min: valores.t2_bw_pw_split_rango_edicion_us[0] / c.factor,
                      max: valores.t2_bw_pw_split_rango_edicion_us[1] / c.factor }
                  : { min: c.min, max: c.max };
              // En modo libre, el techo del rango no puede quedar bajo el suelo.
              const limitesLibres =
                c.clave === 't2_libre_techo_us'
                  ? { min: Math.max(c.min, valores.t2_libre_suelo_us / 1000 + c.paso), max: c.max }
                  : limites;
              return (
                <div key={c.clave} className={deshabilitado ? 'opacity-45' : ''}>
                  <div className="flex items-center gap-3">
                    <label className="flex-1 text-xs font-medium text-gray-600 dark:text-gray-300">
                      {c.etiqueta}
                    </label>
                    <input
                      type="number"
                      disabled={deshabilitado}
                      value={Number.isFinite(mostrado) ? +mostrado.toFixed(4) : mostrado}
                      min={limitesLibres.min} max={limitesLibres.max} step={c.paso}
                      onChange={e => {
                        const v = parseFloat(e.target.value);
                        if (!isNaN(v)) set(c.clave, v, c.factor);
                      }}
                      className={inputCls(Boolean(tocado))}
                    />
                    <span className="w-7 text-xs text-gray-400">{c.unidad}</span>
                  </div>
                  <p className="mt-0.5 text-[11px] leading-snug text-gray-400">
                    {anuladoPorLibre
                      ? uiText("Deshabilitado: en bandas libres el ajuste no consulta este prior.")
                      : soloEnLibre
                        ? uiText("Deshabilitado: este rango sólo se usa con las bandas libres encendidas.")
                        : deshabilitado
                          ? uiText("Deshabilitado: con el prior desde ROI, este valor sale de la médula del sujeto.")
                          : <>{base ? uiText("Perfil base") : uiText("Por defecto")} {porDefecto} {c.unidad}. {c.nota}</>}
                  </p>
                </div>
              );
            })}

            {/* Rangos en pares [lo, hi] — fisiológico + rangos de edición P6.
                En bandas libres ambos quedan anulados (médula sin prior y
                frontera sin banda) y se deshabilitan igual que los campos. */}
            {RANGOS.map(RANGO => {
              const tocado = rangosTocados.some(r => r.clave === RANGO.clave);
              const deshabilitadoR = bandasLibres;
              return (
                <div key={RANGO.clave} className={deshabilitadoR ? 'opacity-45' : ''}>
                  <div className="flex items-center gap-3">
                    <label className="flex-1 text-xs font-medium text-gray-600 dark:text-gray-300">
                      {RANGO.etiqueta}
                    </label>
                    <input
                      type="number"
                      disabled={deshabilitadoR}
                      value={+(valores[RANGO.clave][0] / RANGO.factor).toFixed(1)}
                      min={RANGO.min} max={RANGO.max} step={RANGO.paso}
                      onChange={e => {
                        const v = parseFloat(e.target.value);
                        if (!isNaN(v)) setRangoPar(RANGO.clave, 0, v, RANGO.factor);
                      }}
                      className={inputCls(Boolean(tocado))}
                    />
                    <span className="text-xs text-gray-400">–</span>
                    <input
                      type="number"
                      disabled={deshabilitadoR}
                      value={+(valores[RANGO.clave][1] / RANGO.factor).toFixed(1)}
                      min={RANGO.min} max={RANGO.max} step={RANGO.paso}
                      onChange={e => {
                        const v = parseFloat(e.target.value);
                        if (!isNaN(v)) setRangoPar(RANGO.clave, 1, v, RANGO.factor);
                      }}
                      className={inputCls(Boolean(tocado))}
                    />
                    <span className="w-7 text-xs text-gray-400">{RANGO.unidad}</span>
                  </div>
                  <p className="mt-0.5 text-[11px] leading-snug text-gray-400">
                    {deshabilitadoR
                      ? uiText("Deshabilitado: en bandas libres este rango no se consulta.")
                      : <>{base ? uiText("Perfil base") : uiText("Por defecto")} {refBase[RANGO.clave][0] / RANGO.factor}–
                        {refBase[RANGO.clave][1] / RANGO.factor} {RANGO.unidad}. {RANGO.nota}</>}
                  </p>
                </div>
              );
            })}
          </div>

          <button
            onClick={() => onChange({
              ...PRIORS_DEFECTO,
              t2_bm_rango_fisiologico_us: [...PRIORS_DEFECTO.t2_bm_rango_fisiologico_us] as [number, number],
              t2_bw_pw_split_rango_edicion_us: [...PRIORS_DEFECTO.t2_bw_pw_split_rango_edicion_us] as [number, number],
            })}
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
