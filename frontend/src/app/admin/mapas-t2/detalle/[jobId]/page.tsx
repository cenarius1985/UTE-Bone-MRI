'use client';

import { currentRegion, useUiText } from 'components/Language';
/**
 * Detalle de un análisis de Mapas T2
 * ==================================
 * Página exclusiva por job (t2_/t2w_/t2f_/wf_/seg_), linkeada desde el
 * listado del historial en /admin/mapas-t2.
 *
 * Para un mapa T2, arriba lleva las PESTAÑAS de su sesión (T2 Total | T2
 * Water | T2 Fat) seguidas de las vistas del mapa: «Gráficas» (las gráficas
 * de distribución del informe), «Estadísticas del ajuste» y «Archivos». Así
 * la vista del mapa tiene todo el ancho: el mapa T2* sobre la anatomía junto
 * al panel de Índice de Porosidad, cada uno con su escala a la vista.
 *
 * Todas las imágenes salen encuadradas en la máscara (zoom automático: la caja
 * cuadrada de la segmentación); «Imagen completa» se elige y se aplica al
 * momento. Un análisis anterior al encuadre —o pintado en el otro— se rehace
 * solo al abrirlo o al cambiar el selector, con los parámetros con que está.
 */

import {
  useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode,
} from 'react';
import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import {
  MdArrowBack, MdContentCopy, MdDelete, MdDownload, MdInfoOutline, MdOpenInNew,
  MdPictureAsPdf,
} from 'react-icons/md';

import Card from 'components/card';
import CorticalAreaCalculator from 'components/admin/mapas-t2/CorticalAreaCalculator';
import DistribucionCharts from 'components/admin/mapas-t2/DistribucionCharts';
import HistogramDataTable from 'components/admin/mapas-t2/HistogramDataTable';
import PiMapPanel from 'components/admin/mapas-t2/PiMapPanel';
import T2ColorbarLegend from 'components/admin/mapas-t2/T2ColorbarLegend';
import type { Colormap } from 'components/admin/mapas-t2/colormaps';
import {
  AYUDA_ENCUADRE, TEXTO_ENCUADRE, avisoDeEncuadre, cargarEncuadre, encuadreDeMetadata,
  encuadreDelOverlay, guardarEncuadre, pieDeEncuadre, recorteDeMetadata,
} from 'components/admin/mapas-t2/encuadreConfig';
import { useAncho } from 'components/admin/mapas-t2/useAncho';
import { anchoDeBloques } from 'components/admin/mapas-t2/tamanoDeImagen';
import { MapasT2Service } from 'services/mapasT2.service';
import type { Encuadre, RecorteMascara, T2StatsResponse } from 'types/mapasT2.types';
import {
  EntradaHmrgc, KIND_META, MARCA_FASE_HMRGC, HistoryItem, downloadableFiles, entradaHmrgcDe,
  etiquetaConHora, etiquetasRepetidas, fmtDate, idSujetoDe, mainImageInfo,
  naceDeSeparacionConFase, publicUrl, separacionesConFase, tabOrder, tituloDeAnalisis,
} from 'components/admin/mapas-t2/historyUtils';

/** Colores de las series, iguales a los del gráfico del histograma. */
const SERIE_COLOR: Record<string, string> = { total: '#2563eb', water: '#0d9488', fat: '#ea580c' };

/** Los colormaps que sabe dibujar la escala (los del visor). */
const COLORMAPS: Colormap[] = ['viridis', 'magma', 'inferno', 'turbo', 'plasma', 'cividis'];

/** Vistas de un mapa T2 que acompañan a las pestañas de su sesión. */
type Ficha = 'mapa' | 'graficas' | 'estadisticas' | 'archivos';

const FICHAS: { id: Ficha; label: string; title: string }[] = [
  {
    id: 'graficas',
    label: 'Gráficas',
    title: 'Histograma, escala logarítmica, distribución acumulada y señal media por eco: '
      + 'las mismas gráficas del informe PDF',
  },
  {
    id: 'estadisticas',
    label: 'Estadísticas del ajuste',
    title: 'Píxeles ajustados, T2* media, mediana, percentiles y R² medio de este mapa',
  },
  {
    id: 'archivos',
    label: 'Archivos',
    title: 'Descargas de este análisis y datos con que se calculó',
  },
];

const CLS_PESTANA = 'rounded-t px-4 py-2 text-sm font-semibold transition-colors';
const CLS_PESTANA_ACTIVA =
  'bg-white text-brand-700 border-x border-t border-gray-200 -mb-px '
  + 'dark:bg-navy-900/60 dark:text-brand-300 dark:border-navy-600';
const CLS_PESTANA_INACTIVA = 'text-gray-500 hover:text-gray-800 dark:text-gray-400 dark:hover:text-gray-200';

