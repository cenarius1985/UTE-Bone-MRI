'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * PiMapPanel / PiMapsSection
 * ==========================
 * Mapa de Índice de Porosidad dual-eco por píxel sobre la anatomía del hueso:
 *   PI(x,y) = 100 · S(TE_largo) / S(TE_corto)   (señal cruda, valid_mask del mapa)
 *
 * - Los TEs se eligen con SELECTS alimentados por la rejilla de ecos DEFINIDOS
 *   del recon (GET /t2-map/{id}/pi-info) — mismo contrato que PIEcoSelector de
 *   analisis-t2: no se tipean números libres. Defaults canónicos: corto = primer
 *   eco, largo = eco más cercano a 12 200 µs (en-fase a 0,55 T); la última
 *   elección queda sticky y se re-ancla a la rejilla. Al cambiar un eco el mapa
 *   se recalcula con esos dos ecos (ecos y escala: `piConfig.ts`).
 * - El mapa se pinta en la escala natural del índice, 0–100 %, la misma en todos
 *   los mapas; `auto` (p5–p95 del propio mapa) se pide expresamente.
 * - SE VE SIN PULSAR NADA: al abrir, un mapa sin PI (o con el PI pintado en otra
 *   escala, o sin el encuadre elegido) se genera solo. Un PI hecho con otros
 *   ecos se muestra como está y el botón ofrece recalcular con los elegidos.
 * - El encuadre de la imagen (zoom en la máscara, por defecto) llega como
 *   prop `encuadre`: es la misma preferencia de vista que la del mapa T2* de al
 *   lado, así los dos se ven con el mismo recorte.
 * - El cálculo vive en POST /t2-map/{id}/pi-overlay: recalcula mapas YA calculados
 *   sin re-ajustar (lee 2 ecos + la máscara guardada) y lo deja persistido.
 * - `PiMapsSection` → paso 5 del visor: ecos y escala compartidos (unión de las
 *   rejillas de los mapas cargados) + un PI por mapa (Total/Water/Fat), en la
 *   misma grilla y debajo de los overlays T2*.
 * - `PiMapPanel`  → un mapa (página de detalle), junto a su mapa T2*.
 */

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { MdDownload, MdRefresh } from 'react-icons/md';

import Card from 'components/card';
import { ENCUADRE_POR_DEFECTO } from 'components/admin/mapas-t2/encuadreConfig';
import {
  PiCalculo, PiTes, agruparCalculos, cargarEscala, cargarTes, encuadreDelPi, etiquetaEscalaPi,
  fmtTe, guardarEscala, guardarTes, planDeApertura, tesDelPi, tesDistintosALosElegidos,
} from 'components/admin/mapas-t2/piConfig';
import { MapasT2Service } from 'services/mapasT2.service';
import type {
  Colormap, Encuadre, PiEscala, PiInfoResponse, PiOverlayResponse,
} from 'types/mapasT2.types';


interface PiSlot {
  id: string;
  label: string;
  /** Marca junto a la etiqueta (p. ej. φ = nació de la separación con ecos complejos). */
  nota?: ReactNode;
}

const AVISO_TE_INVERTIDO =
  'El TE largo debe ser mayor que el TE corto — así el PI sale menor que 100 %.';


// ── Estado y cálculo de uno o varios mapas PI ────────────────────────────────

