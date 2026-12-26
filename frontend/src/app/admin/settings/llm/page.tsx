'use client';

/**
 * Configuración del modelo de IA para el pre-análisis.
 *
 * Cada usuario guarda SUS propias API keys: se cifran en Mongo y no vuelven
 * nunca en claro — de cada una sólo se muestra una pista de sus últimos
 * caracteres. Aquí se elige también qué modelo atiende los análisis.
 *
 * Sigue el patrón visual de `settings/remote-storage`, que ya resuelve este
 * mismo problema para las credenciales de Neon.
 */

import {useLabels,useLocale} from 'components/Language';
import { useCallback, useEffect, useState } from 'react';
import {
  MdSave, MdDelete, MdWifiTethering, MdKey, MdCheckCircle,
  MdWarning, MdError, MdComputer, MdCloud, MdRefresh,
} from 'react-icons/md';

import Card from 'components/card';
import AdminGuard from 'components/auth/AdminGuard';
import {
  getProviders, saveProviderKey, deleteProviderKey, setActiveProvider,
  verifyProvider, getCatalogo, getConsumo,
  type ProviderEstado, type ActivoConfig, type CatalogoProveedor,
  type VerifyResult, type Consumo,
} from 'services/llmAnalysis.service';

const PROVEEDOR_LOCAL = 'ollama';
const PROVEEDOR_CUSTOM = 'custom';

const ETIQUETAS: Record<string, string> = {
  ollama: 'Sin servidor seleccionado',
  gemini: 'Google Gemini',
  moonshot: 'Moonshot / Kimi',
  deepseek: 'DeepSeek',
  claude: 'Anthropic Claude',
  custom: 'Ollama, LM Studio o API compatible',
};

const COLOR_ESTADO: Record<string, string> = {
  ok: 'text-green-600 dark:text-green-400',
  degradado: 'text-amber-600 dark:text-amber-400',
  roto: 'text-red-600 dark:text-red-400',
};

function IconoEstado({ estado }: { estado: string }) {
  if (estado === 'ok') return <MdCheckCircle className="text-green-500" />;
  if (estado === 'degradado') return <MdWarning className="text-amber-500" />;
  return <MdError className="text-red-500" />;
}