/** Las series Water/Fat no son ecos medidos: texto de referencia para leer su T2*. */
const AVISO_SERIE_SEPARADA = (
  'Serie separada por hmrGC: se reconstruye desde un R2* compartido (un solo R2* por píxel, ' +
  'común a agua y grasa), así que este T2* no es independiente de cada componente —sobre agua ' +
  're-deriva 1/R2* del mapa de hmrGC y sobre grasa arrastra además la envolvente de su espectro ' +
  'multi-pico—. Estimar un T2* independiente para agua y grasa requiere evaluar otro modelo de ajuste.'
);


/** Qué entró a hmrGC y qué sale de él. Lo primero lo dice la separación misma
 *  (`entradaHmrgcDe`, compartido con el listado). */
const SALE_DEL_HMRGC =
  'Salen los cinco mapas, y con ellos se RECONSTRUYEN las series Water y Fat con un solo R2* por ' +
  'píxel, común a agua y grasa: su T2* no es independiente de cada componente.';

const TEXTO_ENTRADA_HMRGC: Record<EntradaHmrgc, string> = {
  complejo:
    'Entran los ecos complejos de la reconstrucción (archivos .npy, con su fase), alineados con la ' +
    'misma corrección que las magnitudes. Ningún PNG participa en la separación. ' + SALE_DEL_HMRGC,
  magnitud: 'Entra sólo la magnitud de los ecos alineados, sin fase (fase = 0). ' + SALE_DEL_HMRGC,
  sin_registro:
    'Entra sólo la magnitud de los ecos alineados, sin fase (fase = 0); esta separación es anterior ' +
    'al registro explícito del dato. ' + SALE_DEL_HMRGC,
};


/** Una imagen de mapa agrandada sin interpolar: cada píxel original queda en
 *  pantalla como un bloque cuadrado de un número ENTERO de píxeles, y todos
 *  iguales —el mayor que cabe en el ancho disponible—. Así se ve nítido a
 *  cualquier tamaño de ventana y aprovecha el sitio: con la ventana más ancha
 *  salen bloques más grandes, nunca estirados de forma dispareja.
 *
 *  `caja` es el lado de la caja encuadrada en píxeles de la imagen original
 *  (el zoom en la máscara); sin él —o si la imagen no fue agrandada un número
 *  entero de veces— se conservan enteros los píxeles de la imagen.
 *  Si no cabe entera, se reduce hasta el ancho disponible. El pie y la escala
 *  van dentro, alineados con los bordes de la imagen. `textoEnEspera`
 *  reemplaza a la imagen mientras se rehace (nunca se ve con el encuadre
 *  anterior). */
function MarcoDeImagen({ src, alt, enlace, textoEnEspera, caja, children }: {
  src: string;
  alt: string;
  enlace: string;
  textoEnEspera: string | null;
  caja: number | null;
  children?: ReactNode;
}) {
  const uiText = useUiText();
  // Se mide el contenedor (siempre a todo el ancho de la carta), no la caja
  // cuyo ancho se fija: si no, al fijarlo se dejaría de ver el ancho real.
  const ref = useRef<HTMLDivElement>(null);
  const ancho = useAncho(ref);
  const [natural, setNatural] = useState<{ w: number } | null>(null);

  let estilo: CSSProperties | undefined;
  if (natural && ancho > 0) {
    const anchoFijo = anchoDeBloques(natural.w, ancho, caja);
    if (anchoFijo) estilo = { width: anchoFijo };
  }

  return (
    <div ref={ref} className="w-full">
      <div className="mx-auto max-w-full" style={estilo}>
        {textoEnEspera ? (
          <p className="py-12 text-center text-xs text-gray-400">{textoEnEspera}</p>
        ) : (
          <a href={enlace} target="_blank" rel="noopener noreferrer" title={uiText("Abrir en pestaña nueva")}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={src}
              alt={alt}
              className="block h-auto w-full"
              style={{ imageRendering: 'pixelated' }}
              onLoad={(e) => setNatural({ w: e.currentTarget.naturalWidth })}
            />
          </a>
        )}
        {children}
      </div>
    </div>
  );
}


