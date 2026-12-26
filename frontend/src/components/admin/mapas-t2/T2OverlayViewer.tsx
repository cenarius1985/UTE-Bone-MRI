'use client';

import { useUiText } from 'components/Language';
/**
 * T2OverlayViewer
 * ===============
 * Visor lado-a-lado del overlay T2 sobre la anatomía (Etapa 8). Cada columna
 * corresponde a un mapa (Total / Water / Fat) y comparte la misma referencia
 * anatómica. Controles globales (vmin/vmax/colormap/alpha) regeneran los
 * overlays in-place vía POST /t2-map/{id}/overlay sin re-correr el ajuste.
 *
 * Todas las imágenes salen encuadradas en la máscara (zoom automático: la caja
 * cuadrada de la segmentación); «Imagen completa» se elige y se aplica al
 * momento. Es la preferencia de vista de todo el módulo y se recuerda entre
 * páginas (`encuadreConfig.ts`). Un overlay que está pintado con otro encuadre
 * que el elegido se repinta solo al montar, con los parámetros con que está.
 */

import { useEffect, useRef, useState } from 'react';
import { MdAutoFixHigh, MdRefresh } from 'react-icons/md';

import T2ColorbarLegend from 'components/admin/mapas-t2/T2ColorbarLegend';
import { PiMapsSection } from 'components/admin/mapas-t2/PiMapPanel';
import {
  AYUDA_ENCUADRE, TEXTO_ENCUADRE, avisoDeEncuadre, cargarEncuadre, encuadreDelOverlay,
  guardarEncuadre, pieDeEncuadre,
} from 'components/admin/mapas-t2/encuadreConfig';
import { MapasT2Service } from 'services/mapasT2.service';
import type {
  Colormap, Encuadre, OverlayParamsGuardados, T2StatsResponse,
} from 'types/mapasT2.types';


// ── Slot con medición de ancho real de la imagen ─────────────────────────────
// La colorbar se renderiza con el MISMO width que la imagen visible (después
// de aplicar max-h-[60vh] + max-w-full). Usa ResizeObserver para mantener el
// match en responsive.

interface OverlaySlotProps {
  label: string;
  jobId: string;
  overlayHref: string | null;
  /** Texto mientras no hay imagen que mostrar. */
  aviso?: string;
  /** Qué se está viendo: el zoom en la máscara (con el tamaño de su caja) o la
   *  imagen completa, según lo que el servidor registró del overlay. */
  pie: string | null;
  effectiveVmin: number;
  effectiveVmax: number;
  colormap: Colormap;
  showBands: boolean;
  rangeIsManual: boolean;
}