function LLMSettings() {
  const tr = useLabels();
  const locale = useLocale();
  const [providers, setProviders] = useState<ProviderEstado[]>([]);
  const [activo, setActivo] = useState<ActivoConfig | null>(null);
  const [catalogo, setCatalogo] = useState<CatalogoProveedor[]>([]);
  const [consumo, setConsumo] = useState<Consumo | null>(null);
  const [claves, setClaves] = useState<Record<string, string>>({});
  const [urls, setUrls] = useState<Record<string, string>>({});
  const [modeloCustom, setModeloCustom] = useState('');
  const [verificaciones, setVerificaciones] = useState<Record<string, VerifyResult>>({});
  const [cargando, setCargando] = useState(true);
  const [ocupado, setOcupado] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      const [p, c] = await Promise.all([getProviders(), getCatalogo()]);
      setProviders(p.providers);
      setActivo(p.activo);
      setCatalogo(c.proveedores);
      // La URL guardada alimenta el campo editable (sólo custom la usa hoy).
      setUrls(Object.fromEntries(p.providers.map((x) => [x.provider, x.base_url ?? ''])));
      if (p.activo.provider_activo === PROVEEDOR_CUSTOM && p.activo.modelo_activo) {
        setModeloCustom(p.activo.modelo_activo);
      }
      // El consumo no debe impedir ver la pantalla si falla.
      try { setConsumo(await getConsumo()); } catch { /* opcional */ }
    } catch (e: any) {
      setError(e?.message ?? 'No se pudo cargar la configuración.');
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => { void cargar(); }, [cargar]);

  const guardar = async (provider: string) => {
    setOcupado(provider);
    setError(null);
    try {
      setVerificaciones({});
      await saveProviderKey(provider, {
        api_key: claves[provider] || undefined,
        // custom: la URL es parte de la credencial; '' la limpia.
        ...(provider === PROVEEDOR_CUSTOM
          ? { base_url: urls[provider]?.trim() ?? '' }
          : {}),
      });
      setClaves((c) => ({ ...c, [provider]: '' }));   // no dejar la clave en pantalla
      await cargar();
    } catch (e: any) {
      setError(e?.message ?? 'No se pudo guardar.');
    } finally { setOcupado(null); }
  };

  const borrar = async (provider: string) => {
    setOcupado(provider);
    try {
      await deleteProviderKey(provider);
      setVerificaciones((v) => { const n = { ...v }; delete n[provider]; return n; });
      await cargar();
    } catch (e: any) {
      setError(e?.message ?? 'No se pudo borrar.');
    } finally { setOcupado(null); }
  };

  const probar = async (provider: string) => {
    setOcupado(provider);
    setError(null);
    try {
      // El await va fuera del updater: dentro sería un `await` en función no async.
      const resultado = await verifyProvider(provider);
      setVerificaciones((v) => ({ ...v, [provider]: resultado }));
    } catch (e: any) {
      setError(e?.message ?? 'No se pudo verificar.');
    } finally { setOcupado(null); }
  };

  const activar = async (provider: string, modelo: string | null) => {
    setOcupado('activo');
    setError(null);
    try {
      setActivo(await setActiveProvider(provider, modelo));
      await cargar();
    } catch (e: any) {
      setError(e?.message ?? 'No se pudo activar.');
    } finally { setOcupado(null); }
  };

  const catalogoDe = (p: string) => catalogo.find((c) => c.provider === p);

  if (cargando) {
    return <div className="mt-4 p-6 text-gray-500">{tr("Cargando configuración…")}</div>;
  }

  const esRemoto = activo?.provider_activo !== PROVEEDOR_LOCAL;

  return (
    <div className="mt-4 flex flex-col gap-5">

      {error && (
        <div className="rounded-xl border border-red-300 bg-red-50 p-3 text-sm text-red-800
                        dark:border-red-500/40 dark:bg-red-500/10 dark:text-red-300">
          {error && tr(error)}
        </div>
      )}

      {/* ── Modelo activo ─────────────────────────────────────────────────── */}
      <Card extra="p-5">
        <div className="mb-3 flex items-center gap-2">
          {esRemoto ? <MdCloud className="text-brand-500" /> : <MdComputer className="text-brand-500" />}
          <h2 className="text-lg font-bold text-navy-700 dark:text-white">
            {tr("Modelo que analiza")} </h2>
        </div>

        <div className="mb-4 rounded-xl bg-gray-50 p-3 dark:bg-navy-800">
          <p className="text-sm text-navy-700 dark:text-white">
            {tr("Ahora mismo:")}{' '}
            <b>{tr(ETIQUETAS[activo?.provider_activo ?? PROVEEDOR_LOCAL] ?? activo?.provider_activo ?? '')}</b>
            {activo?.modelo_activo && <> · <span className="font-mono text-xs">{activo.modelo_activo}</span></>}
          </p>
          <p className="mt-1 text-xs text-gray-600 dark:text-gray-400">
            {esRemoto
              ? tr("Las solicitudes se envían al servidor seleccionado. Si falla, revisa la conexión.")
              : tr("La IA es opcional. Puedes reconstruir y analizar T2* sin instalar un modelo.")}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {Object.keys(ETIQUETAS).filter(p => p !== PROVEEDOR_LOCAL).map((prov) => {
            const cat = catalogoDe(prov);
            const puede = prov === PROVEEDOR_CUSTOM
              ? !!modeloCustom.trim() && !!urls[prov] && urls[prov] === providers.find(x => x.provider === prov)?.base_url
              : cat?.disponible;
            const seleccionado = activo?.provider_activo === prov;
            return (
              <button
                key={prov}
                disabled={!puede || ocupado === 'activo'}
                onClick={() => {
                  if (prov === PROVEEDOR_CUSTOM) {
                    if (!modeloCustom.trim()) {
                      setError('Personalizado: guardá la URL del servidor y elegí un modelo en la sección “Tus credenciales”.');
                      return;
                    }
                    activar(prov, modeloCustom.trim());
                    return;
                  }
                  activar(prov, cat?.modelo_alto ?? null);
                }}
                title={puede ? undefined : (cat?.razon ?? tr("No disponible"))}
                className={`rounded-xl px-4 py-2 text-sm font-medium transition
                  ${seleccionado
                    ? 'bg-brand-500 text-white'
                    : puede
                      ? 'bg-gray-100 text-navy-700 hover:bg-gray-200 dark:bg-navy-700 dark:text-white'
                      : 'cursor-not-allowed bg-gray-100 text-gray-400 dark:bg-navy-800 dark:text-gray-600'}`}
              >
                {tr(ETIQUETAS[prov] ?? '')}
                {prov === PROVEEDOR_CUSTOM && modeloCustom && (
                  <span className="ml-1 font-mono text-xs opacity-70">· {modeloCustom}</span>
                )}
                {prov !== PROVEEDOR_LOCAL && prov !== PROVEEDOR_CUSTOM && cat?.modelo_alto && (
                  <span className="ml-1 opacity-70">· {cat.modelo_alto}</span>
                )}
              </button>
            );
          })}
        </div>
      </Card>

      {/* ── Credenciales ──────────────────────────────────────────────────── */}
      <Card extra="p-5">
        <div className="mb-1 flex items-center gap-2">
          <MdKey className="text-brand-500" />
          <h2 className="text-lg font-bold text-navy-700 dark:text-white">
            {tr("Tus credenciales")} </h2>
        </div>
        <p className="mb-4 text-xs text-gray-600 dark:text-gray-400">
          {tr("Se guardan cifradas y son tuyas: otro usuario de esta instancia no las ve. Una vez guardadas no se pueden volver a leer — sólo se muestra una pista.")} </p>

        <div className="flex flex-col gap-3">
          {providers.filter((p) => p.provider !== PROVEEDOR_LOCAL).sort((a,b) => Number(b.provider === PROVEEDOR_CUSTOM) - Number(a.provider === PROVEEDOR_CUSTOM)).map((p) => {
            const v = verificaciones[p.provider];
            const cat = catalogoDe(p.provider);
            return (
              <div key={p.provider}
                   className="rounded-xl border border-gray-200 p-3 dark:border-navy-700">
                <div className="mb-2 flex items-center justify-between">
                  <span className="font-semibold text-navy-700 dark:text-white">
                    {tr(ETIQUETAS[p.provider] ?? '')}
                  </span>
                  <span className="text-xs">
                    {p.provider === PROVEEDOR_CUSTOM ? (
                      p.base_url
                        ? <span className="text-green-600 dark:text-green-400">
                            <span className="font-mono">{p.base_url}</span>
                            {p.has_key ? ' ' + tr("· clave guardada") : ' ' + tr("· sin clave (opcional)")}
                          </span>
                        : <span className="text-gray-500">{tr("sin URL configurada")}</span>
                    ) : p.has_key
                      ? <span className="text-green-600 dark:text-green-400">
                          {tr("clave guardada")} <span className="font-mono">{p.key_hint}</span>
                        </span>
                      : <span className="text-gray-500">{tr("sin clave")}</span>}
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="password"
                    autoComplete="off"
                    placeholder={p.provider === PROVEEDOR_CUSTOM
                      ? (p.has_key ? tr("Nueva clave (opcional)") : tr("API key — opcional en servidores locales"))
                      : (p.has_key ? tr("Escribí una nueva para reemplazarla") : tr("Pegá tu API key"))}
                    value={claves[p.provider] ?? ''}
                    onChange={(e) => setClaves((c) => ({ ...c, [p.provider]: e.target.value }))}
                    className="min-w-[220px] flex-1 rounded-lg border border-gray-300 px-3 py-1.5
                               text-sm dark:border-navy-600 dark:bg-navy-800 dark:text-white"
                  />
                  <button
                    onClick={() => guardar(p.provider)}
                    disabled={
                      (p.provider === PROVEEDOR_CUSTOM
                        ? !urls[p.provider]?.trim()
                        : !claves[p.provider]) || ocupado === p.provider
                    }
                    className="flex items-center gap-1 rounded-lg bg-brand-500 px-3 py-1.5 text-sm
                               text-white disabled:opacity-40"
                  >
                    <MdSave /> {tr("Guardar")} </button>
                  <button
                    onClick={() => probar(p.provider)}
                    disabled={
                      p.provider === PROVEEDOR_CUSTOM
                        ? !p.base_url || urls[p.provider] !== p.base_url || ocupado === p.provider
                        : !p.has_key || ocupado === p.provider
                    }
                    className="flex items-center gap-1 rounded-lg bg-gray-100 px-3 py-1.5 text-sm
                               text-navy-700 disabled:opacity-40 dark:bg-navy-700 dark:text-white"
                  >
                    <MdWifiTethering /> {tr("Probar")} </button>
                  {(p.provider !== PROVEEDOR_CUSTOM || p.base_url) && (
                    <button
                      onClick={() => borrar(p.provider)}
                      disabled={!(p.has_key || p.base_url) || ocupado === p.provider}
                      className="flex items-center gap-1 rounded-lg px-3 py-1.5 text-sm
                                 text-red-600 disabled:opacity-40"
                    >
                      <MdDelete /> {tr("Borrar")} </button>
                  )}
                </div>

                {/*
                  Personalizado: la URL del servidor y el modelo son parte de la
                  configuración. El catálogo (si el servidor expone /models)
                  llena el input; también se puede escribir el ID a mano — hay
                  backends locales que no listan sus modelos.
                */}
                {p.provider === PROVEEDOR_CUSTOM && (
                  <div className="mt-3 flex flex-col gap-2 rounded-lg bg-gray-50 p-3 dark:bg-navy-800">
                    <div className="flex flex-wrap gap-2">
                      {(['Ollama', 'LM Studio'] as const).map(name => (
                        <button key={name} type="button" className="rounded-lg border px-3 py-2 text-sm font-semibold dark:border-navy-600"
                          onClick={() => {
                            const port = name === 'Ollama' ? 11434 : 1234;
                            setUrls(u => ({...u, custom: `http://host.docker.internal:${port}/v1`}));
                            setModeloCustom('');
                            setClaves(c => ({...c, custom: ''}));
                            setVerificaciones({});
                          }}>{name}</button>
                      ))}
                    </div>
                    <p className="text-xs">{tr("Inicia el servidor en tu equipo y carga el modelo. Elige un acceso rápido o escribe una URL accesible desde Docker. Si el servidor requiere una clave, introdúcela antes de guardar.")}</p>
                    <input
                      type="text"
                      aria-label={tr("URL del servidor de IA")}
                      spellCheck={false}
                      placeholder={tr("URL del servidor — raíz OpenAI-compatible, p. ej. http://host.docker.internal:8080/v1 u https://openrouter.ai/api/v1")}
                      value={urls[p.provider] ?? ''}
                      onChange={(e) => setUrls((u) => ({ ...u, [p.provider]: e.target.value }))}
                      className="w-full rounded-lg border border-gray-300 px-3 py-1.5 font-mono text-xs
                                 dark:border-navy-600 dark:bg-navy-900 dark:text-white"
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      {cat && cat.disponible && cat.modelos.length > 0 && (
                        <select
                          value={cat.modelos.includes(modeloCustom) ? modeloCustom : ''}
                          onChange={(e) => e.target.value && setModeloCustom(e.target.value)}
                          className="max-w-[240px] rounded-lg border border-gray-300 px-2 py-1.5 text-xs
                                     dark:border-navy-600 dark:bg-navy-900 dark:text-white"
                        >
                          <option value="">{tr("Del catálogo (")}{cat.modelos.length})…</option>
                          {cat.modelos.map((m) => <option key={m} value={m}>{m}</option>)}
                        </select>
                      )}
                      <input
                        type="text"
                        spellCheck={false}
                        placeholder={tr("Identificador del modelo en tu servidor")}
                        value={modeloCustom}
                        onChange={(e) => setModeloCustom(e.target.value)}
                        className="min-w-[200px] flex-1 rounded-lg border border-gray-300 px-3 py-1.5
                                   font-mono text-xs dark:border-navy-600 dark:bg-navy-900 dark:text-white"
                      />
                      <button
                        onClick={() => activar(PROVEEDOR_CUSTOM, modeloCustom.trim())}
                        disabled={!p.base_url || urls[p.provider] !== p.base_url || !modeloCustom.trim() || ocupado === 'activo'}
                        className="rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white
                                   disabled:opacity-40"
                      >
                        {tr("Usar este modelo")} </button>
                    </div>
                    <p className="text-xs text-gray-500 dark:text-gray-400">
                      {tr("Guarda la URL y pulsa «Probar». Elige un modelo del catálogo o escribe su identificador y pulsa «Usar este modelo». Cambiar de servidor sustituye la conexión personalizada.")} </p>
                  </div>
                )}

                {(p.provider === PROVEEDOR_CUSTOM ? !p.base_url : !p.has_key) && cat?.razon && (
                  <p className="mt-2 text-xs text-gray-500">{cat.razon}</p>
                )}

                {/*
                  Detalle de la verificación, no un ✓/✗.
                  Cuando algo deriva, lo útil es saber QUÉ derivó: un ID de
                  modelo movido y un campo de tokens renombrado se arreglan de
                  formas distintas.
                */}
                {v && (
                  <div className="mt-3 rounded-lg bg-gray-50 p-2 dark:bg-navy-800">
                    <p className={`mb-1 text-sm font-semibold ${COLOR_ESTADO[v.estado]}`}>
                      {v.estado === 'ok' && tr("Responde como se espera")}
                      {v.estado === 'degradado' && tr("Responde, pero algo cambió")}
                      {v.estado === 'roto' && tr("No se puede usar")}
                      <span className="ml-2 font-normal text-gray-500">
                        {v.modelo_probado} · {v.elapsed_s}s
                      </span>
                    </p>
                    <ul className="flex flex-col gap-0.5">
                      {v.checks.map((c) => (
                        <li key={c.check} className="flex items-start gap-1.5 text-xs">
                          <span className="mt-0.5"><IconoEstado estado={c.estado} /></span>
                          <span className="font-mono text-gray-500">{c.check}</span>
                          <span className="text-gray-600 dark:text-gray-400">{c.detalle}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </Card>

      {/* ── Consumo ───────────────────────────────────────────────────────── */}
      {consumo && (
        <Card extra="p-5">
          <div className="mb-1 flex items-center justify-between">
            <h2 className="text-lg font-bold text-navy-700 dark:text-white">
              {tr("Consumo de")} {consumo.periodo}
            </h2>
            <button onClick={() => void cargar()}
                    className="flex items-center gap-1 text-sm text-gray-500 hover:text-brand-500">
              <MdRefresh /> {tr("Actualizar")} </button>
          </div>

          <div className="mb-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              [tr("Llamadas"), consumo.total.llamadas],
              [tr("Tokens entrada"), consumo.total.tokens_input.toLocaleString(locale === 'es' ? 'es-CL' : 'en-US')],
              [tr("Tokens salida"), consumo.total.tokens_output.toLocaleString(locale === 'es' ? 'es-CL' : 'en-US')],
              [tr("Costo estimado"), `US$ ${consumo.total.costo_estimado_usd.toFixed(4)}`],
            ].map(([k, v]) => (
              <div key={String(k)} className="rounded-xl bg-gray-50 p-3 dark:bg-navy-800">
                <p className="text-xs text-gray-500">{k}</p>
                <p className="font-mono text-lg text-navy-700 dark:text-white">{v}</p>
              </div>
            ))}
          </div>

          {/*
            La honestidad de esta cifra importa más que la cifra.
            Los tokens son reales; el costo sale de una tabla de precios que
            puede estar incompleta. Sin este aviso, un total bajo se leería como
            "gasté poco" cuando puede ser "no sé el precio de la mitad".
          */}
          <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs
                          text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/10
                          dark:text-amber-300">
            <b>{tr("El costo es una ESTIMACIÓN, no tu factura.")}</b>{' '}
            {tr("Los tokens son reales —los reporta cada proveedor—, pero el importe sale de una tabla de precios local")} {consumo.precios_actualizados
              ? <> {tr("(actualizada el")} {consumo.precios_actualizados})</>
              : <> {tr("que")} <b>{tr("todavía no está rellenada")}</b></>}
            {consumo.total.sin_precio > 0 && (
              <>{tr(", y")} <b>{consumo.total.sin_precio}</b> {tr("de las")} {consumo.total.llamadas}{' '}
                {tr("llamadas no se pudieron valorar por falta de precio")}</>
            )}{tr(". No incluye descuentos ni caché de contexto.")} </div>

          {Object.keys(consumo.por_proveedor).length > 0 && (
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-gray-500">
                    <th className="pb-1">{tr("Proveedor")}</th>
                    <th className="pb-1 text-right">{tr("Llamadas")}</th>
                    <th className="pb-1 text-right">{tr("Entrada")}</th>
                    <th className="pb-1 text-right">{tr("Salida")}</th>
                    <th className="pb-1 text-right">{tr("Estimado")}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(consumo.por_proveedor).map(([prov, t]) => (
                    <tr key={prov} className="border-t border-gray-100 dark:border-navy-700">
                      <td className="py-1">{tr(ETIQUETAS[prov] ?? prov ?? '')}</td>
                      <td className="py-1 text-right font-mono">{t.llamadas}</td>
                      <td className="py-1 text-right font-mono">{t.tokens_input.toLocaleString(locale === 'es' ? 'es-CL' : 'en-US')}</td>
                      <td className="py-1 text-right font-mono">{t.tokens_output.toLocaleString(locale === 'es' ? 'es-CL' : 'en-US')}</td>
                      <td className="py-1 text-right font-mono">
                        {t.sin_precio > 0 ? '—' : `US$ ${t.costo_estimado_usd.toFixed(4)}`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}


export default function Page() {
  return (
    <AdminGuard>
      <LLMSettings />
    </AdminGuard>
  );
}