function usePiMaps(
  slots: PiSlot[],
  colormap: Colormap,
  alpha: number,
  baseTeUs?: number | null,
  /** Encuadre de la imagen: el zoom en la máscara (por defecto) o la imagen
   *  completa. Es la preferencia de vista del módulo. */
  encuadre: Encuadre = ENCUADRE_POR_DEFECTO,
  /** Contador de «Aplicar» del visor: cada subida repinta los PI con el
   *  colormap/alpha recién aplicados a los overlays T2* (ecos y escala igual). */
  repintar = 0,
) {
  const slotIds = slots.map((s) => s.id).join(',');
  const etiquetas = useMemo(
    () => new Map(slots.map((s) => [s.id, s.label] as const)),
    [slotIds],   // eslint-disable-line react-hooks/exhaustive-deps
  );

  const [tes, setTes] = useState<number[]>([]);          // unión de las rejillas
  const [teC, setTeC] = useState<number | null>(null);
  const [teL, setTeL] = useState<number | null>(null);
  const [escala, setEscala] = useState<PiEscala>(cargarEscala);
  const [results, setResults] = useState<Record<string, PiOverlayResponse>>({});
  const [busy, setBusy] = useState(false);
  const [cargando, setCargando] = useState(true);   // leyendo ecos y PIs guardados
  const [error, setError] = useState<string | null>(null);

  const calcular = useCallback(async (ids: string[], sel: PiCalculo) => {
    setBusy(true);
    setError(null);
    const entradas = await Promise.all(ids.map((id) =>
      MapasT2Service.generatePiOverlay(id, {
        te_corto_us: sel.corto, te_largo_us: sel.largo, escala: sel.escala,
        encuadre: sel.encuadre,
        colormap, alpha, base_te_us: baseTeUs ?? null,
      })
        .then((r) => [id, r] as const)
        .catch((e) => {
          setError((prev) => (prev ? `${prev} · ` : '') + `${etiquetas.get(id) ?? id}: ${String(e)}`);
          return [id, null] as const;
        })));
    // Un mapa que falló conserva el PI que ya se veía.
    setResults((prev) => {
      const next = { ...prev };
      for (const [id, r] of entradas) if (r) next[id] = r;
      return next;
    });
    setBusy(false);
  }, [colormap, alpha, baseTeUs, etiquetas]);

  // El cálculo del montaje no debe repetirse cuando cambian el colormap o el
  // alpha del visor: se toma siempre la última versión por esta referencia.
  const calcularRef = useRef(calcular);
  useEffect(() => { calcularRef.current = calcular; }, [calcular]);

  // Montaje: unión de rejillas + PIs previos (se ven solos) + generación
  // automática de los que faltan, están pintados con otra escala o con otro
  // encuadre. Las preferencias se leen en este montaje, antes de esperar; el
  // encuadre, en el momento de armar el plan (si cambió mientras se cargaban
  // los ecos, manda el nuevo).
  const encuadreRef = useRef(encuadre);
  useEffect(() => { encuadreRef.current = encuadre; }, [encuadre]);
  useEffect(() => {
    let cancelled = false;
    const escalaIni = cargarEscala();
    setCargando(true);
    (async () => {
      // Un mapa cuya consulta falló entra con r = null y el motivo en `e`.
      const infos: Array<{ id: string; r: PiInfoResponse | null; e?: string }> = await Promise.all(
        slots.map((s) =>
          MapasT2Service.getPiInfo(s.id)
            .then((r): { id: string; r: PiInfoResponse | null; e?: string } => ({ id: s.id, r }))
            .catch((e): { id: string; r: PiInfoResponse | null; e?: string } => ({ id: s.id, r: null, e: String(e) }))));
      if (cancelled) return;
      setCargando(false);

      const previos: Record<string, PiOverlayResponse> = {};
      for (const { id, r } of infos) if (r?.pi_previo) previos[id] = r.pi_previo;

      const fallos = infos.flatMap(({ id, r, e }) => (
        r == null ? [`${etiquetas.get(id) ?? id}: ${e ?? 'error'}`] : []));
      const union = Array.from(new Set(infos.flatMap(({ r }) => r?.tes_us ?? [])))
        .sort((a, b) => a - b);
      setTes(union);
      if (union.length < 2) {
        // Sin par de ecos no se genera nada: los PI que ya están se ven como están.
        setResults(previos);
        if (fallos.length) setError(fallos.join(' · '));
        return;
      }
      const ini = cargarTes(union);
      setTeC(ini.corto);
      setTeL(ini.largo);
      if (fallos.length) setError(fallos.join(' · '));

      // Qué mapas se generan solos y con qué ecos (ver `planDeApertura`).
      const plan = planDeApertura(
        infos.flatMap(({ id, r }) => (r == null ? [] : [{ id, previo: r.pi_previo }])),
        ini,
        escalaIni,
        encuadreRef.current,
      );
      // Los que se van a generar no se enseñan con su imagen anterior (pintada
      // en otra escala, o con la imagen completa): aparecen ya con la nueva.
      const aRenovar = new Set(plan.flatMap((g) => g.ids));
      setResults(Object.fromEntries(Object.entries(previos).filter(([id]) => !aRenovar.has(id))));
      for (const g of plan) await calcularRef.current(g.ids, g.sel);
    })();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slotIds]);

  // Repintado pedido desde fuera: mismos ecos (los de cada PI guardado) y misma
  // escala; sólo cambian el colormap y la alpha. Los mapas sin PI se omiten.
  useEffect(() => {
    if (repintar === 0 || teC == null || teL == null) return;
    const plan = agruparCalculos(
      slots.flatMap((s) => {
        const r = results[s.id];
        return r ? [{ id: s.id, tes: tesDelPi(r) ?? { corto: teC, largo: teL } }] : [];
      }),
      escala,
      encuadre,
    );
    for (const g of plan) calcularRef.current(g.ids, g.sel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [repintar]);

  // El encuadre elegido cambió (página de detalle): los PI que se ven se
  // recalculan con sus mismos ecos y escala, sólo con el nuevo encuadre. El
  // montaje ya se ocupó de la primera vez.
  const encuadreAnterior = useRef(encuadre);
  useEffect(() => {
    const cambio = encuadreAnterior.current !== encuadre;
    encuadreAnterior.current = encuadre;
    if (!cambio || teC == null || teL == null) return;
    const plan = agruparCalculos(
      slots.flatMap((s) => {
        const r = results[s.id];
        if (!r || encuadreDelPi(r) === encuadre) return [];
        return [{ id: s.id, tes: tesDelPi(r) ?? { corto: teC, largo: teL } }];
      }),
      escala,
      encuadre,
    );
    for (const g of plan) calcularRef.current(g.ids, g.sel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [encuadre]);

  function cambiarTe(lado: 'corto' | 'largo', valor: number) {
    const sel: PiTes = {
      corto: lado === 'corto' ? valor : (teC ?? valor),
      largo: lado === 'largo' ? valor : (teL ?? valor),
    };
    setTeC(sel.corto);
    setTeL(sel.largo);
    if (sel.largo <= sel.corto) {
      setError(AVISO_TE_INVERTIDO);
      return;
    }
    guardarTes(sel);
    calcular(slots.map((s) => s.id), { ...sel, escala, encuadre });
  }

  function cambiarEscala(nueva: PiEscala) {
    setEscala(nueva);
    guardarEscala(nueva);
    if (teC == null || teL == null || teL <= teC) return;
    calcular(slots.map((s) => s.id), { corto: teC, largo: teL, escala: nueva, encuadre });
  }

  function recalcular() {
    if (teC == null || teL == null) return;
    if (teL <= teC) {
      setError(AVISO_TE_INVERTIDO);
      return;
    }
    guardarTes({ corto: teC, largo: teL });
    calcular(slots.map((s) => s.id), { corto: teC, largo: teL, escala, encuadre });
  }

  // Algún PI que se ve fue calculado con otros ecos que los elegidos.
  const tesSucios = teC != null && teL != null && Object.values(results).some(
    (r) => tesDistintosALosElegidos(r, { corto: teC, largo: teL }),
  );

  return {
    tes, teC, teL, escala, results, busy, cargando, error, tesSucios,
    cambiarTe, cambiarEscala, recalcular,
  };
}


// ── Selects de ecos, escala y botón ─────────────────────────────────────────

interface PiControlesProps {
  tes: number[];
  teC: number | null;
  teL: number | null;
  escala: PiEscala;
  busy: boolean;
  tesSucios: boolean;
  onTe: (lado: 'corto' | 'largo', valor: number) => void;
  onEscala: (e: PiEscala) => void;
  onRecalcular: () => void;
}

const CLS_SELECT =
  'ml-2 rounded border border-gray-300 bg-white px-2 py-1 text-xs dark:border-navy-600 dark:bg-navy-800 dark:text-gray-200';

function PiControles({
  tes, teC, teL, escala, busy, tesSucios, onTe, onEscala, onRecalcular,
}: PiControlesProps) {
  const uiText = useUiText();
  // Sin par de ecos no hay PI dual-eco: el contenedor explica cuál es el caso
  // (cargando todavía, o mapa sin rejilla).
  if (tes.length < 2) return null;
  return (
    <>
      <label
        className="flex items-center gap-1.5 text-xs font-medium text-gray-600 dark:text-gray-300"
        title={uiText("Ecos con los que se calcula el PI. Al cambiar uno, el mapa se recalcula con esos dos ecos.")}
      >
        <span className="text-gray-500 dark:text-gray-400">{uiText("TE corto")}</span>
        <select
          value={teC ?? tes[0]}
          onChange={(e) => onTe('corto', Number(e.target.value))}
          className={CLS_SELECT}
        >
          {tes.map((t) => <option key={t} value={t}>{fmtTe(t)}</option>)}
        </select>
      </label>
      <span className="text-gray-300">→</span>
      <label
        className="flex items-center gap-1.5 text-xs font-medium text-gray-600 dark:text-gray-300"
        title={uiText("Ecos con los que se calcula el PI. Al cambiar uno, el mapa se recalcula con esos dos ecos.")}
      >
        <span className="text-gray-500 dark:text-gray-400">{uiText("TE largo")}</span>
        <select
          value={teL ?? tes[tes.length - 1]}
          onChange={(e) => onTe('largo', Number(e.target.value))}
          className={CLS_SELECT}
        >
          {tes.map((t) => <option key={t} value={t}>{fmtTe(t)}</option>)}
        </select>
      </label>
      <label
        className="flex items-center gap-1.5 text-xs font-medium text-gray-600 dark:text-gray-300"
        title={uiText("0–100 %: el mismo color es el mismo PI en todos los mapas y sujetos. Automática: estira el rango a los percentiles 5–95 de cada mapa — más contraste, pero sus colores no se comparan con los de otros mapas.")}
      >
        <span className="text-gray-500 dark:text-gray-400">{uiText("Escala")}</span>
        <select
          value={escala}
          onChange={(e) => onEscala(e.target.value as PiEscala)}
          className={CLS_SELECT}
        >
          <option value="0-100">{uiText("0–100 % (igual en todos los mapas)")}</option>
          <option value="auto">{uiText("Automática (p5–p95 del mapa)")}</option>
        </select>
      </label>
      <button
        onClick={onRecalcular}
        disabled={busy || tes.length < 2}
        className={`inline-flex items-center gap-1 rounded px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50 ${
          tesSucios
            ? 'bg-amber-500 hover:bg-amber-600 animate-pulse'
            : 'bg-emerald-600 hover:bg-emerald-700'
        }`}
      >
        <MdRefresh className={busy ? 'animate-spin' : ''} />
        {busy ? uiText("Calculando…") : tesSucios ? uiText("Calcular PI con los nuevos TEs") : uiText("Recalcular PI")}
      </button>
    </>
  );
}


// ── Tarjeta de un mapa PI ───────────────────────────────────────────────────

interface PiResultCardProps {
  label: string;
  jobId: string;
  res: PiOverlayResponse;
  /** Marca junto a la etiqueta (la φ de la sesión con ecos complejos). */
  nota?: ReactNode;
  /** Sin enlaces de descarga (grilla del visor). */
  compact?: boolean;
  /** Sin marco propio: lo pone el contenedor (página de detalle). */
  sinMarco?: boolean;
}

export function PiResultCard({ label, jobId, res, nota, compact, sinMarco }: PiResultCardProps) {
  const uiText = useUiText();
  const esPng = res.fuente?.formato === 'png';
  const aviso = typeof res.fuente?.aviso === 'string' ? res.fuente.aviso : null;
  const s = res.stats;
  const fmt = (v: number | null | undefined, d = 1) =>
    v == null ? '—' : v.toLocaleString(currentRegion(), { maximumFractionDigits: d });
  const tick = encodeURIComponent(String(res.params?.generated_at ?? jobId));
  const sobre100 = s?.n_sobre_100 ?? 0;
  const escala = etiquetaEscalaPi(res);

  const marco = sinMarco ? '' : 'rounded-md border border-gray-200 bg-white p-2 dark:bg-navy-800 dark:border-navy-600';
  return (
    <div className={marco}>
      <p className="mb-2 text-center text-sm font-semibold text-gray-700 dark:text-gray-200">
        {nota && <span className="mr-1.5 inline-flex">{uiText(nota)}</span>}
        {uiText(label)}
        <span
          className="ml-2 rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300"
          title={uiText("Ecos con los que se calculó este PI (corto → largo) y escala con la que está pintado")}
        >
          PI {fmt(res.te_corto_efectivo_us, 0)}→{fmt(res.te_largo_efectivo_us, 0)} µs · {escala}
        </span>
        {esPng && (
          <span
            title={aviso ?? undefined}
            className="ml-1 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-700 dark:bg-amber-900/30 dark:text-amber-300"
          >
            PNG
          </span>
        )}
      </p>

      {/* Figura de publicación: mapa + colorbar vertical a la derecha (4x).
          Fallback al overlay clásico si la figura aún no existe (generaciones
          anteriores a la figura). */}
      <a href={`${res.figura_url ?? res.overlay_url}?v=${tick}`} target="_blank" rel="noopener noreferrer">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          key={tick}
          src={`${res.figura_url ?? res.overlay_url}?v=${tick}`}
          alt={uiText("Mapa PI {{0}}", label)}
          className="mx-auto block max-h-[70vh] max-w-full h-auto"
          style={{ imageRendering: 'pixelated' }}
          onError={(e) => {
            const el = e.target as HTMLImageElement;
            if (el.dataset.fallback) return;   // ya cayó al overlay
            el.dataset.fallback = '1';
            el.src = `${res.overlay_url}?v=${tick}`;
          }}
        />
      </a>

      {/* Colorbar horizontal sólo cuando NO hay figura compuesta disponible */}
      {!res.figura_url && (
        /* eslint-disable-next-line @next/next/no-img-element */
        <img
          key={`cb-${tick}`}
          src={`${res.colorbar_url}?v=${tick}`}
          alt={uiText("Escala PI")}
          className="mx-auto mt-2 block max-w-full"
        />
      )}

      <p className="mt-2 text-center text-xs text-gray-600 dark:text-gray-300">
        {uiText("media")} <strong>{fmt(s?.pi_mean)} %</strong> {uiText("· mediana")} {fmt(s?.pi_median)} ·
        p5 {fmt(s?.pi_p05)} · p95 {fmt(s?.pi_p95)} · {(s?.n_pixels ?? 0).toLocaleString(currentRegion())} px
      </p>
      {sobre100 > 0 && (
        <p className="mt-1 text-center text-[11px] text-amber-700 dark:text-amber-300">
          ⚠ {sobre100.toLocaleString(currentRegion())} {(sobre100 === 1 ? uiText("píxel") : uiText("píxeles"))} {uiText("sobre 100 %: se")} {(sobre100 === 1 ? uiText("pinta") : uiText("pintan"))} {uiText("como 100 %")}
        </p>
      )}

      {!compact && (
        <div className="mt-2 flex flex-wrap justify-center gap-3 text-[11px]">
          {res.figura_url && (
            <a
              href={`${res.figura_url}?v=${tick}`}
              download
              className="inline-flex items-center gap-1 rounded bg-emerald-50 px-1.5 py-0.5 font-semibold text-emerald-700 hover:underline dark:bg-emerald-900/30 dark:text-emerald-300"
            >
              <MdDownload /> {uiText("PI_figura.png (artículo, 4×, con colorbar)")}
            </a>
          )}
          <a
            href={`${res.pi_map_url}?v=${tick}`}
            download
            className="inline-flex items-center gap-1 text-brand-600 hover:underline dark:text-brand-300 font-mono"
          >
            <MdDownload /> PI_map.npy
          </a>
          <a
            href={`${res.overlay_url}?v=${tick}`}
            download
            className="inline-flex items-center gap-1 text-brand-600 hover:underline dark:text-brand-300 font-mono"
          >
            <MdDownload /> PI_overlay.png
          </a>
        </div>
      )}
      <p className="mt-1 text-center text-[10px] text-gray-400 font-mono">{jobId}</p>
    </div>
  );
}


// ── Un mapa (página de detalle) ─────────────────────────────────────────────

interface PiMapPanelProps {
  jobId: string;
  /** Los demás mapas T2* de la misma sesión: comparten ecos y escala, y su PI
   *  se ve debajo (misma rejilla que el visor) sin cambiar de pestaña. */
  vecinos?: PiSlot[];
  colormap?: Colormap;
  alpha?: number;
  /** Encuadre de la imagen, el mismo que el del mapa T2* de al lado. */
  encuadre?: Encuadre;
}

export default function PiMapPanel({
  jobId, vecinos = [], colormap = 'viridis', alpha = 0.65,
  encuadre = ENCUADRE_POR_DEFECTO,
}: PiMapPanelProps) {
  const uiText = useUiText();
  const vecinosKey = vecinos.map((v) => `${v.id}|${v.label}`).join(',');
  const slots = useMemo(
    () => [{ id: jobId, label: 'Mapa PI' }, ...vecinos.filter((v) => v.id !== jobId)],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [jobId, vecinosKey],
  );
  const pi = usePiMaps(slots, colormap, alpha, undefined, encuadre);
  const res = pi.results[jobId] ?? null;
  const otros = slots.filter((s) => s.id !== jobId && pi.results[s.id]);
  const gridCols = otros.length <= 3
    ? ['grid-cols-1', 'grid-cols-2', 'grid-cols-3'][Math.max(otros.length, 1) - 1]
    : 'grid-cols-2 xl:grid-cols-4';

  return (
    <>
    <Card extra="p-4">
      <h2 className="mb-3 text-sm font-bold text-gray-700 dark:text-gray-200">
        {uiText("Índice de porosidad dual-eco")}
      </h2>
      <div className="flex flex-wrap items-center gap-3">
        <PiControles
          tes={pi.tes}
          teC={pi.teC}
          teL={pi.teL}
          escala={pi.escala}
          busy={pi.busy}
          tesSucios={pi.tesSucios}
          onTe={pi.cambiarTe}
          onEscala={pi.cambiarEscala}
          onRecalcular={pi.recalcular}
        />
      </div>
      <p className="mt-2 text-[10px] text-gray-500 dark:text-gray-400">
        {uiText("PI = 100 · S(TE largo) / S(TE corto) · señal cruda sobre la máscara del mapa · recalcula sin re-ajustar")}
      </p>
      {pi.error && <p className="mt-2 text-xs text-red-600">{uiText(pi.error)}</p>}
      {res ? (
        <div className="mt-3">
          <PiResultCard label={uiText("Mapa PI")} jobId={jobId} res={res} sinMarco />
        </div>
      ) : (
        !pi.error && (
          <p className="mt-3 text-xs text-gray-500">
            {pi.cargando
              ? uiText("Cargando los ecos del mapa…")
              : pi.busy
                ? uiText("Calculando el mapa PI…")
                : uiText("Este mapa no tiene un par de ecos para el PI dual-eco.")}
          </p>
        )
      )}
    </Card>

    {/* PI de los demás mapas de la sesión (Total / Water / Fat), mismos ecos y
        escala: se comparan sin cambiar de pestaña. */}
    {otros.length > 0 && (
      <div className="rounded-md border border-gray-200 bg-white p-3 dark:bg-navy-800 dark:border-navy-600 lg:col-span-2">
        <p className="mb-2 text-xs font-bold text-gray-700 dark:text-gray-200">
          {uiText("PI de los demás mapas de esta sesión")}
          <span className="ml-2 text-[10px] font-normal text-gray-500 dark:text-gray-400">
            {uiText("mismos ecos y escala — en la pestaña de cada mapa está junto a su T2*")}
          </span>
        </p>
        <div className={`grid ${gridCols} gap-3`}>
          {otros.map((s) => (
            <PiResultCard
              key={s.id} label={uiText(s.label)} jobId={s.id} res={pi.results[s.id]} nota={s.nota} compact
            />
          ))}
        </div>
      </div>
    )}
    </>
  );
}


// ── Varios mapas (paso 5 del visor comparativo) ─────────────────────────────

interface PiMapsSectionProps {
  slots: PiSlot[];
  baseTeUs?: number | null;
  colormap?: Colormap;
  alpha?: number;
  /** Encuadre de la imagen, el mismo que el de los overlays T2* de arriba. */
  encuadre?: Encuadre;
  /** Sube con cada «Aplicar» del visor: repinta los PI con ese colormap/alpha. */
  repintar?: number;
}

export function PiMapsSection({
  slots, baseTeUs, colormap = 'viridis', alpha = 0.65,
  encuadre = ENCUADRE_POR_DEFECTO, repintar = 0,
}: PiMapsSectionProps) {
  const uiText = useUiText();
  const pi = usePiMaps(slots, colormap, alpha, baseTeUs, encuadre, repintar);
  const visibles = slots.filter((s) => pi.results[s.id]);
  const gridCols = slots.length === 1 ? 'grid-cols-1' : slots.length === 2 ? 'grid-cols-2' : 'grid-cols-3';

  return (
    <div className="space-y-3">
      <div className="rounded-md border border-gray-200 bg-white p-3 dark:bg-navy-800 dark:border-navy-600">
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-xs font-bold text-emerald-700 dark:text-emerald-300">
            {uiText("Índice de porosidad (dual-eco)")}
          </p>
          <PiControles
            tes={pi.tes}
            teC={pi.teC}
            teL={pi.teL}
            escala={pi.escala}
            busy={pi.busy}
            tesSucios={pi.tesSucios}
            onTe={pi.cambiarTe}
            onEscala={pi.cambiarEscala}
            onRecalcular={pi.recalcular}
          />
        </div>
        <p className="mt-2 text-[10px] text-gray-500 dark:text-gray-400">
          {uiText("PI = 100 · S(TE largo) / S(TE corto) · señal cruda sobre la máscara de cada mapa · un PI por mapa, debajo de su mapa T2*")}
        </p>
        {pi.error && <p className="mt-2 text-xs text-red-600">{uiText(pi.error)}</p>}
      </div>

      {visibles.length > 0 ? (
        <div className={`grid ${gridCols} gap-3`}>
          {visibles.map((s) => (
            <PiResultCard
              key={s.id} label={uiText(s.label)} jobId={s.id} res={pi.results[s.id]} nota={s.nota} compact
            />
          ))}
        </div>
      ) : (
        !pi.error && (
          <p className="text-xs text-gray-500">
            {pi.cargando ? uiText("Cargando los ecos de los mapas…") : pi.busy ? uiText("Calculando los mapas PI…") : uiText("Ninguno de estos mapas tiene un par de ecos para el PI dual-eco.")}
          </p>
        )
      )}
    </div>
  );
}
