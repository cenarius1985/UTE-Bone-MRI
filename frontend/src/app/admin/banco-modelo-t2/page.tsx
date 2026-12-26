'use client';

import { useUiText } from 'components/Language';
/**
 * Banco de pruebas del modelo T2.
 *
 * QUÉ RESUELVE
 * ------------
 * Permite comprobar que los modelos funcionan **sin un paciente delante**: se
 * generan datos con la verdad conocida por construcción, se pasan por el mismo
 * ajuste que usa producción y se compara lo recuperado con lo verdadero.
 *
 * LO QUE SE REUTILIZA
 * -------------------
 * El gráfico, el panel de resultados y el de priors son **los mismos** que ve el
 * clínico. Eso no es ahorro de código: es lo que garantiza que lo que se enseña
 * aquí describe el modelo que se usa de verdad. Lo único propio es el panel de
 * escenario y la tabla verdad-vs-ajuste, que en producción no existe porque allí
 * no hay verdad contra la que comparar.
 *
 * NO TOCA DATOS DE PACIENTES. Ni lee ni escribe análisis clínicos.
 */

import { useCallback, useEffect, useState } from 'react';
import { MdPlayArrow, MdScience } from 'react-icons/md';

import Card from 'components/card';
import CargaExcelPanel from 'components/admin/banco/CargaExcelPanel';
import RegionalPanel from 'components/admin/banco/RegionalPanel';
import JointPanel from 'components/admin/banco/JointPanel';
import ComparacionPanel from 'components/admin/banco/ComparacionPanel';
import EscenarioPanel from 'components/admin/banco/EscenarioPanel';
import GuardarCasoPanel from 'components/admin/banco/GuardarCasoPanel';
import IndicadoresPanel from 'components/admin/banco/IndicadoresPanel';
import MonteCarloPanel from 'components/admin/banco/MonteCarloPanel';
import PriorsPanel, { PRIORS_DEFECTO, type PriorsValores } from 'components/admin/tricomponent/PriorsPanel';
import TricomponentLLMAnalysisCard from 'components/admin/tricomponent/TricomponentLLMAnalysisCard';
import { buildBancoContext, buildBancoPrompt } from 'components/admin/banco/bancoPromptBuilder';
import T2StarPlotlyChart from 'components/admin/tricomponent/T2StarPlotlyChart';
import T2StarResultsPanel from 'components/admin/tricomponent/T2StarResultsPanel';

import { BancoService } from 'services/banco.service';
import { TricomponentService } from 'services/tricomponent.service';
import { priorsDesdePerfil } from 'components/admin/tricomponent/priorsProfile';
import type {
  EjecutarResponse,
  EscenarioInfo,
  FamiliaEscenario,
  SerieT2,
  SimularResponse,
} from 'types/banco.types';
import type { OrigenT2BM } from 'types/tricomponent.types';

/**
 * De dónde salen los datos. El ajuste es el MISMO en los dos casos: lo que
 * cambia es si hay verdad conocida contra la que comparar.
 */
type Fuente = 'escenario' | 'excel';