export default function MapaT2DetallePage() {
  const uiText = useUiText();
  const params = useParams<{ jobId: string }>();
  const router = useRouter();
  const jobIdParam = params?.jobId ?? '';

  const [items, setItems] = useState<HistoryItem[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [activeJob, setActiveJob] = useState<string>(jobIdParam);
  const [stats, setStats] = useState<T2StatsResponse | null>(null);
  const [statsError, setStatsError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  // Vista de un mapa T2 (las pestañas de arriba); los demás kinds no la usan.
  const [ficha, setFicha] = useState<Ficha>('mapa');

  // Cargar el historial completo una vez y derivar item + sesión
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await fetch('/api/mapas-t2/api/v1/history?limit=200', { cache: 'no-store' })
          .then((r) => r.json());
        if (!cancelled) setItems(data.items || []);
      } catch (e) {
        if (!cancelled) setLoadError(String(e));
      }
    })();
    return () => { cancelled = true; };
  }, []);

  // Reset al navegar con otro jobId (p. ej. cambiar de pestaña con URL)
  useEffect(() => {
    setActiveJob(jobIdParam);
    setFicha('mapa');
  }, [jobIdParam]);

  const item = useMemo(
    () => (items ?? []).find((x) => x.job_id === activeJob) ?? null,
    [items, activeJob],
  );

  /** Sesión = mismos segmentation_ref/recon que el item clickeado. */
  const sesion = useMemo(() => {
    if (!item) return [] as HistoryItem[];
    return (items ?? [])
      .filter((x) => {
        const sid = (i: HistoryItem) =>
          i.kind === 'segmentation' ? i.job_id : (i.segmentation_ref ?? `huerfano_${i.job_id}`);
        return sid(x) === (item.kind === 'segmentation'
          ? item.job_id
          : (item.segmentation_ref ?? `huerfano_${item.job_id}`))
          && x.fecha_reconstruccion === item.fecha_reconstruccion
          && x.carpeta_reconstruccion === item.carpeta_reconstruccion;
      })
      .sort((a, b) => tabOrder(a) - tabOrder(b));
  }, [items, item]);

  // Stats del mapa activo (sólo t2_map)
  const loadStats = useCallback(async (jid: string, kind: string | undefined) => {
    setStats(null);
    setStatsError(null);
    if (kind !== 't2_map') return;
    try {
      setStats(await MapasT2Service.getStats(jid));
    } catch (e) {
      setStatsError(String(e));
    }
  }, []);

  useEffect(() => {
    if (item) loadStats(item.job_id, item.kind);
  }, [item?.job_id, item?.kind, loadStats, item]);

  // ── Encuadre de las imágenes ────────────────────────────────────────────────
  // Todas las imágenes de la página (la principal y el PI) se ven con el mismo
  // encuadre: el zoom en la máscara (por defecto) o la imagen completa. Es la
  // preferencia de vista de todo el módulo y se recuerda entre páginas.
  const [encuadre, setEncuadre] = useState<Encuadre>(cargarEncuadre);

  // Imagen principal de una segmentación o de una separación: con qué encuadre
  // y con qué caja quedó pintada, según su metadata. `null` = todavía no se
  // sabe; `sinPie` = no se pudo leer (la imagen se muestra como está).
  // (La de un mapa T2 sale de sus stats, que ya carga la página.)
  const [pintadoLeido, setPintadoLeido] = useState<{
    id: string; encuadre: Encuadre; recorte: RecorteMascara | null; sinPie: boolean;
  } | null>(null);

  // El servidor deja los PNG de los jobs una hora en la caché del navegador:
  // cada vez que la imagen principal se rehace cambia `imgTick`, y cada visita
  // lleva su propio número adelante —un `?v=` de otra visita puede traer la
  // imagen de antes de un rehacer—.
  const vista = useRef(Date.now());
  const [imgTick, setImgTick] = useState(0);
  // Rehacer la imagen principal en curso (por id): no se pide dos veces.
  const rehaciendo = useRef(new Set<string>());
  // Elecciones (id|encuadre) cuyo rehacer ya falló en esta visita: no se
  // insiste, y la imagen se muestra como está, con el pie del encuadre que tiene.
  const fallidos = useRef(new Set<string>());

  // Con qué encuadre quedó pintada la imagen principal de una segmentación o de
  // una separación (lo que registró el backend).
  useEffect(() => {
    const id = activeJob;
    const kind = item?.kind;
    if (!item || (kind !== 'segmentation' && kind !== 'wf')) return;
    let cancelled = false;
    setPintadoLeido(null);
    (async () => {
      let leido: { encuadre: Encuadre; recorte: RecorteMascara | null };
      try {
        if (kind === 'segmentation') {
          const meta = await MapasT2Service.getSegmentation(id);
          leido = {
            encuadre: encuadreDeMetadata('segmentation', meta),
            recorte: recorteDeMetadata('segmentation', meta),
          };
        } else {
          const r = await fetch(publicUrl(item, 'metadata.json'), { cache: 'no-store' });
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          const meta: Record<string, unknown> = await r.json();
          leido = {
            encuadre: encuadreDeMetadata('wf', meta),
            recorte: recorteDeMetadata('wf', meta),
          };
        }
      } catch {
        // No se pudo leer: se muestra la imagen como está, sin pie, y no se
        // intenta rehacerla (no se sabe con qué encuadre está).
        if (!cancelled) setPintadoLeido({ id, encuadre: 'completa', recorte: null, sinPie: true });
        return;
      }
      if (!cancelled) setPintadoLeido({ id, ...leido, sinPie: false });
    })();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeJob, item?.kind]);

  /** Con qué encuadre está pintada la imagen principal, según el servidor;
   *  `null` mientras no se sabe. */
  const leido = pintadoLeido?.id === activeJob ? pintadoLeido : null;
  const pintado: Encuadre | null = item?.kind === 't2_map'
    ? (stats ? encuadreDelOverlay(stats) : statsError ? encuadre : null)
    : (leido ? (leido.sinPie ? encuadre : leido.encuadre) : null);

  // La imagen principal se rehace sola cuando está pintada con otro encuadre
  // que el elegido: al abrir un análisis anterior al zoom, o al cambiar el
  // selector. Un mapa T2 se repinta con los parámetros con que está (sólo
  // cambia el recorte); los valores del mapa nunca se vuelven a calcular.
  useEffect(() => {
    const id = activeJob;
    const kind = item?.kind;
    if (!item || pintado === null || pintado === encuadre) return;
    if (rehaciendo.current.has(id) || fallidos.current.has(`${id}|${encuadre}`)) return;

    const enc = encuadre;
    const params = stats?.overlay_params ?? null;
    rehaciendo.current.add(id);
    (async () => {
      // Lo que contesta el servidor se aplica aunque mientras tanto cambió la
      // elección o la pestaña: dice la verdad del disco, y los guards por id
      // impiden que caiga sobre otro análisis.
      try {
        if (kind === 't2_map') {
          const r = await MapasT2Service.regenerateOverlay(id, { ...params, encuadre: enc });
          setStats((s) => (s?.t2_map_id === id ? { ...s, overlay_params: r.params } : s));
        } else if (kind === 'segmentation') {
          const r = await MapasT2Service.regenerateSegmentationPreview(id, enc);
          setPintadoLeido((p) => (p?.id === id
            ? { id, encuadre: r.encuadre, recorte: r.recorte, sinPie: false } : p));
        } else {
          const r = await MapasT2Service.regenerateCollage(id, enc);
          setPintadoLeido((p) => (p?.id === id
            ? { id, encuadre: r.encuadre, recorte: r.recorte, sinPie: false } : p));
        }
      } catch {
        fallidos.current.add(`${id}|${enc}`);
      } finally {
        rehaciendo.current.delete(id);
      }
      // También cuando falla: la pantalla vuelve a mostrar la imagen que hay.
      setImgTick((t) => t + 1);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeJob, item?.kind, encuadre, stats, pintadoLeido, pintado]);

  function cambiarEncuadre(nuevo: Encuadre) {
    setEncuadre(nuevo);
    guardarEncuadre(nuevo);
    // Se aplica al momento: el efecto de arriba rehace la imagen principal si
    // está pintada con el encuadre anterior (y el panel del PI hace lo propio
    // con sus mapas). Una elección que antes falló se vuelve a intentar.
    fallidos.current.clear();
    setImgTick((t) => t + 1);
  }

  /** La imagen no se enseña hasta saber con qué encuadre está —y mientras se
   *  rehace por el encuadre—: nunca tiene que aparecer con el encuadre anterior. */
  const rehacerFallido = pintado !== null && fallidos.current.has(`${activeJob}|${encuadre}`);
  const esperando = pintado !== null && pintado !== encuadre && !rehacerFallido;
  const recorte: RecorteMascara | null | undefined = item?.kind === 't2_map'
    ? (statsError ? null : stats?.recorte_mascara)
    : leido?.recorte;
  const conPie = pintado !== null && (item?.kind === 't2_map' ? !statsError : !leido?.sinPie);

  async function copyId(id: string) {
    try { await navigator.clipboard.writeText(id); } catch {/* ignore */}
  }

  async function eliminar() {
    if (!item || deleting) return;
    if (!confirm(uiText("¿Eliminar {{0}} {{1}}?", KIND_META[item.kind]?.label || item.kind, item.job_id))) return;
    setDeleting(true);
    try {
      if (item.kind === 'segmentation') {
        await MapasT2Service.deleteSegmentation(item.job_id);
      } else if (item.kind === 'wf') {
        await fetch(`/api/mapas-t2/api/v1/wf-separation/${item.job_id}`, { method: 'DELETE' });
      } else {
        await fetch(`/api/mapas-t2/api/v1/t2-map/${item.job_id}`, { method: 'DELETE' });
      }
      router.push('/admin/mapas-t2');
    } catch (e) {
      alert(uiText("Error al eliminar: {{0}}", e));
      setDeleting(false);
    }
  }

  const fmt = (v: number | null | undefined, d = 1) =>
    v == null ? '—' : v.toLocaleString(currentRegion(), { maximumFractionDigits: d });

  // ── Estados de carga ────────────────────────────────────────────────────────
  if (loadError) {
    return <div className="p-6 text-sm text-red-600">{uiText("Error cargando el análisis:")} {loadError}</div>;
  }
  if (items === null) {
    return <div className="p-6 text-sm text-gray-500">{uiText("Cargando análisis…")}</div>;
  }
  if (!item) {
    return (
      <div className="space-y-4 p-6">
        <p className="text-sm text-red-600">
          {uiText("No se encontró el análisis")} <code className="font-mono">{jobIdParam}</code> {uiText("en el historial.")}
        </p>
        <Link href="/admin/mapas-t2" className="text-sm text-brand-600 hover:underline dark:text-brand-300">
          {uiText("← Volver al listado")}
        </Link>
      </div>
    );
  }

  const meta = KIND_META[item.kind];
  const esMapa = item.kind === 't2_map';
  const idSujeto = idSujetoDe(item);
  const mainImg = mainImageInfo(item);
  // Cada rehacer y cada visita piden la imagen de nuevo (ver `imgTick`).
  const imgSrc = mainImg ? `${mainImg.url}?v=${vista.current}-${imgTick}` : null;
  const files = downloadableFiles(item);
  const mapasSesion = sesion.filter((x) => x.kind === 't2_map');
  // Reproceso con la misma máscara: dos pestañas «T2 Water» se distinguen por su hora,
  // y la marca φ dice cuál nació de la separación con ecos complejos.
  const etiquetasRepetidasSesion = etiquetasRepetidas(mapasSesion);
  const conFaseSesion = separacionesConFase(sesion);
  // Los demás mapas T2* de la sesión: su PI se ve junto al del mapa activo,
  // con los mismos ecos y la misma escala. Misma etiqueta que su pestaña (con
  // hora si hay repetidos) y la marca φ si nació de la separación compleja.
  const piVecinos = esMapa
    ? mapasSesion
      .filter((m) => m.job_id !== item.job_id)
      .map((m) => ({
        id: m.job_id,
        label: `PI ${etiquetaConHora(m, etiquetasRepetidasSesion).replace(/^T2 /, '')}`,
        nota: naceDeSeparacionConFase(m, conFaseSesion) ? (
          <span className={MARCA_FASE_HMRGC.className} title={uiText(MARCA_FASE_HMRGC.title)}>
            {uiText(MARCA_FASE_HMRGC.texto)}
          </span>
        ) : undefined,
      }))
    : [];

  // ── La escala del mapa T2*: con el rango y el colormap con que está pintado ──
  // (los del último repintado o, si nunca se repintó, los del cálculo: los
  // percentiles 5–95 del mapa). Si el servidor no los trae, esos percentiles.
  const op = stats?.overlay_params;
  const rangoGuardado = op?.vmin_us != null && op.vmax_us != null && op.vmax_us > op.vmin_us;
  const p05 = stats?.t2_p05_us ?? null;
  const p95 = stats?.t2_p95_us ?? null;
  const vminEscala = rangoGuardado ? op.vmin_us : p05;
  const vmaxEscala = rangoGuardado ? op.vmax_us : p95;
  const conEscala = vminEscala != null && vmaxEscala != null && vmaxEscala > vminEscala;
  const colormapEscala: Colormap = COLORMAPS.includes(op?.colormap as Colormap)
    ? (op?.colormap as Colormap)
    : 'viridis';
  const escalaAutomatica = p05 != null && p95 != null && vminEscala != null && vmaxEscala != null
    && Math.abs(vminEscala - p05) < 0.01 && Math.abs(vmaxEscala - p95) < 0.01;
  const tituloEscala = `Escala T2* (µs) · ${colormapEscala}`
    + (escalaAutomatica ? ' · percentiles 5–95 del mapa' : '');

  // ── Cartas ──────────────────────────────────────────────────────────────────

  /** El mapa (o la imagen principal del análisis), con el encuadre elegido. */
  const cartaPrincipal = (
    <Card extra="p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-bold text-gray-700 dark:text-gray-200">
          {esMapa ? uiText("Mapa T2* sobre la anatomía") : uiText("Visualización")}
        </h2>
        <div className="flex flex-wrap items-center gap-3">
          {/* Encuadre de todas las imágenes de esta página (la principal y
              el PI): se aplica al momento y se recuerda para la próxima vez. */}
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
          <span className="font-mono text-[10px] text-gray-400">
            {item.fecha_reconstruccion}/{item.carpeta_reconstruccion}
          </span>
        </div>
      </div>
      {mainImg ? (
        esMapa ? (
          // Cada píxel original como un bloque entero, del mayor tamaño que
          // cabe (véase `MarcoDeImagen`), con el pie y la escala al ancho justo
          // de la imagen.
          <MarcoDeImagen
            src={imgSrc ?? mainImg.url}
            alt={mainImg.alt}
            enlace={imgSrc ?? mainImg.url}
            textoEnEspera={esperando
              ? (pintado === null ? 'Cargando la imagen…' : avisoDeEncuadre(encuadre))
              : null}
            caja={pintado === 'mascara' && recorte ? recorte.x1 - recorte.x0 : null}
          >
            {/* Qué se está viendo: el zoom en la máscara (con el tamaño de su
                caja) o la imagen completa, según lo que registró el servidor. */}
            {conPie && pintado && !esperando && (
              <p className="mt-1 text-center text-[11px] text-gray-500 dark:text-gray-400">
                {pieDeEncuadre(pintado, recorte)}
              </p>
            )}
            {/* La escala del mapa tal como está pintado, dibujada aquí (no la
                imagen pequeña del servidor): los números van en HTML y se leen
                igual a cualquier ancho. */}
            {stats && conEscala && (
              <div className="mt-2">
                <T2ColorbarLegend
                  vminUs={vminEscala}
                  vmaxUs={vmaxEscala}
                  colormap={colormapEscala}
                  bands={[]}
                  showLegend={false}
                  height={16}
                  mostrarAyuda={false}
                  maxMarcas={5}
                  title={tituloEscala}
                />
              </div>
            )}
            <p className="mt-2 text-center text-[10px] text-gray-400">
              {uiText("Escala con la que se pintó este mapa. Para cambiar rango, colormap o transparencia use el visor del módulo.")}
            </p>
          </MarcoDeImagen>
        ) : (
          <>
            {esperando ? (
              // Hasta saber con qué encuadre está —y mientras se rehace para
              // el elegido— no se enseña: nunca aparece con el encuadre anterior.
              <p className="py-12 text-center text-xs text-gray-400">
                {pintado === null ? uiText("Cargando la imagen…") : avisoDeEncuadre(encuadre)}
              </p>
            ) : (
              <a href={imgSrc ?? mainImg.url} target="_blank" rel="noopener noreferrer" title={uiText("Abrir en pestaña nueva")}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  key={item.job_id}
                  src={imgSrc ?? mainImg.url}
                  alt={mainImg.alt}
                  className="mx-auto block max-h-[65vh] max-w-full h-auto"
                  style={{ imageRendering: 'pixelated' }}
                />
              </a>
            )}
            {/* Qué se está viendo: el zoom en la máscara (con el tamaño de su
                caja) o la imagen completa, según lo que registró el servidor. */}
            {conPie && pintado && !esperando && (
              <p className="mt-1 text-center text-[11px] text-gray-500 dark:text-gray-400">
                {pieDeEncuadre(pintado, recorte)}
              </p>
            )}
          </>
        )
      ) : (
        <p className="text-xs text-gray-500">{uiText("Sin imagen disponible.")}</p>
      )}
    </Card>
  );

  /** Datos exactos del histograma de este mapa. */
  const cartaHistograma = stats && (
    <Card extra="p-4">
      <h3 className="mb-2 text-sm font-bold text-gray-700 dark:text-gray-200">
        {uiText("Distribución T2* (µs) — datos del histograma")}
      </h3>
      <HistogramDataTable
        idSujeto={idSujeto || undefined}
        series={[{
          key: (item.serie ?? 'total') as 'total' | 'water' | 'fat',
          label: item.serie === 'water' ? 'Water' : item.serie === 'fat' ? 'Fat' : 'Total',
          color: SERIE_COLOR[item.serie ?? 'total'],
          t2MapId: item.job_id,
          hist: stats.histogram,
        }]}
      />
    </Card>
  );

  /** Estadísticas del ajuste: a todo el ancho, los números a la izquierda y el
   *  cálculo del área a la derecha. */
  const cartaEstadisticas = (
    <Card extra="p-4">
      <h3 className="mb-2 text-sm font-bold text-gray-700 dark:text-gray-200">
        {uiText("Estadísticas del ajuste")}
      </h3>
      {statsError && <p className="text-xs text-red-600">{statsError}</p>}
      {stats ? (
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
          <div className="space-y-1 text-xs text-gray-600 dark:text-gray-300">
            <p>{uiText("Píxeles ajustados:")} <strong>{stats.n_pixels_fitted.toLocaleString(currentRegion())}</strong> / {stats.n_pixels_cortical.toLocaleString(currentRegion())} {uiText("corticales")}</p>
            {/*
              Divergencia numérica (T2 ~1e18 µs): esos píxeles quedaron
              FUERA de las stats de arriba — sin esta línea, la resta
              ajustados−corticales es un número que nadie explica.
            */}
            {(stats.n_pixels_diverged ?? 0) > 0 && (
              <p className="text-amber-600 dark:text-amber-400">
                ⚠ {stats.n_pixels_diverged.toLocaleString(currentRegion())} {uiText("píxeles con ajuste divergido (T2 > 1 s): excluidos de media/percentiles/histograma")}
              </p>
            )}
            <p>{uiText("T2* media:")} <strong>{fmt(stats.t2_mean_us)} µs</strong> {uiText("· mediana")} {fmt(stats.t2_median_us)} µs</p>
            <p>p5 {fmt(stats.t2_p05_us)} · p25 {fmt(stats.t2_p25_us)} · p75 {fmt(stats.t2_p75_us)} · p95 {fmt(stats.t2_p95_us)} µs</p>
            {stats.r2_mean != null && <p>{uiText("R² medio:")} {fmt(stats.r2_mean, 3)}</p>}
          </div>
          <div>
            {item.n_pixels_fit != null && item.n_pixels_fit > 0 && (
              <CorticalAreaCalculator nPixels={item.n_pixels_fit} pixelLabel="ajustados" />
            )}
          </div>
        </div>
      ) : !statsError && <p className="text-xs text-gray-500">{uiText("Cargando…")}</p>}
    </Card>
  );

  /** Descargas y datos con que se calculó el análisis. */
  const cartaArchivos = (
    <Card extra="p-4">
      <h3 className="mb-2 text-sm font-bold text-gray-700 dark:text-gray-200">{uiText("Archivos")}</h3>
      <ul className="space-y-1 text-xs">
        {files.map((f) => (
          <li key={f.filename}>
            <a
              href={publicUrl(item, f.filename)}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-brand-600 hover:underline dark:text-brand-300 font-mono"
            >
              <MdDownload className="h-3.5 w-3.5" /> {uiText(f.label)}
            </a>
          </li>
        ))}
      </ul>
      {esMapa && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <a
            href={MapasT2Service.exportExcelUrl(item.job_id)}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 dark:bg-emerald-900/30 dark:text-emerald-300 dark:border-emerald-700"
          >
            <MdDownload className="h-3.5 w-3.5" /> {uiText("Excel multi-hoja")}
          </a>
          <a
            href={MapasT2Service.reportPdfUrl(item.job_id)}
            target="_blank"
            rel="noopener noreferrer"
            title={uiText("Informe en PDF (tamaño oficio): identificación, imágenes, distribución, señal por eco, calidad y separación agua/grasa. Se descarga como <id_análisis>_<id_sujeto>.pdf")}
            className="inline-flex items-center gap-1 rounded border border-rose-300 bg-rose-50 px-2 py-1 text-xs font-semibold text-rose-700 hover:bg-rose-100 dark:bg-rose-900/30 dark:text-rose-300 dark:border-rose-700"
          >
            <MdPictureAsPdf className="h-3.5 w-3.5" /> Informe (PDF)
          </a>
          <a
            href={MapasT2Service.reportPdfUrl(item.job_id, true)}
            target="_blank"
            rel="noopener noreferrer"
            title={uiText("Abrir el informe en una pestaña nueva")}
            className="inline-flex items-center gap-1 text-xs text-gray-600 hover:underline dark:text-gray-300"
          >
            <MdOpenInNew className="h-3.5 w-3.5" /> {uiText("ver")}
          </a>
        </div>
      )}
      <div className="mt-3 space-y-0.5 text-[10px] font-mono text-gray-500 dark:text-gray-400">
        {item.algoritmo && <p>{uiText("algoritmo:")} {item.algoritmo}</p>}
        {item.modelo && <p>{uiText("modelo:")} {item.modelo}</p>}
        {item.elapsed_s != null && <p>elapsed: {item.elapsed_s.toFixed(2)} s</p>}
        {item.n_echoes != null && <p>{uiText("ecos:")} {item.n_echoes}</p>}
        {item.segmentation_ref && <p className="break-all">seg_ref: {item.segmentation_ref}</p>}
        {item.wf_separation_ref && <p className="break-all">wf_ref: {item.wf_separation_ref}</p>}
      </div>
    </Card>
  );

  /** Qué entró a hmrGC (sólo separaciones). */
  const cartaOtros = item.kind === 'wf' && (
    <Card extra="p-4">
      <h3 className="mb-2 text-sm font-bold text-gray-700 dark:text-gray-200">{uiText("Otros")}</h3>
      <p className="text-xs text-gray-500 flex items-center gap-1">
        <MdInfoOutline /> {uiText("Los mapas T2 water/fat de esta sesión están en sus pestañas del listado.")}
      </p>
      <div className="mt-2 rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-800 dark:bg-amber-900/20 dark:text-amber-200 dark:border-amber-700">
        <p className="font-semibold">{uiText("Qué entra a hmrGC y qué sale de él")}</p>
        <p className="mt-1">{TEXTO_ENTRADA_HMRGC[entradaHmrgcDe(item)]}</p>
        <p className="mt-1">
          {uiText("Lo registrado en esta separación (qué entró, rejilla de R2*, series en flotante) está en el")} <code className="font-mono">metadata.json</code> {uiText("de Archivos y en la hoja Separaciones del Excel general.")}
        </p>
      </div>
    </Card>
  );

  return (
    <div className="space-y-4 p-4">
      {/* Cabecera */}
      <div className="flex flex-wrap items-center gap-3">
        <Link
          href="/admin/mapas-t2"
          className="inline-flex items-center gap-1 rounded border border-gray-200 bg-white px-3 py-1.5 text-xs text-gray-700 hover:bg-gray-50 dark:bg-navy-800 dark:text-gray-300 dark:border-navy-600"
        >
          <MdArrowBack /> {uiText("Volver al listado")}
        </Link>
        <span className={`rounded px-2 py-0.5 text-xs font-semibold ${meta?.cls}`}>
          {uiText(meta?.label) || item.kind}
          {item.serie && ` · ${item.serie === 'water' ? 'Water' : item.serie === 'fat' ? 'Fat' : item.serie}`}
        </span>
        <code className="font-mono text-xs text-gray-600 dark:text-gray-300">{item.job_id}</code>
        <button
          onClick={() => copyId(item.job_id)}
          title={uiText("Copiar ID")}
          className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-200"
        >
          <MdContentCopy />
        </button>
        {idSujeto && (
          <>
            <span
              className="rounded bg-brand-50 px-2 py-0.5 text-xs font-bold text-brand-700 dark:bg-brand-900/30 dark:text-brand-300"
              title={uiText("Id del sujeto de prueba (== Paciente.codigo_estudio): la carpeta de reconstrucción sin el prefijo horario. Es la clave para cruzar este análisis con los demás del mismo sujeto y con el Excel general.")}
            >
              {uiText("Sujeto")} {idSujeto}
            </span>
            <button
              onClick={() => copyId(idSujeto)}
              title={uiText("Copiar id del sujeto")}
              className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-200"
            >
              <MdContentCopy />
            </button>
          </>
        )}
        <span className="ml-auto text-xs text-gray-500">{fmtDate(item.created_at)}</span>
        <button
          onClick={eliminar}
          disabled={deleting}
          className="inline-flex items-center gap-1 rounded border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50 disabled:opacity-50 dark:bg-navy-800 dark:border-red-700"
        >
          <MdDelete /> {uiText("Eliminar")}
        </button>
      </div>

      {/* Pestañas de la sesión (alternar sin volver al listado) y, en un mapa
          T2, sus vistas: Gráficas, Estadísticas del ajuste y Archivos. */}
      {(mapasSesion.length > 1 || esMapa) && (
        <div
          role="tablist"
          aria-label={uiText("Mapas de la sesión y vistas del análisis")}
          className="flex flex-wrap gap-1 border-b border-gray-200 dark:border-navy-600"
        >
          {mapasSesion.map((m) => {
            const activa = m.job_id === item.job_id && ficha === 'mapa';
            return (
              <button
                key={m.job_id}
                role="tab"
                aria-selected={activa}
                onClick={() => { setActiveJob(m.job_id); setFicha('mapa'); }}
                title={tituloDeAnalisis(m)}
                className={`${CLS_PESTANA} ${activa ? CLS_PESTANA_ACTIVA : CLS_PESTANA_INACTIVA}`}
              >
                {etiquetaConHora(m, etiquetasRepetidasSesion)}
                {naceDeSeparacionConFase(m, conFaseSesion) && (
                  <span className={`ml-1.5 ${MARCA_FASE_HMRGC.className}`} title={uiText(MARCA_FASE_HMRGC.title)}>
                    {uiText(MARCA_FASE_HMRGC.texto)}
                  </span>
                )}
                {m.n_pixels_fit != null && (
                  <span className="ml-1.5 text-[10px] font-normal opacity-70">
                    {m.n_pixels_fit.toLocaleString(currentRegion())} px
                  </span>
                )}
              </button>
            );
          })}
          {esMapa && FICHAS.map((f) => (
            <button
              key={f.id}
              role="tab"
              aria-selected={ficha === f.id}
              onClick={() => setFicha(f.id)}
              title={uiText(f.title)}
              className={`${CLS_PESTANA} ${ficha === f.id ? CLS_PESTANA_ACTIVA : CLS_PESTANA_INACTIVA}`}
            >
              {uiText(f.label)}
            </button>
          ))}
        </div>
      )}

      {esMapa ? (
        <>
          {/* Vista del mapa: todo el ancho para las imágenes —el mapa T2* sobre
              la anatomía junto al panel de Índice de Porosidad, cada uno con su
              escala a la vista. */}
          {ficha === 'mapa' && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                {cartaPrincipal}
                {/* Índice de porosidad: se calcula solo al abrir, con los ecos
                    elegidos, y se pinta 0–100 %. `key` = al cambiar de pestaña
                    arranca limpio (nunca el PI del mapa anterior bajo el mapa
                    nuevo). Con el mismo encuadre que el mapa T2* de al lado. */}
                <PiMapPanel
                  key={item.job_id}
                  jobId={item.job_id}
                  vecinos={piVecinos}
                  encuadre={encuadre}
                />
              </div>
              {cartaHistograma}
              {(item.serie === 'water' || item.serie === 'fat') && (
                <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800 dark:bg-amber-900/20 dark:text-amber-200 dark:border-amber-700">
                  <p className="mb-1 flex items-center gap-1 font-semibold">
                    <MdInfoOutline /> {uiText("Cómo leer este mapa")}
                  </p>
                  <p>{AVISO_SERIE_SEPARADA}</p>
                </div>
              )}
            </div>
          )}

          {/* Las gráficas de distribución del informe */}
          {ficha === 'graficas' && (
            <Card extra="p-4">
              <DistribucionCharts key={item.job_id} jobId={item.job_id} />
            </Card>
          )}

          {ficha === 'estadisticas' && cartaEstadisticas}
          {ficha === 'archivos' && cartaArchivos}
        </>
      ) : (
        // Segmentaciones y separaciones: la carta ancha y, al lado, Archivos y Otros.
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
          <div className="xl:col-span-2 space-y-4">{cartaPrincipal}</div>
          <div className="space-y-4">
            {cartaArchivos}
            {cartaOtros}
          </div>
        </div>
      )}
    </div>
  );
}