function OverlaySlot({
  label, jobId, overlayHref, aviso = 'Cargando overlay…', pie,
  effectiveVmin, effectiveVmax, colormap, showBands, rangeIsManual,
}: OverlaySlotProps) {
  const uiText = useUiText();
  const imgRef = useRef<HTMLImageElement>(null);
  const [imgWidth, setImgWidth] = useState<number | null>(null);

  // Mide el ancho renderizado del <img> (= ancho visible después de
  // max-w-full + max-h-[60vh]) y lo replica en la colorbar.
  useEffect(() => {
    const el = imgRef.current;
    if (!el) return;
    const measure = () => {
      const w = el.getBoundingClientRect().width;
      if (w > 0) setImgWidth(w);
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [overlayHref]);

  return (
    <div className="rounded-md border border-gray-200 bg-white p-2 dark:bg-navy-800 dark:border-navy-600">
      <p className="mb-2 text-center text-sm font-semibold text-gray-700 dark:text-gray-200">
        {uiText(label)}
      </p>

      {/* Imagen centrada, max 60vh alto y full width del card.
          El <img> box es exactamente la imagen visible (sin `object-contain`),
          así que ref.getBoundingClientRect().width = ancho real renderizado. */}
      {overlayHref ? (
        <img
          ref={imgRef}
          src={overlayHref}
          alt={`Overlay ${label}`}
          onLoad={() => {
            const w = imgRef.current?.getBoundingClientRect().width;
            if (w && w > 0) setImgWidth(w);
          }}
          className="mx-auto block max-h-[60vh] max-w-full h-auto"
          style={{ imageRendering: 'pixelated' }}
        />
      ) : (
        <div className="mx-auto block w-full py-12 text-center text-xs text-gray-400">
          {aviso}
        </div>
      )}

      {/* Qué encuadre tiene la imagen que se está viendo */}
      {pie && (
        <p className="mt-1 text-center text-[11px] text-gray-500 dark:text-gray-400">
          {pie}
        </p>
      )}

      {/* Colorbar — ancho exacto = ancho renderizado de la imagen */}
      <div
        className="mt-3 mx-auto"
        style={{ width: imgWidth ? `${imgWidth}px` : '100%' }}
      >
        <T2ColorbarLegend
          vminUs={effectiveVmin}
          vmaxUs={effectiveVmax}
          colormap={colormap}
          bands={showBands ? undefined : []}
          showLegend={showBands}
          title={rangeIsManual ? uiText("Escala T2* (rango manual)") : uiText("Escala T2* (auto p5–p95)")}
        />
      </div>

      <p className="mt-2 text-center text-xs text-gray-500 dark:text-gray-400 font-mono">
        {jobId}
      </p>
    </div>
  );
}

interface T2Slot {
  id: string;
  label: string;
  /**
   * URL completa del overlay (viene del backend en `job.overlay_url`). Si no se
   * provee, se intenta cargar vía `getT2Job(id)` para obtener la URL actualizada
   * desde el backend (esto evita hardcodear el layout de carpetas en el frontend).
   */
  overlayUrl?: string | null;
  colorbarUrl?: string | null;
}

interface Props {
  slots: T2Slot[];                  // 1 o 3 slots (total | water+fat | total+water+fat)
  baseTeUs?: number | null;         // TE base para anatomía (default primer TE)
  /** Se avisa cada vez que los overlays quedan repintados por su encuadre (al
   *  montar, si la preferencia es otra, y al cambiar el selector): las demás
   *  imágenes de la misma sesión —el collage— siguen al mismo encuadre. */
  onAplicar?: (encuadre: Encuadre) => void;
}

const COLORMAPS: Colormap[] = ['viridis', 'magma', 'inferno', 'turbo', 'plasma', 'cividis'];

/** Stats de cada slot; `null` si el servidor no las pudo entregar. */
type StatsPorSlot = Record<string, T2StatsResponse | null>;

export default function T2OverlayViewer({ slots, baseTeUs, onAplicar }: Props) {
  const uiText = useUiText();
  const [colormap, setColormap] = useState<Colormap>('viridis');
  const [alpha, setAlpha] = useState(0.65);
  const [vmin, setVmin] = useState<number | null>(null);
  const [vmax, setVmax] = useState<number | null>(null);
  const [showBands, setShowBands] = useState(true);   // mostrar bandas anatómicas en la colorbar
  const [tick, setTick] = useState(0);       // cache-bust de las URLs
  // El servidor deja los PNG de los jobs una hora en la caché del navegador:
  // cada visita los pide con su propio número, porque un `?v=` de una visita
  // anterior puede traer la imagen de antes de un repintado.
  const vista = useRef(Date.now());
  // Sube con cada «Aplicar»: los PI de abajo se repintan con el colormap/alpha
  // recién aplicados a los overlays (sus ecos y su escala no cambian).
  const [piRepintar, setPiRepintar] = useState(0);

  // Encuadre de las imágenes: el zoom en la máscara (por defecto) o la imagen
  // completa. Es la preferencia de vista de todo el módulo y se recuerda.
  const [encuadre, setEncuadre] = useState<Encuadre>(cargarEncuadre);
  // El último valor, para leerlo después de una espera sin que lo congele el
  // cierre del efecto que espera.
  const encuadreRef = useRef(encuadre);
  useEffect(() => { encuadreRef.current = encuadre; }, [encuadre]);
  const onAplicarRef = useRef(onAplicar);
  useEffect(() => { onAplicarRef.current = onAplicar; }, [onAplicar]);

  // URLs reales de overlay/colorbar por slot — pueden venir en props o
  // consultarse al backend tras regenerar
  const [urls, setUrls] = useState<Record<string, { overlay: string | null; colorbar: string | null }>>({});

  // Stats por slot (p5/p95 reales, caja del zoom y parámetros con que está
  // pintado el overlay). Se cargan una vez al montar; no se refetchean al
  // cambiar vmin/vmax manuales.
  const [statsBySlot, setStatsBySlot] = useState<StatsPorSlot>({});
  const [statsListas, setStatsListas] = useState(false);
  // Repintados en curso y lo que se le avisa al usuario mientras tanto.
  const [repintando, setRepintando] = useState(0);
  const [avisoRepintado, setAvisoRepintado] = useState<string | null>(null);
  // Orden del último repintado pedido: si se pide otro antes de que termine el
  // anterior, a la pantalla sólo llega el último.
  const ordenPintura = useRef(0);

  // Cargar URLs iniciales — primero las pasadas por props; si vacías, consultar
  // backend con un retry corto (el job puede haber terminado hace milisegundos y
  // el GET aún no devolver overlay_url consolidada).
  // Re-dispara cuando cambian las URLs de los slots (caso típico: el padre las
  // pasa undefined al primer mount y las completa cuando termina el polling).
  useEffect(() => {
    let cancelled = false;

    async function fetchOverlayWithRetry(id: string): Promise<string | null> {
      for (let attempt = 0; attempt < 5; attempt++) {
        try {
          const job = await MapasT2Service.getT2Job(id);
          if (job.overlay_url) return job.overlay_url;
        } catch {
          // sigue intentando
        }
        if (attempt < 4) {
          // backoff 200 → 400 → 800 → 1600 ms
          await new Promise(r => setTimeout(r, 200 * Math.pow(2, attempt)));
        }
      }
      return null;
    }

    (async () => {
      const results = await Promise.all(slots.map(async (s) => {
        if (s.overlayUrl) {
          return { id: s.id, overlay: s.overlayUrl, colorbar: s.colorbarUrl ?? null };
        }
        const overlay = await fetchOverlayWithRetry(s.id);
        return { id: s.id, overlay, colorbar: null };
      }));
      if (cancelled) return;
      const next: typeof urls = {};
      for (const r of results) next[r.id] = { overlay: r.overlay, colorbar: r.colorbar };
      setUrls(next);
    })();

    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    slots.map(s => s.id).join(','),
    slots.map(s => s.overlayUrl ?? '').join(','),
  ]);

  // Cargar stats en paralelo para todos los slots — usadas como defaults p5/p95
  // si vmin/vmax del usuario son null, y para saber con qué encuadre está
  // pintado cada overlay.
  useEffect(() => {
    let cancelled = false;
    setStatsListas(false);
    Promise.all(
      slots.map(s =>
        MapasT2Service.getStats(s.id)
          .then((st): [string, T2StatsResponse | null] => [s.id, st])
          .catch((): [string, null] => [s.id, null]),
      ),
    ).then(async (resultados) => {
      if (cancelled) return;
      const next: StatsPorSlot = {};
      for (const [id, st] of resultados) next[id] = st;
      setStatsBySlot(next);
      setStatsListas(true);
      // Un overlay pintado con otro encuadre que el elegido se repinta aquí,
      // con los parámetros con que está (sólo cambia el recorte). Pasa cuando
      // la preferencia recordada es «imagen completa»: los mapas recién
      // calculados ya salen con el zoom.
      const enc = encuadreRef.current;
      const aRepintar = resultados.filter(([, st]) => st && encuadreDelOverlay(st) !== enc);
      if (aRepintar.length === 0) return;
      await repintar(
        aRepintar.map(([id]) => id), enc,
        (id) => next[id]?.overlay_params ?? null,
        avisoDeEncuadre(enc), true,
      );
      if (!cancelled) onAplicarRef.current?.(enc);
    });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slots.map(s => s.id).join(',')]);

  // ── Repintar overlays ──────────────────────────────────────────────────────

  /** Parámetros de pintura del visor: lo que dicen sus controles. */
  function paramsDeControles(): OverlayParamsGuardados {
    return { vmin_us: vmin, vmax_us: vmax, colormap, alpha, base_te_us: baseTeUs ?? null };
  }

  /** Repinta los overlays de `ids` con el encuadre `enc` y los parámetros de
   *  pintado que devuelva `paramsDe` para cada uno. Con `ocultar`, las imágenes
   * no se enseñan hasta estar las nuevas (cambia el encuadre: no debe verse la
   * imagen anterior). Nunca falla: si el servidor no puede, se siguen
   *  mostrando las imágenes que había. */
  async function repintar(
    ids: string[],
    enc: Encuadre,
    paramsDe: (id: string) => OverlayParamsGuardados | null,
    aviso: string,
    ocultar: boolean,
  ) {
    const orden = ++ordenPintura.current;
    setRepintando((n) => n + (ocultar ? 1 : 0));
    setAvisoRepintado(aviso);
    try {
      const respuestas = await Promise.all(ids.map((id) => {
        const p = paramsDe(id);
        return MapasT2Service.regenerateOverlay(id, {
          vmin_us: p?.vmin_us ?? null,
          vmax_us: p?.vmax_us ?? null,
          colormap: p?.colormap ?? 'viridis',
          alpha: p?.alpha ?? 0.65,
          base_te_us: p?.base_te_us ?? null,
          encuadre: enc,
        });
      }));
      if (orden !== ordenPintura.current) return;   // hubo uno posterior: manda ése
      // Actualizar las URLs con la respuesta fresca del backend (incluye colorbar)
      setUrls((prev) => {
        const next = { ...prev };
        ids.forEach((id, i) => {
          next[id] = {
            overlay: respuestas[i].overlay_url,
            colorbar: respuestas[i].colorbar_url,
          };
        });
        return next;
      });
      // Lo que quedó registrado (el encuadre con que está pintado ahora)
      setStatsBySlot((prev) => {
        const next = { ...prev };
        ids.forEach((id, i) => {
          if (next[id]) next[id] = { ...next[id], overlay_params: respuestas[i].params };
        });
        return next;
      });
      setTick((t) => t + 1);
    } catch {
      /* se siguen mostrando las imágenes que había */
    } finally {
      setRepintando((n) => n - (ocultar ? 1 : 0));
    }
  }

  function aplicar() {
    repintar(slots.map((s) => s.id), encuadre, paramsDeControles, 'Repintando…', false)
      .then(() => setPiRepintar((n) => n + 1));
  }

  function cambiarEncuadre(enc: Encuadre) {
    setEncuadre(enc);
    guardarEncuadre(enc);
    // Se aplica al momento, con los parámetros de pintura del visor. Los PI de
    // abajo se recalculan solos con el nuevo encuadre (su propio efecto): aquí
    // no sube `piRepintar`, que los repintaría dos veces.
    repintar(slots.map((s) => s.id), enc, paramsDeControles, avisoDeEncuadre(enc), true)
      .then(() => onAplicarRef.current?.(enc));
  }

  // ── Render ──────────────────────────────────────────────────────────────────

  const gridCols = slots.length === 1 ? 'grid-cols-1' : slots.length === 2 ? 'grid-cols-2' : 'grid-cols-3';

  return (
    <div className="space-y-3">
      {/* Controles globales */}
      <div className="rounded-md border border-gray-200 bg-white p-3 dark:bg-navy-800 dark:border-navy-600">
        <div className="flex flex-wrap items-center gap-3">
          <label className="text-xs font-medium text-gray-600 dark:text-gray-300">
            Colormap:
            <select
              value={colormap}
              onChange={(e) => setColormap(e.target.value as Colormap)}
              className="ml-2 rounded border border-gray-200 bg-white px-2 py-1 text-xs dark:bg-navy-700 dark:text-white dark:border-navy-600"
            >
              {COLORMAPS.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </label>

          <label className="text-xs font-medium text-gray-600 dark:text-gray-300">
            Alpha: {alpha.toFixed(2)}
            <input
              type="range" min="0" max="1" step="0.05"
              value={alpha}
              onChange={(e) => setAlpha(parseFloat(e.target.value))}
              className="ml-2 align-middle"
            />
          </label>

          <label className="text-xs font-medium text-gray-600 dark:text-gray-300">
            vmin (µs):
            <input
              type="number"
              value={vmin ?? ''}
              onChange={(e) => setVmin(e.target.value ? parseFloat(e.target.value) : null)}
              placeholder={uiText("auto p5")}
              className="ml-2 w-24 rounded border border-gray-200 bg-white px-2 py-1 text-xs dark:bg-navy-700 dark:text-white dark:border-navy-600"
            />
          </label>

          <label className="text-xs font-medium text-gray-600 dark:text-gray-300">
            vmax (µs):
            <input
              type="number"
              value={vmax ?? ''}
              onChange={(e) => setVmax(e.target.value ? parseFloat(e.target.value) : null)}
              placeholder={uiText("auto p95")}
              className="ml-2 w-24 rounded border border-gray-200 bg-white px-2 py-1 text-xs dark:bg-navy-700 dark:text-white dark:border-navy-600"
            />
          </label>

          <label className="text-xs font-medium text-gray-600 dark:text-gray-300 inline-flex items-center gap-1">
            <input
              type="checkbox"
              checked={showBands}
              onChange={(e) => setShowBands(e.target.checked)}
              className="align-middle"
            />
            {uiText("Bandas anatómicas")}
          </label>

          {/* Encuadre de todas las imágenes de la sesión (overlays, PI y collage):
              se aplica al momento y se recuerda para la próxima vez. */}
          <label
            className="text-xs font-medium text-gray-600 dark:text-gray-300"
            title={AYUDA_ENCUADRE}
          >
            {uiText("Encuadre:")}
            <select
              value={encuadre}
              onChange={(e) => cambiarEncuadre(e.target.value as Encuadre)}
              className="ml-2 rounded border border-gray-200 bg-white px-2 py-1 text-xs dark:bg-navy-700 dark:text-white dark:border-navy-600"
            >
              {(Object.keys(TEXTO_ENCUADRE) as Encuadre[]).map((e) => (
                <option key={e} value={e}>{TEXTO_ENCUADRE[e]}</option>
              ))}
            </select>
          </label>

          <button
            onClick={aplicar}
            className="ml-auto inline-flex items-center gap-1 rounded bg-brand-500 px-3 py-1.5 text-xs font-semibold text-white hover:bg-brand-600"
          >
            <MdAutoFixHigh /> {uiText("Aplicar")}
          </button>
          <button
            onClick={() => { setVmin(null); setVmax(null); setColormap('viridis'); setAlpha(0.65); }}
            className="inline-flex items-center gap-1 rounded border border-gray-200 bg-white px-2 py-1 text-xs text-gray-700 hover:bg-gray-50 dark:bg-navy-800 dark:text-gray-300 dark:border-navy-600"
          >
            <MdRefresh /> {uiText("Defaults")}
          </button>
        </div>
      </div>

      {/* Grid de overlays */}
      <div className={`grid ${gridCols} gap-3`}>
        {slots.map((s) => {
          const u = urls[s.id];
          const st = statsBySlot[s.id];
          const overlayHref = u?.overlay ? `${u.overlay}?v=${vista.current}-${tick}` : null;
          const effectiveVmin = vmin ?? st?.t2_p05_us ?? 0;
          const effectiveVmax = vmax ?? st?.t2_p95_us ?? 5000;
          // Hasta saber con qué encuadre está pintado —y mientras se repinta por
          // el encuadre— la imagen no se enseña: nunca tiene que aparecer con el
          // encuadre anterior.
          const esperando = !statsListas || repintando > 0;
          return (
            <OverlaySlot
              key={s.id}
              label={uiText(s.label)}
              jobId={s.id}
              overlayHref={esperando ? null : overlayHref}
              aviso={repintando > 0 ? (avisoRepintado ?? undefined) : undefined}
              pie={st ? pieDeEncuadre(encuadreDelOverlay(st), st.recorte_mascara) : null}
              effectiveVmin={effectiveVmin}
              effectiveVmax={effectiveVmax}
              colormap={colormap}
              showBands={showBands}
              rangeIsManual={vmin !== null || vmax !== null}
            />
          );
        })}
      </div>

      {/* Índice de porosidad dual-eco por píxel sobre la anatomía: un PI por
          mapa, en la misma columna que su overlay T2*. Se calcula solo al abrir;
          ecos y escala (0–100 % por defecto) se eligen ahí mismo, con el mismo
          encuadre que los overlays. */}
      <PiMapsSection
        slots={slots.map((s) => ({ id: s.id, label: `PI ${s.label.replace('T2 ', '')}` }))}
        baseTeUs={baseTeUs ?? null}
        colormap={colormap}
        alpha={alpha}
        encuadre={encuadre}
        repintar={piRepintar}
      />
    </div>
  );
}