export default function BancoModeloT2Page() {
  const uiText = useUiText();
  const [joint, setJoint] = useState(false);
  const [fuente, setFuente] = useState<Fuente>('escenario');
  const [serieExcel, setSerieExcel] = useState<SerieT2 | null>(null);
  const [nombreExcel, setNombreExcel] = useState<string>('');

  const [escenarios, setEscenarios] = useState<EscenarioInfo[]>([]);
  const [seleccionado, setSeleccionado] = useState<string | null>(null);
  const [params, setParams] = useState<Record<string, number>>({});
  const [semilla, setSemilla] = useState<number | null>(null);

  const [origenT2bm, setOrigenT2bm] = useState<OrigenT2BM>('roi_medula');
  const [priors, setPriors] = useState<PriorsValores>({ ...PRIORS_DEFECTO });

  // ── Perfil de priors persistente: el banco arranca donde está producción ──
  // La página dice correr «el mismo ajuste que el análisis clínico»; si
  // producción arranca con el último perfil guardado y el banco con los
  // defectos canónicos, esa frase deja de ser cierta en cuanto se guarda un
  // perfil. Igual que allí: el perfil SÓLO decide con qué arranca el panel —
  // cada ejecución manda valores explícitos.
  const [saveState, setSaveState] = useState('');
  const [perfilBase, setPerfilBase] = useState<PriorsValores | null>(null);

  useEffect(() => {
    let vivo = true;
    TricomponentService.getPriorsProfile()
      .then((resp) => {
        if (!vivo || resp.origen !== 'guardado') return;
        const cargado = priorsDesdePerfil(resp.valores as Record<string, unknown>);
        setPriors(cargado);
        setPerfilBase(cargado);
        const o = resp.valores.origen_t2_bm;
        if (o === 'roi_medula' || o === 'fijo') setOrigenT2bm(o);
      })
      .catch(() => { /* sin perfil o sin Parse: quedan los defectos */ });
    return () => { vivo = false; };
  }, []);

  const [simulacion, setSimulacion] = useState<SimularResponse | null>(null);
  const [salida, setSalida] = useState<EjecutarResponse | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // ── Catálogo ──────────────────────────────────────────────────────────────
  useEffect(() => {
    BancoService.listarEscenarios()
      .then((lista) => {
        setEscenarios(lista);
        if (lista.length && !seleccionado) setSeleccionado(lista[0].clave);
      })
      .catch((e) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Al cambiar de escenario, los parámetros vuelven a los suyos: arrastrar los
  // del anterior daría combinaciones que ese escenario no contempla.
  const elegir = useCallback((clave: string) => {
    setSeleccionado(clave);
    const e = escenarios.find((x) => x.clave === clave);
    const p: Record<string, number> = {};
    e?.parametros.forEach((par) => { p[par.nombre] = par.valor_defecto; });
    setParams(p);
    setSalida(null);
    setSimulacion(null);
  }, [escenarios]);

  const sortear = useCallback(async (familia?: FamiliaEscenario) => {
    setOcupado(true); setError(null); setSalida(null);
    try {
      const sim = await BancoService.simular({ familia: familia ?? null });
      setSimulacion(sim);
      setSeleccionado(sim.escenario);
      setParams(sim.params ?? {});
      setSemilla(sim.semilla);          // se fija para poder reproducirlo
    } catch (e: any) {
      setError(e.message);
    } finally {
      setOcupado(false);
    }
  }, []);

  /**
   * Los priors viajan igual en los dos modos: el ajuste no sabe —ni debe saber—
   * si la tabla vino de un simulador o de un Excel. Ese es justo el contrato que
   * hace que el banco pruebe el modelo de producción y no una variante suya.
   *
   * El juego COMPLETO, como el análisis clínico: hasta P6 este objeto llevaba
   * sólo los 3 históricos + origen, así que editar ventana, suelo o techo en el
   * panel de abajo cambiaba la pantalla pero no el ajuste — en silencio.
   */
  const ejecutar = useCallback(async () => {
    setOcupado(true); setError(null);
    const comunes = {
      ajuste_conjunto: joint,
      tipo_tejido: 'cortical',
      origen_t2_bm: origenT2bm,
      // El híbrido de producción viaja ENTERO: sin este campo, el checkbox del
      // panel cambiaba la pantalla pero el ajuste corría libre puro (6 libres)
      // en su lugar — el "degrada avisando" 26-09 con SNR de 35 dB.
      congelar_ancla_medida: priors.congelar_ancla_medida,
      t2_bm_fijo_us: priors.t2_bm_fijo_us,
      t2_bw_pw_split_us: priors.t2_bw_pw_split_us,
      delta_f_hz: priors.delta_f_hz,
      t2_bw_suelo_us: priors.t2_bw_suelo_us,
      t2_pw_techo_factor: priors.t2_pw_techo_factor,
      t2_pw_techo_us: priors.t2_pw_techo_us,
      // ── P7: modo de bandas + rango libre ──
      modo_bandas_t2: priors.modo_bandas_t2,
      t2_libre_suelo_us: priors.t2_libre_suelo_us,
      t2_libre_techo_us: priors.t2_libre_techo_us,
      sigma_prior_bm_relativa: priors.sigma_prior_bm_relativa,
      ventana_prior_relativa: priors.ventana_prior_relativa,
      t2_bm_rango_fisiologico_us: priors.t2_bm_rango_fisiologico_us,
      t2_mono_factor_techo: priors.t2_mono_factor_techo,
      t2_mono_factor_suelo: priors.t2_mono_factor_suelo,
      t2_mono_techo_absoluto_us: priors.t2_mono_techo_absoluto_us,
      t2_bw_pw_split_rango_edicion_us: priors.t2_bw_pw_split_rango_edicion_us,
    };

    try {
      // ── Datos propios: sin verdad y sin escenario ──
      if (fuente === 'excel') {
        if (!serieExcel) return;
        setSimulacion(null);
        // Ni `verdad` ni `escenario`: no se inventa un criterio que nadie dio.
        // El backend devuelve `sin_criterio` y la comparación vacía.
        const out = await BancoService.ejecutar({ serie: serieExcel, ...comunes });
        setSalida(out);
        return;
      }

      // ── Escenario simulado: con verdad conocida ──
      if (!seleccionado) return;
      const sim = await BancoService.simular({
        escenario: seleccionado,
        params,
        semilla,
        con_medula: joint || origenT2bm === 'roi_medula',
        delta_f_hz: priors.delta_f_hz,
      });
      setSimulacion(sim);
      setSemilla(sim.semilla);

      const out = await BancoService.ejecutar({
        serie: sim.serie,
        verdad: sim.verdad,             // sólo para comparar; no entra al ajuste
        // Tampoco entra al ajuste: dice QUÉ PREGUNTA hacerle al resultado. En un
        // patológico acertar es marcar los datos, no recuperar la verdad.
        escenario: sim.escenario,
        ...comunes,
      });
      setSalida(out);
    } catch (e: any) {
      setError(e.message);
      setSalida(null);
    } finally {
      setOcupado(false);
    }
  }, [fuente, serieExcel, seleccionado, params, semilla, origenT2bm, priors, joint]);

  const cambiarFuente = useCallback((f: Fuente) => {
    setFuente(f);
    // Los resultados de la fuente anterior se van: dejarlos en pantalla junto a
    // los controles de la nueva sugeriría que describen lo que se está viendo.
    setSalida(null);
    setSimulacion(null);
    setError(null);
  }, []);

  const puedeEjecutar = fuente === 'excel' ? !!serieExcel : !!seleccionado;

  /*
    Los avisos se enseñan SIEMPRE que existan, aunque el ajuste haya salido bien:
    el caso del TE fuera de sitio produce un ajuste impecable sobre datos rotos.
    Tras ajustar manda la validación de la respuesta —vale para las dos fuentes—;
    antes, la de la simulación, para poder verlos sin haber ejecutado.
  */
  const avisosValidacion =
    salida?.validacion.avisos ?? simulacion?.validacion.avisos ?? [];

  /*
    El prefijo `SIM-` está reservado y no puede existir como paciente real, así
    que nada de esto se confunde con un análisis clínico. Además identifica el
    caso: la caché del análisis con IA va por `tri:<analysisId>`, y dos casos
    distintos con el mismo id compartirían un resumen que sólo describe a uno.
  */
  const analysisId = fuente === 'excel'
    ? `SIM-EXCEL-${nombreExcel || 'sin-nombre'}`
    : `SIM-${simulacion?.escenario ?? ''}-${simulacion?.semilla ?? 0}`;

  /*
    El barrido usa EXACTAMENTE el escenario y los priors del caso que se acaba de
    mirar. Si dejara elegir otros por su cuenta, el resultado no diría nada sobre
    lo que hay en pantalla. Con datos de Excel es `null`: no hay de dónde sacar
    repeticiones distintas.
  */
  const peticionMonteCarlo = fuente === 'escenario' && simulacion
    ? {
        escenario: simulacion.escenario,
        params,
        tipo_tejido: 'cortical',
        origen_t2_bm: origenT2bm,
        congelar_ancla_medida: priors.congelar_ancla_medida,
        t2_bm_fijo_us: priors.t2_bm_fijo_us,
        t2_bw_pw_split_us: priors.t2_bw_pw_split_us,
        delta_f_hz: priors.delta_f_hz,
        t2_bw_suelo_us: priors.t2_bw_suelo_us,
        t2_pw_techo_factor: priors.t2_pw_techo_factor,
        t2_pw_techo_us: priors.t2_pw_techo_us,
        // ── P7: modo de bandas + rango libre ──
        modo_bandas_t2: priors.modo_bandas_t2,
        t2_libre_suelo_us: priors.t2_libre_suelo_us,
        t2_libre_techo_us: priors.t2_libre_techo_us,
        sigma_prior_bm_relativa: priors.sigma_prior_bm_relativa,
        ventana_prior_relativa: priors.ventana_prior_relativa,
        t2_bm_rango_fisiologico_us: priors.t2_bm_rango_fisiologico_us,
        t2_mono_factor_techo: priors.t2_mono_factor_techo,
        t2_mono_factor_suelo: priors.t2_mono_factor_suelo,
        t2_mono_techo_absoluto_us: priors.t2_mono_techo_absoluto_us,
        t2_bw_pw_split_rango_edicion_us: priors.t2_bw_pw_split_rango_edicion_us,
      }
    : null;

  const promptMeta = {
    analysisId,
    escenario: simulacion?.escenario ?? null,
    titulo: simulacion?.titulo ?? null,
    familia: simulacion?.familia ?? null,
    espera: simulacion?.espera ?? null,
    semilla: simulacion?.semilla ?? null,
    fichero: fuente === 'excel' ? nombreExcel : null,
  };

  return (
    <div className="mt-3 flex flex-col gap-5">

      {/* ── Cabecera ── */}
      <Card extra="p-5">
        <div className="flex items-start gap-3">
          <MdScience className="mt-0.5 h-7 w-7 shrink-0 text-brand-500" />
          <div>
            <h1 className="text-lg font-bold text-gray-800 dark:text-white">
              {uiText("Banco de pruebas del modelo T2")}
            </h1>
            <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
              {uiText("Datos simulados con la")} <b>{uiText("verdad conocida")}</b> {uiText("para comprobar si los modelos la recuperan — y si")} <b>{uiText("avisan")}</b> {uiText("cuando no pueden. Corre exactamente el mismo ajuste que el análisis clínico.")}
            </p>
            <p className="mt-1.5 text-xs text-gray-400">
              {uiText("No usa ni modifica datos de pacientes.")}
            </p>
          </div>
        </div>
      </Card>

      {/* ── Configuración ── */}
      <Card extra="p-5">
        {/*
          Las dos fuentes entran por el MISMO contrato —una tabla TE + señal— y
          se ajustan con el mismo código. Lo único que cambia es si hay verdad
          conocida, y por tanto si puede haber veredicto.
        */}
        <div className="mb-4 flex flex-wrap gap-1.5">
          {([
            ['escenario', 'Escenario simulado', 'con verdad conocida'],
            ['excel', 'Mis datos (Excel)', 'sin verdad que comparar'],
          ] as [Fuente, string, string][]).map(([f, etiqueta, nota]) => (
            <button
              key={f}
              onClick={() => cambiarFuente(f)}
              className={[
                'rounded-xl border px-3.5 py-2 text-left text-xs transition-colors',
                fuente === f
                  ? 'border-brand-500 bg-brand-50 text-brand-700 dark:bg-brand-900/25 dark:text-brand-300'
                  : 'border-gray-200 text-gray-600 hover:border-brand-300 dark:border-navy-600 dark:text-gray-300',
              ].join(' ')}
            >
              <span className="block font-semibold">{uiText(etiqueta)}</span>
              <span className="block text-[10px] opacity-70">{uiText(nota)}</span>
            </button>
          ))}
        </div>

        {fuente === 'escenario' ? (
          <EscenarioPanel
            escenarios={escenarios}
            seleccionado={seleccionado}
            onSeleccionar={elegir}
            params={params}
            onParams={setParams}
            semilla={semilla}
            onSemilla={setSemilla}
            onAleatorio={sortear}
            cargando={ocupado}
          />
        ) : (
          <CargaExcelPanel
            cargando={ocupado}
            onSerie={(s, nombre) => {
              setSerieExcel(s);
              setNombreExcel(nombre);
              setSalida(null);      // el ajuste anterior ya no describe estos datos
            }}
          />
        )}

        <div className="mt-4">
          {/* Los mismos priors que el análisis clínico, con el mismo componente. */}
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <span className="text-xs font-bold uppercase tracking-wide text-brand-600 dark:text-brand-400">
              {uiText("Prior de médula")}
            </span>
            {(['fijo', 'roi_medula'] as OrigenT2BM[]).map((modo) => (
              <button
                key={modo}
                onClick={() => setOrigenT2bm(modo)}
                className={[
                  'rounded-lg border px-2.5 py-1 text-xs',
                  origenT2bm === modo
                    ? 'border-brand-500 bg-brand-50 font-semibold text-brand-700 dark:bg-brand-900/25 dark:text-brand-300'
                    : 'border-gray-200 text-gray-600 dark:border-navy-600 dark:text-gray-300',
                ].join(' ')}
              >
                {modo === 'fijo' ? uiText("Valor fijo (congelado)") : uiText("Medido de ROI de médula")}
              </button>
            ))}
          </div>
          <label className="my-3 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={joint} onChange={e => setJoint(e.target.checked)} />
            {uiText("Comparar con ajuste conjunto y perfiles de T2* en este caso")}
          </label>
          {joint && <p className="text-xs">{uiText("La comparación requiere ROI medular. Usa las bandas seleccionadas sin congelar el ancla. El análisis habitual se conserva.")}</p>}
          <PriorsPanel valores={priors} onChange={v=>{setPriors(v); setSaveState('');}} origenT2bm={origenT2bm} base={perfilBase} />
          <button type="button" className="rounded border px-3 py-2 text-sm"
            disabled={saveState==='Guardando…'} onClick={async ()=>{
              setSaveState('Guardando…');
              try {
                const saved=await TricomponentService.putPriorsProfile({...priors,origen_t2_bm:origenT2bm});
                setPerfilBase(priorsDesdePerfil(saved.valores));
                setSaveState('Perfil guardado');
              } catch { setSaveState('No se pudo guardar. Revisa los valores y la conexión con Parse.'); }
            }}>{uiText("Guardar perfil para el banco y Análisis T2")}</button>
          <span role="status" className="ml-2 text-sm">{saveState}</span>
        </div>

        <RegionalPanel engine={priors.engine} floor={priors.t2_libre_suelo_us} ceiling={priors.t2_libre_techo_us} hz={priors.delta_f_hz} />
        <button
          onClick={ejecutar}
          disabled={ocupado || !puedeEjecutar}
          className="mt-1 flex items-center gap-2 rounded-xl bg-brand-500 px-5 py-2.5
                     text-sm font-semibold text-white disabled:opacity-40"
        >
          <MdPlayArrow className="h-5 w-5" />
          {ocupado ? uiText("Ejecutando…")
            : fuente === 'excel' ? uiText("Ajustar mis datos") : uiText("Simular y ajustar")}
        </button>

        {fuente === 'excel' && nombreExcel && (
          <p className="mt-1.5 text-[11px] text-gray-400">
            {uiText("Se ajustará")} <b className="font-mono">{nombreExcel}</b> {uiText("con los priors de arriba — el mismo código que el análisis clínico.")}
          </p>
        )}

        {error && (
          <div className="mt-3 rounded-xl border border-red-300 bg-red-50 p-3 text-sm
                          text-red-700 dark:border-red-500/40 dark:bg-red-500/10 dark:text-red-300">
            {uiText(error)}
          </div>
        )}

        {/*
          Los avisos de validación se enseñan SIEMPRE que existan, aunque el
          ajuste haya salido bien: el caso del TE fuera de sitio produce un
          ajuste impecable y unos datos rotos.
        */}
        {avisosValidacion.length > 0 && (
          <div className="mt-3 rounded-xl border border-amber-300 bg-amber-50 p-3
                          dark:border-amber-500/40 dark:bg-amber-500/10">
            <p className="text-sm font-semibold text-amber-800 dark:text-amber-300">
              {uiText("⚠ La validación tiene algo que decir sobre estos datos")}
            </p>
            <ul className="mt-1 list-inside list-disc text-xs text-amber-700 dark:text-amber-200/80">
              {avisosValidacion.map((a) => <li key={a}>{a}</li>)}
            </ul>
          </div>
        )}
      </Card>

      {/* ── Resultados ── */}
      {salida && (
        <>
          {/*
            El veredicto va PRIMERO y a todo lo ancho: es la respuesta a la única
            pregunta que trae aquí a nadie. Enterrarlo bajo el gráfico obligaría
            a interpretar los números para saber si el modelo acertó, que es
            justo el trabajo que esta página existe para ahorrar.
          */}
          <Card extra="p-5">
            <IndicadoresPanel
              evaluacion={salida.evaluacion}
              indicadores={salida.indicadores}
            />
          </Card>

          <Card extra="p-5">
            <T2StarPlotlyChart data={salida.plot_data} />
          </Card>
          {salida.results.conjunto && <JointPanel fit={salida.results.conjunto} />}

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <Card extra="p-5">
              <ComparacionPanel
                comparacion={salida.comparacion}
                veredictoGlobal={salida.veredicto_global}
                origenT2bm={origenT2bm}
                familia={simulacion?.familia ?? null}
              />
              {simulacion && (
                <p className="mt-4 rounded-lg bg-gray-50 p-2.5 text-[11px] leading-snug
                              text-gray-500 dark:bg-navy-800 dark:text-gray-400">
                  <b>{uiText("Qué debía pasar:")}</b> {simulacion.espera}
                  <br />
                  <span className="font-mono">
                    {simulacion.escenario} {uiText("· semilla")} {simulacion.semilla}
                  </span>
                </p>
              )}
            </Card>

            <Card extra="p-5">
              <T2StarResultsPanel
                results={salida.results}
                plotData={null}
                previewRoiUrl={null}
                parseObjectId={null}
                analysisId={analysisId}
              />
            </Card>
          </div>

          {/*
            La MISMA tarjeta que el análisis clínico: mismo streaming, misma
            caché, mismo renderizado. Lo único que cambia es el prompt, porque la
            pregunta es otra. Duplicar la tarjeta habría hecho que el análisis del
            banco dejara de ser el de producción — justo lo que el banco evita.
          */}
          {/*
            Guardar va justo tras el veredicto y las tablas: es cuando se sabe si
            el caso merece conservarse.
          */}
          <Card extra="p-5">
            <GuardarCasoPanel
              analysisId={analysisId}
              salida={salida}
              simulacion={simulacion}
            />
          </Card>

          {/*
            El barrido va DESPUÉS del caso suelto, no en lugar de él: primero se
            mira un caso y se entiende, luego se pregunta si aquello era el
            modelo o era la semilla.
          */}
          <Card extra="p-5">
            <MonteCarloPanel peticion={peticionMonteCarlo} />
          </Card>

          <Card extra="p-5">
            <TricomponentLLMAnalysisCard
              analysisId={analysisId}
              results={salida.results}
              plotData={salida.plot_data}
              tipoTejido="cortical"
              promptOverride={buildBancoPrompt(
                salida.results, salida.plot_data, salida.comparacion,
                salida.evaluacion, salida.indicadores, salida.priors_usados,
                promptMeta,
              )}
              contextOverride={buildBancoContext(
                salida.results, salida.comparacion, salida.evaluacion,
                salida.indicadores, salida.priors_usados, promptMeta,
              )}
            />
            <p className="mt-2 text-[11px] leading-snug text-gray-400">
              La IA <b>{uiText("no decide")}</b> {uiText("si el modelo acertó: el veredicto de arriba se calcula de forma determinista y ella sólo lo explica. Pedirle que vote añadiría una fuente de error donde ya hay una respuesta.")}
            </p>
          </Card>
        </>
      )}
    </div>
  );
}
